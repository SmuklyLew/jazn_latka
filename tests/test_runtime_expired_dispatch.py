from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "worker_kind, local_budget, entry_time, lock_time",
    [
        ("thread", 10.0, 1010.0, 1010.0),
        ("thread", 10.0, 1000.0, 1010.0),
        ("thread", 2.0, 1000.0, 1002.0),
        ("process", 10.0, 1010.0, 1010.0),
        ("process", 10.0, 1000.0, 1010.0),
        ("process", 2.0, 1000.0, 1002.0),
        ("process", 10.0, 1000.0, 1009.5),
    ],
    ids=[
        "thread_expired_before_lock",
        "thread_expired_during_lock",
        "thread_shorter_local_deadline",
        "process_expired_before_lock",
        "process_expired_during_lock",
        "process_shorter_local_deadline",
        "process_only_finalization_reserve_remains",
    ],
)
def test_expired_budget_is_not_dispatched(
    worker_kind: str,
    local_budget: float,
    entry_time: float,
    lock_time: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    fake_time = SimpleNamespace(
        monotonic=lambda: clock[0],
        sleep=lambda seconds: pytest.fail(
            "Expired undispatched turn entered wait loop"
        ),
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
        request_id="cp10-a4-request",
        session_id="cp10-a4-session",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    class DelayedLock:
        def __enter__(self):
            clock[0] = max(clock[0], lock_time)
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
        pytest.fail(
            f"{worker_kind} dispatched an expired "
            "execution budget"
        )

    clock[0] = entry_time

    if worker_kind == "thread":
        worker = object.__new__(tt.RuntimeSessionWorker)

        # Deliberately inject test doubles into a constructor-free worker.
        setattr(worker, "_lifecycle_lock", DelayedLock())
        worker._closed = False
        worker._timed_out = False
        worker._timeout_seconds = local_budget
        worker._command = "cp10-a4-thread"

        setattr(worker, "_requests", SimpleNamespace(
            put=unexpected_dispatch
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
                timeout_seconds=local_budget,
            )

        operation = thread_operation

    else:
        worker = object.__new__(
            tt.HardIsolatedRuntimeSessionWorker
        )

        worker._config = SimpleNamespace(
            audit_db_path=None
        )
        worker._session_id = context.session_id
        worker._private_scope = None
        worker._timeout_seconds = local_budget
        worker._cancel_grace_seconds = 0.5
        worker._command = "cp10-a4-process"
        setattr(worker, "_turn_lock", DelayedLock())
        setattr(worker, "_cancel_event", threading.Event())
        worker._closed = False
        worker._timed_out = False

        # An expired request must not clear cancellation
        # belonging to the existing process lifecycle.
        worker._cancel_event.set()

        setattr(worker, "_connection", SimpleNamespace(
            send=unexpected_dispatch,
            poll=lambda *args: False,
        ))

        setattr(worker, "_process", SimpleNamespace(
            is_alive=lambda: True,
            pid=12345,
            exitcode=None,
        ))

        worker.worker_pid = 12345

        worker.state = SimpleNamespace(
            session_id=context.session_id
        )

        worker.last_turn_context = None

        def unexpected_termination(**kwargs):
            terminated.append(kwargs)
            pytest.fail(
                "Undispatched request retired a worker"
            )

        worker._terminate_child = unexpected_termination

        def process_operation():
            assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            return worker.process_user_text(
                "deadline regression",
                _turn_context=context,
                _timeout_seconds_override=local_budget,
            )

        operation = process_operation

    with pytest.raises(tt.RuntimeTurnTimeoutError):
        operation()

    assert not dispatched
    assert not terminated
    assert not worker._timed_out
    assert not worker._closed
    assert context.deadline_monotonic == 1010.0

    if worker_kind == "process":
        assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
        assert worker._cancel_event.is_set()
