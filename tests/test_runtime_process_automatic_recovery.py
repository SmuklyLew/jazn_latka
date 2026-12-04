from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt

from test_runtime_daemon_timeout_retirement import (
    isolated_server,
)

from test_runtime_retired_process_ownership import (
    SyntheticProcess,
)

from test_runtime_process_recovery_concurrency import (
    build_worker,
)


class ObservedProcess(SyntheticProcess):
    """Observe resource disposal without real OS signals."""

    def __init__(self) -> None:
        super().__init__()
        self.resources_released = threading.Event()
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        super().close()
        self.resources_released.set()


def test_retired_process_recovers_after_capacity_returns(
    isolated_server,
    monkeypatch,
) -> None:
    server, _ = isolated_server

    monkeypatch.setattr(
        server,
        "_close_session_worker_async",
        daemon.JaznDaemonServer
        ._close_session_worker_async.__get__(server),
    )

    process = ObservedProcess()
    worker, connection = build_worker(process)

    initial_cleanup = threading.Event()

    connection.close.side_effect = (
        initial_cleanup.set
    )

    slots = threading.BoundedSemaphore(1)

    assert slots.acquire(blocking=False)

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        slots,
    )

    # Exercise the existing heartbeat lifecycle, but
    # isolate marker publication and time refresh.
    monkeypatch.setattr(
        server,
        "refresh_timestamp_contract",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        server,
        "write_marker",
        lambda *args, **kwargs: {
            "last_heartbeat_at_utc":
                "2026-12-04T00:00:00+00:00",
        },
    )

    monkeypatch.setattr(
        daemon,
        "_emit_visible_daemon_event",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        server,
        "heartbeat_interval",
        0.05,
    )

    session_id = "cp10-red-auto-recovery"

    with server._sessions_lock:
        server.sessions[session_id] = worker

        server._session_last_used_monotonic[
            session_id
        ] = time.monotonic()

    held = True
    heartbeat_started = False

    try:
        server._retire_session_worker(worker)

        assert initial_cleanup.wait(timeout=5.0), (
            "Initial cleanup did not reach IPC disposal"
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

        # Restore capacity without manually calling
        # close(), terminate(), kill(), or recovery.
        slots.release()
        held = False

        server.start_heartbeat()
        heartbeat_started = True

        assert process.resources_released.wait(
            timeout=5.0
        ), "CP10_RED_AUTOMATIC_RECOVERY_MISSING"

        assert process.closed
        assert process.exitcode is not None
        assert process.close_calls == 1

        assert process.terminate_calls == 1
        assert process.kill_calls == 0

        assert session_id not in server.sessions
        assert not worker.usable

        assert server._chat_queue.empty()

    finally:
        if held:
            slots.release()

        if heartbeat_started:
            server.shutdown_requested.set()

            heartbeat = server._heartbeat_thread

            if heartbeat is not None:
                heartbeat.join(timeout=3.0)

                assert not heartbeat.is_alive(), (
                    "Synthetic heartbeat did not stop"
                )


def test_concurrent_close_releases_process_only_once() -> None:

    process = ObservedProcess()
    process.exitcode = 0

    worker, _ = build_worker(process)

    callers = threading.Barrier(2)

    def invoke_close() -> None:
        callers.wait(timeout=3.0)
        worker.close(discard=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(invoke_close)
        second = pool.submit(invoke_close)

        first.result(timeout=5.0)
        second.result(timeout=5.0)

    assert not worker.usable
    assert process.terminate_calls == 0
    assert process.kill_calls == 0

    assert (
        process.closed
        and process.close_calls == 1
    ), "CP10_RED_CONCURRENT_CLOSE_NOT_SAFE"
