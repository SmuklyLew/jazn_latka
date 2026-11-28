"""F01-D: only a durable, exclusive pickup can reach session/model dispatch."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
from threading import Event
from typing import Any, Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon


_REQUEST = "f01-executor-synthetic"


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


def _submit(server: daemon.JaznDaemonServer) -> tuple[daemon.DaemonChatJob | None, bool, dict[str, Any] | None]:
    return server.submit_chat_job(
        request_id=_REQUEST, user_text="synthetic input", session_id="synthetic-session",
        input_field="message", no_carryover=False, client="synthetic-client",
    )


def _pickup(server: daemon.JaznDaemonServer) -> daemon.DaemonChatJob:
    job, created, error = _submit(server)
    assert job is not None and created and error is None
    assert server._chat_queue.get_nowait() is job
    server._chat_queue.task_done()
    return job


def _row(server: daemon.JaznDaemonServer) -> dict[str, Any]:
    rows = json.loads(server._chat_state_path.read_text(encoding="utf-8"))["jobs"]
    return next(row for row in rows if row["request_id"] == _REQUEST)


@pytest.mark.parametrize("terminal_write_fails", [False, True])
def test_failed_durable_pickup_never_enters_session_and_never_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminal_write_fails: bool,
) -> None:
    with _server(tmp_path, monkeypatch) as first:
        job = _pickup(first)
        initial = first._chat_state_path.read_bytes()
        original_write = daemon.write_json_atomic
        attempts: list[str] = []

        def injected(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == first._chat_state_path:
                status = next(row["status"] for row in value["jobs"]
                              if row["request_id"] == _REQUEST)
                attempts.append(status)
                if status == "running" or (status == "failed" and terminal_write_fails):
                    raise OSError("synthetic ledger write failure")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as fault:
            fault.setattr(daemon, "write_json_atomic", injected)
            fault.setattr(first, "get_session", lambda *_a, **_k: pytest.fail("session must not start"))
            first._process_chat_job(job, worker_generation=1)
            assert job.status == "failed" and job.done_event.is_set()
            assert job.started_at_utc is None
            assert job.turn_context is not None and job.turn_context.cancelled
            assert job.result is not None
            assert job.result["error_code"] == "daemon_chat_execution_authority_persist_failed"
            assert job.result["execution_started"] is False
            assert job.result["must_not_replay"] is True
            assert job.result["must_not_resubmit_user_message"] is True
            assert first.state.chat_job_pending_count == 0
            assert first.state.chat_job_failed_count == 1
            first._process_chat_job(job, worker_generation=2)
            assert attempts == ["running", "failed"]
            assert first.state.chat_job_failed_count == 1
            assert first._chat_queue.empty()
        if terminal_write_fails:
            assert first._chat_state_path.read_bytes() == initial
            assert _row(first)["status"] == "queued"
        else:
            assert _row(first)["status"] == "failed"
            assert _row(first)["execution_daemon_instance_id"] == first.daemon_instance_id
    with _server(tmp_path, monkeypatch) as second:
        recovered, created, error = _submit(second)
        assert recovered is not None and not created and error is None
        assert recovered.terminal() and recovered.done_event.is_set()
        assert recovered.result is not None
        assert recovered.result["automatic_replay_performed"] is False
        assert second._chat_queue.empty()
        assert second.state.chat_job_submitted_count == 0
        if not terminal_write_fails:
            assert recovered.result["error_code"] == "daemon_chat_execution_authority_persist_failed"
            assert recovered.worker_generation == 1
            assert recovered.execution_daemon_instance_id == first.daemon_instance_id


def test_duplicate_pickup_cannot_replace_durable_executor_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pickup(server)
        entered = Event()
        release = Event()
        calls: list[str] = []

        def probe(*_a: Any, **_k: Any) -> Any:
            calls.append("session")
            row = _row(server)
            assert row["status"] == "running"
            assert row["worker_generation"] == 7
            assert row["execution_daemon_instance_id"] == server.daemon_instance_id
            assert row["request_id"] == _REQUEST
            assert "user_text" not in row
            entered.set()
            assert release.wait(timeout=15)
            raise RuntimeError("synthetic stop at session boundary")

        monkeypatch.setattr(server, "get_session", probe)
        with ThreadPoolExecutor(max_workers=2) as pool:
            winner = pool.submit(server._process_chat_job, job, worker_generation=7)
            try:
                assert entered.wait(timeout=15)
                deadline = job.turn_context.deadline_monotonic if job.turn_context else None
                loser = pool.submit(server._process_chat_job, job, worker_generation=8)
                loser.result(timeout=10)
                assert job.status == "running" and job.worker_generation == 7
                assert job.turn_context is not None and job.turn_context.deadline_monotonic == deadline
                assert calls == ["session"]
                assert _row(server)["worker_generation"] == 7
            finally:
                release.set()
            winner.result(timeout=15)
        assert job.terminal() and job.done_event.is_set()
        assert job.worker_generation == 7
        assert server.state.chat_job_failed_count == 1
        assert server.state.chat_job_pending_count == 0
        assert _row(server)["worker_generation"] == 7


def test_unregistered_job_has_no_pickup_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        rogue = daemon.DaemonChatJob(
            request_id=_REQUEST, user_text="synthetic input", input_field="message",
            session_id="synthetic-session", no_carryover=False, client="synthetic-client",
        )
        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: pytest.fail("unregistered job"))
        server._process_chat_job(rogue, worker_generation=1)
        assert rogue.status == "queued"
        assert not rogue.done_event.is_set()
        assert not server._chat_state_path.exists()
        assert server._chat_queue.empty()
