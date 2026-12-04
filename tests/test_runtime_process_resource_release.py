import multiprocessing
import threading
from unittest.mock import Mock

from latka_jazn.core.turn_timeout import (
    HardIsolatedRuntimeSessionWorker,
)


def test_close_releases_already_exited_process_resources():
    """An exited worker must release its process resources."""

    process = Mock()
    process.pid = 12345
    process.exitcode = 0
    process.is_alive.return_value = False

    connection = Mock()

    worker = object.__new__(
        HardIsolatedRuntimeSessionWorker
    )

    worker._closed = False
    worker._timed_out = True
    worker._turn_lock = threading.Lock()
    worker._termination_lock = threading.Lock()
    worker._cancel_grace_seconds = 0.2
    worker._startup_authority = None
    worker.last_turn_context = None
    worker.last_termination = None
    worker.hard_termination_count = 0
    worker._cancel_event = multiprocessing.get_context("spawn").Event()

    setattr(worker, "_process", process)
    setattr(worker, "_connection", connection)

    worker.close(discard=True)

    assert not worker.usable

    connection.close.assert_called_once()
    process.terminate.assert_not_called()
    process.kill.assert_not_called()

    assert process.close.call_count == 1, (
        "CP10_RED_PROCESS_RESOURCES_NOT_RELEASED"
    )
