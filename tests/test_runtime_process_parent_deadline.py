from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from latka_jazn.core import turn_execution as te
from latka_jazn.core import turn_timeout as tt


@pytest.mark.parametrize(
    "local_budget, effective_budget",
    [
        (20.0, 10.0),
        (2.0, 2.0),
    ],
    ids=[
        "parent_deadline",
        "shorter_local_deadline",
    ],
)
def test_process_parent_wait_does_not_restart_budget_after_ipc(
    local_budget: float,
    effective_budget: float,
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
    waits = []
    dispatched = []
    remaining_at_dispatch = 0.0078125

    expected_deadline = clock[0] + effective_budget

    def fake_sleep(seconds):
        waits.append(
            (seconds, expected_deadline - clock[0])
        )
        clock[0] += seconds

    fake_time = SimpleNamespace(
        monotonic=lambda: clock[0],
        sleep=fake_sleep,
    )

    monkeypatch.setattr(te, "time", fake_time)
    monkeypatch.setattr(tt, "time", fake_time)

    # This test covers deadline arithmetic, not private scope.
    monkeypatch.setattr(
        tt,
        "_verify_worker_private_scope",
        lambda *args, **kwargs: None,
    )

    parent = te.TurnExecutionContext.create(
        request_id="cp10-2-a3-2-request",
        session_id="cp10-2-a3-2-session",
        timeout_seconds=10.0,
    )

    assert parent.deadline_monotonic == 1010.0

    class Connection:
        def send(self, message):
            dispatched.append(dict(message))

            # Deterministic simulated IPC dispatch delay.
            clock[0] = (
                expected_deadline - remaining_at_dispatch
            )

        def poll(self, timeout=0):
            return bool(waits)

        def recv(self):
            return {
                "kind": "result",
                "lineage": dispatched[0]["lineage"],
                "turn_telemetry": {key: dispatched[0][key] for key in ("request_id", "session_id", "turn_id", "trace_id")},
                "pid": 12345,
                "result": {"ok": True},
            }

    # Exercise the actual parent method without spawning a child.
    worker = object.__new__(
        tt.HardIsolatedRuntimeSessionWorker
    )

    worker._config = SimpleNamespace(audit_db_path=None)
    worker._session_id = parent.session_id
    worker._private_scope = None
    worker._timeout_seconds = local_budget
    worker._cancel_grace_seconds = 0.5
    worker._command = "cp10-2-a3-2"
    worker._turn_lock = threading.Lock()
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_cancel_event", threading.Event())
    worker._closed = False
    worker._timed_out = False
    setattr(worker, "_connection", Connection())

    setattr(worker, "_process", SimpleNamespace(
        is_alive=lambda: True,
        pid=12345,
        exitcode=None,
    ))

    worker.worker_pid = 12345
    worker._worker_id = "fixture-worker"
    worker._sequence = 0
    worker.state = SimpleNamespace(
        session_id=parent.session_id
    )
    worker.last_turn_context = None

    result = worker.process_user_text(
        "Zwykla rozmowa",
        _turn_context=parent,
        _timeout_seconds_override=local_budget,
    )

    assert result["ok"] is True
    assert len(dispatched) == 1
    assert dispatched[0]["request_id"] == parent.request_id
    assert dispatched[0]["turn_id"] == parent.turn_id
    assert dispatched[0]["trace_id"] == parent.trace_id
    assert parent.deadline_monotonic == 1010.0

    assert len(waits) == 1

    requested_sleep, remaining = waits[0]

    assert remaining == remaining_at_dispatch

    assert 0 < requested_sleep <= remaining, (
        f"Parent worker requested {requested_sleep}s "
        f"with only {remaining}s remaining"
    )

    # A.3.3: preserve the finalization reserve in IPC.
    reserve = min(
        worker._cancel_grace_seconds,
        max(0.001, effective_budget * 0.10),
    )
    expected_child_deadline = expected_deadline - reserve

    assert "deadline_monotonic" in dispatched[0], (
        "IPC message lacks an absolute child deadline"
    )
    assert dispatched[0]["deadline_monotonic"] == pytest.approx(
        expected_child_deadline, rel=0, abs=1e-9
    )
