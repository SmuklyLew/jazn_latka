from __future__ import annotations

import gc
import threading
import time
import weakref
from typing import Any
from unittest.mock import Mock

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt

from test_runtime_daemon_timeout_retirement import (
    isolated_server,
)


class SyntheticProcess:
    """No operating-system process or signal is involved."""

    def __init__(self) -> None:
        self.pid = 12345
        self.exitcode: int | None = None
        self.closed = False
        self.terminate_calls = 0
        self.kill_calls = 0

    def is_alive(self) -> bool:
        if self.closed:
            raise ValueError("Process object is closed")
        return self.exitcode is None

    def join(self, timeout: float | None = None) -> None:
        pass

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.exitcode = 1

    def kill(self) -> None:
        self.kill_calls += 1
        self.exitcode = 1

    def close(self) -> None:
        if self.is_alive():
            raise ValueError("Cannot close a running process")
        self.closed = True


def test_retired_process_retains_recovery_owner(
    isolated_server,
    monkeypatch,
) -> None:
    server, _ = isolated_server

    # Restore real cleanup instead of the fixture's
    # recording-only retirement seam.
    monkeypatch.setattr(
        server,
        "_close_session_worker_async",
        daemon.JaznDaemonServer
        ._close_session_worker_async.__get__(server),
    )

    threads: list[threading.Thread] = []

    class CapturedThreading:
        def __getattr__(self, name: str) -> Any:
            return getattr(threading, name)

        def Thread(
            self, *args: Any, **kwargs: Any
        ) -> threading.Thread:
            thread = threading.Thread(*args, **kwargs)

            if kwargs.get("name") == (
                "jazn-retired-session-worker-close"
            ):
                threads.append(thread)

            return thread

    # Patch the daemon's module reference only.
    # Do not replace threading globally.
    monkeypatch.setattr(
        daemon,
        "threading",
        CapturedThreading(),
    )

    slots = threading.BoundedSemaphore(1)
    assert slots.acquire(blocking=False)

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        slots,
    )

    process = SyntheticProcess()
    connection = Mock()

    worker = object.__new__(
        tt.HardIsolatedRuntimeSessionWorker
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
    worker.worker_pid = process.pid

    setattr(worker, "_cancel_event", threading.Event())
    setattr(worker, "_process", process)
    setattr(worker, "_connection", connection)

    session_id = "cp10-red-retired-process"

    with server._sessions_lock:
        server.sessions[session_id] = worker
        server._session_last_used_monotonic[
            session_id
        ] = time.monotonic()

    process_ref = weakref.ref(process)

    try:
        # Exercise the actual daemon retirement path.
        server._retire_session_worker(worker)

        assert threads, "Retirement cleanup was not submitted"

        for thread in threads:
            thread.join(timeout=3.0)
            assert not thread.is_alive(), (
                "Retirement cleanup did not return"
            )

        assert session_id not in server.sessions
        assert not worker.usable

        assert process.is_alive()
        assert process.terminate_calls == 0
        assert process.kill_calls == 0
        assert not process.closed

        assert worker.last_termination is not None
        assert not worker.last_termination[
            "exit_confirmed"
        ]

        connection.close.assert_called_once()

        # Remove test-owned strong references. A live
        # retired process must remain owned by recovery.
        del worker
        del process

        gc.collect()

        assert process_ref() is not None, (
            "CP10_RED_RETIRED_PROCESS_OWNER_LOST"
        )

    finally:
        slots.release()
