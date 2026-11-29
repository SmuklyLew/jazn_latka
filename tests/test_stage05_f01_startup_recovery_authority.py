"""F01-D.4 startup authority, serialized recovery and lifecycle ownership."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path
from types import SimpleNamespace
import json
import threading
from typing import Any

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthorityDenied
from latka_jazn.core.turn_execution import (
    TurnExecutionContext, TurnPublicationDenied, TurnSemanticCommitDenied,
    turn_pending_publication_guard, turn_semantic_commit_scope_active,
    worker_startup_scope,
)
from latka_jazn.core.turn_timeout import (
    RuntimeSessionWorker, HardIsolatedRuntimeSessionWorker, RuntimeWorkerProcessError,
)
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction
from test_stage05_f01_daemon_execution_generation_fence import _binding, _wait_for


class _StartupSession:
    """Spawn-pickleable constructor with a real guarded SQLite transaction."""

    def __init__(
        self, config: JaznConfig, *, session_id: str | None,
        no_carryover: bool, source_client: str,
    ) -> None:
        assert turn_semantic_commit_scope_active()
        self.state = SimpleNamespace(session_id=session_id)
        root = config.root
        if source_client == "before-open":
            (root / "worker-ready").touch()
            _wait_for(root / "worker-release")
        with MemoryTierStore(root / "startup.sqlite3") as store:
            tx = TurnMemoryTransaction(store)
            tx.stage_outbox(event_type="startup", aggregate_id="synthetic",
                            payload={"synthetic": True}, idempotency_key="startup")
            if source_client == "before-commit":
                def pause() -> None:
                    (root / "worker-ready").touch()
                    _wait_for(root / "worker-release")
                tx.stage_before_commit_hook(pause)
            tx.commit()

    def close(self) -> None:
        pass

    def process_user_text(self, user_text: str, **_kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "startup_scope_leaked": turn_semantic_commit_scope_active()}


def _worker(
    root: Path, context: TurnExecutionContext, hard: bool, source: str,
) -> RuntimeSessionWorker | HardIsolatedRuntimeSessionWorker:
    if hard:
        return HardIsolatedRuntimeSessionWorker(
            session_factory=_StartupSession, config=JaznConfig(root=root, memory_mode="off"),
            session_id=context.session_id, no_carryover=True, source_client=source,
            command="--chat", timeout_seconds=75, startup_timeout_seconds=45,
            startup_context=context,
        )
    return RuntimeSessionWorker(
        session_factory=_StartupSession, config=JaznConfig(root=root, memory_mode="off"),
        session_id=context.session_id, no_carryover=True, source_client=source,
        command="--chat", timeout_seconds=75, startup_context=context,
    )


@pytest.mark.parametrize("hard", [False, True])
def test_startup_scope_is_authorized_and_does_not_leak(
    tmp_path: Path, hard: bool,
) -> None:
    context, _, _ = _binding(tmp_path)
    worker = _worker(tmp_path, context, hard, "authorized")
    try:
        assert worker.process_user_text("synthetic", _turn_context=context)["startup_scope_leaked"] is False
    finally:
        worker.close()
    with MemoryTierStore(tmp_path / "startup.sqlite3") as store:
        assert store.stats()["memory_outbox"] == 1
        assert store.validate()["ok"] is True


@pytest.mark.parametrize("hard", [False, True])
@pytest.mark.parametrize("phase", ["before-open", "before-commit"])
def test_worker_startup_revocation_fences_real_storage(
    tmp_path: Path, hard: bool, phase: str,
) -> None:
    context, authority, payload = _binding(tmp_path)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_worker, tmp_path, context, hard, phase)
        try:
            _wait_for(tmp_path / "worker-ready")
            with authority.serialization_guard():
                payload["active_worker_generation"] += 1
                daemon.write_json_atomic(authority.ledger_path, payload, durable=True)
        finally:
            (tmp_path / "worker-release").touch()
        with pytest.raises((DaemonExecutionAuthorityDenied, RuntimeWorkerProcessError,
                            TurnPublicationDenied, TurnSemanticCommitDenied)):
            future.result(timeout=30)
    path = tmp_path / "startup.sqlite3"
    if phase == "before-open":
        assert not path.exists()
    else:
        with MemoryTierStore(path) as store:
            assert store.stats()["memory_outbox"] == 0
            assert store.validate()["ok"] is True


@pytest.mark.parametrize("hard", [False, True])
def test_local_startup_cancel_with_unchanged_durable_grant(tmp_path: Path, hard: bool) -> None:
    context, authority, _ = _binding(tmp_path)
    original = authority.ledger_path.read_bytes()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_worker, tmp_path, context, hard, "before-open")
        try:
            _wait_for(tmp_path / "worker-ready")
            context.cancel(reason="synthetic uncertain revocation", error_code="cancelled")
            # In a spawned child, wait for the parent to observe cancellation
            # and terminate; do not assume the IPC signal is instantaneous.
            if not hard:
                (tmp_path / "worker-release").touch()
            with pytest.raises((DaemonExecutionAuthorityDenied, RuntimeWorkerProcessError,
                                TurnPublicationDenied, TurnSemanticCommitDenied)):
                future.result(timeout=30)
        finally:
            (tmp_path / "worker-release").touch()
    assert authority.ledger_path.read_bytes() == original
    assert not (tmp_path / "startup.sqlite3").exists()


def test_startup_cannot_publish_phase1(tmp_path: Path) -> None:
    context, _, _ = _binding(tmp_path)
    with worker_startup_scope(context):
        with pytest.raises(TurnPublicationDenied, match="daemon_worker_startup_cannot_publish_phase1"):
            with turn_pending_publication_guard(turn_id=context.turn_id, trace_id=context.trace_id):
                pytest.fail("constructor published phase1")
    assert not turn_semantic_commit_scope_active()


def test_startup_scope_rejects_missing_grant() -> None:
    with pytest.raises(DaemonExecutionAuthorityDenied, match="daemon_worker_startup_context_unverified"):
        with worker_startup_scope(TurnExecutionContext.create()):
            pytest.fail("constructor entered with no durable grant")


def _server(root: Path, monkeypatch: pytest.MonkeyPatch) -> daemon.JaznDaemonServer:
    server = daemon.JaznDaemonServer(
        ("127.0.0.1", 0), daemon.JaznDaemonHandler,
        config=JaznConfig(root=root, memory_mode="off"),
        marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
        hard_worker_process_isolation=False,
    )
    monkeypatch.setattr(server, "start_chat_worker", lambda: None)
    monkeypatch.setattr(server, "start_chat_watchdog", lambda: None)
    return server


def _submit(server: daemon.JaznDaemonServer, request_id: str):
    return server.submit_chat_job(
        request_id=request_id, user_text="synthetic", session_id="synthetic-session",
        input_field="message", no_carryover=False, client="synthetic",
    )


def test_stale_virgin_server_cannot_claim_newer_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _server(tmp_path, monkeypatch)
    second = _server(tmp_path, monkeypatch)
    try:
        job, created, error = _submit(first, "first")
        assert job is not None and created and error is None
        ledger_before = first._chat_state_path.read_bytes()
        witness_before = first._chat_ledger_guard_path.read_bytes()
        denied, created, error = _submit(second, "second")
        assert denied is None and not created and error is not None
        assert error["error_code"] == "daemon_chat_state_persist_failed"
        assert second._chat_execution_recovery_required
        assert second._chat_queue.empty()
        assert first._chat_state_path.read_bytes() == ledger_before
        assert first._chat_ledger_guard_path.read_bytes() == witness_before
        assert json.loads(ledger_before)["execution_daemon_instance_id"] == first.daemon_instance_id
        fresh, created, error = _submit(first, "third")
        assert fresh is not None and created and error is None
    finally:
        second.close_sessions()
        second.server_close()
        first.close_sessions()
        first.server_close()


def test_startup_recovery_waits_for_existing_writer_before_quarantine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "workspace_runtime" / "daemon_chat_jobs.json"
    path.parent.mkdir(parents=True)
    path.write_text("{temporarily invalid", encoding="utf-8")
    attempted = threading.Event()
    entered_read = threading.Event()
    original = daemon.JaznDaemonServer._read_chat_admission_ledger_locked

    def observed_read(self: daemon.JaznDaemonServer) -> list[dict[str, Any]] | None:
        entered_read.set()
        return original(self)

    def construct() -> daemon.JaznDaemonServer:
        attempted.set()
        return _server(tmp_path, monkeypatch)

    monkeypatch.setattr(daemon.JaznDaemonServer, "_read_chat_admission_ledger_locked", observed_read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with runtime_sqlite_write_guard(path, timeout_ms=1000):
            future = pool.submit(construct)
            assert attempted.wait(5)
            with pytest.raises(FutureTimeout):
                future.result(timeout=0.15)
            assert not entered_read.is_set()
            daemon.write_json_atomic(path, {"jobs": []}, durable=True)
        server = future.result(timeout=15)
    try:
        assert entered_read.is_set()
        assert path.is_file()
        assert not list(path.parent.glob("daemon_chat_jobs.json.corrupt-*"))
        assert not server._chat_execution_recovery_required
        job, created, error = _submit(server, "fresh")
        assert job is not None and created and error is None
    finally:
        server.close_sessions()
        server.server_close()


def test_canonical_daemon_lifetime_owner_blocks_before_runtime_init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(daemon, "verify_package_integrity_manifest", lambda _root: {"ok": True})
    monkeypatch.setattr(daemon, "read_source_provenance", lambda *_a, **_k: SimpleNamespace(
        to_dict=lambda: {"status": "clean_checkout_verified"},
    ))
    monkeypatch.setattr(daemon, "EXECUTION_FENCE_TIMEOUT_MS", 100)
    monkeypatch.setattr(daemon, "runtime_memory_transition_lock",
                        lambda *_a, **_k: pytest.fail("competing daemon entered runtime initialization"))
    lock_path = daemon.workspace_runtime_path(tmp_path) / ".locks" / "daemon-lifecycle"
    with ThreadPoolExecutor(max_workers=1) as pool:
        with runtime_sqlite_write_guard(lock_path, timeout_ms=1000):
            result = pool.submit(daemon.run_daemon, JaznConfig(root=tmp_path, memory_mode="off"), port=0)
            assert result.result(timeout=15) == 4

def test_startup_reconciliation_releases_ledger_before_host_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_stage05_f01_phase2_settlement_fence import _pending
    from latka_jazn.version import PACKAGE_VERSION_FULL
    import sqlite3

    first = _server(tmp_path, monkeypatch)
    second: daemon.JaznDaemonServer | None = None
    try:
        job = _pending(first, monkeypatch, runtime_version=PACKAGE_VERSION_FULL)
        original = daemon.JaznDaemonServer._reconcile_host_finalization_job_locked
        observed: list[str] = []

        def acquire(path: Path) -> None:
            with runtime_sqlite_write_guard(path, timeout_ms=300):
                pass

        def reconcile(server: daemon.JaznDaemonServer, recovered: daemon.DaemonChatJob) -> bool:
            assert server._chat_authority_claimed
            assert recovered.request_id == job.request_id
            with ThreadPoolExecutor(max_workers=1) as pool:
                # Independent thread cannot inherit reentrant guard depth.
                pool.submit(acquire, server._chat_state_path).result(timeout=5)
                with pytest.raises(sqlite3.OperationalError, match="timeout"):
                    pool.submit(acquire, server._phase2_owner_fence_path()).result(timeout=5)
            observed.append(recovered.request_id)
            return original(server, recovered)

        monkeypatch.setattr(daemon.JaznDaemonServer, "_reconcile_host_finalization_job_locked", reconcile)
        second = _server(tmp_path, monkeypatch)
        assert observed == [job.request_id]
        assert second._chat_authority_claimed
        assert not second._chat_execution_recovery_required
        assert second._chat_queue.empty()
        assert json.loads(second._chat_state_path.read_text(encoding="utf-8"))[
            "execution_daemon_instance_id"
        ] == second.daemon_instance_id
    finally:
        if second is not None:
            second.close_sessions()
            second.server_close()
        first.close_sessions()
        first.server_close()
