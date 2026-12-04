from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt


REQUEST = "cp10-a612-request"
SESSION = "synthetic-session"


@pytest.fixture
def isolated_server(tmp_path, monkeypatch):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "runtime_daemon.py"
    )

    assert Path(daemon.__file__).resolve() == expected_source

    server = daemon.JaznDaemonServer(
        ("127.0.0.1", 0),
        daemon.JaznDaemonHandler,
        config=JaznConfig(
            root=tmp_path,
            memory_mode="off",
        ),
        marker_path=(
            tmp_path
            / "workspace_runtime"
            / "JAZN_ACTIVE_RUNTIME.json"
        ),
        hard_worker_process_isolation=False,
    )

    monkeypatch.setattr(
        server,
        "start_chat_worker",
        lambda: None,
    )

    monkeypatch.setattr(
        server,
        "start_chat_watchdog",
        lambda: None,
    )

    retired = []

    # Preserve the real retirement method and registry
    # eviction. Only resource cleanup is simulated.
    monkeypatch.setattr(
        server,
        "_close_session_worker_async",
        retired.append,
    )

    monkeypatch.setattr(
        tt,
        "_verify_worker_private_scope",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        tt,
        "_persist_turn_audit_async",
        lambda *args, **kwargs: None,
    )

    try:
        yield server, retired

    finally:
        # Injected workers have no actual thread/process.
        with server._sessions_lock:
            server.sessions.clear()

        server.close_sessions()
        server.server_close()


def submit(server):
    return server.submit_chat_job(
        request_id=REQUEST,
        user_text="synthetic input",
        session_id=SESSION,
        input_field="message",
        no_carryover=False,
        client="synthetic-client",
    )


def durable_row(server):
    ledger = json.loads(
        server._chat_state_path.read_text(
            encoding="utf-8"
        )
    )

    return next(
        row for row in ledger["jobs"]
        if row["request_id"] == REQUEST
    )


def execute_case(
    isolated_server,
    monkeypatch,
    route,
    scenario,
):
    server, retired = isolated_server

    job, created, error = submit(server)

    assert job is not None
    assert created
    assert error is None

    assert server._chat_queue.get_nowait() is job
    server._chat_queue.task_done()

    dispatched = []
    invocations = []
    caught_phases = []

    def unexpected_dispatch(message):
        dispatched.append(message)
        pytest.fail(
            "Expired request entered queue or IPC"
        )

    if route == "thread":
        worker = object.__new__(
            tt.RuntimeSessionWorker
        )

        worker._lifecycle_lock = threading.Lock()

        # Deliberately inject test doubles into a constructor-free worker.
        setattr(worker, "_thread", SimpleNamespace(
            is_alive=lambda: True,
        ))

        setattr(worker, "_requests", SimpleNamespace(
            put=unexpected_dispatch,
        ))

    else:
        worker = object.__new__(
            tt.HardIsolatedRuntimeSessionWorker
        )

        worker._turn_lock = threading.Lock()
        setattr(worker, "_cancel_event", threading.Event())
        worker._cancel_grace_seconds = 0.5

        setattr(worker, "_process", SimpleNamespace(
            is_alive=lambda: True,
            pid=12345,
            exitcode=None,
        ))

        worker.worker_pid = 12345

        setattr(worker, "_connection", SimpleNamespace(
            send=unexpected_dispatch,
            poll=lambda *args: False,
        ))

        worker.last_termination = None
        worker.hard_termination_count = 0

    worker._config = server.config
    setattr(worker, "_private_scope", None)
    worker._session_id = SESSION
    worker._source_client = "synthetic-client"
    worker._no_carryover = False

    worker._closed = False
    worker._timed_out = False
    worker._timeout_seconds = 10.0
    worker._command = "cp10-a612"

    worker.state = SimpleNamespace(
        session_id=SESSION,
    )

    worker.last_turn_context = None

    original_process_user_text = (
        worker.process_user_text
    )

    def invoke(user_text, **kwargs):
        invocations.append(user_text)

        context = kwargs["_turn_context"]

        assert context is job.turn_context
        assert context.can_continue()

        if scenario == "unverified_phase":
            # A phase label alone is not sufficient proof
            # that dispatch has safely been refused.
            raise tt.RuntimeTurnTimeoutError(
                command="synthetic",
                timeout_seconds=10.0,
                phase="worker_dispatch",
            )

        if scenario == "runtime_timeout":
            worker._timed_out = True

            context.cancel(
                reason="synthetic running timeout",
                error_code="execution_timeout",
            )

            raise tt.RuntimeTurnTimeoutError(
                command="synthetic",
                timeout_seconds=10.0,
            )

        # Expire only after the daemon has acquired
        # durable authority and entered the worker.
        # No sleep or scheduling assumptions.
        context.restrict_execution_deadline(
            time.monotonic()
        )

        try:
            return original_process_user_text(
                user_text,
                **kwargs,
            )

        except tt.RuntimeTurnTimeoutError as exc:
            caught_phases.append(exc.phase)

            if scenario == "unhealthy_worker":
                worker._timed_out = True

            raise

    monkeypatch.setattr(
        worker,
        "process_user_text",
        invoke,
    )

    with server._sessions_lock:
        server.sessions[SESSION] = worker

    monkeypatch.setattr(
        server,
        "get_session",
        lambda *args, **kwargs: (
            worker,
            "synthetic_test",
        ),
    )

    server._process_chat_job(
        job,
        worker_generation=1,
    )

    # These are mandatory invariants independent
    # of the eventual worker-retirement decision.
    assert invocations == ["synthetic input"]
    assert not dispatched

    assert job.terminal()
    assert job.done_event.is_set()
    assert job.status == "execution_timeout"
    assert job.result is not None

    assert job.result["ok"] is False
    assert job.result["error_code"] == (
        "execution_timeout"
    )
    assert job.result["request_id"] == REQUEST

    assert job.active_session_worker is None
    assert not job.execution_settlement_pending
    assert server.state.chat_job_pending_count == 0
    assert server.state.chat_job_execution_timeout_count == 1

    assert durable_row(server)["status"] == (
        "execution_timeout"
    )

    assert job.turn_context is not None
    assert (
        job.turn_context.check_daemon_execution_authority()
        is not None
    )

    if scenario in (
        "confirmed_dispatch_timeout",
        "unhealthy_worker",
    ):
        assert caught_phases == [
            "worker_dispatch"
        ]
        assert job.turn_context.cancelled

    # Duplicate pickup must never restart execution.
    server._process_chat_job(
        job,
        worker_generation=1,
    )

    assert len(invocations) == 1
    assert server.state.chat_job_execution_timeout_count == 1

    # An identical request must reconcile with the
    # existing terminal job, without enqueueing again.
    duplicate, created_again, duplicate_error = (
        submit(server)
    )

    assert duplicate is job
    assert not created_again
    assert duplicate_error is None
    assert server._chat_queue.empty()
    assert len(invocations) == 1

    return server, worker, job, retired


@pytest.mark.parametrize(
    "route, scenario, preserve",
    [
        (
            "thread",
            "confirmed_dispatch_timeout",
            True,
        ),
        (
            "process",
            "confirmed_dispatch_timeout",
            True,
        ),
        (
            "thread",
            "unhealthy_worker",
            False,
        ),
        (
            "thread",
            "unverified_phase",
            False,
        ),
        (
            "thread",
            "runtime_timeout",
            False,
        ),
    ],
    ids=[
        "healthy_thread_pre_dispatch",
        "healthy_process_pre_dispatch",
        "unhealthy_thread",
        "unverified_dispatch_label",
        "runtime_turn_timeout",
    ],
)
def test_daemon_timeout_retirement_policy(
    isolated_server,
    monkeypatch,
    route,
    scenario,
    preserve,
):
    server, worker, job, retired = execute_case(
        isolated_server,
        monkeypatch,
        route,
        scenario,
    )

    if preserve:
        assert worker.usable

        assert not retired, (
            "Healthy worker retired after confirmed "
            "pre-dispatch timeout"
        )

        assert server.sessions.get(SESSION) is worker

    else:
        assert retired
        assert all(item is worker for item in retired)

        assert SESSION not in server.sessions


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
def test_daemon_preserves_worker_timeout_phase(
    isolated_server,
    monkeypatch,
    route,
):
    _, _, job, _ = execute_case(
        isolated_server,
        monkeypatch,
        route,
        "confirmed_dispatch_timeout",
    )

    # Preserve the existing daemon phase contract.
    assert job.result["timeout_phase"] == "executing"

    # Add the precise classification without
    # overwriting the daemon lifecycle phase.
    assert job.result.get("worker_timeout_phase") == (
        "worker_dispatch"
    )
