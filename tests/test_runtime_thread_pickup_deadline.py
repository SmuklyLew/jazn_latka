from __future__ import annotations

import queue
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "local_budget, pickup_at, cancel_before_pickup, allowed",
    [
        (20.0, 1009.5, False, True),
        (20.0, 1010.0, False, False),
        (20.0, 1010.5, False, False),
        (2.0, 1001.5, False, True),
        (2.0, 1002.0, False, False),
        (2.0, 1002.5, False, False),
        (10.0, 1001.0, True, False),
    ],
    ids=[
        "active_parent_budget",
        "exact_parent_deadline",
        "expired_parent_deadline",
        "active_shorter_local_budget",
        "exact_shorter_local_deadline",
        "expired_shorter_local_deadline",
        "cancelled_after_dispatch",
    ],
)
def test_thread_pickup_respects_execution_authority(
    local_budget: float,
    pickup_at: float,
    cancel_before_pickup: bool,
    allowed: bool,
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
    observed = []
    pickups = []

    fake_time = SimpleNamespace(
        monotonic=lambda: clock[0]
    )

    monkeypatch.setattr(te, "time", fake_time)
    monkeypatch.setattr(tt, "time", fake_time)

    monkeypatch.setattr(
        tt,
        "_persist_turn_audit_async",
        lambda *args, **kwargs: None,
    )

    context = te.TurnExecutionContext.create(
        request_id="cp10-a42-request",
        session_id="cp10-a42-session",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    def execute(user_text, *, _turn_context, **kwargs):
        observed.append(
            (
                user_text,
                _turn_context,
                clock[0],
            )
        )
        return {"ok": True}

    session = SimpleNamespace(
        state=SimpleNamespace(
            session_id=context.session_id
        ),
        process_user_text=execute,
    )

    # No constructor, real worker thread or runtime session.
    worker = object.__new__(tt.RuntimeSessionWorker)

    worker._session_factory = (
        lambda *args, **kwargs: session
    )
    worker._config = SimpleNamespace(audit_db_path=None)
    worker._session_id = context.session_id
    worker._no_carryover = True
    worker._source_client = "test"
    worker._command = "cp10-a42"
    worker._timeout_seconds = local_budget
    worker._startup_cancelled = threading.Event()
    worker._startup_parent_context = None
    worker._startup_deadline = None
    worker._lifecycle_lock = threading.Lock()
    worker._closed = False
    worker._timed_out = False
    worker._ready = queue.Queue(maxsize=1)
    worker.state = session.state
    worker.last_turn_context = context

    queued = queue.Queue()

    # Real queue storage, nonblocking pickup in this test.
    # An unexpected additional get fails rather than hanging.
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_requests", SimpleNamespace(
        put=queued.put,
        get=queued.get_nowait,
    ))

    def simulate_pickup():
        if pickups:
            return

        assert queued.qsize() == 1

        # The request is already dispatched and the
        # lifecycle lock has been released.
        assert not worker._lifecycle_lock.locked()

        clock[0] = pickup_at

        if cancel_before_pickup:
            context.cancel(
                reason="deterministic test cancellation",
                error_code="execution_timeout",
            )

        pickups.append(clock[0])

        # Bound the simulated worker lifecycle.
        queued.put(("close", False, None))

        # Run the actual consumer in the test thread.
        worker._run()

    result = None
    error = None

    try:
        result = worker._call(
            "process_user_text",
            {
                "user_text": "deadline regression",
                "_turn_context": context,
            },
            heartbeat_callback=simulate_pickup,
            turn_context=context,
            timeout_seconds=local_budget,
        )
    except tt.RuntimeTurnTimeoutError as exc:
        error = exc

    assert pickups == [pickup_at]

    startup_status, startup_state = (
        worker._ready.get_nowait()
    )

    assert startup_status == "ok"
    assert startup_state is session.state
    assert queued.empty()

    if allowed:
        assert error is None
        assert result == {"ok": True}
        assert observed == [
            ("deadline regression", context, pickup_at)
        ]
    else:
        assert not observed, (
            "Expired or cancelled queued request "
            "entered session execution"
        )
        assert isinstance(error, tt.RuntimeTurnTimeoutError)
        assert result is None

    assert context.deadline_monotonic <= 1010.0
