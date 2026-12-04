from __future__ import annotations

import queue
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


def test_thread_worker_wait_respects_parent_deadline(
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
    fake_time = SimpleNamespace(monotonic=lambda: clock[0])

    monkeypatch.setattr(te, "time", fake_time)
    monkeypatch.setattr(tt, "time", fake_time)

    context = te.TurnExecutionContext.create(
        request_id="cp10-2-a3-request",
        session_id="cp10-2-a3-session",
        timeout_seconds=10.0,
    )

    assert context.deadline_monotonic == 1010.0

    waits = []
    dispatched = []

    class ResponseQueue:
        def get_nowait(self):
            raise queue.Empty

        def get(self, *, timeout):
            waits.append(timeout)
            return "ok", {"ok": True}

    response_queue = ResponseQueue()

    class RequestQueue:
        def put(self, item):
            dispatched.append(item)

            # Simulate time consumed during dispatch.
            clock[0] = 1009.875

    monkeypatch.setattr(
        tt,
        "queue",
        SimpleNamespace(
            Queue=lambda **kwargs: response_queue,
            Empty=queue.Empty,
        ),
    )

    # No constructor, runtime session or real worker thread.
    worker = object.__new__(tt.RuntimeSessionWorker)
    worker._lifecycle_lock = threading.Lock()
    worker._closed = False
    worker._timed_out = False
    worker._timeout_seconds = 10.0
    worker._command = "cp10-2-a3"
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_requests", RequestQueue())

    result = worker._call(
        "process_user_text",
        {},
        turn_context=context,
        timeout_seconds=10.0,
    )

    assert result == {"ok": True}
    assert len(dispatched) == 1
    assert context.deadline_monotonic == 1010.0
    assert context.remaining_seconds() == 0.125
    assert len(waits) == 1

    assert 0 < waits[0] <= context.remaining_seconds(), (
        f"Worker waited {waits[0]}s with only "
        f"{context.remaining_seconds()}s remaining"
    )
