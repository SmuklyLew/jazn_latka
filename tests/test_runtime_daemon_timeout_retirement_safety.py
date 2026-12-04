from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from test_runtime_daemon_timeout_retirement import (
    REQUEST,
    SESSION,
    durable_row,
    isolated_server,
    submit,
)

from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
@pytest.mark.parametrize(
    "scenario",
    [
        "confirmed",
        "wrong_worker",
        "wrong_context",
        "stale_generation",
        "watchdog",
        "settlement_failure",
    ],
)
def test_dispatch_refusal_retirement_safety(
    isolated_server,
    monkeypatch,
    route,
    scenario,
):
    server, retired = isolated_server

    # Exercise a positive generation rather than
    # the standalone generation-zero test seam.
    server._chat_worker_generation = 1

    replacements = []

    def observe_worker_start(*, force_new=False):
        if force_new:
            replacements.append(force_new)

    monkeypatch.setattr(
        server,
        "start_chat_worker",
        observe_worker_start,
    )

    job, created, error = submit(server)

    assert job is not None
    assert created
    assert error is None

    assert server._chat_queue.get_nowait() is job
    server._chat_queue.task_done()

    dispatched = []
    invocations = []
    refusals = []
    settlement_attempts = []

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
    worker._command = "cp10-a612b"

    worker.state = SimpleNamespace(
        session_id=SESSION,
    )

    worker.last_turn_context = None

    original_operation = worker.process_user_text
    original_persist = server._persist_chat_jobs_locked

    def controlled_persist(*, stage="runtime"):
        if stage == "job_terminal":
            settlement_attempts.append(stage)

            if scenario == "settlement_failure":
                # Refuse the final ledger write only.
                # Admission and durable pickup are real.
                assert durable_row(server)["status"] == (
                    "running"
                )
                return False

        return original_persist(stage=stage)

    monkeypatch.setattr(
        server,
        "_persist_chat_jobs_locked",
        controlled_persist,
    )

    def operation(user_text, **kwargs):
        invocations.append(user_text)

        context = kwargs["_turn_context"]

        assert context is job.turn_context
        assert context.can_continue()

        assert job.worker_generation == 1
        assert server._chat_worker_generation == 1

        assert (
            context.check_daemon_execution_authority()
            is None
        )

        context.restrict_execution_deadline(
            time.monotonic()
        )

        try:
            return original_operation(
                user_text,
                **kwargs,
            )

        except tt.RuntimeTurnTimeoutError as exc:
            refusals.append(exc.phase)

            assert exc.phase == "worker_dispatch"
            assert exc.confirmed_dispatch_refusal(
                worker,
                context,
            )

            assert worker.usable
            assert context.cancelled
            assert not dispatched

            if scenario == "wrong_worker":
                exc._dispatch_refusal = (
                    object(),
                    context,
                )

            elif scenario == "wrong_context":
                exc._dispatch_refusal = (
                    worker,
                    object(),
                )

            elif scenario == "stale_generation":
                # Simulate the in-memory generation
                # mismatch at the consumer boundary.
                with server._chat_jobs_lock:
                    server._chat_worker_generation = 2

            elif scenario == "watchdog":
                # Invoke the actual watchdog scanner
                # before the worker exception unwinds.
                assert server._scan_overdue_chat_jobs()

                assert job.watchdog_terminalized
                assert job.done_event.is_set()
                assert retired

            raise

    monkeypatch.setattr(
        worker,
        "process_user_text",
        operation,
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

    assert invocations == ["synthetic input"]
    assert refusals == ["worker_dispatch"]

    assert not dispatched
    assert job.terminal()
    assert job.done_event.is_set()
    assert job.active_session_worker is None
    assert not job.execution_settlement_pending

    assert server.state.chat_job_pending_count == 0

    assert job.result is not None
    assert job.result["request_id"] == REQUEST
    assert job.result["ok"] is False

    assert job.turn_context is not None
    assert not job.turn_context.can_continue()

    if scenario == "confirmed":
        assert not retired
        assert worker.usable
        assert server.sessions.get(SESSION) is worker
        assert not replacements

    else:
        assert retired
        assert all(item is worker for item in retired)
        assert SESSION not in server.sessions

    if scenario == "settlement_failure":
        assert settlement_attempts == ["job_terminal"]

        assert server._chat_execution_recovery_required

        assert job.status == "failed"

        assert job.result["error_code"] == (
            "daemon_chat_execution_settlement_unverified"
        )

        assert job.result["recovery_required"] is True
        assert job.result["must_not_replay"] is True

        assert job.result[
            "must_not_resubmit_user_message"
        ] is True

        assert job.result[
            "durable_revocation_verified"
        ] is False

        assert job.result["final_visible_text"] == ""

        # A local rejection does not prove that the
        # previous durable running grant was revoked.
        assert durable_row(server)["status"] == (
            "running"
        )

    else:
        assert job.status == "execution_timeout"

        assert durable_row(server)["status"] == (
            "execution_timeout"
        )

        assert (
            job.turn_context.check_daemon_execution_authority()
            is not None
        )

        assert (
            server.state.chat_job_execution_timeout_count
            == 1
        )

        if scenario == "watchdog":
            assert replacements == [True]
            assert not settlement_attempts

            assert job.result["timeout_owner"] == (
                "daemon_chat_watchdog"
            )

            assert job.recovery_disposition == (
                "watchdog_terminalized_without_replay"
            )

        else:
            assert settlement_attempts == ["job_terminal"]

            assert job.result["worker_timeout_phase"] == (
                "worker_dispatch"
            )

    # Duplicate pickup cannot execute the same request.
    server._process_chat_job(
        job,
        worker_generation=1,
    )

    assert len(invocations) == 1
    assert not dispatched
    assert server._chat_queue.empty()
