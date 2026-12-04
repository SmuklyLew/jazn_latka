from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt
from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthorityDenied,
)

from test_runtime_daemon_timeout_retirement import (
    REQUEST,
    SESSION,
    durable_row,
    isolated_server,
    submit,
)

from test_stage05_f01_execution_settlement_fence import (
    _submit,
    _pickup,
)


@pytest.mark.parametrize("route", ["thread", "process"])
@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_dispatch_refusal_with_uncertain_durable_settlement(
    isolated_server,
    monkeypatch,
    route,
    fault,
):
    server, retired = isolated_server

    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "runtime_daemon.py"
    )

    assert Path(daemon.__file__).resolve() == expected_source

    server._chat_worker_generation = 1

    job, created, error = submit(server)

    assert job is not None
    assert created
    assert error is None
    assert _pickup(server) is job

    queued, created, error = _submit(
        server,
        "synthetic-already-admitted",
    )

    assert queued is not None
    assert created
    assert error is None

    dispatched = []
    calls = []
    refusals = []
    attempts = []

    def unexpected_dispatch(message):
        dispatched.append(message)
        pytest.fail("Expired request reached dispatch")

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

        setattr(worker, "_connection", SimpleNamespace(
            send=unexpected_dispatch,
            poll=lambda *args: False,
        ))

        worker.worker_pid = 12345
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
    worker._command = "cp10-a624"

    worker.state = SimpleNamespace(
        session_id=SESSION,
    )

    worker.last_turn_context = None

    original_operation = worker.process_user_text
    original_write = daemon.write_json_atomic

    def operation(user_text, **kwargs):
        calls.append(user_text)

        context = kwargs["_turn_context"]

        assert context is job.turn_context
        assert context.can_continue()
        assert context.check_daemon_execution_authority() is None

        context.restrict_execution_deadline(
            time.monotonic()
        )

        try:
            return original_operation(
                user_text,
                **kwargs,
            )

        except tt.RuntimeTurnTimeoutError as exc:
            assert exc.phase == "worker_dispatch"

            assert exc.confirmed_dispatch_refusal(
                worker,
                context,
            )

            assert worker.usable
            assert context.cancelled
            assert not dispatched

            refusals.append(exc.phase)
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

    def inject_write_failure(
        path,
        value,
        *args,
        **kwargs,
    ):
        if path == server._chat_state_path:
            row = next(
                item for item in value["jobs"]
                if item["request_id"] == REQUEST
            )

            if row["status"] == "execution_timeout":
                attempts.append(fault)

                # The worker is still a reuse candidate.
                # Retirement must follow failed settlement.
                assert worker.usable
                assert not retired
                assert server.sessions.get(SESSION) is worker

                snapshot = job.snapshot()

                assert snapshot[
                    "execution_settlement_pending"
                ] is True

                assert snapshot["ok"] is False
                assert snapshot["done"] is False
                assert snapshot["phase_result_ready"] is False

                assert not job.done_event.is_set()
                assert "result" not in snapshot

                if fault == "after_replace":
                    original_write(
                        path,
                        value,
                        *args,
                        **kwargs,
                    )

                raise OSError(
                    "synthetic uncertain timeout settlement: "
                    + fault
                )

        return original_write(
            path,
            value,
            *args,
            **kwargs,
        )

    with monkeypatch.context() as injection:
        injection.setattr(
            daemon,
            "write_json_atomic",
            inject_write_failure,
        )

        server._process_chat_job(
            job,
            worker_generation=1,
        )

    assert attempts == [fault]
    assert calls == ["synthetic input"]
    assert refusals == ["worker_dispatch"]
    assert not dispatched

    # A healthy worker must not be reused following
    # an uncertain durable settlement.
    assert retired == [worker]
    assert SESSION not in server.sessions

    assert job.terminal()
    assert job.done_event.is_set()
    assert job.active_session_worker is None
    assert not job.execution_settlement_pending

    assert job.status == "failed"
    assert job.result is not None

    assert job.result["error_code"] == (
        "daemon_chat_execution_settlement_unverified"
    )

    for field in (
        "recovery_required",
        "persistence_effects_unknown",
        "must_not_replay",
        "must_not_resubmit_user_message",
        "must_not_claim_runtime_voice",
    ):
        assert job.result[field] is True

    assert job.result["durable_revocation_verified"] is False
    assert job.result["final_visible_text"] == ""

    assert not job.phase_result_ready()
    assert job.snapshot()["ok"] is False
    assert server._chat_execution_recovery_required

    context = job.turn_context

    assert context is not None
    assert context.cancelled
    assert not context.can_continue()

    authority = context.daemon_execution_authority

    assert authority is not None

    expected_status = (
        "running"
        if fault == "before_replace"
        else "execution_timeout"
    )

    assert durable_row(server)["status"] == expected_status

    if fault == "before_replace":
        # Local cancellation is not proof of durable
        # revocation of the previous running grant.
        with authority.guard():
            pass

    else:
        with pytest.raises(
            DaemonExecutionAuthorityDenied
        ):
            with authority.guard():
                pytest.fail("Settled grant accepted execution")

    # A retry is only an identity lookup.
    duplicate, created, error = submit(server)

    assert duplicate is job
    assert not created
    assert error is None

    denied, created, error = _submit(
        server,
        "synthetic-new-before-repair",
    )

    assert denied is None
    assert not created
    assert error is not None

    assert error["error_code"] == (
        "daemon_chat_execution_recovery_required"
    )

    before = json.loads(
        server._chat_state_path.read_text(
            encoding="utf-8"
        )
    )

    witness = server._chat_ledger_guard_path.read_bytes()
    repairs = []

    def observe_repair(
        path,
        value,
        *args,
        **kwargs,
    ):
        if path == server._chat_state_path:
            repairs.append("ledger")

        return original_write(
            path,
            value,
            *args,
            **kwargs,
        )

    # The watchdog may repair metadata once, but
    # must not replay execution or adopt the old result.
    with monkeypatch.context() as repair:
        repair.setattr(
            daemon,
            "write_json_atomic",
            observe_repair,
        )

        repair.setattr(
            server,
            "_persist_chat_jobs_locked",
            lambda **kwargs: pytest.fail(
                "Recovery attempted full-cache publication"
            ),
        )

        server._scan_overdue_chat_jobs()
        server._scan_overdue_chat_jobs()

    assert repairs == ["ledger"]

    assert job.result[
        "durable_revocation_repair_attempted"
    ] is True

    assert job.result[
        "durable_revocation_verified"
    ] is True

    assert job.result["persistence_effects_unknown"] is True
    assert job.result["must_not_replay"] is True
    assert job.result["final_visible_text"] == ""

    assert server._chat_execution_recovery_required
    assert not job.phase_result_ready()

    after = json.loads(
        server._chat_state_path.read_text(
            encoding="utf-8"
        )
    )

    assert server._chat_ledger_guard_path.read_bytes() == witness

    if fault == "after_replace":
        assert after == before

    else:
        assert durable_row(server)["status"] == "cancelled"

        assert {
            key: value
            for key, value in after.items()
            if key != "jobs"
        } == {
            key: value
            for key, value in before.items()
            if key != "jobs"
        }

        assert [
            row for row in after["jobs"]
            if row["request_id"] != REQUEST
        ] == [
            row for row in before["jobs"]
            if row["request_id"] != REQUEST
        ]

    with pytest.raises(
        DaemonExecutionAuthorityDenied
    ):
        with authority.guard():
            pytest.fail("Revoked grant regained authority")

    denied, created, error = _submit(
        server,
        "synthetic-new-after-repair",
    )

    assert denied is None
    assert not created
    assert error is not None

    assert error["error_code"] == (
        "daemon_chat_execution_recovery_required"
    )

    # An already admitted request is also fenced.
    assert _pickup(server) is queued

    server._process_chat_job(
        queued,
        worker_generation=1,
    )

    assert queued.terminal()
    assert queued.done_event.is_set()
    assert queued.status == "failed"
    assert queued.result is not None
    assert queued.result["execution_started"] is False

    # Neither duplicate pickup nor repair may
    # execute the original request a second time.
    server._process_chat_job(
        job,
        worker_generation=1,
    )

    assert calls == ["synthetic input"]
    assert not dispatched
    assert server._chat_queue.empty()
