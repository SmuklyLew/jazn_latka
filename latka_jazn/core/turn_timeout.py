from __future__ import annotations

from concurrent.futures import Future
import math
import os
import multiprocessing
from multiprocessing.process import BaseProcess
import queue
import sqlite3
import sys
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, TypeVar

from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthority, DaemonExecutionAuthorityDenied,
)
from latka_jazn.core.turn_execution import TurnExecutionContext, worker_startup_scope
from latka_jazn.core.session_cleanup import session_cleanup_scope
from latka_jazn.core.worker_owner_guard import WindowsWorkerJob, armed_worker_owner
from latka_jazn.core.dedicated_private_context import (
    DEDICATED_OWNER_ENV, dedicated_context_enabled, dedicated_context_root,
)

T = TypeVar("T")

DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS = 45.0
DEFAULT_DEEP_RECALL_TURN_TIMEOUT_SECONDS = 600.0

_DEEP_RECALL_MEMORY_MARKERS = (
    "pamiet", "wspomn", "archiw", "baza danych", "dziennik", "rozmow", "histori",
)
_DEEP_RECALL_SCOPE_MARKERS = (
    "przeszuk", "przejrz", "odtworz", "rekonstruk", "znajdz", "wszystk",
    "co sie dzialo", "pierwsz wers", "ksiazk", "pamietnik", "moimi oczami",
    "swiat moimi oczami", "witaj w podrozy jazni",
)


class RuntimeTurnTimeoutError(TimeoutError):
    """Raised when a chat-facing runtime turn does not finish in bounded time."""

    def __init__(self, *, command: str, timeout_seconds: float, phase: str = "runtime_turn") -> None:
        self.command = command
        self.timeout_seconds = timeout_seconds
        self.phase = phase
        self._dispatch_refusal: tuple[object, object] | None = None
        super().__init__(
            f"{command} {phase} exceeded {timeout_seconds:.3g}s; returning a controlled timeout instead of hanging"
        )

    def confirmed_dispatch_refusal(
        self, worker: object, context: object,
    ) -> bool:
        evidence = self._dispatch_refusal
        return (
            self.phase == "worker_dispatch"
            and context is not None
            and evidence is not None
            and evidence[0] is worker
            and evidence[1] is context
        )


class RuntimeWorkerProcessError(RuntimeError):
    """Raised when a hard-isolated runtime worker exits without a valid result."""

    def __init__(self, *, error_code: str, message: str, remote_type: str | None = None) -> None:
        self.error_code = str(error_code or "runtime_worker_process_failed")
        self.remote_type = str(remote_type or "") or None
        super().__init__(str(message or self.error_code))


# Each permit belongs to the physical operation until its thread actually exits.
# A timed-out caller cannot replenish capacity or submit the operation again.
_IPC_SLOTS = threading.BoundedSemaphore(16)
_AUDIT_SLOTS = threading.BoundedSemaphore(4)
_CANCEL_SLOTS = threading.BoundedSemaphore(4)
_RECOVERY_SLOTS = threading.BoundedSemaphore(8)
_OWNER_LOCK = threading.Lock()


if sys.platform == "win32":
    from multiprocessing.context import SpawnProcess
    from multiprocessing.popen_spawn_win32 import Popen as _WindowsPopen

    class _OwnedWindowsPopen(_WindowsPopen):
        def __init__(self, process_obj: Any) -> None:
            try:
                super().__init__(process_obj)
            except BaseException:
                # CPython has already created the child and installed its
                # handle finalizer when serializing the bootstrap arguments.
                # BaseProcess.start assigns _popen only on a successful return.
                # Preserve the same Popen so normal join/terminate/close work.
                if hasattr(self, "finalizer"):
                    process_obj._popen = self
                    process_obj._sentinel = self.sentinel
                raise

    class _OwnedWindowsSpawnProcess(SpawnProcess):
        _Popen = staticmethod(_OwnedWindowsPopen)


class _OperationExpired(TimeoutError):
    pass


def _bounded_operation(
    operation: Callable[[], T], deadline: float, *,
    context: TurnExecutionContext | None = None,
    heartbeat: Callable[[], None] | None = None,
    slots: threading.BoundedSemaphore = _IPC_SLOTS,
) -> T:
    if not slots.acquire(blocking=False):
        raise RuntimeWorkerProcessError(error_code="runtime_worker_capacity_exhausted",
                                        message="No capacity for another worker operation")
    future: Future[T] = Future()
    done = threading.Event()

    def run() -> None:
        try:
            if time.monotonic() >= deadline or (context is not None and not context.can_continue()):
                raise _OperationExpired()
            future.set_result(operation())
        except BaseException as exc:
            future.set_exception(exc)
        finally:
            slots.release()
            done.set()

    try:
        threading.Thread(target=run, daemon=True, name="jazn-worker-operation").start()
    except BaseException:
        slots.release()
        raise
    while True:
        remaining = min(deadline, context.deadline_monotonic if context else deadline) - time.monotonic()
        if done.is_set():
            if remaining < 0 or (context is not None and context.cancelled):
                raise _OperationExpired()
            return future.result()
        if remaining <= 0 or (context is not None and not context.can_continue()):
            raise _OperationExpired()
        if not done.wait(min(remaining, 0.025)) and heartbeat is not None:
            _bounded_operation(heartbeat, deadline, context=context)


def _dispatch_deadline(
    worker: object, command: str, context: TurnExecutionContext | None,
    deadline: float, timeout_seconds: float, *, reserve: float = 0.0,
) -> float:
    """Check current authority before dispatch, including after lock contention."""
    if context is not None:
        deadline = min(deadline, context.deadline_monotonic)
    cutoff = deadline - reserve
    if time.monotonic() < cutoff and (context is None or context.can_continue()):
        return cutoff
    if context is not None and not context.cancelled:
        context.cancel(reason=f"{command} deadline expired before dispatch", error_code="execution_timeout")
    error = RuntimeTurnTimeoutError(command=command, timeout_seconds=timeout_seconds, phase="worker_dispatch")
    error._dispatch_refusal = (worker, context)
    raise error


def _valid_timeout_budget(value: float) -> bool:
    return (
        math.isfinite(value)
        and 0.0 < value <= threading.TIMEOUT_MAX
    )


def _require_worker_timeout_budget(value: float) -> float:
    """Validate execution budgets without granting fallback authority."""
    try:
        budget = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid worker timeout budget") from exc

    if not _valid_timeout_budget(budget):
        raise ValueError("invalid worker timeout budget")

    return budget


def runtime_turn_timeout_seconds(config: object | None = None) -> float:
    raw = os.environ.get("JAZN_RUNTIME_TURN_TIMEOUT_SECONDS") or os.environ.get("JAZN_TURN_TIMEOUT")
    if raw is not None:
        try:
            value = float(raw)
            return value if _valid_timeout_budget(value) else DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS
        except Exception:
            return DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS
    configured = getattr(config, "runtime_turn_timeout_seconds", None)
    try:
        value = float(configured) if configured is not None else DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS
        return value if _valid_timeout_budget(value) else DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS
    except Exception:
        return DEFAULT_RUNTIME_TURN_TIMEOUT_SECONDS


def _timeout_normalize(text: str) -> str:
    value = unicodedata.normalize("NFKD", str(text or "").casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(value.replace("ł", "l").split())


def runtime_turn_timeout_for_text(
    user_text: str,
    *,
    config: object | None = None,
    base_timeout_seconds: float | None = None,
) -> tuple[float, str]:
    """Return a bounded per-turn budget without turning every turn into a long wait.

    Deep autobiographical/archive recall is the known expensive class.  It gets a
    larger hard deadline, while ordinary dialogue keeps the existing default.
    This is deliberately a conservative pre-routing classifier: it only extends
    the deadline when both a memory signal and a broad/deep retrieval signal are
    present.
    """

    base = float(base_timeout_seconds or runtime_turn_timeout_seconds(config))
    if not math.isfinite(base) or base > threading.TIMEOUT_MAX:
        base = runtime_turn_timeout_seconds(config)
    normalized = _timeout_normalize(user_text)
    memory_signal = any(marker in normalized for marker in _DEEP_RECALL_MEMORY_MARKERS)
    scope_signal = any(marker in normalized for marker in _DEEP_RECALL_SCOPE_MARKERS)
    if not (memory_signal and scope_signal):
        return max(0.001, base), "default"

    raw = os.environ.get("JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS")
    configured = getattr(config, "deep_recall_turn_timeout_seconds", None)
    candidate = raw if raw is not None else configured
    try:
        deep = float(candidate) if candidate is not None else DEFAULT_DEEP_RECALL_TURN_TIMEOUT_SECONDS
    except (TypeError, ValueError, OverflowError):
        deep = DEFAULT_DEEP_RECALL_TURN_TIMEOUT_SECONDS
    if not _valid_timeout_budget(deep):
        deep = DEFAULT_DEEP_RECALL_TURN_TIMEOUT_SECONDS
    return max(base, deep), "deep_memory_recall"


def _persist_turn_audit_async(turn_context: TurnExecutionContext, *, event_type: str) -> None:
    """Persist fail-soft timeout telemetry without delaying the terminal result."""

    if not _AUDIT_SLOTS.acquire(blocking=False):
        return

    def persist() -> None:
        try:
            turn_context.persist_audit(event_type=event_type)
        finally:
            _AUDIT_SLOTS.release()

    try:
        threading.Thread(target=persist, name="jazn-turn-audit-persist", daemon=True).start()
    except RuntimeError:
        _AUDIT_SLOTS.release()


def run_with_runtime_turn_timeout(func: Callable[[], T], *, command: str, timeout_seconds: float) -> T:
    """Run a stateless call with a daemon-thread watchdog.

    Do not use this around an object that already owns thread-bound resources
    such as sqlite3 connections.  For JaznRuntimeSession use
    RuntimeSessionWorker instead, which creates and uses the session inside one
    dedicated worker thread.
    """

    result_queue: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)

    def _target() -> None:
        try:
            result_queue.put(("ok", func()))
        except BaseException as exc:  # noqa: BLE001 - propagated to caller as-is
            result_queue.put(("error", exc))

    worker = threading.Thread(target=_target, name=f"jazn-{command}-turn-watchdog", daemon=True)
    worker.start()
    try:
        status, payload = result_queue.get(timeout=timeout_seconds)
    except queue.Empty as exc:
        raise RuntimeTurnTimeoutError(command=command, timeout_seconds=timeout_seconds) from exc
    if status == "error":
        raise payload  # type: ignore[misc]
    return payload  # type: ignore[return-value]


def _build_worker_startup_context(
    authority: DaemonExecutionAuthority | None, deadline: float | None,
    session_id: str | None, cancelled: Callable[[], bool],
) -> TurnExecutionContext | None:
    if authority is None:
        if deadline is not None:
            raise DaemonExecutionAuthorityDenied("daemon_worker_startup_grant_missing")
        return None
    if deadline is None or session_id != authority.session_id:
        raise DaemonExecutionAuthorityDenied("daemon_worker_startup_lineage_mismatch")
    context = TurnExecutionContext.create(
        request_id=authority.request_id, turn_id=authority.turn_id,
        trace_id=authority.trace_id, session_id=authority.session_id,
        timeout_seconds=max(0.001, deadline - time.monotonic()),
    )
    context.deadline_monotonic = deadline
    context.bind_daemon_execution_authority(authority)
    context.bind_external_cancellation(cancelled)
    return context


def _close_runtime_session(session: Any, *, discard: bool) -> None:
    close = getattr(session, "close", None)
    if callable(close):
        with session_cleanup_scope(discard=discard):
            close()


def _checked_worker_constructor_budget(
    value: float,
    *,
    parameter: str,
) -> float:
    """Reject invalid budgets before allocating worker resources."""
    try:
        budget = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"invalid worker constructor budget: {parameter}"
        ) from exc

    if not math.isfinite(budget) or budget > threading.TIMEOUT_MAX:
        raise ValueError(
            f"invalid worker constructor budget: {parameter}"
        )

    return budget


class RuntimeSessionWorker:
    """Own one JaznRuntimeSession in the same daemon thread for all turns.

    sqlite3 objects are thread-bound by default.  This worker prevents the chat
    watchdog from calling a session that was created in a different thread while
    still letting --chat and --chat-gpt return controlled timeout errors.
    """

    runtime_turn_timeout_managed = True

    def __init__(
        self,
        *,
        session_factory: Callable[..., Any],
        config: Any,
        session_id: str | None,
        no_carryover: bool,
        source_client: str,
        command: str,
        timeout_seconds: float | None = None,
        startup_context: TurnExecutionContext | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._config = config
        self._session_id = session_id
        self._no_carryover = no_carryover
        self._source_client = source_client
        self._command = command
        self._timeout_seconds = _checked_worker_constructor_budget(timeout_seconds or runtime_turn_timeout_seconds(config), parameter="timeout_seconds")
        self._requests: queue.Queue[tuple[str, Any, queue.Queue[tuple[str, object]] | None]] = queue.Queue()
        self._ready: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)
        self._closed = False
        self._timed_out = False
        self._startup_cancelled = threading.Event()
        self._startup_parent_context: TurnExecutionContext | None = startup_context
        self._startup_deadline = (
            min(startup_context.deadline_monotonic, time.monotonic() + self._timeout_seconds)
            if startup_context is not None else None
        )
        self._lifecycle_lock = threading.Lock()
        self.state: Any = None
        self.config = config
        self.last_turn_context: TurnExecutionContext | None = None
        self._thread = threading.Thread(target=self._run, name=f"jazn-{command}-session-worker", daemon=True)
        self._thread.start()
        # Session construction is part of the configured runtime execution budget.
        # Do not impose a second hidden 10-second cap: on Windows, opening the
        # active-memory SQLite runtime can legitimately take longer than that.
        ready_timeout = max(float(self._timeout_seconds), 0.001)
        if self._startup_deadline is not None:
            ready_timeout = max(0.001, min(ready_timeout, self._startup_deadline - time.monotonic()))
        try:
            status, payload = self._ready.get(timeout=ready_timeout)
        except queue.Empty as exc:
            self._startup_cancelled.set()
            raise RuntimeTurnTimeoutError(
                command=self._command,
                timeout_seconds=ready_timeout,
                phase="session_startup",
            ) from exc
        if status == "error":
            raise payload  # type: ignore[misc]
        self.state = payload

    def _run(self) -> None:
        session: Any | None = None
        parent = self._startup_parent_context
        self._startup_parent_context = None
        try:
            startup = _build_worker_startup_context(
                parent.daemon_execution_authority if parent is not None else None,
                self._startup_deadline, self._session_id,
                lambda: self._startup_cancelled.is_set() or (
                    parent is not None and parent.execution_revocation_reason() is not None
                ),
            )
            with worker_startup_scope(startup):
                session = self._session_factory(
                    self._config,
                    session_id=self._session_id,
                    no_carryover=self._no_carryover,
                    source_client=self._source_client,
                )
            if self._startup_cancelled.is_set():
                _close_runtime_session(session, discard=True)
                return
            self._ready.put(("ok", getattr(session, "state", None)))
        except BaseException as exc:  # noqa: BLE001
            try:
                _close_runtime_session(session, discard=True)
            except BaseException:
                pass  # The failed startup cannot become a usable session.
            self._ready.put(("error", exc))
            return
        finally:
            # Never keep the startup grant as the authority of a reused worker.
            parent = None
            startup = None

        while True:
            op, payload, response_queue = self._requests.get()
            if op == "close":
                try:
                    _close_runtime_session(session, discard=bool(payload) or self._timed_out)
                    if response_queue is not None:
                        response_queue.put(("ok", True))
                except BaseException as exc:  # noqa: BLE001
                    if response_queue is not None:
                        response_queue.put(("error", exc))
                return
            if op == "process_user_text":
                kwargs = dict(payload)
                pickup_deadline = kwargs.pop(
                    "_worker_deadline_monotonic", None
                )
                turn_context = kwargs.get("_turn_context")
                try:
                    assert session is not None
                    if isinstance(turn_context, TurnExecutionContext):
                        if pickup_deadline is not None:
                            turn_context.restrict_execution_deadline(
                                pickup_deadline
                            )

                        reason = turn_context.execution_revocation_reason()

                        if reason is not None:
                            if reason == "execution_timeout":
                                if not turn_context.cancelled:
                                    turn_context.cancel(
                                        reason="execution deadline expired before worker pickup",
                                        error_code="execution_timeout",
                                    )

                                error: Exception = RuntimeTurnTimeoutError(
                                    command=self._command,
                                    timeout_seconds=max(
                                        0.0,
                                        turn_context.deadline_monotonic
                                        - turn_context.created_monotonic,
                                    ),
                                    phase="worker_pickup",
                                )
                            else:
                                error = RuntimeError(
                                    f"runtime turn revoked before worker pickup: {reason}"
                                )

                            if response_queue is not None:
                                response_queue.put(("error", error))
                            continue

                    from latka_jazn.core.local_observations import observe_turn
                    metrics: dict[str, float] = {}
                    with observe_turn(metrics):
                        result = session.process_user_text(**kwargs)
                    if isinstance(turn_context, TurnExecutionContext) and turn_context.cancelled:
                        turn_context.mark_stage(
                            "final_result_serialization",
                            status="late_completion_ignored",
                            error_code="execution_timeout",
                        )
                        turn_context.finalize_total(status="late_completion_ignored", error_code="execution_timeout")
                        _persist_turn_audit_async(
                            turn_context, event_type="runtime_turn_late_completion"
                        )
                    if response_queue is not None:
                        response_queue.put(("measured", (result, metrics)))
                except BaseException as exc:  # noqa: BLE001
                    if isinstance(turn_context, TurnExecutionContext) and turn_context.cancelled:
                        turn_context.record_technical_event(
                            "runtime_turn_late_exception",
                            {"error_code": type(exc).__name__, "error": str(exc)},
                        )
                        turn_context.finalize_total(status="late_exception_ignored", error_code=type(exc).__name__)
                        _persist_turn_audit_async(
                            turn_context, event_type="runtime_turn_late_exception"
                        )
                    if response_queue is not None:
                        response_queue.put(("error", exc))

    @property
    def timed_out(self) -> bool:
        return self._timed_out

    @property
    def usable(self) -> bool:
        return not self._closed and not self._timed_out and self._thread.is_alive()

    def _call(
        self,
        op: str,
        payload: Any,
        *,
        heartbeat_callback: Callable[[], None] | None = None,
        turn_context: TurnExecutionContext | None = None,
        timeout_seconds: float | None = None,
        timeout_profile: str = "default",
    ) -> Any:
        response_queue: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)
        effective_timeout = _require_worker_timeout_budget(
            self._timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        deadline = time.monotonic() + effective_timeout
        if turn_context is not None:
            deadline = min(deadline, turn_context.deadline_monotonic)

        def dispatch_deadline() -> float:
            return _dispatch_deadline(self, self._command, turn_context, deadline, effective_timeout)

        while True:
            lock_wait = min(0.025, max(0.0, dispatch_deadline() - time.monotonic()))
            if self._lifecycle_lock.acquire(timeout=lock_wait):
                break
        try:
            if self._closed:
                raise RuntimeError("RuntimeSessionWorker is closed")
            if self._timed_out:
                raise RuntimeError("RuntimeSessionWorker is retired after an execution timeout")
            deadline = dispatch_deadline()
            self.last_turn_context = turn_context
            if op == "process_user_text":
                payload = dict(payload)
                payload["_worker_deadline_monotonic"] = deadline
            self._requests.put((op, payload, response_queue))
        finally:
            self._lifecycle_lock.release()
        while True:
            if heartbeat_callback is not None:
                heartbeat_callback()

            # Prefer a result that is already available at the deadline boundary.
            # This avoids reporting a timeout merely because the scheduler woke the
            # caller a fraction late after the worker had already completed.
            try:
                status, value = response_queue.get_nowait()
                break
            except queue.Empty:
                pass

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._timed_out = True
                if turn_context is not None:
                    turn_context.cancel(
                        reason=f"{self._command} execution deadline exceeded",
                        error_code="execution_timeout",
                    )
                    turn_context.record_technical_event(
                        "runtime_turn_execution_timeout",
                        {
                            "command": self._command,
                            "timeout_seconds": effective_timeout,
                            "timeout_profile": timeout_profile,
                            "phase": "runtime_turn",
                        },
                    )
                    _persist_turn_audit_async(
                        turn_context,
                        event_type="runtime_turn_execution_timeout",
                    )
                raise RuntimeTurnTimeoutError(command=self._command, timeout_seconds=effective_timeout)
            try:
                status, value = response_queue.get(timeout=min(0.25, remaining))
                break
            except queue.Empty:
                continue
        if status == "error":
            raise value  # type: ignore[misc]
        if status == "measured" and isinstance(value, tuple):
            from latka_jazn.core.local_observations import merge_worker_metrics
            merge_worker_metrics(value[1])
            return value[0]
        return value

    def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
        heartbeat_callback = kwargs.pop("_heartbeat_callback", None)
        request_id = str(kwargs.pop("request_id", "") or kwargs.pop("_request_id", "") or "") or None
        timeout_override = kwargs.pop("_timeout_seconds_override", None)
        timeout_profile_override = str(kwargs.pop("_timeout_profile", "") or "").strip() or None
        base_timeout = _require_worker_timeout_budget(
            self._timeout_seconds
            if timeout_override is None
            else timeout_override
        )
        effective_timeout, timeout_profile = runtime_turn_timeout_for_text(
            user_text,
            config=self._config,
            base_timeout_seconds=base_timeout,
        )
        if timeout_override is not None or timeout_profile == "default":
            effective_timeout = min(effective_timeout, base_timeout)
        if timeout_profile_override is not None:
            timeout_profile = timeout_profile_override
        turn_context = kwargs.pop("_turn_context", None)
        if not isinstance(turn_context, TurnExecutionContext):
            turn_context = TurnExecutionContext.create(
                request_id=request_id,
                session_id=str(getattr(self.state, "session_id", None) or self._session_id or "runtime-session"),
                timeout_seconds=effective_timeout,
                audit_db_path=getattr(self._config, "audit_db_path", None),
            )
        else:
            # The daemon creates the shared context with the same adaptive budget.
            # Never extend an already-created context here; only respect its bound.
            remaining = turn_context.remaining_seconds()
            if remaining > 0:
                effective_timeout = min(effective_timeout, remaining)
        turn_context.mark_stage("session_initialization", status="reused")
        turn_context.record_technical_event(
            "runtime_turn_timeout_budget",
            {
                "timeout_seconds": round(float(effective_timeout), 6),
                "timeout_profile": timeout_profile,
                "base_timeout_seconds": self._timeout_seconds,
            },
        )
        payload = {"user_text": user_text, "_turn_context": turn_context, **kwargs}
        return self._call(
            "process_user_text",
            payload,
            heartbeat_callback=heartbeat_callback,
            turn_context=turn_context,
            timeout_seconds=effective_timeout,
            timeout_profile=timeout_profile,
        )

    def discard_close(self) -> None:
        self.close(discard=True)

    def close(self, *, discard: bool = False) -> None:
        with self._lifecycle_lock:
            if self._closed:
                return
            self._closed = True
            if not self._thread.is_alive():
                return
            response_queue: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)
            self._requests.put(("close", discard, response_queue))
        wait_seconds = min(max(self._timeout_seconds, 1.0), 5.0)
        try:
            response_queue.get(timeout=wait_seconds)
        except queue.Empty:
            pass
        self._thread.join(timeout=wait_seconds)


def _hard_worker_state_payload(state: Any) -> dict[str, Any]:
    to_dict = getattr(state, "to_dict", None)
    if callable(to_dict):
        value = to_dict()
        if isinstance(value, dict):
            return dict(value)
    session_id = getattr(state, "session_id", None)
    return {"session_id": str(session_id or "runtime-session")}


def _worker_private_scope(config: Any) -> tuple[str, ...] | None:
    """Snapshot non-secret data authority at worker construction.

    A worker cannot silently switch owner, ROOT, memory mode or storage
    selection after spawn. This is not an OS sandbox for arbitrary code.
    """
    if not dedicated_context_enabled():
        return None
    root = dedicated_context_root(config.root)
    if root is None:
        raise ValueError("dedicated_worker_scope_unverified")
    if config.memory_sync_mode != "off":
        raise ValueError("dedicated_private_context_sync_not_verified")
    if os.environ.get("JAZN_MEMORY_SOURCE_ROOTS", "").strip():
        raise ValueError("dedicated_private_context_external_sources_not_allowed")
    # Resolve both roots, even when persistent MEMORY is disabled.
    return (str(root), os.environ[DEDICATED_OWNER_ENV], str(config.memory_mode),
            str(config.runtime_workspace_dir), str(config.memory_root),
            str(config.runtime_memory_storage_root), str(config.rest_cycle_db_path))


def _verify_worker_private_scope(
    config: Any, expected: tuple[str, ...] | None, *, audit_db_path: Path | None = None,
) -> None:
    if _worker_private_scope(config) != expected:
        raise ValueError("dedicated_worker_scope_mismatch")
    if expected is not None and audit_db_path is not None:
        if audit_db_path != config.audit_db_path_readonly:
            raise ValueError("dedicated_worker_audit_path_mismatch")


_IPC_CONTRACT = "runtime_session_ipc/v2"


def _ipc_lineage(
    worker_id: str, sequence: int, operation: str, session_id: str | None,
    authority: DaemonExecutionAuthority | None, turn: dict[str, Any] | None = None,
) -> dict[str, Any]:
    binding: dict[str, Any] = {
        "contract": _IPC_CONTRACT, "worker_id": worker_id, "sequence": sequence,
        "operation": operation, "session_id": session_id,
        "daemon_instance_id": authority.daemon_instance_id if authority else None,
        "worker_generation": authority.worker_generation if authority else None,
    }
    for key in ("request_id", "turn_id", "trace_id"):
        binding[key] = turn[key] if turn is not None else getattr(authority, key, None)
    if turn is not None:
        for key in ("deadline_monotonic", "timeout_seconds", "timeout_profile"):
            binding[key] = turn[key]
    return binding


def _check_ipc_lineage(message: dict[str, Any], expected: dict[str, Any], *, pid: int | None = None) -> None:
    binding = message.get("lineage")
    if (type(binding) is not dict or binding.keys() != expected.keys()
            or any(type(binding[key]) is not type(value) or binding[key] != value for key, value in expected.items())
            or (pid is not None and (type(message.get("pid")) is not int or message["pid"] != pid))):
        raise RuntimeWorkerProcessError(error_code="runtime_worker_process_lineage_mismatch",
                                        message="Worker message does not match the outstanding operation")


def _hard_worker_child_main(
    connection: Any,
    cancel_event: Any,
    session_factory: Callable[..., Any],
    config: Any,
    session_id: str | None,
    no_carryover: bool,
    source_client: str,
    expected_private_scope: tuple[str, ...] | None = None,
    startup_authority: DaemonExecutionAuthority | None = None,
    startup_deadline: float | None = None,
    startup_limit: float | None = None,
    *, worker_id: str,
) -> None:
    """Own the runtime session inside a spawn-safe child process.

    Only bounded, structured messages cross the process boundary.  In
    particular, TurnExecutionContext is rebuilt in the child because its locks
    and staged write callbacks are intentionally process-local.
    """

    session: Any | None = None
    daemon_owned = startup_authority is not None
    sequence = 0
    lineage = _ipc_lineage(worker_id, sequence, "startup", session_id, startup_authority)

    def reply(message: dict[str, Any]) -> None:
        connection.send({**message, "pid": os.getpid(), "lineage": lineage})

    try:
        if cancel_event.is_set() or (startup_limit is not None and time.monotonic() >= startup_limit):
            raise DaemonExecutionAuthorityDenied("daemon_worker_startup_expired")
        _verify_worker_private_scope(config, expected_private_scope)
        startup_context = _build_worker_startup_context(
            startup_authority, startup_deadline, session_id, cancel_event.is_set,
        )
        with worker_startup_scope(startup_context):
            session = session_factory(
                config,
                session_id=session_id,
                no_carryover=no_carryover,
                source_client=source_client,
            )
        startup_context = None
        startup_authority = None
        reply(
            {
                "kind": "ready",
                "pid": os.getpid(),
                "state": _hard_worker_state_payload(getattr(session, "state", None)),
            }
        )
    except BaseException as exc:  # noqa: BLE001 - child must report startup failure
        try:
            _close_runtime_session(session, discard=True)
        except BaseException:
            pass  # Do not publish a result or retry construction.
        try:
            reply(
                {
                    "kind": "error",
                    "error_code": "runtime_worker_process_startup_failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            )
        except (BrokenPipeError, EOFError, OSError):
            pass
        connection.close()
        return

    try:
        while True:
            try:
                message = connection.recv()
            except (EOFError, OSError):
                return
            if not isinstance(message, dict):
                return
            operation = message.get("op")
            sequence += 1
            if operation == "close":
                lineage = _ipc_lineage(worker_id, sequence, "close", session_id, None)
                _check_ipc_lineage(message, lineage)
                # Transfer ownership before closing: the finally block must
                # not call close twice, even if cleanup itself raises.
                closing_session, session = session, None
                _close_runtime_session(closing_session, discard=bool(message.get("discard")))
                try:
                    reply({"kind": "closed", "pid": os.getpid()})
                except (BrokenPipeError, EOFError, OSError):
                    pass
                return
            if operation != "process_user_text":
                return

            authority = message.get("daemon_execution_authority")
            if ((daemon_owned and authority is None)
                    or (authority is not None and not isinstance(authority, DaemonExecutionAuthority))
                    or not all(type(message.get(key)) is str and message[key] for key in
                               ("request_id", "turn_id", "trace_id", "session_id"))
                    or (session_id and message["session_id"] != session_id)):
                return
            # Validate routing before executing or acknowledging the request.
            # Invalid deadline values still take the explicit budget-error path below.
            lineage = _ipc_lineage(worker_id, sequence, operation, message["session_id"], authority,
                                   {**message, "deadline_monotonic": message.get("deadline_monotonic"),
                                    "timeout_seconds": message.get("timeout_seconds")})
            audit_db_raw = str(message.get("audit_db_path") or "").strip()
            try:
                _verify_worker_private_scope(
                    config, expected_private_scope,
                    audit_db_path=Path(audit_db_raw) if audit_db_raw else None,
                )
            except (ValueError, OSError, KeyError) as exc:
                reply({
                    "kind": "error",
                    "error_code": "runtime_worker_private_scope_unverified",
                    "error_type": type(exc).__name__,
                    "error": "worker private scope or audit authority no longer matches",
                })
                return
            try:
                raw_deadline = message["deadline_monotonic"]
                raw_timeout = message["timeout_seconds"]

                if (
                    type(raw_deadline) not in (int, float)
                    or type(raw_timeout) not in (int, float)
                ):
                    raise ValueError("invalid IPC deadline type")

                child_deadline = float(raw_deadline)
                timeout_seconds = float(raw_timeout)

                if (
                    not math.isfinite(child_deadline)
                    or not _valid_timeout_budget(timeout_seconds)
                ):
                    raise ValueError("invalid IPC deadline budget")

                now = time.monotonic()
                remaining = child_deadline - now

                if remaining > threading.TIMEOUT_MAX:
                    raise ValueError("IPC deadline exceeds platform limit")

                # Both the absolute deadline and relative budget constrain
                # execution. Neither can extend the other.
                child_deadline = min(
                    child_deadline,
                    now + timeout_seconds,
                )
                timeout_seconds = child_deadline - now

            except (KeyError, TypeError, ValueError, OverflowError):
                reply({
                    "kind": "error",
                    "error_code": "runtime_worker_process_invalid_deadline",
                    "error_type": "ValueError",
                    "error": "invalid or missing IPC execution deadline",
                    "pid": os.getpid(),
                })
                return

            _check_ipc_lineage(message, lineage)
            if timeout_seconds <= 0 or cancel_event.is_set():
                reply({
                    "kind": "error",
                    "error_code": "execution_timeout",
                    "error_type": "TimeoutError",
                    "error": "IPC execution deadline expired or cancelled",
                    "pid": os.getpid(),
                })
                return

            turn_context = TurnExecutionContext.create(
                request_id=str(message.get("request_id") or "") or None,
                turn_id=str(message.get("turn_id") or "") or None,
                trace_id=str(message.get("trace_id") or "") or None,
                session_id=str(message.get("session_id") or session_id or "runtime-session"),
                timeout_seconds=timeout_seconds,
                audit_db_path=Path(audit_db_raw) if audit_db_raw else None,
            )
            turn_context.deadline_monotonic = min(
                turn_context.deadline_monotonic,
                child_deadline,
            )
            authority = message.get("daemon_execution_authority")
            if isinstance(authority, DaemonExecutionAuthority):
                turn_context.bind_daemon_execution_authority(authority)
            turn_context.bind_external_cancellation(cancel_event.is_set)
            turn_context.mark_stage("session_initialization", status="reused_in_worker_process")
            turn_context.record_technical_event(
                "runtime_worker_process_boundary",
                {
                    "worker_pid": os.getpid(),
                    "parent_pid": os.getppid(),
                    "start_method": "spawn",
                    "hard_process_isolation": True,
                },
            )
            watcher_stop = threading.Event()

            def _watch_cancel() -> None:
                while not watcher_stop.is_set():
                    if cancel_event.wait(0.025):
                        turn_context.cancel(
                            reason="parent requested cooperative cancellation before process termination",
                            error_code="execution_timeout",
                        )
                        return

            watcher = threading.Thread(
                target=_watch_cancel,
                name="jazn-worker-process-cancellation-watch",
                daemon=True,
            )
            watcher.start()
            try:
                kwargs = dict(message.get("kwargs") or {})
                assert session is not None
                authority_reason = (
                    turn_context.execution_revocation_reason()
                    or turn_context.check_daemon_execution_authority()
                    or turn_context.execution_revocation_reason()
                )
                if authority_reason is not None:
                    raise RuntimeError(authority_reason)
                from latka_jazn.core.local_observations import observe_turn
                metrics: dict[str, float] = {}
                with observe_turn(metrics):
                    result = session.process_user_text(
                        str(message.get("user_text") or ""),
                        _turn_context=turn_context,
                        **kwargs,
                    )
                reply(
                    {
                        "kind": "result",
                        "pid": os.getpid(),
                        "result": result,
                        "turn_metrics": metrics,
                        "turn_telemetry": turn_context.snapshot(),
                    }
                )
            except BaseException as exc:  # noqa: BLE001 - serialized for the parent
                try:
                    reply(
                        {
                            "kind": "error",
                            "error_code": "runtime_worker_process_turn_failed",
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "pid": os.getpid(),
                            "turn_telemetry": turn_context.snapshot(),
                        }
                    )
                except (BrokenPipeError, EOFError, OSError):
                    return
            finally:
                watcher_stop.set()
                watcher.join(timeout=0.1)
    finally:
        try:
            # EOF, pipe failure or an exception is not a graceful grant.
            _close_runtime_session(session, discard=True)
        except BaseException:  # noqa: BLE001 - process is already shutting down
            pass
        connection.close()


def _owned_hard_worker_child_main(
    *args: Any, owner_gate: Any, owner_deadline: float, **kwargs: Any,
) -> None:
    with armed_worker_owner(owner_gate, owner_deadline):
        _hard_worker_child_main(*args, **kwargs)


class HardIsolatedRuntimeSessionWorker:
    """Run a persistent runtime session in a replaceable spawned process.

    The daemon remains in the parent process.  A deadline first requests
    cooperative cancellation, waits a short bounded grace period, then
    terminates (and, if needed, kills) only the child.  A timed-out child is
    never reused, so the next turn receives a fresh process boundary.
    """

    runtime_turn_timeout_managed = True
    hard_worker_process_isolation = True
    process_start_method = "spawn"

    def __init__(
        self,
        *,
        session_factory: Callable[..., Any],
        config: Any,
        session_id: str | None,
        no_carryover: bool,
        source_client: str,
        command: str,
        timeout_seconds: float | None = None,
        cancel_grace_seconds: float = 0.5,
        startup_timeout_seconds: float = 30.0,
        startup_context: TurnExecutionContext | None = None,
        startup_recovery_owner: Callable[[HardIsolatedRuntimeSessionWorker], None] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._config = config
        self._session_id = session_id
        self._no_carryover = no_carryover
        self._source_client = source_client
        self._command = command
        self._timeout_seconds = _checked_worker_constructor_budget(timeout_seconds or runtime_turn_timeout_seconds(config), parameter="timeout_seconds")
        self._cancel_grace_seconds = max(0.05, _checked_worker_constructor_budget(cancel_grace_seconds, parameter="cancel_grace_seconds"))
        self._startup_timeout_seconds = max(1.0, _checked_worker_constructor_budget(startup_timeout_seconds, parameter="startup_timeout_seconds"))
        self._startup_authority: DaemonExecutionAuthority | None = (
            startup_context.daemon_execution_authority if startup_context is not None else None
        )
        startup_deadline = (
            min(startup_context.deadline_monotonic, time.monotonic() + self._startup_timeout_seconds)
            if startup_context is not None else None
        )
        if startup_deadline is not None and self._startup_authority is None:
            raise DaemonExecutionAuthorityDenied("daemon_worker_startup_grant_missing")
        self._closed = False
        self._timed_out = False
        self._turn_lock = threading.Lock()
        self._termination_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._ipc_activity_lock = threading.Lock()
        self._process_probe_lock = threading.Lock()
        self._process_resources_released = False
        self._connection_closed = False
        self.last_turn_context: TurnExecutionContext | None = None
        self.last_termination: dict[str, Any] | None = None
        self.hard_termination_count = 0
        self._private_scope = _worker_private_scope(config)
        context = multiprocessing.get_context(self.process_start_method)
        parent_connection, child_connection = context.Pipe(duplex=True)
        self._connection = parent_connection
        self._cancel_event = context.Event()
        self._owner_job: WindowsWorkerJob | None = None
        self._owner_job_ready = context.Event() if sys.platform == "win32" else None
        process_factory: Callable[..., BaseProcess] = getattr(context, "Process")
        if sys.platform == "win32":
            process_factory = _OwnedWindowsSpawnProcess
        ready_deadline = min(
            time.monotonic() + self._startup_timeout_seconds,
            startup_deadline if startup_deadline is not None else math.inf,
        )
        self._worker_id = uuid.uuid4().hex
        self._sequence = 0
        self._process = process_factory(
            target=_owned_hard_worker_child_main,
            args=(
                child_connection,
                self._cancel_event,
                session_factory,
                config,
                session_id,
                no_carryover,
                source_client,
                self._private_scope,
                self._startup_authority,
                startup_deadline,
                ready_deadline,
            ),
            kwargs={"worker_id": self._worker_id, "owner_gate": self._owner_job_ready,
                    "owner_deadline": ready_deadline},
            name=f"jazn-{command}-session-process",
            daemon=False,
        )
        self._physical_start_pending = False
        self._startup_without_handle = False
        abandoned = False

        def dispose_rejected_start() -> None:
            try:
                self.discard_close()
            finally:
                if startup_recovery_owner is not None:
                    startup_recovery_owner(self)

        def start_and_receive() -> dict[str, Any]:
            with _OWNER_LOCK:
                if abandoned:
                    raise _OperationExpired()
                self._physical_start_pending = True
            try:
                try:
                    if sys.platform == "win32":
                        self._owner_job = WindowsWorkerJob()
                    self._process.start()
                    if self._owner_job is not None:
                        self._owner_job.assign(self._process.sentinel)
                        with _OWNER_LOCK:
                            grant = not abandoned and time.monotonic() < ready_deadline
                        if grant:
                            assert self._owner_job_ready is not None
                            self._owner_job_ready.set()
                finally:
                    child_connection.close()
            finally:
                with _OWNER_LOCK:
                    self._startup_without_handle = self._process.pid is None
                    self._physical_start_pending = False
                    rejected = abandoned
                if rejected:
                    dispose_rejected_start()

            if rejected:
                raise _OperationExpired()
            try:
                return self._run_ipc_operation(
                    lambda: self._recv_message(error_code="runtime_worker_process_startup_failed")
                )
            finally:
                # A constructor timeout may race a physical recv. The IPC
                # lock fences disposal until that operation actually returns.
                with _OWNER_LOCK:
                    rejected = abandoned
                if rejected:
                    dispose_rejected_start()

        try:
            startup = _bounded_operation(start_and_receive, ready_deadline, context=startup_context)
            _check_ipc_lineage(startup, _ipc_lineage(self._worker_id, 0, "startup", session_id, self._startup_authority),
                               pid=self._process.pid)
            if startup.get("kind") != "ready" or not isinstance(startup.get("state"), dict):
                raise RuntimeWorkerProcessError(
                    error_code=str(startup.get("error_code") or "runtime_worker_process_startup_failed"),
                    message=str(startup.get("error") or "runtime worker process failed during startup"),
                    remote_type=str(startup.get("error_type") or "") or None,
                )
            if startup_context is not None:
                reason = startup_context.check_daemon_execution_authority()
                if reason is not None:
                    raise DaemonExecutionAuthorityDenied(reason)
            self.worker_pid = int(startup.get("pid") or self._process.pid or 0)
            self.state = SimpleNamespace(**startup["state"])
            self.config = config
        except BaseException as exc:
            with _OWNER_LOCK:
                self._closed = True
                abandoned = True
                pending = self._physical_start_pending
                if not pending:
                    self._startup_without_handle = self._process.pid is None

            if not pending:
                # The abandoned flag also fences a submitted operation that
                # has not entered start_and_receive yet.
                child_connection.close()
            dispose_rejected_start()
            if isinstance(exc, _OperationExpired):
                if startup_context is not None and startup_context.cancelled:
                    raise DaemonExecutionAuthorityDenied(startup_context.execution_revocation_reason() or "cancelled") from exc
                self._timed_out = True
                raise RuntimeTurnTimeoutError(command=self._command, timeout_seconds=self._startup_timeout_seconds,
                                              phase="session_process_startup") from exc
            raise
        finally:
            self._startup_authority = None

    def _recv_message(self, *, error_code: str) -> dict[str, Any]:
        try:
            value = self._connection.recv()
        except (EOFError, OSError) as exc:
            raise RuntimeWorkerProcessError(
                error_code=error_code,
                message=(
                    f"runtime worker process exited without a response "
                    f"(pid={self._process.pid}, exitcode={self._process.exitcode})"
                ),
                remote_type=type(exc).__name__,
            ) from exc
        if not isinstance(value, dict):
            raise RuntimeWorkerProcessError(
                error_code=error_code,
                message="runtime worker process returned an invalid message",
            )
        return value

    def _signal_child_cancellation(self) -> None:
        context = self.last_turn_context
        authority = context.daemon_execution_authority if context is not None else self._startup_authority
        if authority is not None:
            try:
                with authority.serialization_guard():
                    self._cancel_event.set()
                return
            except (OSError, sqlite3.Error):
                # If the shared lock cannot be acquired, signal and proceed
                # to hard termination. Do not claim a serialized revocation.
                pass
        self._cancel_event.set()

    def cancel_active_turn(self, context: TurnExecutionContext) -> None:
        # Revocation is permanent for this process. A delayed signal therefore
        # can never land on a successor turn in a reused process.
        with _OWNER_LOCK:
            if self.last_turn_context is not context:
                return
            self._timed_out = True
        _bounded_operation(self._signal_child_cancellation, time.monotonic() + self._cancel_grace_seconds,
                           slots=_CANCEL_SLOTS)

    def _resource_locks(
        self,
    ) -> tuple[threading.Lock, threading.Lock, threading.Lock]:
        # Preserve constructor-free test seams while using
        # independent locks for each real worker.
        with _OWNER_LOCK:
            if not hasattr(self, "_close_lock"):
                self._close_lock = threading.Lock()
            if not hasattr(self, "_ipc_activity_lock"):
                self._ipc_activity_lock = threading.Lock()
            if not hasattr(self, "_process_probe_lock"):
                self._process_probe_lock = threading.Lock()
            return (
                self._close_lock,
                self._ipc_activity_lock,
                self._process_probe_lock,
            )

    @property
    def physical_start_pending(self) -> bool:
        with _OWNER_LOCK:
            return getattr(self, "_physical_start_pending", False)

    @property
    def process_resources_released(self) -> bool:
        with _OWNER_LOCK:
            return bool(
                getattr(self, "_process_resources_released", False)
            )

    @property
    def cleanup_complete(self) -> bool:
        with _OWNER_LOCK:
            return (
                bool(getattr(self, "_process_resources_released", False))
                and bool(getattr(self, "_connection_closed", False))
            )

    def _run_ipc_operation(
        self,
        operation: Callable[[], T],
        *,
        allow_closed: bool = False,
    ) -> T:
        _, ipc_lock, _ = self._resource_locks()

        if not ipc_lock.acquire(blocking=False):
            raise RuntimeWorkerProcessError(
                error_code="runtime_worker_capacity_exhausted",
                message="Worker IPC operation is still active",
            )

        try:
            if (
                self.process_resources_released
                or getattr(self, "_connection_closed", False)
                or (
                    not allow_closed
                    and (self._closed or self._timed_out)
                )
            ):
                raise RuntimeWorkerProcessError(
                    error_code="runtime_worker_process_retired",
                    message="Worker IPC is no longer available",
                )

            return operation()

        finally:
            # Release only when the physical operation ends,
            # never merely because its caller timed out.
            ipc_lock.release()

    def _close_connection_resources(self) -> bool:
        with _OWNER_LOCK:
            if getattr(self, "_connection_closed", False):
                return True

        _, ipc_lock, _ = self._resource_locks()

        def release_connection() -> bool:
            if not ipc_lock.acquire(blocking=False):
                return False

            try:
                # A previous physical close may have completed
                # after its caller's deadline.
                with _OWNER_LOCK:
                    if getattr(self, "_connection_closed", False):
                        return True

                self._connection.close()

                # Publish completion inside the actual operation.
                # A waiting caller's timeout is not completion.
                with _OWNER_LOCK:
                    self._connection_closed = True

                return True

            finally:
                ipc_lock.release()

        try:
            return _bounded_operation(
                release_connection,
                time.monotonic() + self._cancel_grace_seconds,
                slots=_IPC_SLOTS,
            )
        except (
            OSError,
            ValueError,
            RuntimeWorkerProcessError,
            _OperationExpired,
        ):
            with _OWNER_LOCK:
                return bool(
                    getattr(self, "_connection_closed", False)
                )

    def _release_process_resources(self) -> bool:
        if self.process_resources_released:
            return True

        with _OWNER_LOCK:
            outcome = getattr(self, "last_termination", None)
            without_handle = getattr(self, "_startup_without_handle", False)
            if not without_handle and (outcome is None or outcome.get("exit_confirmed") is not True):
                return False

        _, ipc_lock, probe_lock = self._resource_locks()

        def release() -> bool:
            if not self._turn_lock.acquire(blocking=False):
                return False

            try:
                if not self._termination_lock.acquire(blocking=False):
                    return False

                try:
                    if self.process_resources_released:
                        return True

                    if not ipc_lock.acquire(blocking=False):
                        return False

                    try:
                        with _OWNER_LOCK:
                            if not getattr(self, "_connection_closed", False):
                                return False

                        # Drain an existing liveness probe. A retired
                        # worker cannot start another process probe.
                        if not probe_lock.acquire(blocking=False):
                            return False

                        probe_lock.release()

                        if (
                            self._process.is_alive()
                            or (not without_handle and self._process.exitcode is None)
                        ):
                            return False

                        job = getattr(self, "_owner_job", None)
                        if job is not None:
                            job.close()
                            self._owner_job = None
                        self._process.close()

                        with _OWNER_LOCK:
                            self._process_resources_released = True

                        return True

                    finally:
                        ipc_lock.release()

                finally:
                    self._termination_lock.release()

            finally:
                self._turn_lock.release()

        try:
            return _bounded_operation(
                release,
                time.monotonic() + self._cancel_grace_seconds,
                slots=_RECOVERY_SLOTS,
            )
        except (OSError, ValueError, RuntimeWorkerProcessError, _OperationExpired):
            return self.process_resources_released

    def _terminate_child(self, *, reason: str) -> dict[str, Any]:
        grace = self._cancel_grace_seconds
        deadline = time.monotonic() + 4 * grace

        # Terminal evidence must remain available after Process.close().
        # Capture the pending PID before disposal can become authorized.
        with _OWNER_LOCK:
            self._closed = True

            previous = getattr(self, "last_termination", None)
            if previous is not None and previous.get("exit_confirmed") is True:
                return previous

            pending = {
                "reason": reason, "worker_pid": self._process.pid, "parent_pid": os.getpid(),
                "worker_reusable": False, "parent_process_alive": True, "cancel_grace_seconds": grace,
                "cooperative_cancel_requested": False, "terminate_requested": False, "kill_requested": False,
                "terminated": False, "killed": False, "exitcode": None, "exit_confirmed": False,
            }

        def confirmed_or(fallback: dict[str, Any]) -> dict[str, Any]:
            with _OWNER_LOCK:
                latest = self.last_termination
                if latest is not None and latest.get("exit_confirmed") is True:
                    return latest
                return fallback

        def reap() -> dict[str, Any]:
            if not self._termination_lock.acquire(timeout=min(grace, max(0.0, deadline - time.monotonic()))):
                return confirmed_or(pending)
            try:
                previous = confirmed_or(pending)
                if previous.get("exit_confirmed") is True:
                    return previous

                outcome = dict(pending)
                if self._process.is_alive():
                    try:
                        _bounded_operation(self._signal_child_cancellation, time.monotonic() + grace,
                                           slots=_CANCEL_SLOTS)
                        outcome["cooperative_cancel_requested"] = True
                    except (OSError, ValueError, RuntimeWorkerProcessError):
                        pass
                    self._process.join(timeout=min(grace, max(0.0, deadline - time.monotonic())))
                for method, flag in (("terminate", "terminate_requested"), ("kill", "kill_requested")):
                    if not self._process.is_alive():
                        break
                    getattr(self._process, method)()
                    outcome[flag] = True
                    self._process.join(timeout=min(grace, max(0.0, deadline - time.monotonic())))
                outcome["exitcode"] = self._process.exitcode
                confirmed = outcome["exitcode"] is not None and not self._process.is_alive()
                outcome.update(exit_confirmed=confirmed, killed=confirmed and outcome["kill_requested"],
                               terminated=confirmed and outcome["terminate_requested"])
                with _OWNER_LOCK:
                    if outcome["terminated"] or outcome["killed"]:
                        self.hard_termination_count += 1
                    self.last_termination = outcome
                return outcome
            finally:
                self._termination_lock.release()

        with _OWNER_LOCK:
            previous = getattr(self, "last_termination", None)
            if previous is not None and previous.get("exit_confirmed") is True:
                return previous
            self.last_termination = pending
        try:
            outcome = _bounded_operation(reap, deadline, slots=_RECOVERY_SLOTS)
        except (OSError, ValueError, RuntimeWorkerProcessError):
            outcome = pending
        return confirmed_or(outcome)

    @property
    def timed_out(self) -> bool:
        return self._timed_out

    @property
    def usable(self) -> bool:
        if self._closed or self._timed_out:
            return False

        _, _, probe_lock = self._resource_locks()

        with probe_lock:
            return (
                not self._closed
                and not self._timed_out
                and self._process.is_alive()
            )

    def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
        heartbeat_callback = kwargs.pop("_heartbeat_callback", None)
        request_id = str(kwargs.pop("request_id", "") or kwargs.pop("_request_id", "") or "") or None
        timeout_override = kwargs.pop("_timeout_seconds_override", None)
        timeout_profile_override = str(kwargs.pop("_timeout_profile", "") or "").strip() or None
        base_timeout = _require_worker_timeout_budget(
            self._timeout_seconds
            if timeout_override is None
            else timeout_override
        )
        effective_timeout, timeout_profile = runtime_turn_timeout_for_text(
            user_text,
            config=self._config,
            base_timeout_seconds=base_timeout,
        )
        if timeout_override is not None or timeout_profile == "default":
            effective_timeout = min(effective_timeout, base_timeout)
        if timeout_profile_override is not None:
            timeout_profile = timeout_profile_override
        parent_context = kwargs.pop("_turn_context", None)
        try:
            _verify_worker_private_scope(
                self._config, self._private_scope,
                audit_db_path=parent_context.audit_db_path if isinstance(parent_context, TurnExecutionContext) else None,
            )
        except (ValueError, OSError, KeyError) as exc:
            raise RuntimeWorkerProcessError(
                error_code="runtime_worker_private_scope_unverified",
                message="worker private scope or audit authority no longer matches",
                remote_type=type(exc).__name__,
            ) from exc
        if not isinstance(parent_context, TurnExecutionContext):
            parent_context = TurnExecutionContext.create(
                request_id=request_id,
                session_id=str(getattr(self.state, "session_id", None) or self._session_id or "runtime-session"),
                timeout_seconds=effective_timeout,
                audit_db_path=getattr(self._config, "audit_db_path", None),
            )
        else:
            remaining = parent_context.remaining_seconds()
            if remaining > 0:
                effective_timeout = min(effective_timeout, remaining)
        deadline = min(
            time.monotonic() + effective_timeout,
            parent_context.deadline_monotonic,
        )
        parent_context.mark_stage("session_initialization", status="hard_process_ready")
        parent_context.record_technical_event(
            "runtime_worker_process_dispatch",
            {
                "worker_pid": self.worker_pid,
                "parent_pid": os.getpid(),
                "timeout_seconds": round(float(effective_timeout), 6),
                "timeout_profile": timeout_profile,
                "cancel_grace_seconds": self._cancel_grace_seconds,
            },
        )
        # Reserve a small finalization margin inside the parent's hard budget.
        # For very short test/diagnostic deadlines the reserve scales down so a
        # healthy fast turn still has useful execution time.
        finalization_reserve = min(
            self._cancel_grace_seconds,
            effective_timeout * 0.10,
        )
        child_context_budget = effective_timeout - finalization_reserve
        message = {
            "op": "process_user_text",
            "user_text": user_text,
            "kwargs": kwargs,
            "request_id": parent_context.request_id,
            "turn_id": parent_context.turn_id,
            "trace_id": parent_context.trace_id,
            "session_id": parent_context.session_id,
            "daemon_execution_authority": parent_context.daemon_execution_authority,
            "timeout_seconds": child_context_budget,
            "deadline_monotonic": deadline - finalization_reserve,
            "timeout_profile": timeout_profile,
            "audit_db_path": str(parent_context.audit_db_path or ""),
        }
        def dispatch_deadline() -> float:
            return _dispatch_deadline(
                self, self._command, parent_context, deadline, effective_timeout, reserve=finalization_reserve,
            )

        while True:
            lock_wait = min(0.025, max(0.0, dispatch_deadline() - time.monotonic()))
            if self._turn_lock.acquire(timeout=lock_wait):
                break
        try:
            if self._closed:
                raise RuntimeError("HardIsolatedRuntimeSessionWorker is closed")
            if self._timed_out:
                raise RuntimeError("HardIsolatedRuntimeSessionWorker is retired after an execution timeout")
            if not self._process.is_alive():
                self._closed = True
                raise RuntimeWorkerProcessError(
                    error_code="runtime_worker_process_not_alive",
                    message=f"runtime worker process is not alive (exitcode={self._process.exitcode})",
                )
            message["deadline_monotonic"] = dispatch_deadline()
            if parent_context.daemon_execution_authority is not None:
                with parent_context.daemon_dispatch_guard():
                    message["deadline_monotonic"] = dispatch_deadline()
            with _OWNER_LOCK:
                if self._closed or self._timed_out:
                    raise RuntimeWorkerProcessError(error_code="runtime_worker_process_retired",
                                                    message="Worker lost execution authority")
                self.last_turn_context = parent_context
            self._sequence += 1
            lineage = _ipc_lineage(self._worker_id, self._sequence, "process_user_text", parent_context.session_id,
                                   parent_context.daemon_execution_authority, message)
            message["lineage"] = lineage

            def exchange() -> dict[str, Any]:
                self._connection.send(message)
                while True:
                    if self._connection.poll(0):
                        return self._recv_message(error_code="runtime_worker_process_response_failed")
                    if not self._process.is_alive():
                        raise RuntimeWorkerProcessError(
                            error_code="runtime_worker_process_exited",
                            message=f"runtime worker process exited during turn (pid={self.worker_pid})",
                        )
                    remaining = min(deadline, parent_context.deadline_monotonic) - time.monotonic()
                    if remaining <= 0 or parent_context.cancelled:
                        raise _OperationExpired()
                    time.sleep(min(0.025, remaining))

            try:
                response = _bounded_operation(
                    lambda: self._run_ipc_operation(exchange),
                    deadline,
                    context=parent_context,
                    heartbeat=heartbeat_callback,
                )
                _check_ipc_lineage(response, lineage, pid=self.worker_pid)
                telemetry = response.get("turn_telemetry")
                if response.get("kind") == "result" or telemetry is not None:
                    if not isinstance(telemetry, dict) or any(
                        telemetry.get(key) != lineage[key] for key in ("request_id", "session_id", "turn_id", "trace_id")
                    ):
                        raise RuntimeWorkerProcessError(error_code="runtime_worker_process_lineage_mismatch",
                                                        message="Turn telemetry does not match the outstanding request")
            except _OperationExpired:
                self._timed_out = True
                parent_context.cancel(
                    reason=f"{self._command} execution deadline exceeded",
                    error_code="execution_timeout",
                )
                parent_context.record_technical_event(
                    "runtime_turn_hard_process_timeout",
                    {
                        "command": self._command,
                        "timeout_seconds": effective_timeout,
                        "timeout_profile": timeout_profile,
                        "worker_pid": self.worker_pid,
                        "cooperative_cancel_first": True,
                    },
                )
                termination = self._terminate_child(reason="runtime_turn_execution_timeout")
                parent_context.record_technical_event(
                    "runtime_worker_process_terminated",
                    termination,
                )
                _persist_turn_audit_async(
                    parent_context,
                    event_type="runtime_turn_hard_process_timeout",
                )
                raise RuntimeTurnTimeoutError(
                    command=self._command,
                    timeout_seconds=effective_timeout,
                )
            except Exception as exc:
                self._closed = True
                parent_context.cancel(reason="uncertain IPC exchange", error_code="runtime_worker_process_failed")
                self._terminate_child(reason="runtime_worker_process_exchange_failed")
                if isinstance(exc, RuntimeWorkerProcessError):
                    raise
                raise RuntimeWorkerProcessError(error_code="runtime_worker_process_dispatch_failed",
                                                message=str(exc), remote_type=type(exc).__name__) from exc

            if (
                response.get("kind") == "error"
                and response.get("error_code") == "execution_timeout"
                and response.get("error_type") == "TimeoutError"
            ):
                self._timed_out = True
                self._closed = True
                parent_context.cancel(
                    reason="IPC execution deadline expired or cancelled before child pickup",
                    error_code="execution_timeout",
                )
                parent_context.record_technical_event(
                    "runtime_turn_hard_process_timeout",
                    {
                        "command": self._command,
                        "timeout_seconds": effective_timeout,
                        "timeout_profile": timeout_profile,
                        "worker_pid": self.worker_pid,
                        "phase": "worker_pickup",
                        "cooperative_cancel_first": True,
                    },
                )
                termination = self._terminate_child(
                    reason="runtime_turn_ipc_pickup_timeout",
                )
                parent_context.record_technical_event(
                    "runtime_worker_process_terminated",
                    termination,
                )
                _persist_turn_audit_async(
                    parent_context,
                    event_type="runtime_turn_hard_process_timeout",
                )
                raise RuntimeTurnTimeoutError(
                    command=self._command,
                    timeout_seconds=effective_timeout,
                    phase="worker_pickup",
                )

            if response.get("kind") == "error":
                self._closed = True
                parent_context.cancel(reason="worker reported failure", error_code="runtime_worker_process_turn_failed")
                self._terminate_child(reason="runtime_turn_failed")
                raise RuntimeWorkerProcessError(
                    error_code=str(response.get("error_code") or "runtime_worker_process_turn_failed"),
                    message=str(response.get("error") or "runtime worker process turn failed"),
                    remote_type=str(response.get("error_type") or "") or None,
                )
            if response.get("kind") != "result" or not isinstance(response.get("result"), dict):
                self._closed = True
                parent_context.cancel(reason="invalid result", error_code="runtime_worker_process_invalid_result")
                self._terminate_child(reason="invalid_runtime_result")
                raise RuntimeWorkerProcessError(
                    error_code="runtime_worker_process_invalid_result",
                    message="runtime worker process returned an invalid result envelope",
                )
            from latka_jazn.core.local_observations import merge_worker_metrics
            from latka_jazn.core.local_observations import publish_process_metrics
            merge_worker_metrics(response.get("turn_metrics"))
            if hasattr(self._config, "root"):
                publish_process_metrics(self._config.root, response.get("turn_metrics"))
            result = dict(response["result"])
            result["hard_worker_process"] = {
                "active": True,
                "worker_pid": int(response.get("pid") or self.worker_pid),
                "parent_pid": os.getpid(),
                "start_method": self.process_start_method,
                "replaceable": True,
                "cancel_grace_seconds": self._cancel_grace_seconds,
            }
            return result
        finally:
            self._turn_lock.release()

    def discard_close(self) -> None:
        self.close(discard=True)

    def close(self, *, discard: bool = False) -> None:
        close_lock, _, _ = self._resource_locks()

        if self.physical_start_pending:
            return

        # Concurrent cleanup is owned by one caller. A subsequent
        # recovery attempt can retry an incomplete disposal.
        if not close_lock.acquire(blocking=False):
            return

        try:
            if (
                self.process_resources_released
                and getattr(self, "_connection_closed", False)
            ):
                return

            with _OWNER_LOCK:
                graceful = not self._closed and not self._timed_out
                self._closed = True

            # Never consume a turn result as a close acknowledgement.
            acquired = self._turn_lock.acquire(blocking=False)

            try:
                if graceful and acquired and self._process.is_alive():
                    self._sequence += 1
                    lineage = _ipc_lineage(
                        self._worker_id, self._sequence, "close",
                        self._session_id, None,
                    )

                    def close_exchange() -> None:
                        self._connection.send({
                            "op": "close",
                            "discard": discard,
                            "lineage": lineage,
                        })
                        reply = self._recv_message(
                            error_code="runtime_worker_process_close_failed",
                        )
                        _check_ipc_lineage(
                            reply, lineage, pid=self.worker_pid,
                        )

                        if (
                            reply.get("kind") == "closed"
                            and reply.get("pid") == self.worker_pid
                        ):
                            self._process.join(
                                timeout=self._cancel_grace_seconds,
                            )

                    try:
                        _bounded_operation(
                            lambda: self._run_ipc_operation(
                                close_exchange, allow_closed=True,
                            ),
                            time.monotonic() + self._cancel_grace_seconds,
                        )
                    except (OSError, EOFError, RuntimeWorkerProcessError):
                        pass

                # Confirm exit even for an already stopped process.
                # Previously confirmed evidence requires no new signals.
                if not getattr(self, "_startup_without_handle", False):
                    self._terminate_child(reason="worker_close")

            finally:
                if acquired:
                    self._turn_lock.release()

                try:
                    self._close_connection_resources()
                finally:
                    # Both IPC activity and physical connection
                    # disposal must settle before process disposal.
                    self._release_process_resources()

        finally:
            close_lock.release()
