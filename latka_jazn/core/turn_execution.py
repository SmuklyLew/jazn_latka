from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping
import math
import threading
import time
import uuid
import json
import os
import hashlib

from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthority, DaemonExecutionAuthorityDenied
from latka_jazn.core.json_types import json_object
from latka_jazn.core.dedicated_private_context import dedicated_context_enabled, private_child, private_database_path
from latka_jazn.core.turn_diagnostics import (
    BlindRouteFinding,
    DiagnosticSeverity,
    FailureKind,
    FallbackDecision,
    TurnDiagnosticTrace,
    TurnStage,
)


TURN_STAGE_NAMES = (
    "request_accepted",
    "queue_wait",
    "worker_pickup",
    "session_initialization",
    "route_classification",
    "pipeline_prepare",
    "pipeline_route",
    "pipeline_response",
    "pipeline_validation",
    "pipeline_settlement",
    "health_check_detection",
    "startup_status_collection",
    "timestamp_acquisition",
    "memory_use_gate",
    "memory_planning",
    "memory_search_plan",
    "memory_living_recall",
    "memory_legacy_recall",
    "memory_source_file_scan",
    "memory_conversation_archive_recall",
    "memory_raw_fallback",
    "memory_reads",
    "truth_audit_generation",
    "candidate_persistence_staging",
    "synthesis",
    "finalization_timestamp_refresh",
    "host_visible_finalization",
    "integrity_validation",
    "consensus",
    "runtime_truth_gate",
    "provenance",
    "canonical_persistence_commit",
    "audit_persistence",
    "final_result_serialization",
    "total_execution_time",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class StagedSemanticWrite:
    write_id: str
    request_id: str
    turn_id: str
    session_id: str
    data_type: str
    stage: str
    created_at_utc: str
    commit: Callable[[], Any] = field(repr=False)
    compensate: Callable[[], Any] | None = field(default=None, repr=False)


class TurnPublicationDenied(OSError):
    """A scoped turn lost permission before atomic file publication."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_publication_context: ContextVar[TurnExecutionContext | None] = ContextVar(
    "jazn_turn_publication_context", default=None,
)


class TurnSemanticCommitDenied(RuntimeError):
    """A scoped semantic callback no longer owns the SQLite commit."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_semantic_commit_context: ContextVar[tuple[TurnExecutionContext, int] | None] = ContextVar(
    "jazn_semantic_commit_context", default=None,
)
_worker_startup_context: ContextVar[TurnExecutionContext | None] = ContextVar(
    "jazn_worker_startup_context", default=None,
)


class TurnExecutionContext:
    """Turn-local telemetry, cancellation and delayed semantic persistence.

    The object is shared by the timeout owner and the session worker.  Canonical
    callbacks remain in memory until the final integrity, consensus and truth
    gates authorize a single commit attempt. Authority is checked before and
    after every callback and at the final settlement boundary. An already
    entered callback is not interruptible by this coordinator: its effects
    require storage-level fencing or compensation. Never hold the context
    lock across arbitrary storage callbacks or recovery I/O.
    """

    def __init__(
        self,
        *,
        request_id: str,
        turn_id: str,
        session_id: str,
        trace_id: str,
        timeout_seconds: float,
        audit_db_path: Path | None,
    ) -> None:
        self.request_id = request_id
        self.turn_id = turn_id
        self.session_id = session_id
        self.trace_id = trace_id
        self.root_span_id = hashlib.sha256(f"{trace_id}:root".encode("utf-8")).hexdigest()[:16]
        budget = float(timeout_seconds)
        if not math.isfinite(budget) or not 0.0 < budget <= threading.TIMEOUT_MAX:
            raise ValueError("invalid execution timeout budget")
        self.timeout_seconds = budget
        self.audit_db_path = Path(audit_db_path) if audit_db_path else None
        self.created_at_utc = _utc_now()
        self.created_monotonic = time.monotonic()
        self.deadline_monotonic = self.created_monotonic + self.timeout_seconds
        self._lock = threading.RLock()
        self.daemon_execution_authority: DaemonExecutionAuthority | None = None
        self._external_cancelled: Callable[[], bool] | None = None
        self._stages: dict[str, dict[str, Any]] = {}
        self._staged_writes: list[StagedSemanticWrite] = []
        self._technical_events: list[tuple[str, dict[str, Any]]] = []
        self._cancelled = False
        self._cancellation_reason: str | None = None
        self._cancellation_error_code: str | None = None
        self._cancelled_at_utc: str | None = None
        self._canonical_committed = False
        self._commit_started = False
        self._commit_in_progress = False
        self._staging_rejected_reason: str | None = None
        self._committed_write_ids: set[str] = set()
        self._rejected_write_ids: set[str] = set()
        self._audit_sequence = 0
        self._diagnostics = TurnDiagnosticTrace.create(
            session_id=self.session_id,
            request_id=self.request_id,
            turn_id=self.turn_id,
            trace_id=self.trace_id,
        )
        self._diagnostics.record_event(
            stage=TurnStage.INGRESS,
            component="TurnExecutionContext",
            event_type="request_accepted",
            outcome="accepted",
        )
        self.mark_stage("request_accepted", status="completed")

    @classmethod
    def create(
        cls,
        *,
        request_id: str | None = None,
        turn_id: str | None = None,
        session_id: str | None = None,
        trace_id: str | None = None,
        timeout_seconds: float = 45.0,
        audit_db_path: Path | None = None,
    ) -> "TurnExecutionContext":
        resolved_request_id = str(request_id or uuid.uuid4())
        return cls(
            request_id=resolved_request_id,
            turn_id=str(turn_id or uuid.uuid4()),
            session_id=str(session_id or "runtime-session"),
            trace_id=str(trace_id or resolved_request_id),
            timeout_seconds=timeout_seconds,
            audit_db_path=audit_db_path,
        )

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def restrict_execution_deadline(self, deadline_monotonic: float) -> float:
        """Narrow execution authority without renewing the turn budget."""
        deadline = float(deadline_monotonic)
        if not math.isfinite(deadline):
            raise ValueError("invalid execution deadline")

        with self._lock:
            self.deadline_monotonic = min(
                self.deadline_monotonic,
                deadline,
            )
            return self.deadline_monotonic

    def remaining_seconds(self) -> float:
        return self.deadline_monotonic - time.monotonic()

    def _deadline_expired_locked(self) -> bool:
        return time.monotonic() >= self.deadline_monotonic

    def _execution_revocation_reason_locked(self) -> str | None:
        if self._cancelled:
            return self._cancellation_error_code or "cancelled"
        if self._external_cancelled is not None and self._external_cancelled():
            return "execution_timeout"
        if self._deadline_expired_locked():
            return "execution_timeout"
        return None

    def execution_revocation_reason(self) -> str | None:
        """Current execution authority, independent of phase-1 staging rejection."""
        with self._lock:
            return self._execution_revocation_reason_locked()

    def can_continue(self) -> bool:
        return self.execution_revocation_reason() is None

    def bind_daemon_execution_authority(self, authority: DaemonExecutionAuthority) -> None:
        with self._lock:
            if (self.daemon_execution_authority is not None
                    or (authority.request_id, authority.turn_id, authority.trace_id, authority.session_id)
                    != (self.request_id, self.turn_id, self.trace_id, self.session_id)):
                raise DaemonExecutionAuthorityDenied("daemon_execution_lineage_mismatch")
            self.daemon_execution_authority = authority

    def bind_external_cancellation(self, probe: Callable[[], bool]) -> None:
        with self._lock:
            self._external_cancelled = probe

    @contextmanager
    def _durable_execution_guard(self) -> Iterator[None]:
        authority = self.daemon_execution_authority
        if authority is None:
            yield
            return
        try:
            with authority.guard():
                yield
        except DaemonExecutionAuthorityDenied as exc:
            self.cancel(reason=exc.reason, error_code=exc.reason)
            raise

    @contextmanager
    def daemon_dispatch_guard(self) -> Iterator[None]:
        """Serialize clearing the child's cancellation signal with parent revocation."""
        with self._lock:
            with self._durable_execution_guard():
                reason = self._execution_revocation_reason_locked()
                if reason is not None:
                    raise DaemonExecutionAuthorityDenied(reason)
                yield

    def check_daemon_execution_authority(self) -> str | None:
        """Check the durable grant at dispatch/settlement, not every recall step."""
        with self._lock:
            if self.daemon_execution_authority is None:
                return None
            try:
                with self._durable_execution_guard():
                    return self._execution_revocation_reason_locked()
            except DaemonExecutionAuthorityDenied as exc:
                return exc.reason

    @contextmanager
    def publication_scope(self) -> Iterator[None]:
        """Bind existing synchronous session-store calls to this exact turn."""
        current = _publication_context.get()
        if current is not None and current is not self:
            raise TurnPublicationDenied("publication_context_conflict")
        token = _publication_context.set(self)
        try:
            yield
        finally:
            _publication_context.reset(token)

    @contextmanager
    def publication_guard(
        self, *, session_id: str, turn_id: str | None = None,
        trace_id: str | None = None,
    ) -> Iterator[None]:
        # Only the atomic replace belongs inside this critical section.
        # Preparing/fsyncing the temporary file and directory fsync stay out.
        with self._lock:
            if (session_id != self.session_id
                    or (turn_id is not None and turn_id != self.turn_id)
                    or (trace_id is not None and trace_id != self.trace_id)):
                raise TurnPublicationDenied("publication_lineage_mismatch")
            reason = self._execution_revocation_reason_locked()
            if reason is not None:
                raise TurnPublicationDenied(reason)
            try:
                with self._durable_execution_guard():
                    reason = self._execution_revocation_reason_locked()
                    if reason is not None:
                        raise TurnPublicationDenied(reason)
                    yield
            except DaemonExecutionAuthorityDenied as exc:
                raise TurnPublicationDenied(exc.reason) from exc

    @contextmanager
    def _semantic_commit_guard(self, *, owner_thread_id: int) -> Iterator[None]:
        # Only the actual SQLite commit (or a brief preflight) is fenced.
        # SQL preparation, BEGIN and rollback must not hold the turn lock.
        with self._lock:
            if owner_thread_id != threading.get_ident() or not self._commit_in_progress:
                raise TurnSemanticCommitDenied("semantic_commit_owner_mismatch")
            reason = self._commit_revocation_reason_locked()
            if reason is not None:
                raise TurnSemanticCommitDenied(reason)
            try:
                with self._durable_execution_guard():
                    reason = self._commit_revocation_reason_locked()
                    if reason is not None:
                        raise TurnSemanticCommitDenied(reason)
                    yield
            except DaemonExecutionAuthorityDenied as exc:
                raise TurnSemanticCommitDenied(exc.reason) from exc

    def _commit_revocation_reason_locked(self) -> str | None:
        return self._execution_revocation_reason_locked() or self._staging_rejected_reason

    def cancel(self, *, reason: str, error_code: str = "cancelled") -> None:
        with self._lock:
            if not self._cancelled:
                self._cancelled = True
                self._cancellation_reason = reason
                self._cancellation_error_code = error_code
                self._cancelled_at_utc = _utc_now()
            for stage in self._stages.values():
                if stage.get("status") == "running":
                    self._complete_stage_locked(stage, status="cancelled", error_code=error_code)
            self._reject_staging_locked(reason=error_code)
            self._diagnostics.record_failure(
                kind=FailureKind.CANCELLED,
                stage=TurnStage.SETTLEMENT,
                component="TurnExecutionContext.cancel",
                reason_code=error_code,
                attributes={
                    "cancellation_reason_present": bool(str(reason or "").strip()),
                },
            )
            self.mark_stage("total_execution_time", status="cancelled", error_code=error_code)

    def start_stage(self, name: str) -> None:
        with self._lock:
            now_utc = _utc_now()
            now_mono = time.monotonic()
            span_id = hashlib.sha256(
                f"{self.trace_id}:{name}:{len(self._stages)}".encode("utf-8")
            ).hexdigest()[:16]
            self._stages[name] = {
                "started_at": now_utc,
                "trace_id": self.trace_id,
                "span_id": span_id,
                "parent_span_id": self.root_span_id,
                "completed_at": None,
                "duration_ms": None,
                "status": "running",
                "cancelled": self._cancelled,
                "cancellation_reason": self._cancellation_reason,
                "error_code": None,
                "_started_monotonic": now_mono,
            }

    def _complete_stage_locked(
        self,
        stage: dict[str, Any],
        *,
        status: str,
        error_code: str | None,
    ) -> None:
        now_mono = time.monotonic()
        started_mono = float(stage.get("_started_monotonic") or now_mono)
        stage["completed_at"] = _utc_now()
        stage["duration_ms"] = round(max(0.0, now_mono - started_mono) * 1000.0, 3)
        stage["status"] = status
        stage["cancelled"] = self._cancelled
        stage["cancellation_reason"] = self._cancellation_reason
        stage["error_code"] = error_code

    def complete_stage(self, name: str, *, status: str = "completed", error_code: str | None = None) -> None:
        with self._lock:
            stage = self._stages.get(name)
            if stage is None:
                self.start_stage(name)
                stage = self._stages[name]
            self._complete_stage_locked(stage, status=status, error_code=error_code)

    def mark_stage(self, name: str, *, status: str, error_code: str | None = None) -> None:
        with self._lock:
            self.start_stage(name)
            self.complete_stage(name, status=status, error_code=error_code)

    def mark_interval(
        self,
        name: str,
        *,
        started_monotonic: float,
        status: str = "completed",
        error_code: str | None = None,
    ) -> None:
        with self._lock:
            now_mono = time.monotonic()
            duration = max(0.0, now_mono - started_monotonic)
            span_id = hashlib.sha256(
                f"{self.trace_id}:{name}:interval".encode("utf-8")
            ).hexdigest()[:16]
            self._stages[name] = {
                "started_at": None,
                "completed_at": _utc_now(),
                "trace_id": self.trace_id,
                "span_id": span_id,
                "parent_span_id": self.root_span_id,
                "duration_ms": round(duration * 1000.0, 3),
                "status": status,
                "cancelled": self._cancelled,
                "cancellation_reason": self._cancellation_reason,
                "error_code": error_code,
                "_started_monotonic": started_monotonic,
            }

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        self.start_stage(name)
        try:
            yield
        except BaseException as exc:
            self.complete_stage(name, status="failed", error_code=type(exc).__name__)
            raise
        else:
            status = "cancelled" if self.cancelled else "completed"
            self.complete_stage(name, status=status, error_code=self._cancellation_error_code if self.cancelled else None)

    def stage_semantic_write(
        self,
        *,
        data_type: str,
        stage: str,
        commit: Callable[[], Any],
        compensate: Callable[[], Any] | None = None,
    ) -> str | None:
        with self._lock:
            if self._commit_started or self._commit_revocation_reason_locked() is not None:
                return None
            write = StagedSemanticWrite(
                write_id=str(uuid.uuid4()),
                request_id=self.request_id,
                turn_id=self.turn_id,
                session_id=self.session_id,
                data_type=str(data_type),
                stage=str(stage),
                created_at_utc=_utc_now(),
                commit=commit,
                compensate=compensate,
            )
            self._staged_writes.append(write)
            return write.write_id

    def record_technical_event(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._technical_events.append((str(event_type), dict(payload or {})))

    @property
    def diagnostic_trace(self) -> TurnDiagnosticTrace:
        return self._diagnostics

    def record_diagnostic_event(
        self,
        *,
        stage: TurnStage | str,
        component: str,
        event_type: str,
        outcome: str,
        reason_code: str | None = None,
        severity: DiagnosticSeverity | str = DiagnosticSeverity.INFO,
        attributes: Mapping[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._diagnostics.record_event(
                stage=stage,
                component=component,
                event_type=event_type,
                outcome=outcome,
                reason_code=reason_code,
                severity=severity,
                attributes=attributes,
            )

    def bind_diagnostic_route(
        self,
        *,
        intent: str | None,
        route: str | None,
        handler: str | None,
        attributes: Mapping[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._diagnostics.bind_route(
                intent=intent,
                route=route,
                handler=handler,
                attributes=attributes,
            )

    def record_diagnostic_fallback(self, decision: FallbackDecision) -> None:
        with self._lock:
            self._diagnostics.record_fallback(decision)

    def record_diagnostic_failure(
        self,
        *,
        kind: FailureKind | str,
        stage: TurnStage | str,
        component: str,
        reason_code: str,
        validator_code: str | None = None,
        attributes: Mapping[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._diagnostics.record_failure(
                kind=kind,
                stage=stage,
                component=component,
                reason_code=reason_code,
                validator_code=validator_code,
                attributes=attributes,
            )

    def add_blind_route_findings(
        self,
        findings: Iterable[BlindRouteFinding],
    ) -> None:
        with self._lock:
            self._diagnostics.add_findings(findings)

    def finalize_diagnostics(
        self,
        *,
        outcome: str,
        failure_kind: FailureKind | str | None = None,
        reason_code: str | None = None,
        component: str = "TurnExecutionContext",
    ) -> None:
        with self._lock:
            self._diagnostics.finalize(
                outcome=outcome,
                failure_kind=failure_kind,
                reason_code=reason_code,
                component=component,
            )

    def diagnostic_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._diagnostics.to_dict()

    @staticmethod
    def _gate_failure_reason(result: dict[str, Any], *, job_status: str) -> str | None:
        if job_status != "completed":
            return "job_not_completed"
        if result.get("ok") is not True:
            return "result_not_ok"
        if not str(result.get("final_visible_text") or "").strip():
            return "final_visible_text_missing"
        integrity = json_object(result.get("final_visible_integrity"))
        if integrity.get("valid") is not True:
            return "integrity_invalid"
        consensus = json_object(result.get("final_visible_integrity_consensus"))
        if consensus.get("mismatch") is True or integrity.get("consensus") is False:
            return "consensus_mismatch"
        gate = json_object(result.get("runtime_truth_gate"))
        if gate.get("ok") is not True:
            return "runtime_truth_gate_failed"
        if gate.get("normal_response_allowed") is False:
            return "normal_response_blocked"
        if result.get("normal_response_blocked") is True:
            return "normal_response_blocked"
        return None

    def _reject_staging_locked(self, *, reason: str) -> int:
        # A rejected staging set is terminal for this turn. An empty set
        # after rejection must never be mistaken for a fresh successful commit.
        if self._staging_rejected_reason is None:
            self._staging_rejected_reason = reason
        count = 0
        for write in self._staged_writes:
            if write.write_id not in self._committed_write_ids and write.write_id not in self._rejected_write_ids:
                self._rejected_write_ids.add(write.write_id)
                count += 1
        self._staged_writes.clear()
        return count

    def reject_staging(self, *, reason: str) -> dict[str, Any]:
        with self._lock:
            rejected = self._reject_staging_locked(reason=reason)
            self.mark_stage("canonical_persistence_commit", status="rejected", error_code=reason)
            return {"committed": False, "committed_count": 0, "rejected_count": rejected, "reason": reason, "persistence_degraded": False, "partial_commit_detected": False}

    def _write_recovery_outbox(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.audit_db_path is None:
            return {"written": False, "path": None, "error_code": "recovery_outbox_path_unavailable"}
        path = self.audit_db_path.parent / "turn_persistence_recovery.jsonl"
        record = {
            "schema_version": "turn_persistence_recovery/v1",
            "created_at_utc": _utc_now(),
            "request_id": self.request_id,
            "turn_id": self.turn_id,
            "session_id": self.session_id,
            **dict(payload),
        }
        try:
            if dedicated_context_enabled():
                private_database_path(self.audit_db_path.parent, self.audit_db_path)
                path = private_child(self.audit_db_path.parent, path)
                if path.exists() and not path.is_file():
                    raise ValueError("dedicated_recovery_outbox_file_required")
            path.parent.mkdir(parents=True, exist_ok=True)
            encoded = (json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n").encode("utf-8")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)
            return {"written": True, "path": str(path), "error_code": None}
        except (OSError, ValueError) as exc:
            return {
                "written": False,
                "path": str(path),
                "error_code": type(exc).__name__,
                "error": str(exc),
            }

    def _compensate_committed_writes(self, writes: list[StagedSemanticWrite]) -> dict[str, Any]:
        attempted = 0
        compensated: list[str] = []
        failures: list[dict[str, str]] = []
        unavailable: list[str] = []
        for write in reversed(writes):
            if write.compensate is None:
                unavailable.append(write.write_id)
                continue
            attempted += 1
            try:
                write.compensate()
                compensated.append(write.write_id)
            except Exception as exc:
                failures.append({
                    "write_id": write.write_id,
                    "error_code": type(exc).__name__,
                    "error": str(exc),
                })
        return {
            "attempted": attempted,
            "compensated_count": len(compensated),
            "compensated_write_ids": compensated,
            "unavailable_write_ids": unavailable,
            "failures": failures,
            "complete": bool(writes) and len(compensated) == len(writes) and not failures,
        }

    def _revoked_commit_outcome(
        self,
        *,
        reason: str,
        writes: list[StagedSemanticWrite],
        committed_writes: list[StagedSemanticWrite],
        pending_writes: list[StagedSemanticWrite],
    ) -> dict[str, Any]:
        with self._lock:
            self._reject_staging_locked(reason=reason)
            rejected = sum(write.write_id in self._rejected_write_ids for write in writes)
            self.complete_stage("canonical_persistence_commit", status="cancelled", error_code=reason)
        # Cancellation/watchdog must not wait for an arbitrary compensator
        # or a blocked recovery outbox. Only the single commit owner may do it.
        compensation = self._compensate_committed_writes(committed_writes)
        recovery = self._write_recovery_outbox({
            "reason": reason,
            "authority_revoked": True,
            "partial_commit_detected": bool(committed_writes),
            "committed_write_ids": [item.write_id for item in committed_writes],
            "pending_write_ids": [item.write_id for item in pending_writes],
            "compensation": compensation,
        })
        return {
            "committed": False,
            "committed_count": len(committed_writes),
            "rejected_count": rejected,
            "reason": reason,
            "authority_revoked": True,
            "persistence_degraded": True,
            "partial_commit_detected": bool(committed_writes),
            "compensation": compensation,
            "recovery_outbox": recovery,
        }

    def _failed_callback_outcome(
        self,
        *,
        exc: Exception,
        write: StagedSemanticWrite,
        writes: list[StagedSemanticWrite],
        committed_writes: list[StagedSemanticWrite],
        pending_writes: list[StagedSemanticWrite],
    ) -> dict[str, Any]:
        with self._lock:
            revoked = self._commit_revocation_reason_locked() is not None
            self._reject_staging_locked(reason="canonical_commit_failed")
            rejected = sum(item.write_id in self._rejected_write_ids for item in writes)
            self.complete_stage(
                "canonical_persistence_commit", status="failed_degraded",
                error_code=type(exc).__name__,
            )
        compensation = self._compensate_committed_writes(committed_writes)
        # An exception is not evidence that the failing callback made no
        # durable change. Only completed callbacks have known effects here.
        failure = {
            "reason": "canonical_commit_failed",
            "error_code": type(exc).__name__,
            "error": str(exc),
            "failed_write_id": write.write_id,
            "failed_write_effect_unknown": True,
            "authority_revoked": revoked,
            "partial_commit_detected": bool(committed_writes),
        }
        recovery = self._write_recovery_outbox({
            **failure,
            "committed_write_ids": [item.write_id for item in committed_writes],
            "pending_write_ids": [item.write_id for item in pending_writes],
            "compensation": compensation,
        })
        return {
            **failure,
            "committed": False,
            "committed_count": len(committed_writes),
            "rejected_count": rejected,
            "persistence_degraded": True,
            "compensation": compensation,
            "recovery_outbox": recovery,
        }

    def _commit_staged_writes(self, writes: list[StagedSemanticWrite]) -> dict[str, Any]:
        committed_writes: list[StagedSemanticWrite] = []
        for index, write in enumerate(writes):
            self.check_daemon_execution_authority()
            with self._lock:
                reason = self._commit_revocation_reason_locked()
            if reason is not None:
                return self._revoked_commit_outcome(
                    reason=reason, writes=writes, committed_writes=committed_writes,
                    pending_writes=writes[index:],
                )
            try:
                if _semantic_commit_context.get() is not None:
                    raise TurnSemanticCommitDenied("semantic_commit_context_conflict")
                token = _semantic_commit_context.set((self, threading.get_ident()))
                try:
                    write.commit()
                finally:
                    _semantic_commit_context.reset(token)
            except Exception as exc:
                return self._failed_callback_outcome(
                    exc=exc, write=write, writes=writes, committed_writes=committed_writes,
                    pending_writes=writes[index + 1:],
                )
            self.check_daemon_execution_authority()
            with self._lock:
                self._committed_write_ids.add(write.write_id)
                # Cancellation may have classified an in-flight callback as
                # rejected before it returned. Account for the actual effect.
                self._rejected_write_ids.discard(write.write_id)
                committed_writes.append(write)
                reason = self._commit_revocation_reason_locked()
            if reason is not None:
                return self._revoked_commit_outcome(
                    reason=reason, writes=writes, committed_writes=committed_writes,
                    pending_writes=writes[index + 1:],
                )

        # Cancellation and successful settlement compete under the same lock.
        # In particular, a cancelled last callback cannot publish success, and
        # an empty staging set cannot bypass the final authority check.
        with self._lock:
            reason = self._commit_revocation_reason_locked()
            if reason is None:
                self._staged_writes.clear()
                self._canonical_committed = True
                self.complete_stage("canonical_persistence_commit", status="completed")
                return {
                    "committed": True,
                    "committed_count": len(committed_writes),
                    "rejected_count": 0,
                    "reason": "success_gates_passed",
                    "persistence_degraded": False,
                    "partial_commit_detected": False,
                    "compensation": {
                        "attempted": 0, "compensated_count": 0, "compensated_write_ids": [],
                        "unavailable_write_ids": [], "failures": [], "complete": False,
                    },
                    "recovery_outbox": {"written": False, "path": None, "error_code": None},
                }
        return self._revoked_commit_outcome(
            reason=reason, writes=writes, committed_writes=committed_writes,
            pending_writes=[],
        )

    def commit_if_allowed(self, result: dict[str, Any], *, job_status: str) -> dict[str, Any]:
        self.check_daemon_execution_authority()
        with self._lock:
            if self._canonical_committed:
                return {
                    "committed": True, "committed_count": 0, "rejected_count": 0,
                    "reason": "already_committed", "persistence_degraded": False,
                    "partial_commit_detected": False,
                }
            if self._commit_started:
                return {
                    "committed": False, "committed_count": 0, "rejected_count": 0,
                    "reason": ("canonical_commit_in_progress" if self._commit_in_progress
                               else "canonical_commit_already_attempted"),
                    "authority_revoked": True,
                    "persistence_degraded": True,
                    "partial_commit_detected": bool(self._committed_write_ids),
                }
            reason = self._commit_revocation_reason_locked()
            if reason is not None:
                return {**self.reject_staging(reason=reason), "authority_revoked": True}
            failure = self._gate_failure_reason(result, job_status=job_status)
            if failure:
                return self.reject_staging(reason=failure)
            writes = list(self._staged_writes)
            self._commit_started = True
            self._commit_in_progress = True
            self.start_stage("canonical_persistence_commit")
        try:
            return self._commit_staged_writes(writes)
        finally:
            with self._lock:
                self._commit_in_progress = False

    def finalize_total(self, *, status: str, error_code: str | None = None) -> None:
        with self._lock:
            now_mono = time.monotonic()
            self._stages["total_execution_time"] = {
                "started_at": self.created_at_utc,
                "completed_at": _utc_now(),
                "duration_ms": round(max(0.0, now_mono - self.created_monotonic) * 1000.0, 3),
                "status": status,
                "cancelled": self._cancelled,
                "cancellation_reason": self._cancellation_reason,
                "error_code": error_code,
                "_started_monotonic": self.created_monotonic,
            }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            stages: dict[str, dict[str, Any]] = {}
            for name in TURN_STAGE_NAMES:
                raw = dict(self._stages.get(name) or {})
                raw.pop("_started_monotonic", None)
                stages[name] = raw or {
                    "started_at": None,
                    "completed_at": None,
                    "duration_ms": None,
                    "status": "not_started",
                    "cancelled": self._cancelled,
                    "cancellation_reason": self._cancellation_reason,
                    "error_code": None,
                }
            return {
                "schema_version": "turn_execution_context/v1",
                "request_id": self.request_id,
                "turn_id": self.turn_id,
                "trace_id": self.trace_id,
                "root_span_id": self.root_span_id,
                "session_id": self.session_id,
                "created_at_utc": self.created_at_utc,
                "timeout_seconds": self.timeout_seconds,
                "deadline_remaining_seconds": round(self.remaining_seconds(), 6),
                "cancellation": {
                    "cancelled": self._cancelled,
                    "reason": self._cancellation_reason,
                    "error_code": self._cancellation_error_code,
                    "cancelled_at_utc": self._cancelled_at_utc,
                },
                "canonical_persistence": {
                    "staged_current": len(self._staged_writes),
                    "committed_total": len(self._committed_write_ids),
                    "rejected_total": len(self._rejected_write_ids),
                    "commit_complete": self._canonical_committed,
                },
                "turn_diagnostics": self._diagnostics.to_dict(),
                "stages": stages,
            }

    def persist_audit(self, *, event_type: str = "runtime_turn_telemetry") -> dict[str, Any]:
        """Persist non-canonical telemetry without changing the turn outcome.

        Audit storage is deliberately fail-soft.  A locked, missing or damaged
        runtime_audit database must not mask an execution timeout and must not
        turn an already validated response into a failed turn after canonical
        persistence has completed.
        """

        if self.audit_db_path is None:
            return {
                "ok": False,
                "available": False,
                "event_type": event_type,
                "technical_event_count": 0,
                "error_code": "audit_db_unavailable",
                "error": None,
            }

        from latka_jazn.audit.audit_context_store import AuditContextStore

        with self._lock:
            technical = list(self._technical_events)
            self._audit_sequence += 1
            sequence = self._audit_sequence
        self.start_stage("audit_persistence")
        store: AuditContextStore | None = None
        try:
            audit_path = self.audit_db_path
            if dedicated_context_enabled():
                audit_path = private_database_path(audit_path.parent, audit_path)
            store = AuditContextStore(audit_path)
            for technical_type, payload in technical:
                enriched = {
                    "request_id": self.request_id,
                    "turn_id": self.turn_id,
                    "session_id": self.session_id,
                    **payload,
                }
                store.append_event(
                    technical_type,
                    enriched,
                    source="TurnExecutionContext",
                    actor="runtime",
                    tags=["technical_audit", "non_canonical"],
                    trace_id=self.trace_id,
                    turn_id=self.turn_id,
                )
            self.complete_stage("audit_persistence", status="completed")
            store.append_event(
                event_type,
                {"audit_sequence": sequence, **self.snapshot()},
                source="TurnExecutionContext",
                actor="runtime",
                tags=["turn_telemetry", "non_canonical"],
                trace_id=self.trace_id,
                turn_id=self.turn_id,
            )
            with self._lock:
                for _ in range(min(len(technical), len(self._technical_events))):
                    self._technical_events.pop(0)
            return {
                "ok": True,
                "available": True,
                "event_type": event_type,
                "technical_event_count": len(technical),
                "error_code": None,
                "error": None,
            }
        except Exception as exc:
            self.complete_stage(
                "audit_persistence",
                status="failed_non_blocking",
                error_code=type(exc).__name__,
            )
            return {
                "ok": False,
                "available": True,
                "event_type": event_type,
                "technical_event_count": len(technical),
                "error_code": type(exc).__name__,
                "error": str(exc),
            }
        finally:
            if store is not None:
                try:
                    store.close()
                except Exception:
                    pass



@contextmanager
def turn_publication_guard(
    *, session_id: str, turn_id: str | None = None, trace_id: str | None = None,
) -> Iterator[None]:
    """Fence scoped local-turn publication; preserve independent recovery callers."""
    context = _publication_context.get()
    if context is None:
        # Host phase-2 and operator recovery have their own authority gates.
        yield
        return
    with context.publication_guard(session_id=session_id, turn_id=turn_id, trace_id=trace_id):
        yield


@contextmanager
def worker_startup_scope(context: TurnExecutionContext | None) -> Iterator[None]:
    """Bind cooperating constructor writes to the original durable pickup.

    Startup authority permits construction/hydration, not turn acceptance.
    Never hold the ledger lock across the entire arbitrary constructor.
    """
    if context is None:
        yield
        return
    if (context.daemon_execution_authority is None
            or _worker_startup_context.get() is not None
            or _publication_context.get() is not None
            or _semantic_commit_context.get() is not None):
        raise DaemonExecutionAuthorityDenied("daemon_worker_startup_context_unverified")
    with context.daemon_dispatch_guard():
        pass
    token = _worker_startup_context.set(context)
    try:
        with context.publication_scope():
            yield
            # Even a constructor that caught a denied sink cannot report ready
            # once its original grant, cancellation or deadline was revoked.
            with context.daemon_dispatch_guard():
                pass
    finally:
        _worker_startup_context.reset(token)


@contextmanager
def turn_worker_startup_guard() -> Iterator[None]:
    """Fence writable database opening/journal configuration during startup."""
    context = _worker_startup_context.get()
    if context is None:
        yield
        return
    with context.publication_guard(session_id=context.session_id):
        yield


def turn_semantic_commit_scope_active() -> bool:
    """A staged semantic callback or a durably authorized worker startup."""
    return _semantic_commit_context.get() is not None or _worker_startup_context.get() is not None


@contextmanager
def turn_semantic_commit_guard(
    *, turn_id: str | None = None, trace_id: str | None = None,
) -> Iterator[None]:
    """Fence a staged SQLite commit or file publication against revocation.

    For daemon-owned turns this includes durable generation authority. Unscoped
    operator/recovery and independent maintenance retain their own contracts.
    Explicit lineage is required to match when a sink carries those IDs.
    """
    binding = _semantic_commit_context.get()
    if binding is None:
        startup = _worker_startup_context.get()
        if startup is None:
            yield
            return
        try:
            with startup.publication_guard(
                session_id=startup.session_id, turn_id=turn_id, trace_id=trace_id,
            ):
                yield
        except TurnPublicationDenied as exc:
            raise TurnSemanticCommitDenied(exc.reason) from exc
        return
    context, owner_thread_id = binding
    if ((turn_id is not None and turn_id != context.turn_id)
            or (trace_id is not None and trace_id != context.trace_id)):
        raise TurnSemanticCommitDenied("semantic_commit_lineage_mismatch")
    with context._semantic_commit_guard(owner_thread_id=owner_thread_id):
        yield


@contextmanager
def turn_pending_publication_guard(
    *, turn_id: str, trace_id: str, request_id: str | None = None,
    daemon_instance_id: str | None = None,
) -> Iterator[None]:
    """Phase-1 publication is still part of the original daemon execution."""
    if _worker_startup_context.get() is not None:
        raise TurnPublicationDenied("daemon_worker_startup_cannot_publish_phase1")
    context = _publication_context.get()
    if context is None:
        yield
        return
    authority = context.daemon_execution_authority
    if (request_id is not None and request_id != context.request_id
            or (daemon_instance_id and authority is not None
                and daemon_instance_id != authority.daemon_instance_id)):
        raise TurnPublicationDenied("publication_lineage_mismatch")
    with context.publication_guard(session_id=context.session_id, turn_id=turn_id, trace_id=trace_id):
        yield
