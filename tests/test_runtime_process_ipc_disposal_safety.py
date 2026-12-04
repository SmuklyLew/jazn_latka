from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from latka_jazn.core import turn_timeout as tt

from test_runtime_retired_process_ownership import (
    SyntheticProcess,
)

from test_runtime_process_recovery_concurrency import (
    build_worker,
)


def test_connection_disposal_waits_for_physical_ipc_completion(
    monkeypatch,
) -> None:

    process = SyntheticProcess()

    worker, connection = build_worker(process)

    worker._timed_out = False

    entered = threading.Event()
    release = threading.Event()

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        threading.BoundedSemaphore(2),
    )

    def exchange() -> None:
        entered.set()

        if not release.wait(timeout=15.0):
            raise RuntimeError(
                "Synthetic IPC operation was not released"
            )

    try:
        # The waiting caller expires, but the physical
        # operation remains inside the IPC activity fence.
        with pytest.raises(tt._OperationExpired):
            tt._bounded_operation(
                lambda: worker._run_ipc_operation(exchange),
                time.monotonic() + 1.0,
                slots=slots,
            )

        assert entered.is_set()

        unexpected_permit = slots.acquire(
            blocking=False,
        )

        if unexpected_permit:
            slots.release()

        assert not unexpected_permit

        # Independently confirm the synthetic child's
        # exit while its parent-side IPC is still active.
        process.exitcode = 0

        worker._timed_out = True

        worker.close(discard=True)

        assert not worker.usable

        assert worker.last_termination is not None

        assert worker.last_termination[
            "exit_confirmed"
        ] is True

        assert not worker.process_resources_released
        assert not worker.cleanup_complete
        assert not process.closed

        # Ordinary connection disposal must not overlap
        # a physical operation that still owns the channel.
        assert (
            connection.close.call_count == 0
        ), "CP10_RED_CONNECTION_CLOSED_DURING_PHYSICAL_IPC"

    finally:
        release.set()

        acquired = slots.acquire(timeout=5.0)

        assert acquired, (
            "Physical IPC operation failed to finish"
        )

        slots.release()

        worker.close(discard=True)

    assert connection.close.call_count == 1
    assert worker.process_resources_released
    assert worker.cleanup_complete
    assert process.closed


def test_blocked_connection_close_does_not_hold_cleanup_caller(
    monkeypatch,
) -> None:

    process = SyntheticProcess()
    process.exitcode = 0

    worker, connection = build_worker(process)

    entered = threading.Event()
    release = threading.Event()
    physically_finished = threading.Event()
    caller_finished = threading.Event()

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        threading.BoundedSemaphore(2),
    )

    def blocked_close() -> None:
        entered.set()

        try:
            if not release.wait(timeout=15.0):
                raise RuntimeError(
                    "Synthetic connection close was not released"
                )
        finally:
            physically_finished.set()

    connection.close.side_effect = blocked_close

    def close_worker() -> None:
        try:
            worker.close(discard=True)
        finally:
            caller_finished.set()

    with ThreadPoolExecutor(max_workers=1) as pool:

        future = pool.submit(close_worker)

        try:
            assert entered.wait(timeout=5.0), (
                "Cleanup did not reach connection disposal"
            )

            # The physical close is deliberately held.
            # The caller must not wait without a bound.
            assert caller_finished.wait(
                timeout=4.0
            ), "CP10_RED_CONNECTION_CLOSE_BLOCKS_CLEANUP_CALLER"

            future.result(timeout=1.0)

            assert not physically_finished.is_set()
            assert not worker.cleanup_complete
            assert not worker.usable

        finally:
            release.set()

            future.result(timeout=5.0)

            assert physically_finished.wait(
                timeout=5.0
            )

    # Allow bounded recovery to observe completion
    # without issuing another physical connection close.
    deadline = time.monotonic() + 5.0

    while not worker.cleanup_complete:
        worker.close(discard=True)

        if time.monotonic() >= deadline:
            pytest.fail(
                "Cleanup did not settle after physical close"
            )

        if not worker.cleanup_complete:
            time.sleep(0.01)

    assert connection.close.call_count == 1
    assert worker.process_resources_released
    assert process.closed
