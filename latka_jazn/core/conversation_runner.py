from __future__ import annotations

import inspect
from dataclasses import asdict
from typing import Any

from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_composition import RuntimeCompositionRoot
from latka_jazn.core.conversation_state_store import ConversationStateStore
from latka_jazn.core.memory_intent_contract import is_session_dialogue_reference, parse_session_turn_reference, session_history_forbidden
from latka_jazn.core.conversation_channel import canonical_chat_command, normalize_model_channel_config
from latka_jazn.core.json_types import json_object
from latka_jazn.core.model_executor_preflight import host_generation_requested
from latka_jazn.core.model_transport_failure import model_failure_projection, terminal_model_failure
from latka_jazn.core.runtime_session_state import RuntimeSessionStateStore
from latka_jazn.core.runtime_truth_gate import apply_runtime_truth_gate
from latka_jazn.core.session_provenance import (
    build_session_provenance,
    project_turn_session_load,
    repair_final_visible_integrity,
    validate_final_visible_integrity,
)
from latka_jazn.core.turn_execution import TurnExecutionContext, TurnPublicationDenied
from latka_jazn.core.session_cleanup import discard_session_persistence_active, session_cleanup_scope
from latka_jazn.core.turn_diagnostics import (
    DiagnosticSeverity,
    FailureKind,
    TurnStage,
)
from latka_jazn.core.turn_timeout import runtime_turn_timeout_seconds
from latka_jazn.core.visible_integrity import enforce_integrity_consensus
from latka_jazn.memory.memory_tier_status import inspect_memory_tier_store
from latka_jazn.memory.runtime_memory import RuntimeMemoryWriteContext
from latka_jazn.memory.runtime_memory_install import install_runtime_memory
from latka_jazn.memory.wake_state_runtime import WakeStateRuntimeBridge
from latka_jazn.version import schema_version
from latka_jazn.core.conversation_turn_api import RunnerOperations

SCHEMA_VERSION = schema_version("runtime_session")


def _with_targeted_session_recall(
    store: ConversationStateStore | None,
    session_id: str,
    user_text: str,
    conversation_history: dict[str, Any],
    *,
    allow_history: bool,
) -> dict[str, Any]:
    """Attach a verified requested turn without replay, writes or memory promotion."""
    reference = parse_session_turn_reference(user_text)
    if reference is None:
        return conversation_history
    if not allow_history:
        lookup = {"ok": False, "status": "history_disabled"}
    elif store is None:
        # Missing store cannot supply accepted provenance; never guess a turn.
        lookup = {"ok": False, "status": "history_unavailable"}
    else:
        # The selector is passed to the verified store; quote/role metadata is
        # interpreted later by a deterministic runtime-only path.
        lookup = store.lookup_accepted_turn(
            session_id, **{key: value for key, value in reference.items()
                           if key in {"selector", "ordinal", "turn_id"}}
        )
    return {**conversation_history, "targeted_recall": lookup}


def _update_runtime_session_state(
    state: Any,
    *,
    user_text: str,
    visible_text: str,
    intent: str,
    route: str,
    task_state: dict[str, Any] | None = None,
) -> None:
    """Update canonical and minimal session-state implementations compatibly."""
    update = getattr(state, "update")
    kwargs: dict[str, Any] = {
        "user_text": user_text,
        "intent": intent,
        "route": route,
    }
    try:
        parameters = inspect.signature(update).parameters.values()
    except (TypeError, ValueError):
        parameters = ()
    supports_visible_text = any(
        parameter.name == "visible_text"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    if supports_visible_text:
        kwargs["visible_text"] = visible_text
    supports_task_state = any(
        parameter.name == "task_state"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    if supports_task_state and task_state is not None:
        kwargs["task_state"] = task_state
    update(**kwargs)
    if not supports_visible_text:
        try:
            setattr(state, "last_visible_text", visible_text)
        except (AttributeError, TypeError):
            pass


def _host_finalization_pending(result: dict[str, Any], *, can_continue: bool) -> tuple[bool, list[str]]:
    """Recognize a complete, safe phase-1 contract without treating it as a final answer."""
    decision = json_object(result.get("conversation_decision"))
    if terminal_model_failure(decision) is not None:
        # A failed or unavailable selected executor does not authorize host phase-2.
        return False, []
    runtime_turn = json_object(result.get("runtime_turn_contract"))
    final_contract = json_object(result.get("final_response_contract"))
    if not host_generation_requested(result):
        return False, []
    truth_gate = json_object(result.get("runtime_truth_gate"))
    blocked_for_host_generation = bool(
        truth_gate.get("normal_response_allowed") is False
        and "model_guided_speech_required" in (truth_gate.get("errors") or [])
    )
    # A blocked runtime disclosure may still occupy final_visible_text while the
    # canonical phase-1 contract requests host language generation. It is not a
    # displayable answer and must not prevent the daemon job from entering
    # awaiting_host_finalization. Any genuinely accepted runtime final remains
    # terminal and bypasses phase 2.
    if str(result.get("final_visible_text") or "").strip() and not blocked_for_host_generation:
        return False, []

    trace = json_object(result.get("trace"))
    timestamp_contract = json_object(decision.get("timestamp_contract"))
    required_values = {
        "turn_id": trace.get("turn_id") or runtime_turn.get("turn_id") or final_contract.get("turn_id"),
        "trace_id": trace.get("trace_id") or runtime_turn.get("trace_id") or final_contract.get("trace_id"),
        "timestamp_header": trace.get("timestamp_header")
        or runtime_turn.get("timestamp_header")
        or final_contract.get("timestamp_header"),
        "timezone": final_contract.get("timezone")
        or trace.get("timezone")
        or timestamp_contract.get("timezone")
        or timestamp_contract.get("timezone_key"),
        "timestamp_sample_iso": final_contract.get("timestamp_sample_iso")
        or timestamp_contract.get("sample_iso"),
        "timestamp_source": final_contract.get("timestamp_source")
        or timestamp_contract.get("source"),
        "author_id": final_contract.get("author_id"),
        "author_label": final_contract.get("author_label"),
        "author_source": final_contract.get("author_source"),
        "state_emoticon": final_contract.get("state_emoticon") or decision.get("state_emoticon"),
    }
    missing = [name for name, value in required_values.items() if not str(value or "").strip()]
    timestamp_trusted = (
        final_contract.get("timestamp_trusted")
        if isinstance(final_contract.get("timestamp_trusted"), bool)
        else timestamp_contract.get("trusted")
    )
    if not isinstance(timestamp_trusted, bool):
        missing.append("timestamp_trusted")
    if not can_continue:
        missing.append("turn_context")
    return not missing, missing


class ConversationRunner(RunnerOperations):
    """Canonical session owner and execution boundary for every chat adapter."""

    def __init__(
        self,
        config: JaznConfig | None = None,
        *,
        session_id: str | None = None,
        no_carryover: bool = False,
        source_client: str = "runtime_session",
    ) -> None:
        self.config = config or JaznConfig()
        self.composition = RuntimeCompositionRoot(self.config)
        self.engine = self.composition.create_engine()
        self.transactional_memory_install_status = install_runtime_memory(self.engine)
        self.state_store = RuntimeSessionStateStore(self.config.root)
        self.conversation_state_store = ConversationStateStore(self.config.root)
        self.state = self.state_store.load_or_create(
            session_id=session_id,
            source_client=source_client,
            no_carryover=no_carryover,
        )
        self.wake_state_bridge = WakeStateRuntimeBridge(self.config)
        self.wake_state_runtime_status = self.wake_state_bridge.hydrate_l1(
            session_id=self.state.session_id
        )
        self.restart_continuity_status = self.state_store.verify_loaded_continuity(
            self.state,
            self.wake_state_runtime_status,
        )
        self.no_carryover = no_carryover
        self._last_locally_accepted_turn_id: str | None = None
        self._checkpoint_state_unchanged = True
        self._checkpoint_write_revoked: bool = False
        self._daemon_owned_session: bool = False
        self._turn_count = int(
            self.state_store.last_load_metadata.get("continuity_turn_count") or 0
        )

    def _wake_state_runtime_payload(self) -> dict[str, Any]:
        status = getattr(self, "wake_state_runtime_status", None)
        to_dict = getattr(status, "to_dict", None)
        if callable(to_dict):
            payload = json_object(to_dict())
            payload["restart_continuity"] = dict(
                getattr(self, "restart_continuity_status", {}) or {}
            )
            return payload
        return {
            "schema_version": schema_version("wake_state_runtime"),
            "status": "not_initialized",
            "ok": False,
            "context": None,
            "l1_memory_id": None,
            "errors": ["wake_state_bridge_not_initialized"],
            "truth_boundary": (
                "Minimalna lub testowa sesja nie uruchomiła mostu wake_state. "
                "Brak pakietu ciągłości nie jest dowodem pustej pamięci."
            ),
        }

    def _transactional_memory_status_payload(self) -> dict[str, Any]:
        install_status = getattr(self, "transactional_memory_install_status", None)
        if install_status is None:
            return {
                "available": False,
                "reason": "installer_not_initialized",
                "install": None,
                "store": None,
                "truth_boundary": (
                    "Minimalna lub testowa sesja nie uruchomiła instalatora pamięci poprzednia linia runtime. "
                    "Brak statusu nie jest dowodem pustej ani uszkodzonej pamięci."
                ),
            }
        return {
            "available": True,
            "install": install_status.to_dict(),
            "store": inspect_memory_tier_store(
                install_status.database_path,
                full=False,
            ).to_dict(),
            "truth_boundary": (
                "Status L1/L2/L3 jest diagnostyką po zatwierdzeniu tury. "
                "Nie dowodzi poprawnego recall ani aktywnej tożsamości."
            ),
        }

    def _execute_user_text(
        self,
        user_text: str,
        *,
        client: str = "runtime_session",
        lifecycle: str = "runtime_session",
        session_id_source: str | None = None,
        process_reused: bool = True,
        request_id: str | None = None,
        previous_user_text: str | None = None,
        previous_visible_text: str | None = None,
        command: str | None = None,
        model_channel_config: dict[str, Any] | None = None,
        _turn_context: TurnExecutionContext | None = None,
    ) -> dict[str, Any]:
        config = getattr(self, "config", None)
        audit_db_path = getattr(config, "audit_db_path", None) if config is not None else None
        turn_context = _turn_context or TurnExecutionContext.create(
            request_id=request_id,
            session_id=self.state.session_id,
            timeout_seconds=runtime_turn_timeout_seconds(config),
            audit_db_path=audit_db_path,
        )
        if turn_context.daemon_execution_authority is not None:
            self._daemon_owned_session = True
        persistence_available = config is not None
        memory_context_token = None
        bind_memory_context = getattr(
            getattr(self.engine, "runtime_memory", None), "bind_context", None
        )
        if callable(bind_memory_context):
            memory_context_token = bind_memory_context(
                RuntimeMemoryWriteContext(
                    session_id=self.state.session_id,
                    turn_id=turn_context.turn_id,
                    actor="user",
                    active_goal="validated_runtime_turn",
                )
            )
        if not persistence_available:
            turn_context.record_technical_event(
                "runtime_session_config_unavailable",
                {
                    "canonical_persistence_available": False,
                    "audit_persistence_available": False,
                },
            )
        live_previous_user = str(previous_user_text or "").strip() or None
        current_previous_user = live_previous_user or (
            str(self.state.last_user_text or "").strip() or None
        )
        current_previous_visible = str(
            previous_visible_text or getattr(self.state, "last_visible_text", None) or ""
        ).strip() or None
        turn_scoped_no_carryover = bool(self.no_carryover and not current_previous_user)
        turn_scoped_no_carryover = turn_scoped_no_carryover or session_history_forbidden(user_text)
        if turn_scoped_no_carryover or is_session_dialogue_reference(user_text):
            current_previous_user = current_previous_visible = None
        conversation_history = (
            {
                "schema_version": "conversation_context_projection/v1",
                "session_id": self.state.session_id,
                "turns": [],
                "total_turn_count": 0,
                "selected_turn_count": 0,
                "omitted_turn_count": 0,
                "compaction_mode": "disabled_for_no_carryover",
            }
            if turn_scoped_no_carryover
            else self.conversation_state_store.load_context_projection(self.state.session_id)
        )
        # A no-carryover turn has no authorized session store to read.
        # Synthetic integrity fixtures may intentionally omit that store.
        if turn_scoped_no_carryover:
            if parse_session_turn_reference(user_text) is not None:
                conversation_history["targeted_recall"] = {
                    "ok": False,
                    "status": "history_disabled",
                }
        else:
            conversation_history = _with_targeted_session_recall(
                self.conversation_state_store,
                self.state.session_id,
                user_text,
                conversation_history,
                allow_history=not self.no_carryover,
            )
        # Capture evidence BEFORE this turn can mutate or persist any state.
        turn_load_metadata = project_turn_session_load(
            session_id=self.state.session_id,
            initial_load_metadata=self.state_store.last_load_metadata,
            conversation_history=conversation_history,
            last_locally_accepted_turn_id=getattr(self, "_last_locally_accepted_turn_id", None),
            previous_user_text=self.state.last_user_text,
            previous_visible_text=getattr(self.state, "last_visible_text", None),
            history_allowed=not turn_scoped_no_carryover,
            checkpoint_state_unchanged=getattr(self, "_checkpoint_state_unchanged", False),
        )
        ctx = {
            "client": client,
            "lifecycle": lifecycle,
            "session_id": self.state.session_id,
            "no_carryover": turn_scoped_no_carryover,
            "request_id": turn_context.request_id,
            "trace_id": turn_context.trace_id,
            "conversation_history": conversation_history,
            "_turn_context": turn_context,
            "wake_state_runtime": self._wake_state_runtime_payload(),
        }
        if command is not None:
            ctx["command"] = canonical_chat_command(command)
        if model_channel_config is not None:
            ctx["model_channel_config"] = normalize_model_channel_config(model_channel_config)
        previous_task_state = dict(getattr(self.state, "task_state", {}) or {})
        if current_previous_user:
            ctx["previous_user_text"] = current_previous_user
            if not live_previous_user:
                ctx["previous_detected_intent"] = self.state.last_intent
                ctx["previous_runtime_route"] = self.state.last_route
            if previous_task_state:
                ctx["previous_task_state"] = previous_task_state
        if current_previous_visible:
            ctx["previous_visible_text"] = current_previous_visible
        try:
            envelope = self.engine.process_turn(user_text, client_context=ctx)
            with turn_context.stage("final_result_serialization"):
                env = envelope.to_dict()
                decision = (env.get("cognitive_frame") or {}).get(
                    "conversation_decision"
                ) or {}
                runtime_provenance = decision.get("runtime_provenance") or {}
                memory_recall_observability = dict(
                    (env.get("cognitive_frame") or {}).get("memory_recall_observability")
                    or {}
                )
                memory_recall_contract = dict(
                    (env.get("cognitive_frame") or {}).get("memory_recall_contract")
                    or {}
                )
                result = {
                    "schema_version": SCHEMA_VERSION,
                    "session": self.state.to_dict(),
                    "session_id_source": session_id_source or "generated",
                    "trace": env.get("trace"),
                    "conversation_decision": decision,
                    "runtime_turn_contract": env.get("runtime_turn_contract"),
                    "final_response_contract": env.get("final_response_contract"),
                    "final_visible_text": env.get("final_visible_text"),
                    "runtime_provenance": runtime_provenance,
                    "exact_runtime_text": runtime_provenance.get("exact_runtime_text"),
                    "memory_recall_observability": memory_recall_observability,
                    "memory_recall_contract": memory_recall_contract,
                }

            with turn_context.stage("integrity_validation"):
                engine_contract_integrity = dict(
                    (
                        (result.get("final_response_contract") or {}).get(
                            "final_visible_integrity"
                        )
                        or {}
                    )
                )
                if isinstance(engine_contract_integrity.get("valid"), bool):
                    result["final_visible_integrity_pre_repair_contract_valid"] = (
                        engine_contract_integrity["valid"]
                    )
                result, integrity_repair_audit = repair_final_visible_integrity(result)
                result["final_visible_integrity"] = validate_final_visible_integrity(result)
                if integrity_repair_audit:
                    result["final_visible_integrity"]["repair_audit"] = integrity_repair_audit
                    result["final_visible_integrity_repair_audit"] = integrity_repair_audit
                contract = dict(result.get("final_response_contract") or {})
                contract["final_visible_integrity"] = dict(
                    result["final_visible_integrity"]
                )
                result["final_response_contract"] = contract
                decision = dict(result.get("conversation_decision") or {})
                decision["origin_truth_valid"] = bool(
                    result["final_visible_integrity"].get("origin_truth_valid")
                )
                decision["origin_truth_errors"] = list(
                    result["final_visible_integrity"].get("errors") or []
                )
                result["conversation_decision"] = decision

            with turn_context.stage("runtime_truth_gate"):
                result, gate_payload = apply_runtime_truth_gate(result)
            gate_errors = list((gate_payload or {}).get("errors") or [])
            visible_allowed = ((gate_payload or {}).get("ok") is True
                               and (gate_payload or {}).get("normal_response_allowed") is True)
            turn_context.record_diagnostic_event(
                stage=TurnStage.FINALIZATION,
                component="RuntimeTruthGate",
                event_type="runtime_truth_gate",
                outcome="accepted" if visible_allowed else "blocked",
                reason_code=str(gate_errors[0]) if gate_errors else None,
                severity=(
                    DiagnosticSeverity.INFO
                    if visible_allowed else DiagnosticSeverity.ERROR
                ),
                attributes={
                    "normal_response_allowed": (gate_payload or {}).get("normal_response_allowed"),
                    "error_count": len(gate_errors),
                },
            )
            with turn_context.stage("consensus"):
                result, consensus = enforce_integrity_consensus(result)
                result["final_visible_integrity_consensus"] = consensus
            turn_context.record_diagnostic_event(
                stage=TurnStage.VALIDATION,
                component="IntegrityConsensus",
                event_type="integrity_consensus",
                outcome="mismatch" if consensus.get("mismatch") is True else "accepted",
                reason_code=(
                    "INTEGRITY_CONSENSUS_MISMATCH"
                    if consensus.get("mismatch") is True
                    else None
                ),
                severity=(
                    DiagnosticSeverity.ERROR
                    if consensus.get("mismatch") is True
                    else DiagnosticSeverity.INFO
                ),
            )

            gate_payload = dict(result.get("runtime_truth_gate") or gate_payload)
            if gate_payload.get("normal_response_allowed") is False:
                result["final_visible_integrity"]["runtime_truth_gate_blocked"] = not bool(
                    gate_payload.get("ok")
                )
                result["final_visible_integrity"]["truthful_degraded_disclosure"] = bool(
                    gate_payload.get("truthful_degraded_disclosure")
                )
                result["final_visible_integrity"]["runtime_truth_gate_errors"] = list(
                    gate_payload.get("errors") or []
                )

            integrity = result.get("final_visible_integrity") or {}
            answer_ok = bool(
                str(result.get("final_visible_text") or "").strip()
                and integrity.get("valid") is True
                and integrity.get("consensus") is True
                and consensus.get("mismatch") is False
                and gate_payload.get("ok") is True
                and gate_payload.get("normal_response_allowed") is not False
                and result.get("normal_response_blocked") is not True
                and turn_context.can_continue()
            )
            host_pending, host_pending_missing = _host_finalization_pending(
                result,
                can_continue=turn_context.can_continue(),
            )
            result["answer_ok"] = answer_ok
            result["host_finalization_pending"] = host_pending
            result["host_finalization_contract_missing"] = host_pending_missing
            result["execution_state"] = (
                "final_visible_answer"
                if answer_ok
                else "awaiting_host_finalization"
                if host_pending
                else "rejected"
            )
            # A complete phase-1 request is a successful runtime execution, but it
            # is not a displayable answer and must not commit final-answer state.
            result["ok"] = bool(answer_ok or host_pending)
            model_failure = terminal_model_failure(result.get("conversation_decision"))
            if not answer_ok and not host_pending and model_failure is not None:
                failure_key, _ = model_failure_projection(model_failure)
                result[failure_key] = model_failure
                if not result.get("error_code"):
                    result["error_code"] = model_failure["error_code"]
                result["must_not_replay"] = True

            if persistence_available and answer_ok:
                commit_status = turn_context.commit_if_allowed(result, job_status="completed")
            elif host_pending:
                commit_status = turn_context.reject_staging(
                    reason="awaiting_host_finalization"
                )
                commit_status["intermediate_state"] = True
                commit_status["finalization_required"] = True
            else:
                commit_status = turn_context.reject_staging(
                    reason="runtime_config_unavailable"
                    if not persistence_available
                    else "turn_not_accepted"
                )
                if not persistence_available:
                    commit_status["available"] = False
                    commit_status["diagnostic"] = (
                        "canonical persistence skipped because session config is unavailable"
                    )
            if not persistence_available:
                commit_status["persistence_degraded"] = bool(answer_ok)

            state_mutated = False

            def reject_lost_authority(publication_error: str | None = None) -> bool:
                nonlocal answer_ok, host_pending
                if not (answer_ok or host_pending):
                    return False
                reason = publication_error or turn_context.execution_revocation_reason()
                if reason is None and commit_status.get("authority_revoked") is True:
                    reason = str(commit_status.get("reason") or "canonical_authority_revoked")
                if reason is None:
                    return False
                answer_ok = host_pending = False
                if state_mutated:
                    # Do not let close() republish a rejected in-memory state.
                    self._checkpoint_write_revoked = True
                result.update(
                    ok=False, answer_ok=False, host_finalization_pending=False,
                    execution_state="rejected", error_code=reason,
                    final_visible_text="", exact_runtime_text=None,
                    must_not_replay=True, must_not_resubmit_user_message=True,
                    must_not_claim_runtime_voice=True,
                )
                result["persistence_degraded"] = bool(
                    result.get("persistence_degraded")
                    or commit_status.get("persistence_degraded")
                    or commit_status.get("committed_count")
                    or result.get("session_persistence_ok")
                )
                result["persistence_state"] = (
                    "degraded" if result["persistence_degraded"] else "not_committed"
                )
                return True

            authority_lost = reject_lost_authority()
            canonical_persistence_ok = bool(commit_status.get("committed"))
            persistence_degraded = bool(
                (answer_ok and not canonical_persistence_ok)
                or (authority_lost and result.get("persistence_degraded"))
            )
            result["canonical_persistence"] = commit_status
            result["canonical_persistence_ok"] = canonical_persistence_ok
            result["persistence_degraded"] = persistence_degraded
            if persistence_degraded:
                turn_context.record_diagnostic_event(
                    stage=TurnStage.PERSISTENCE,
                    component="TurnExecutionContext.commit_if_allowed",
                    event_type="canonical_persistence",
                    outcome="degraded",
                    reason_code=str(commit_status.get("reason") or "PERSISTENCE_DEGRADED"),
                    severity=DiagnosticSeverity.WARNING,
                    attributes={
                        "partial_commit_detected": bool(commit_status.get("partial_commit_detected")),
                        "committed_count": int(commit_status.get("committed_count") or 0),
                        "rejected_count": int(commit_status.get("rejected_count") or 0),
                    },
                )
            result["persistence_state"] = (
                ("degraded" if persistence_degraded else "not_committed")
                if authority_lost
                else "committed"
                if canonical_persistence_ok
                else "awaiting_finalization"
                if host_pending
                else "degraded"
                if persistence_degraded
                else "not_committed"
            )

            result["transactional_memory"] = self._transactional_memory_status_payload()
            result["wake_state_runtime"] = self._wake_state_runtime_payload()
            conversation_state_status: dict[str, Any] = {
                "ok": False,
                "status": "not_committed",
                "session_id": self.state.session_id,
                "turn_id": turn_context.turn_id,
                "trace_id": turn_context.trace_id,
            }

            # Recheck after status collection, before touching session state.
            # This is a gate, not a transaction fence for the storage methods.
            reject_lost_authority()
            if answer_ok:
                # This worker may no longer represent its original disk checkpoint.
                self._checkpoint_state_unchanged = False
                state_mutated = True
                _update_runtime_session_state(
                    self.state,
                    user_text=user_text,
                    visible_text=str(result.get("final_visible_text") or ""),
                    intent=str(decision.get("detected_user_intent") or "unknown"),
                    route=str(decision.get("route") or "unknown"),
                    task_state=(
                        dict(decision.get("dialogue_task_state") or {})
                        if isinstance(decision.get("dialogue_task_state"), dict)
                        else None
                    ),
                )
                self._turn_count += 1
                try:
                    with turn_context.publication_scope():
                        save_status = self.state_store.save(
                            self.state,
                            continuity_context=self.wake_state_runtime_status,
                            turn_count=self._turn_count,
                        )
                except Exception as exc:
                    save_status = {
                        "saved": False,
                        "reason": "session_checkpoint_failed",
                        "error_code": type(exc).__name__,
                        "error": str(exc),
                        "persistence_degraded": True,
                    }
                    if isinstance(exc, TurnPublicationDenied):
                        save_status["publication_authority_error"] = exc.reason
                    result["persistence_degraded"] = True
                    result["persistence_state"] = "degraded"
                if reject_lost_authority(save_status.get("publication_authority_error")):
                    # A checkpoint may already have changed; never report it
                    # as rolled back or append a new accepted history record.
                    result["persistence_degraded"] = True
                    result["persistence_state"] = "degraded"
                else:
                    try:
                        with turn_context.publication_scope():
                            conversation_state_status = self.conversation_state_store.append_finalized_turn(
                                session_id=self.state.session_id,
                                turn_id=turn_context.turn_id,
                                trace_id=turn_context.trace_id,
                                user_text=user_text,
                                assistant_text=str(result.get("final_visible_text") or ""),
                                source=client,
                            )
                    except Exception as exc:
                        conversation_state_status = {
                            "ok": False,
                            "status": "conversation_state_commit_exception",
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "session_id": self.state.session_id,
                            "turn_id": turn_context.turn_id,
                            "trace_id": turn_context.trace_id,
                        }
                        if isinstance(exc, TurnPublicationDenied):
                            conversation_state_status["publication_authority_error"] = exc.reason
                reject_lost_authority(conversation_state_status.get("publication_authority_error"))
                self._last_locally_accepted_turn_id = (
                    turn_context.turn_id
                    if answer_ok and canonical_persistence_ok and conversation_state_status.get("ok") is True
                    else None
                )
                if conversation_state_status.get("ok") is not True:
                    result["persistence_degraded"] = True
                    result["persistence_state"] = "degraded"
            else:
                if persistence_available and host_pending:
                    # Persist the *pre-turn* checkpoint only.  This binds the
                    # session identity/state that phase-2 is allowed to advance
                    # without committing an unfinalized visible answer.
                    try:
                        with turn_context.publication_scope():
                            pending_checkpoint = self.state_store.save(
                                self.state,
                                continuity_context=self.wake_state_runtime_status,
                                turn_count=self._turn_count,
                            )
                        save_status = {
                            **pending_checkpoint,
                            "saved": bool(pending_checkpoint.get("session_state_saved")),
                            "reason": "awaiting_host_finalization_pre_turn_checkpoint",
                            "persistence_degraded": False,
                            "intermediate_state": True,
                            "final_turn_state_committed": False,
                        }
                        if reject_lost_authority(save_status.get("publication_authority_error")):
                            result["persistence_degraded"] = bool(
                                save_status.get("continuity_checkpoint_written")
                            )
                            result["persistence_state"] = (
                                "degraded" if result["persistence_degraded"] else "not_committed"
                            )
                    except Exception as exc:
                        save_status = {
                            "saved": False,
                            "reason": "awaiting_host_finalization_checkpoint_failed",
                            "error_code": type(exc).__name__,
                            "error": str(exc),
                            "persistence_degraded": True,
                            "intermediate_state": True,
                            "final_turn_state_committed": False,
                        }
                        if isinstance(exc, TurnPublicationDenied):
                            save_status["publication_authority_error"] = exc.reason
                            reject_lost_authority(exc.reason)
                else:
                    save_status = {
                        "saved": False,
                        "reason": (
                            "awaiting_host_finalization"
                            if host_pending
                            else commit_status.get("reason") or "turn_not_committed"
                        ),
                        "persistence_degraded": False,
                        "intermediate_state": host_pending,
                    }
            # RuntimeSessionStateStore.save returns session_state_saved, while
            # exception paths and host pre-turn checkpoints expose saved.
            # Preserve any explicit failure; never turn an absent flag into PASS.
            save_status.setdefault("saved", save_status.get("session_state_saved") is True)
            result["conversation_state_persistence"] = dict(conversation_state_status)
            result["session_persistence"] = dict(save_status)
            result["session_persistence_ok"] = save_status["saved"] is True
            result["session"] = self.state.to_dict()
            with turn_context.stage("provenance"):
                session_provenance = build_session_provenance(
                    session_id=self.state.session_id,
                    client=client,
                    lifecycle=lifecycle,
                    process_reused=process_reused,
                    engine_reused_between_turns=True,
                    load_metadata=turn_load_metadata,
                    save_status=save_status,
                )
                session_provenance["final_visible_integrity_valid"] = bool(
                    integrity.get("valid")
                )
                session_provenance["transactional_memory_ready"] = bool(
                    ((result.get("transactional_memory") or {}).get("store") or {}).get(
                        "ready"
                    )
                )
                session_provenance["host_finalization_pending"] = host_pending
                result["session_provenance"] = session_provenance

            if reject_lost_authority():
                # Authority lost during a storage callback is not a successful
                # settlement. Keep truthful storage receipts for recovery.
                if (result.get("session_persistence_ok")
                        or conversation_state_status.get("ok") is True):
                    result["persistence_degraded"] = True
                    result["persistence_state"] = "degraded"
                self._last_locally_accepted_turn_id = None
                result["session_provenance"]["host_finalization_pending"] = False
            final_status = (
                "awaiting_host_finalization"
                if host_pending
                else "completed_persistence_degraded"
                if result.get("ok") and result.get("persistence_degraded")
                else "completed"
                if result.get("ok")
                else "rejected"
            )
            if final_status == "rejected":
                turn_context.finalize_diagnostics(
                    outcome=final_status,
                    failure_kind=FailureKind.FINALIZATION_REJECTED,
                    reason_code=(
                        str((gate_payload.get("errors") or ["TURN_NOT_ACCEPTED"])[0])
                        if isinstance(gate_payload, dict)
                        else "TURN_NOT_ACCEPTED"
                    ),
                    component="JaznRuntimeSession.process_user_text",
                )
            else:
                turn_context.finalize_diagnostics(
                    outcome=final_status,
                    component="JaznRuntimeSession.process_user_text",
                )
            result["turn_diagnostic_trace"] = turn_context.diagnostic_snapshot()
            turn_context.finalize_total(status=final_status)
            audit_status = turn_context.persist_audit(
                event_type=(
                    "runtime_turn_awaiting_host_finalization"
                    if host_pending
                    else "runtime_turn_completed"
                    if answer_ok
                    else "runtime_turn_rejected"
                )
            )
            result["turn_audit_persistence"] = audit_status
            result["audit_persistence_ok"] = bool(audit_status.get("ok"))
            result["audit_persistence_degraded"] = not bool(audit_status.get("ok"))
            result["turn_telemetry"] = turn_context.snapshot()
            return result
        except BaseException as exc:
            turn_context.reject_staging(reason=type(exc).__name__)
            turn_context.record_technical_event(
                "runtime_turn_failed",
                {"error_code": type(exc).__name__, "error": str(exc)},
            )
            turn_context.record_diagnostic_failure(
                kind=FailureKind.INTERNAL_INVARIANT_BROKEN,
                stage=TurnStage.SETTLEMENT,
                component="JaznRuntimeSession.process_user_text",
                reason_code=type(exc).__name__,
                attributes={"exception_type": type(exc).__name__},
            )
            turn_context.finalize_diagnostics(
                outcome="failed",
                component="JaznRuntimeSession.process_user_text",
            )
            turn_context.finalize_total(status="failed", error_code=type(exc).__name__)
            turn_context.persist_audit(event_type="runtime_turn_failed")
            raise
        finally:
            if memory_context_token is not None:
                reset_memory_context = getattr(
                    getattr(self.engine, "runtime_memory", None), "reset_context", None
                )
                if callable(reset_memory_context):
                    reset_memory_context(memory_context_token)

    def close(self) -> None:
        # A daemon-owned turn publishes its checkpoint at settlement, not at
        # worker teardown. Phase-2 or a replacement may already own the newer
        # disk state (and the same session's L1 records).
        discard = bool(getattr(self, "_daemon_owned_session", False)
                       or getattr(self, "_checkpoint_write_revoked", False)
                       or discard_session_persistence_active())
        with session_cleanup_scope(discard=discard):
            self._close_resources()

    def _close_resources(self) -> None:
        bridge = getattr(self, "wake_state_bridge", None)
        try:
            if not discard_session_persistence_active():
                try:
                    self.state_store.save(
                        self.state,
                        continuity_context=getattr(self, "wake_state_runtime_status", None),
                        turn_count=getattr(self, "_turn_count", 0),
                    )
                except Exception:
                    pass
                try:
                    if bridge is not None:
                        bridge.end_session(self.state.session_id)
                except Exception:
                    pass
        finally:
            composition = getattr(self, "composition", None)
            if composition is not None:
                composition.close()
            else:
                self.engine.shutdown()
