from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Callable, ContextManager
import sqlite3
import threading
import time

from latka_jazn.config import JaznConfig
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied, check_background_authority
from latka_jazn.core.dedicated_private_context import dedicated_context_enabled
from latka_jazn.memory.continuity_readiness import build_memory_continuity_readiness
from latka_jazn.memory.dream_sandbox import DreamSandbox
from latka_jazn.memory.offline_rest_consolidation import OfflineRestConsolidator
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_reflection import RestReflectionEvaluator
from latka_jazn.memory.rest_replay import RestReplayEngine
from latka_jazn.memory.rest_wake_report import RestWakeReportBuilder
from latka_jazn.version import PACKAGE_VERSION_FULL, schema_version

SCHEMA_VERSION = schema_version("rest_cycle_controller")
RuntimeBusy = Callable[[], bool]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class RestControllerStatus:
    schema_version: str = SCHEMA_VERSION
    enabled: bool = False
    shadow_mode: bool = True
    state: str = "not_started"
    episode_id: str | None = None
    cycle_count: int = 0
    last_cycle_id: str | None = None
    last_cycle_status: str | None = None
    last_cycle_at_utc: str | None = None
    last_error: str | None = None
    last_user_activity_monotonic_ns: int = 0
    local_model_required_for_dream_generation: bool = True
    external_tool_authority: bool = False
    automatic_l3_allowed: bool = False
    offline_rest_ready: bool = True
    truth_boundary: str = (
        "Rest cycles are auditable internal computation. Scheduler activity does not prove biological sleep or consciousness; "
        "synthetic scenes have no external tool authority and cannot auto-promote to L3."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RestCycleController:
    """Bounded scheduler for replay -> offline consolidation -> optional dream -> evaluation."""

    def __init__(
        self,
        config: JaznConfig,
        *,
        runtime_busy: RuntimeBusy | None = None,
        execution_scope: Callable[[], ContextManager[None]] | None = None,
        maintenance_scope: Callable[[], ContextManager[None]] | None = None,
        recovery_scope: Callable[[str], ContextManager[None]] | None = None,
        defer_startup_recovery: bool = False,
        revoke_execution: Callable[[], None] | None = None,
        store: RestCycleStore | None = None,
        replay: RestReplayEngine | None = None,
        dream: DreamSandbox | None = None,
        evaluator: RestReflectionEvaluator | None = None,
        consolidation: RestConsolidationGate | None = None,
        offline_consolidator: OfflineRestConsolidator | None = None,
        monotonic_ns: Callable[[], int] = time.monotonic_ns,
        utc_now: Callable[[], str] = utc_now_iso,
    ) -> None:
        self.config = config
        self.runtime_busy = runtime_busy or (lambda: False)
        self._execution_scope = execution_scope or nullcontext
        self._maintenance_scope = maintenance_scope or nullcontext
        self._recovery_scope = recovery_scope
        self._startup_recovery_pending = defer_startup_recovery
        self._revoke_execution = revoke_execution
        self._monotonic_ns = monotonic_ns
        self._utc_now = utc_now
        expected_store = config.rest_cycle_db_path
        if dedicated_context_enabled() and store is not None and store.path != expected_store:
            raise ValueError("dedicated_rest_store_path_mismatch")
        self.store = store or RestCycleStore(expected_store)
        self.replay = replay or RestReplayEngine(config)
        self.dream = dream or DreamSandbox(config)
        self.evaluator = evaluator or RestReflectionEvaluator()
        self.consolidation = consolidation or RestConsolidationGate(config, intent_store=self.store)
        self.offline_consolidator = offline_consolidator or OfflineRestConsolidator()
        self.wake_reports = RestWakeReportBuilder(self.store)
        self.shutdown_requested = threading.Event()
        self._thread: threading.Thread | None = None
        self._execution_lock = threading.Lock()
        self._last_user_activity_ns = self._monotonic_ns()
        self._last_cycle_ns = 0
        self.status = RestControllerStatus(
            enabled=bool(getattr(config, "rest_cycle_enabled", True)),
            shadow_mode=bool(getattr(config, "rest_shadow_mode", True)),
            state="initialized",
            last_user_activity_monotonic_ns=self._last_user_activity_ns,
        )
        if not defer_startup_recovery:
            # Existing local constructors retain their original contract.
            self._recover_startup(maintenance_already_held=True)

    def recover_startup(self) -> None:
        """Canonical daemon calls this outside its broad initialization grant."""
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("rest_startup_recovery_scheduler_running")
        if not self._execution_lock.acquire(blocking=False):
            raise RuntimeError("rest_startup_recovery_execution_busy")
        try:
            self._startup_recovery_pending = True
            self._recover_startup(maintenance_already_held=False)
        finally:
            self._execution_lock.release()

    def _recover_startup(self, *, maintenance_already_held: bool) -> None:
        try:
            if not maintenance_already_held:
                self._recover_l2_pending(include_terminal=True)
            with (nullcontext() if maintenance_already_held else self._maintenance_scope()):
                self.store.recover_open_episode(
                    ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=self._monotonic_ns(),
                )
                for episode_id in self.store.pending_wake_report_repairs():
                    self.wake_reports.build_and_persist(episode_id)
            self._startup_recovery_pending = False
        except Exception as exc:  # rest is non-blocking for main daemon readiness
            self.status.last_error = f"recovery:{type(exc).__name__}:{exc}"
            self.status.state = "degraded"

    def _recover_l2_pending(self, *, include_terminal: bool = False) -> None:
        if self._recovery_scope is None:
            return
        active = self.store.active_episode()
        if not include_terminal and active is None:
            return
        episode_id = None if include_terminal else str(active["episode_id"]) if active else None
        for scene_id in self.store.pending_l2_scene_ids(episode_id):
            try:
                with self._recovery_scope(scene_id):
                    if not self.store.recover_l2_projection(self.config, scene_id):
                        self.status.last_error = "rest_l2_recovery_unsettled"
            except (ValueError, OSError, sqlite3.DatabaseError) as exc:
                # Missing/conflicting evidence is not a license to replay.
                # Continue terminal metadata recovery; retain diagnostics.
                self.status.last_error = f"rest_l2_recovery_unverified:{type(exc).__name__}"

    def note_user_activity(self) -> None:
        now = self._monotonic_ns()
        self._last_user_activity_ns = now
        self.status.last_user_activity_monotonic_ns = now
        if self._revoke_execution is not None:
            self._revoke_execution()
        # Never hold up a user turn behind a possibly slow local dream-model call.
        # If a cycle is in progress, the cycle observes the newer activity timestamp
        # and closes itself without persisting a post-activity scene.
        if not self._execution_lock.acquire(blocking=False):
            self.status.state = "user_activity_interrupt_pending"
            return
        try:
            if self.store.active_episode():
                with self._maintenance_scope():
                    self._finish_active_episode_for_user_activity(now)
            else:
                self.status.state = "active_dialogue"
        finally:
            self._execution_lock.release()

    def _finish_active_episode_for_user_activity(self, now_ns: int) -> None:
        active = self.store.active_episode()
        if active:
            episode_id = str(active["episode_id"])
            try:
                self.store.finish_episode(
                    episode_id,
                    status="completed",
                    ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=now_ns,
                )
                self.wake_reports.build_and_persist(episode_id)
            except Exception as exc:
                self.status.last_error = f"finish_on_user_activity:{type(exc).__name__}:{exc}"
            self.status.episode_id = None
        self.status.state = "active_dialogue"

    def start(self) -> None:
        if self._startup_recovery_pending:
            self.status.state = "degraded"
            return
        if not self.status.enabled or (self._thread is not None and self._thread.is_alive()):
            return
        self.shutdown_requested.clear()
        self.status.state = "waiting_for_idle"

        def loop() -> None:
            poll = max(0.1, float(getattr(self.config, "rest_poll_seconds", 5.0)))
            while not self.shutdown_requested.wait(poll):
                try:
                    self.tick()
                except Exception as exc:  # fail-soft: background rest cannot kill daemon
                    self.status.state = "degraded"
                    self.status.last_error = f"tick:{type(exc).__name__}:{exc}"

        self._thread = threading.Thread(target=loop, name="jazn-rest-cycle-controller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.shutdown_requested.set()
        if self._revoke_execution is not None:
            try:
                self._revoke_execution()
            except BackgroundAuthorityDenied as exc:
                self.status.last_error = str(exc)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=max(1.0, float(getattr(self.config, "rest_poll_seconds", 5.0)) + 1.0))
        if not self._execution_lock.acquire(blocking=False):
            self.status.state = "shutdown_wait_timeout"
            return
        try:
            active = self.store.active_episode()
            if active:
                with self._maintenance_scope():
                    episode_id = str(active["episode_id"])
                    try:
                        self.store.finish_episode(
                            episode_id,
                            status="completed",
                            ended_at_utc=self._utc_now(),
                            ended_monotonic_ns=self._monotonic_ns(),
                        )
                        self.wake_reports.build_and_persist(episode_id)
                    except Exception as exc:
                        self.status.last_error = f"stop:{type(exc).__name__}:{exc}"
        except BackgroundAuthorityDenied as exc:
            self.status.last_error = str(exc)
        finally:
            self._execution_lock.release()
        self.status.state = "stopped"

    def close(self) -> None:
        self.stop()
        if self._execution_lock.acquire(blocking=False):
            try:
                self.store.close()
            finally:
                self._execution_lock.release()

    def tick(self, *, force: bool = False) -> dict[str, Any] | None:
        if not self.status.enabled or self._startup_recovery_pending:
            return None
        if dedicated_context_enabled() and self.store.path != self.config.rest_cycle_db_path:
            raise ValueError("dedicated_rest_store_path_mismatch")
        now_ns = self._monotonic_ns()
        idle_seconds = max(0.0, (now_ns - self._last_user_activity_ns) / 1_000_000_000)
        idle_start = max(1.0, float(getattr(self.config, "rest_idle_start_seconds", 900.0)))
        interval = max(1.0, float(getattr(self.config, "rest_cycle_interval_seconds", 1800.0)))
        if not force and idle_seconds < idle_start:
            self.status.state = "waiting_for_idle"
            return None
        if self.runtime_busy():
            self.status.state = "paused_runtime_busy"
            return None
        if not force and self._last_cycle_ns and (now_ns - self._last_cycle_ns) / 1_000_000_000 < interval:
            self.status.state = "resting_between_cycles"
            return None
        if not self._execution_lock.acquire(blocking=False):
            self.status.state = "cycle_already_running"
            return None
        try:
            # Recheck after acquiring the local execution lock, including
            # forced ticks. This is admission, not in-flight revocation.
            if self.runtime_busy():
                self.status.state = "paused_runtime_busy"
                return None
            if self.shutdown_requested.is_set():
                return None
            started = False
            try:
                with self._execution_scope():
                    # Admission can race a user-activity notification. The
                    # durable queued/running check also runs at each COMMIT.
                    if self._last_user_activity_ns > now_ns:
                        return None
                    started = True
                    result = self._run_cycle(idle_seconds=idle_seconds, now_ns=now_ns)
                    check_background_authority()
                    return result
            except BackgroundAuthorityDenied as exc:
                # The execution scope has exited. Only a separate, current
                # owner maintenance scope may settle already persisted rows.
                if started:
                    try:
                        self._recover_l2_pending()
                        with self._maintenance_scope():
                            recovered = self.store.recover_open_episode(
                                ended_at_utc=self._utc_now(),
                                ended_monotonic_ns=self._monotonic_ns(),
                                reason="background_authority_revoked",
                            )
                            if recovered:
                                self.wake_reports.build_and_persist(recovered)
                                self.status.episode_id = None
                    except (BackgroundAuthorityDenied, OSError, RuntimeError) as repair_error:
                        self.status.last_error = f"recovery_pending:{repair_error}"
                        self.status.state = "authority_revoked"
                        return {"status": "authority_revoked", "error": str(exc), "recovery_required": True}
                self.status.state = "authority_revoked"
                self.status.last_error = str(exc)
                return {"status": "authority_revoked", "error": str(exc)}
        finally:
            self._execution_lock.release()

    def _ensure_episode(self, now_ns: int) -> str:
        active = self.store.active_episode()
        if active:
            return str(active["episode_id"])
        readiness = build_memory_continuity_readiness(self.config, deep_verify=False)
        episode_id = self.store.start_episode(
            trigger="idle_threshold",
            continuity_mode=readiness.status,
            continuity_claim_allowed=readiness.continuity_claim_allowed,
            shadow_mode=self.status.shadow_mode,
            started_at_utc=self._utc_now(),
            started_monotonic_ns=now_ns,
        )
        self.status.episode_id = episode_id
        return episode_id

    def _run_cycle(self, *, idle_seconds: float, now_ns: int) -> dict[str, Any]:
        episode_id = self._ensure_episode(now_ns)
        ordinal = self.store.next_cycle_ordinal(episode_id)
        max_cycles = max(1, int(getattr(self.config, "rest_max_cycles_per_episode", 16)))
        if ordinal > max_cycles:
            self.status.state = "episode_cycle_budget_exhausted"
            return {"status": "budget_exhausted", "episode_id": episode_id, "ordinal": ordinal}
        cycle_id = self.store.begin_cycle(
            episode_id=episode_id,
            ordinal=ordinal,
            idle_seconds=idle_seconds,
            started_at_utc=self._utc_now(),
            started_monotonic_ns=now_ns,
        )
        self.status.state = "cycle_running"
        self.status.last_cycle_id = cycle_id
        phase = 0
        model_status: str | None = None
        payload: dict[str, Any] = {"cycle_id": cycle_id, "episode_id": episode_id, "ordinal": ordinal}
        try:
            recent = self.store.recent_replay_memory_ids(limit_cycles=max(1, int(getattr(self.config, "rest_replay_anti_loop_cycles", 4))))
            replay_items = self.replay.select(
                limit=max(1, int(getattr(self.config, "rest_replay_limit", 6))),
                recent_memory_ids=recent,
            )
            selected_at = self._utc_now()
            for item in replay_items:
                self.store.add_replay_item(cycle_id, item, selected_at_utc=selected_at)
            phase = 2
            self.store.update_cycle_phase(cycle_id, phase)
            payload["replay_count"] = len(replay_items)
            offline_report = self.offline_consolidator.run(replay_items)
            payload["offline_consolidation"] = offline_report.to_dict()
            payload["offline_rest_ready"] = True
            payload["flow"] = ["replay", "offline_consolidation"]
            if offline_report.status == "integrity_failed":
                raise RuntimeError("offline_rest_consolidation_integrity_failed")
            if self._last_user_activity_ns > now_ns:
                payload["reason"] = "user_activity_interrupted_rest_cycle"
                self.store.finish_cycle(
                    cycle_id, status="skipped", ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=self._monotonic_ns(), phase_reached=phase,
                    model_status="not_started_after_user_activity", error=None, payload=payload,
                )
                self._mark_cycle(cycle_id, "skipped")
                self._finish_active_episode_for_user_activity(self._last_user_activity_ns)
                return {**payload, "status": "skipped"}
            scene, diagnostics = self.dream.generate(
                cycle_id=cycle_id,
                ordinal=ordinal,
                replay_items=replay_items,
                created_at_utc=self._utc_now(),
            )
            model_status = str(diagnostics.get("status") or "unknown")
            payload["dream_diagnostics"] = diagnostics
            if self._last_user_activity_ns > now_ns:
                payload["reason"] = "user_activity_interrupted_rest_cycle"
                self.store.finish_cycle(
                    cycle_id, status="skipped", ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=self._monotonic_ns(), phase_reached=3,
                    model_status=model_status, error=None, payload=payload,
                )
                self._mark_cycle(cycle_id, "skipped")
                self._finish_active_episode_for_user_activity(self._last_user_activity_ns)
                return {**payload, "status": "skipped"}
            if scene is None:
                phase = 3
                payload["flow"].append("dream_unavailable")
                self.store.finish_cycle(
                    cycle_id,
                    status="completed",
                    ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=self._monotonic_ns(),
                    phase_reached=phase,
                    model_status=model_status,
                    error=None,
                    payload=payload,
                )
                self._mark_cycle(cycle_id, "completed")
                return {
                    **payload,
                    "status": "completed",
                    "completion_mode": "offline_consolidation_only",
                    "reason": model_status,
                }
            self.store.add_scene(scene, replay_items)
            payload["flow"].append("dream")
            phase = 3
            self.store.update_cycle_phase(cycle_id, phase, model_status=model_status)
            evaluation = self.evaluator.evaluate(scene, replay_items, created_at_utc=self._utc_now())
            payload["flow"].append("evaluation")
            self.store.add_evaluation(evaluation)
            phase = 4
            decision = self.consolidation.decide(scene, evaluation, replay_items, decided_at_utc=self._utc_now())
            payload["flow"].append("promotion_gate")
            if decision.materialized_memory_id is not None:
                self.store.project_l2_decision(self.config, decision)
            else:
                self.store.add_consolidation_decision(decision)
            phase = 5
            payload.update({
                "scene_id": scene.scene_id,
                "simulation_kind": scene.simulation_kind.value,
                "evaluation_id": evaluation.evaluation_id,
                "disposition": decision.disposition.value,
                "materialized_memory_id": decision.materialized_memory_id,
                "automatic_l3_allowed": False,
            })
            self.store.finish_cycle(
                cycle_id,
                status="completed",
                ended_at_utc=self._utc_now(),
                ended_monotonic_ns=self._monotonic_ns(),
                phase_reached=phase,
                model_status=model_status,
                error=None,
                payload=payload,
            )
            self._mark_cycle(cycle_id, "completed")
            return {**payload, "status": "completed"}
        except BackgroundAuthorityDenied:
            # A revoked executor cannot write its own failure settlement.
            # Keep durable partial effects for the current owner's recovery.
            raise
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            payload["error"] = error
            try:
                self.store.finish_cycle(
                    cycle_id,
                    status="failed",
                    ended_at_utc=self._utc_now(),
                    ended_monotonic_ns=self._monotonic_ns(),
                    phase_reached=phase,
                    model_status=model_status,
                    error=error,
                    payload=payload,
                )
            finally:
                self._mark_cycle(cycle_id, "failed", error=error)
            return {**payload, "status": "failed"}

    def _mark_cycle(self, cycle_id: str, status: str, *, error: str | None = None) -> None:
        self._last_cycle_ns = self._monotonic_ns()
        self.status.cycle_count += 1
        self.status.last_cycle_id = cycle_id
        self.status.last_cycle_status = status
        self.status.last_cycle_at_utc = self._utc_now()
        self.status.last_error = error
        self.status.state = "resting_between_cycles"

    def status_payload(self, *, deep_verify: bool = False) -> dict[str, Any]:
        data = self.status.to_dict()
        data["runtime_version"] = PACKAGE_VERSION_FULL
        data["store_path"] = str(self.store.path)
        data["store_verification_mode"] = "deep" if deep_verify else "metadata"
        scheduler_running = bool(self._thread is not None and self._thread.is_alive())
        scheduler_ready = bool(
            self.status.enabled
            and scheduler_running
            and self.status.state not in {"degraded", "stopped"}
        )
        try:
            data["dream_readiness"] = self.dream.readiness()
            data["rest_scheduler_ready"] = scheduler_ready
            data["rest_scheduler_running"] = scheduler_running
            data["rest_dream_ready"] = bool(data["dream_readiness"].get("rest_dream_ready"))
            data["offline_rest_ready"] = True
        except Exception as exc:
            data["dream_readiness"] = {"rest_dream_ready": False, "status": "readiness_error", "error": f"{type(exc).__name__}: {exc}"}
            data["rest_scheduler_ready"] = scheduler_ready
            data["rest_scheduler_running"] = scheduler_running
            data["rest_dream_ready"] = False
            data["offline_rest_ready"] = True
        try:
            if deep_verify:
                data["store_validation"] = self.store.validate()
            else:
                data["store_validation"] = {"ok": True, "verification_mode": "metadata", "path": str(self.store.path)}
            data["latest_wake_report"] = RestWakeReportBuilder.bounded_context(self.wake_reports.load_latest_verified())
        except Exception as exc:
            data["store_validation"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        return data
