from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
@pytest.mark.parametrize(
    "expiry",
    ["before_lock", "during_lock"],
)
def test_undispatched_timeout_has_distinct_phase(
    route,
    expiry,
    monkeypatch,
):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "turn_timeout.py"
    )

    assert Path(tt.__file__).resolve() == expected_source

    clock = [1000.0]
    dispatched = []
    terminated = []
    lock_entries = []

    for key in (
        "JAZN_RUNTIME_TURN_TIMEOUT_SECONDS",
        "JAZN_TURN_TIMEOUT",
        "JAZN_DEEP_RECALL_TURN_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    def unexpected_sleep(seconds):
        pytest.fail("Undispatched turn entered wait loop")

    fake_time = SimpleNamespace(
        monotonic=lambda: clock[0],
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
        request_id="cp10-a611-request",
        session_id="cp10-a611-session",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    class ControlledLock:
        def __enter__(self):
            lock_entries.append(True)
            if expiry == "during_lock":
                clock[0] = 1010.0
            return self

        def __exit__(self, *args):
            return False

        def acquire(self, *, timeout):
            assert 0.0 <= timeout
            self.__enter__()
            return True

        def release(self):
            self.__exit__(None, None, None)

    def unexpected_dispatch(message):
        dispatched.append(message)
        pytest.fail("Expired request reached dispatch")

    def unexpected_termination(**kwargs):
        terminated.append(kwargs)
        pytest.fail("Undispatched turn terminated a worker")

    if route == "thread":
        worker = object.__new__(
            tt.RuntimeSessionWorker
        )

        # Deliberately inject test doubles into a constructor-free worker.
        setattr(worker, "_lifecycle_lock", ControlledLock())
        worker._closed = False
        worker._timed_out = False
        worker._timeout_seconds = 10.0
        worker._command = "cp10-a611-thread"

        setattr(worker, "_thread", SimpleNamespace(
            is_alive=lambda: True,
        ))

        setattr(worker, "_requests", SimpleNamespace(
            put=unexpected_dispatch,
        ))

        def thread_operation():
            assert isinstance(worker, tt.RuntimeSessionWorker)
            return worker._call(
                "process_user_text",
                {
                    "user_text": "deadline regression",
                    "_turn_context": context,
                },
                turn_context=context,
                timeout_seconds=10.0,
            )

        operation = thread_operation

    else:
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
        worker._command = "cp10-a611-process"
        setattr(worker, "_turn_lock", ControlledLock())
        worker._closed = False
        worker._timed_out = False
        setattr(worker, "_cancel_event", threading.Event())
        worker._cancel_event.set()

        setattr(worker, "_process", SimpleNamespace(
            is_alive=lambda: True,
            pid=12345,
            exitcode=None,
        ))

        setattr(worker, "_connection", SimpleNamespace(
            send=unexpected_dispatch,
            poll=lambda *args: False,
        ))

        worker._terminate_child = unexpected_termination
        worker.worker_pid = 12345
        worker.last_turn_context = None

        worker.state = SimpleNamespace(
            session_id=context.session_id,
        )

        def process_operation():
            assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            return worker.process_user_text(
                "deadline regression",
                _turn_context=context,
                _timeout_seconds_override=10.0,
            )

        operation = process_operation

    if expiry == "before_lock":
        clock[0] = 1010.0

    with pytest.raises(
        tt.RuntimeTurnTimeoutError
    ) as caught:
        operation()

    # Existing execution-safety invariants.
    assert not dispatched
    assert not terminated
    assert not worker._timed_out
    assert not worker._closed
    assert worker.usable
    assert context.cancelled
    assert not context.can_continue()
    assert context.deadline_monotonic == 1010.0

    if expiry == "before_lock":
        assert not lock_entries
    else:
        assert len(lock_entries) == 1

    if route == "process":
        assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
        assert worker._cancel_event.is_set()
        assert worker.last_turn_context is None

    # A.6.1.1: preserve the actual timeout phase.
    assert caught.value.phase == "worker_dispatch"


def test_unclassified_timeout_preserves_legacy_phase():
    error = tt.RuntimeTurnTimeoutError(
        command="cp10-a611-legacy",
        timeout_seconds=10.0,
    )

    assert error.phase == "runtime_turn"
    assert isinstance(error, TimeoutError)
