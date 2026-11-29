"""F01-D.4: an ambiguous final ledger write must not authorize result delivery."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from test_host_finalization_gate import _host_pending_result


@contextmanager
def _server(root: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[daemon.JaznDaemonServer]:
    server = daemon.JaznDaemonServer(
        ("127.0.0.1", 0), daemon.JaznDaemonHandler,
        config=JaznConfig(root=root, memory_mode="off"),
        marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
        hard_worker_process_isolation=False,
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
