from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.fixture
def ipc_worker(monkeypatch):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_timeout.py"
    )

    assert Path(tt.__file__).resolve() == expected_source

    for key in (
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS",
        "JAZN_TURN_TIMEOUT",
        "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    def unexpected_sleep(seconds):
        pytest.fail("Immediate IPC response entered wait loop")

    fake_time = SimpleNamespace(
        monotonic=lambda: 1000.0,
        sleep=unexpected_sleep,
    )

    monkeypatch.setattr(te, "time", fake_time)
    monkeypatch.setattr(tt, "time", fake_time)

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

    context = te.TurnExecutionContext.create(
        request_id="cp10-a613-request",
        session_id="cp10-a613-session",
        timeout_seconds=10.0,
    )

    worker = object.__new__(
        tt.HardIsolatedRuntimeSessionWorker
    )

    worker._config = SimpleNamespace(
        audit_db_path=None,
    )

    worker._private_scope = None
    worker._session_id = context.session_id
    worker._timeout_seconds = 10.0
    worker._cancel_grace_seconds = 0.5
    worker._command = "cp10-a613"

    worker._turn_lock = threading.Lock()
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_cancel_event", threading.Event())

    worker._closed = False
    worker._timed_out = False

    alive = [True]

    setattr(worker, "_process", SimpleNamespace(
        is_alive=lambda: alive[0],
        pid=12345,
        exitcode=None,
    ))

    worker.worker_pid = 12345
    worker._worker_id = "fixture-worker"
    worker._sequence = 0
    worker.last_termination = None
    worker.hard_termination_count = 0
    worker.last_turn_context = None

    worker.state = SimpleNamespace(
        session_id=context.session_id,
    )

    response = {}
    sent = []
    received = []
    terminated = []

    def receive():
        received.append(True)
        return {**response, "lineage": sent[0]["lineage"]}

    setattr(worker, "_connection", SimpleNamespace(
        send=sent.append,
        poll=lambda *args: True,
        recv=receive,
    ))

    def terminate(*, reason):
        terminated.append({
            "reason": reason,
            "context_cancelled": context.cancelled,
        })

        alive[0] = False

        outcome = {
            "reason": reason,
            "worker_pid": worker.worker_pid,
            "worker_reusable": False,
        }

        worker.last_termination = outcome

        return outcome

    worker._terminate_child = terminate

    return SimpleNamespace(
        worker=worker,
        context=context,
        response=response,
        sent=sent,
        received=received,
        terminated=terminated,
    )


def invoke(case):
    return case.worker.process_user_text(
        "synthetic IPC request",
        _turn_context=case.context,
        _timeout_seconds_override=10.0,
    )


def assert_single_dispatch_and_retirement(case):
    assert len(case.sent) == 1
    assert len(case.received) == 1

    assert case.sent[0]["request_id"] == (
        case.context.request_id
    )

    assert case.sent[0]["turn_id"] == (
        case.context.turn_id
    )

    assert case.sent[0]["trace_id"] == (
        case.context.trace_id
    )

    assert len(case.terminated) == 1

    assert not case.worker.usable
    assert case.worker.last_termination is not None

    assert (
        case.worker.last_termination["worker_reusable"]
        is False
    )


def test_child_timeout_is_classified_as_execution_timeout(
    ipc_worker,
):
    case = ipc_worker

    case.response.update({
        "kind": "error",
        "error_code": "execution_timeout",
        "error_type": "TimeoutError",
        "error": "IPC execution deadline expired or cancelled",
        "pid": 12345,
    })

    assert case.context.can_continue()

    with pytest.raises(
        tt.RuntimeTurnTimeoutError
    ) as caught:
        invoke(case)

    error = caught.value

    assert error.phase == "worker_pickup"

    # IPC was already sent: this is not evidence
    # of a refusal before parent dispatch.
    assert not error.confirmed_dispatch_refusal(
        case.worker,
        case.context,
    )

    assert case.context.cancelled
    assert not case.context.can_continue()

    assert (
        case.context.execution_revocation_reason()
        == "execution_timeout"
    )

    assert case.context.deadline_monotonic == 1010.0

    assert case.worker.timed_out

    assert_single_dispatch_and_retirement(case)

    # Revoke the local parent authority before
    # entering potentially blocking process cleanup.
    assert (
        case.terminated[0]["context_cancelled"]
        is True
    )


@pytest.mark.parametrize(
    "error_code, error_type",
    [
        (
            "runtime_worker_process_invalid_deadline",
            "ValueError",
        ),
        (
            "runtime_worker_process_turn_failed",
            "RuntimeError",
        ),
        (
            "execution_timeout",
            "ValueError",
        ),
    ],
    ids=[
        "invalid_ipc_deadline",
        "ordinary_process_failure",
        "inconsistent_timeout_envelope",
    ],
)
def test_non_timeout_ipc_error_remains_process_failure(
    ipc_worker,
    error_code,
    error_type,
):
    case = ipc_worker

    case.response.update({
        "kind": "error",
        "error_code": error_code,
        "error_type": error_type,
        "error": "synthetic IPC error",
        "pid": 12345,
    })

    with pytest.raises(
        tt.RuntimeWorkerProcessError
    ) as caught:
        invoke(case)

    assert caught.value.error_code == error_code
    assert caught.value.remote_type == error_type

    assert not case.worker.timed_out

    assert_single_dispatch_and_retirement(case)
