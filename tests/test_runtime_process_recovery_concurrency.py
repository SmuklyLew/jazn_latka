from __future__ import annotations

import threading
from unittest.mock import Mock

from latka_jazn.core import turn_timeout as tt

from test_runtime_retired_process_ownership import (
    SyntheticProcess,
)


def build_worker(
    process: SyntheticProcess,
) -> tuple[tt.HardIsolatedRuntimeSessionWorker, Mock]:

    connection = Mock()

    worker = object.__new__(
        tt.HardIsolatedRuntimeSessionWorker
    )

    worker._closed = False
    worker._timed_out = True
    worker._turn_lock = threading.Lock()
    worker._termination_lock = threading.Lock()
    worker._cancel_grace_seconds = 0.5
    worker._startup_authority = None
    worker.last_turn_context = None
    worker.last_termination = None
    worker.hard_termination_count = 0
    worker.worker_pid = process.pid

    setattr(worker, "_cancel_event", threading.Event())
    setattr(worker, "_process", process)
    setattr(worker, "_connection", connection)

    return worker, connection


def test_late_termination_evidence_is_not_downgraded(
    monkeypatch,
) -> None:

    entered = threading.Event()
    release = threading.Event()

    class DelayedProcess(SyntheticProcess):
        def terminate(self) -> None:
            entered.set()

            if not release.wait(timeout=10.0):
                raise RuntimeError(
                    "Synthetic termination was not released"
                )

            super().terminate()

    process = DelayedProcess()
    worker, _ = build_worker(process)

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        slots,
    )

    held = False

    try:
        # The physical termination operation starts,
        # but cannot finish before the caller's deadline.
        initial = worker._terminate_child(
            reason="synthetic_late_termination",
        )

        assert entered.is_set()
        assert not initial["exit_confirmed"]
        assert not worker.usable

        # A caller timeout must not replenish the
        # physical operation's recovery permit.
        unexpected_permit = slots.acquire(
            blocking=False,
        )

        if unexpected_permit:
            slots.release()

        assert not unexpected_permit

        # Allow the original operation to finish.
        release.set()

        # Acquiring its permit establishes that the
        # physical operation has completed.
        held = slots.acquire(timeout=5.0)

        assert held, (
            "Original recovery operation did not finish"
        )

        confirmed = worker.last_termination

        assert confirmed is not None
        assert confirmed["exit_confirmed"] is True
        assert confirmed["exitcode"] == 1

        assert process.terminate_calls == 1
        assert process.kill_calls == 0

        # Recovery capacity remains unavailable.
        # A duplicate attempt must not erase the
        # already-confirmed terminal process evidence.
        repeated = worker._terminate_child(
            reason="synthetic_duplicate_recovery",
        )

        latest = worker.last_termination

        assert (
            latest is not None
            and latest["exit_confirmed"] is True
            and latest["exitcode"] == 1
            and repeated["exit_confirmed"] is True
            and repeated["exitcode"] == 1
        ), "CP10_RED_CONFIRMED_EXIT_EVIDENCE_DOWNGRADED"

        assert process.terminate_calls == 1
        assert process.kill_calls == 0
        assert not worker.usable

    finally:
        release.set()

        if held:
            slots.release()
        elif slots.acquire(timeout=5.0):
            slots.release()


def test_repeated_close_releases_process_only_once() -> None:

    class StrictProcess(SyntheticProcess):
        def __init__(self) -> None:
            super().__init__()
            self.exitcode = 0
            self.close_calls = 0

        def close(self) -> None:
            self.close_calls += 1
            super().close()

    process = StrictProcess()
    worker, _ = build_worker(process)

    worker.close(discard=True)

    # Repeated cleanup must remain safe even after
    # the process object has been explicitly closed.
    worker.close(discard=True)

    assert not worker.usable
    assert process.terminate_calls == 0
    assert process.kill_calls == 0

    assert (
        process.closed
        and process.close_calls == 1
    ), "CP10_RED_PROCESS_CLOSE_NOT_IDEMPOTENT"
