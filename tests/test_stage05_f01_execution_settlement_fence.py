"""F01-D.4: an ambiguous final ledger write must not authorize result delivery."""
from __future__ import annotations

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthorityDenied
from test_host_finalization_gate import _host_pending_result
from test_stage05_f01_daemon_execution_generation_fence import _wait_for, _result, _assert_db
from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.turn_memory_transaction import TurnMemoryTransaction


@contextmanager
def _server(
    root: Path, monkeypatch: pytest.MonkeyPatch, *, bootstrap_background_owner: bool = False,
) -> Iterator[daemon.JaznDaemonServer]:
    server = daemon.JaznDaemonServer(
        ("127.0.0.1", 0), daemon.JaznDaemonHandler,
        config=JaznConfig(root=root, memory_mode="off"),
        marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
        hard_worker_process_isolation=False,
        bootstrap_background_owner=bootstrap_background_owner,
    )
    monkeypatch.setattr(server, "start_chat_worker", lambda: None)
    monkeypatch.setattr(server, "start_chat_watchdog", lambda: None)
    try:
        yield server
    finally:
        server.close_sessions()
        server.server_close()


def _submit(server: daemon.JaznDaemonServer, request_id: str, *, host: bool = False):
    return server.submit_chat_job(
        request_id=request_id, user_text="synthetic", session_id="session-" + request_id,
        input_field="message", no_carryover=False,
        client="chatgpt_daemon_bridge" if host else "synthetic-client",
    )


def _pickup(server: daemon.JaznDaemonServer) -> daemon.DaemonChatJob:
    job = server._chat_queue.get_nowait()
    server._chat_queue.task_done()
    assert job is not None
    return job


@pytest.mark.parametrize("host", [False, True])
@pytest.mark.parametrize("fault", ["none", "before_replace", "after_replace"])
def test_final_ledger_write_is_required_for_result_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, host: bool, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job, created, error = _submit(server, "first", host=host)
        assert job is not None and created and error is None
        assert _pickup(server) is job
        queued, created, error = _submit(server, "already-admitted")
        assert queued is not None and created and error is None
        calls: list[str] = []
        retired: list[Any] = []

        class SyntheticSession:
            state = SimpleNamespace(session_id=job.session_id)

            def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
                calls.append(user_text)
                if host:
                    return _host_pending_result(user_text, turn_context=kwargs["_turn_context"])
                return {"ok": True, "answer_ok": True, "final_visible_text": "synthetic visible reply"}

        session = SyntheticSession()
        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (session, "payload"))
        monkeypatch.setattr(server, "_retire_session_worker", lambda worker: retired.append(worker))
        original_write = daemon.write_json_atomic
        attempts: list[str] = []
        final_status = "awaiting_host_finalization" if host else "completed"

        def injected(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                row = next(item for item in value["jobs"] if item["request_id"] == job.request_id)
                if row["status"] == final_status:
                    attempts.append(row["status"])
                    provisional = job.snapshot()
                    assert provisional["execution_settlement_pending"] is True
                    assert provisional["ok"] is False
                    assert provisional["done"] is False
                    assert provisional["phase_result_ready"] is False
                    assert "result" not in provisional
                    assert not job.done_event.is_set()
                    if fault == "before_replace":
                        raise OSError("synthetic failure before final ledger replace")
                    result = original_write(path, value, *args, **kwargs)
                    if fault == "after_replace":
                        raise OSError("synthetic failure after final ledger replace")
                    return result
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", injected)
            server._process_chat_job(job, worker_generation=1)
        assert attempts == [final_status]
        assert calls == ["synthetic"]
        assert job.done_event.is_set() and not job.execution_settlement_pending
        durable = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        row = next(item for item in durable["jobs"] if item["request_id"] == job.request_id)
        if fault == "none":
            assert job.status == final_status and row["status"] == final_status
            assert job.snapshot()["ok"] is True
            assert not server._chat_execution_recovery_required
            assert not retired
            return

        assert row["status"] == ("running" if fault == "before_replace" else final_status)
        assert job.status == "failed"
        assert job.result is not None
        assert job.result["error_code"] == "daemon_chat_execution_settlement_unverified"
        assert job.result["final_visible_text"] == ""
        assert job.result["recovery_required"] is True
        assert job.result["persistence_effects_unknown"] is True
        assert job.result["durable_revocation_verified"] is False
        assert job.result["must_not_replay"] is True
        assert job.result["must_not_claim_runtime_voice"] is True
        assert not job.phase_result_ready()
        assert job.snapshot()["ok"] is False
        assert job.accepted_finalization_at_utc is None
        assert job.turn_context is not None and job.turn_context.cancelled
        assert server._chat_execution_recovery_required
        assert retired == [session]

        # A retry is only an identity lookup; new and already queued work
        # cannot reach the session while this instance has unknown settlement.
        duplicate, created, error = _submit(server, "first", host=host)
        assert duplicate is job and not created and error is None
        denied, created, error = _submit(server, "new")
        assert denied is None and not created and error is not None
        assert error["error_code"] == "daemon_chat_execution_recovery_required"
        assert _pickup(server) is queued
        server._process_chat_job(queued, worker_generation=1)
        assert queued.done_event.is_set() and queued.status == "failed"
        assert queued.result is not None and queued.result["execution_started"] is False
        assert calls == ["synthetic"]

@pytest.mark.parametrize("route", ["watchdog", "shutdown", "finally"])
@pytest.mark.parametrize("fault", ["none", "before_replace", "after_replace"])
def test_latched_execution_revocation_preserves_other_durable_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job, created, error = _submit(server, "active")
        assert job is not None and created and error is None
        assert _pickup(server) is job
        other, created, error = _submit(server, "unrelated")
        assert other is not None and created and error is None
        original_write = daemon.write_json_atomic
        before: dict[str, Any] = {}
        witness: bytes = b""
        attempts: list[str] = []

        def injected(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                row = next(item for item in value["jobs"] if item["request_id"] == job.request_id)
                assert row["status"] == "cancelled"
                assert row["error"] == "daemon_recovery_execution_revoked"
                attempts.append(fault)
                if fault == "before_replace":
                    raise OSError("synthetic revocation failure before replace")
                result = original_write(path, value, *args, **kwargs)
                if fault == "after_replace":
                    raise OSError("synthetic revocation failure after replace")
                return result
            return original_write(path, value, *args, **kwargs)

        class Session:
            state = SimpleNamespace(session_id=job.session_id)

            def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
                nonlocal before, witness
                before = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
                witness = server._chat_ledger_guard_path.read_bytes()
                other.host_finalization_reason = "synthetic unpersisted cache mutation"
                server._chat_execution_recovery_required = True
                monkeypatch.setattr(daemon, "write_json_atomic", injected)
                monkeypatch.setattr(server, "_persist_chat_jobs_locked",
                                    lambda **_k: pytest.fail("latched full-cache publication"))
                if route == "watchdog":
                    with server._chat_jobs_lock:
                        server._terminalize_watchdog_timeout_locked(job, source="synthetic")
                        job.done_event.set()
                elif route == "shutdown":
                    server.close_sessions()
                return {"ok": True, "answer_ok": True, "final_visible_text": "synthetic late result"}

        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (Session(), "payload"))
        monkeypatch.setattr(server, "_retire_session_worker", lambda _worker: None)
        server._process_chat_job(job, worker_generation=1)
        assert attempts == [fault]
        after = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        assert {k: v for k, v in after.items() if k != "jobs"} == {
            k: v for k, v in before.items() if k != "jobs"
        }
        assert [r for r in after["jobs"] if r["request_id"] != job.request_id] == [
            r for r in before["jobs"] if r["request_id"] != job.request_id
        ]
        assert server._chat_ledger_guard_path.read_bytes() == witness
        assert job.result is not None and job.result["recovery_required"] is True
        assert job.result["durable_revocation_verified"] is (fault == "none")
        assert job.result["must_not_replay"] is True
        assert job.result.get("final_visible_text") in (None, "")
        assert job.done_event.is_set() and server._chat_execution_recovery_required
        assert job.turn_context is not None and job.turn_context.cancelled
        authority = job.turn_context.daemon_execution_authority
        assert authority is not None
        if fault == "before_replace":
            assert after == before
            with authority.guard():
                pass  # The old durable grant is still present: do not claim revocation.
        else:
            with pytest.raises(DaemonExecutionAuthorityDenied):
                with authority.guard():
                    pytest.fail("revoked grant entered publication")

@pytest.mark.parametrize("host", [False, True])
@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_watchdog_repairs_locally_terminal_uncertain_settlement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, host: bool, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job, created, error = _submit(server, "uncertain", host=host)
        assert job is not None and created and error is None
        assert _pickup(server) is job
        other, created, error = _submit(server, "other")
        assert other is not None and created and error is None
        final_status = "awaiting_host_finalization" if host else "completed"
        original_write = daemon.write_json_atomic

        class Session:
            state = SimpleNamespace(session_id=job.session_id)

            def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
                if host:
                    return _host_pending_result(user_text, turn_context=kwargs["_turn_context"])
                return {"ok": True, "answer_ok": True, "final_visible_text": "synthetic"}

        def injected(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                row = next(r for r in value["jobs"] if r["request_id"] == job.request_id)
                if row["status"] == final_status:
                    if fault == "after_replace":
                        original_write(path, value, *args, **kwargs)
                    raise OSError("synthetic ambiguous settlement")
            return original_write(path, value, *args, **kwargs)

        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (Session(), "payload"))
        monkeypatch.setattr(server, "_retire_session_worker", lambda _worker: None)
        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", injected)
            server._process_chat_job(job, worker_generation=1)
        assert job.result is not None and job.result["durable_revocation_verified"] is False
        assert job.terminal() and job.done_event.is_set()
        assert job.turn_context is not None and job.turn_context.cancelled
        authority = job.turn_context.daemon_execution_authority
        assert authority is not None
        before = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        witness = server._chat_ledger_guard_path.read_bytes()
        attempts: list[str] = []

        def observe(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                attempts.append("repair")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as observation:
            observation.setattr(daemon, "write_json_atomic", observe)
            observation.setattr(server, "_persist_chat_jobs_locked",
                                lambda **_k: pytest.fail("repair published live cache"))
            server._scan_overdue_chat_jobs()
            server._scan_overdue_chat_jobs()
        assert attempts == ["repair"]
        assert job.result["durable_revocation_verified"] is True
        assert job.result["durable_revocation_repair_attempted"] is True
        assert job.result["must_not_replay"] is True
        assert job.result["persistence_effects_unknown"] is True
        assert job.snapshot()["ok"] is False and not job.phase_result_ready()
        assert server._chat_execution_recovery_required
        after = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        if fault == "after_replace":
            assert after == before  # reflush only, no adoption of settlement
        else:
            assert {k: v for k, v in after.items() if k != "jobs"} == {
                k: v for k, v in before.items() if k != "jobs"
            }
            assert [r for r in after["jobs"] if r["request_id"] != job.request_id] == [
                r for r in before["jobs"] if r["request_id"] != job.request_id
            ]
            row = next(r for r in after["jobs"] if r["request_id"] == job.request_id)
            assert row["status"] == "cancelled"
        assert server._chat_ledger_guard_path.read_bytes() == witness
        with pytest.raises(DaemonExecutionAuthorityDenied):
            with authority.guard():
                pytest.fail("repaired grant authorized execution")


class _RevocationProbeSession:
    """A real spawned child stalled at a cooperating SQLite write boundary."""

    def __init__(
        self, config: JaznConfig, *, session_id: str | None,
        no_carryover: bool, source_client: str,
    ) -> None:
        self.config = config
        self.state = SimpleNamespace(session_id=session_id)

    def close(self) -> None:
        pass

    def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
        context = kwargs["_turn_context"]
        assert isinstance(context, TurnExecutionContext)
        root = self.config.root

        def pause() -> None:
            (root / "worker-ready").touch()
            _wait_for(root / "worker-release")

        def callback() -> None:
            with MemoryTierStore(root / "synthetic.sqlite3") as store:
                tx = TurnMemoryTransaction(store)
                tx.stage_outbox(event_type="synthetic", aggregate_id="synthetic",
                                payload={"synthetic": True}, idempotency_key="synthetic")
                tx.stage_before_commit_hook(pause)
                tx.commit()

        assert context.stage_semantic_write(data_type="memory", stage="test", commit=callback)
        outcome = context.commit_if_allowed(_result(), job_status="completed")
        (root / "worker-outcome.json").write_text(json.dumps(outcome), encoding="utf-8")
        return {"ok": outcome["committed"], "outcome": outcome}


@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_spawned_worker_denied_after_disk_and_ipc_failure_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job, created, error = _submit(server, "spawned")
        assert job is not None and created and error is None
        assert _pickup(server) is job
        worker = HardIsolatedRuntimeSessionWorker(
            session_factory=_RevocationProbeSession,
            config=JaznConfig(root=tmp_path, memory_mode="off"),
            session_id=job.session_id, no_carryover=True, source_client="test",
            command="--chat", timeout_seconds=75, startup_timeout_seconds=45,
        )
        original_write = daemon.write_json_atomic

        def fail_ipc(_context: TurnExecutionContext) -> None:
            raise OSError("synthetic IPC cancellation failure")

        def fail_disk(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                if fault == "after_replace":
                    original_write(path, value, *args, **kwargs)
                raise OSError("synthetic revocation write failure")
            return original_write(path, value, *args, **kwargs)

        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (worker, "payload"))
        monkeypatch.setattr(server, "_retire_session_worker", lambda _worker: None)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(server._process_chat_job, job, worker_generation=1)
                try:
                    _wait_for(tmp_path / "worker-ready")
                    with monkeypatch.context() as injection:
                        injection.setattr(worker, "cancel_active_turn", fail_ipc)
                        injection.setattr(daemon, "write_json_atomic", fail_disk)
                        with server._chat_jobs_lock:
                            server._terminalize_watchdog_timeout_locked(job, source="synthetic")
                            job.done_event.set()
                    assert job.result is not None
                    assert job.result["ipc_cancellation_signal_failed"] is True
                    assert job.result["durable_revocation_verified"] is False
                    assert worker._process.is_alive()
                    server._scan_overdue_chat_jobs()
                    assert job.result["durable_revocation_verified"] is True
                    assert server._chat_execution_recovery_required
                finally:
                    (tmp_path / "worker-release").touch()
                future.result(timeout=30)
            outcome = json.loads((tmp_path / "worker-outcome.json").read_text(encoding="utf-8"))
            assert outcome["committed"] is False
            assert outcome["authority_revoked"] is True
            assert job.result is not None and job.result["must_not_replay"] is True
        finally:
            worker.close()
        _assert_db(tmp_path, 0)


def test_latched_idle_daemon_blocks_new_background_cycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch) as server:
        assert not server._rest_runtime_busy()
        server._chat_execution_recovery_required = True
        assert server._rest_runtime_busy()
