from __future__ import annotations

import multiprocessing
import os
import threading

from concurrent.futures import ThreadPoolExecutor

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt

from test_hard_process_isolation import (
    _ProcessScenarioSession,
)

from test_runtime_daemon_timeout_retirement import (
    isolated_server,
)

from test_runtime_process_recovery_capacity_shutdown import (
    drain_recovery,
    recovery_snapshot,
    restore_cleanup,
    wait_until,
)

from test_runtime_process_startup_disposal import (
    release_fixture_resources,
)


def test_late_real_startup_retains_owner_when_recovery_exhausted(
    isolated_server,
    monkeypatch,
) -> None:

    server, _ = isolated_server

    restore_cleanup(server, monkeypatch)

    monkeypatch.setattr(
        server,
        "_session_factory",
        _ProcessScenarioSession,
    )

    monkeypatch.setattr(
        server,
        "hard_worker_process_isolation",
        True,
    )

    monkeypatch.setattr(
        server,
        "worker_process_startup_timeout_seconds",
        1.0,
    )

    monkeypatch.setattr(
        server,
        "worker_process_cancel_grace_seconds",
        0.5,
    )

    # Keep the actual heartbeat recovery lifecycle.
    # Isolate unrelated timestamp and marker operations.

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

    entered = threading.Event()
    release = threading.Event()
    physical_finished = threading.Event()

    captured = []
    observed_pids = []

    worker_type = tt.HardIsolatedRuntimeSessionWorker

    process_type = multiprocessing.get_context(
        "spawn"
    ).Process

    original_start = process_type.start
    original_init = worker_type.__init__
    original_bounded = tt._bounded_operation

    def capture_worker(worker, *args, **kwargs):

        captured.append(worker)

        original_init(worker, *args, **kwargs)

    def slow_start(process):

        entered.set()

        if not release.wait(timeout=15.0):
            raise RuntimeError(
                "Synthetic startup gate was not released"
            )

        original_start(process)

        pid = process.pid

        assert type(pid) is int
        assert pid > 0
        assert pid != os.getpid()

        observed_pids.append(pid)

    def observe_bounded(operation, *args, **kwargs):

        if getattr(operation, "__name__", "") != (
            "start_and_receive"
        ):

            return original_bounded(
                operation, *args, **kwargs
            )

        def observed_operation():

            try:
                return operation()
            finally:
                physical_finished.set()

        return original_bounded(
            observed_operation,
            *args,
            **kwargs,
        )

    monkeypatch.setattr(
        worker_type,
        "__init__",
        capture_worker,
    )

    monkeypatch.setattr(
        process_type,
        "start",
        slow_start,
    )

    monkeypatch.setattr(
        tt,
        "_bounded_operation",
        observe_bounded,
    )

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt,
        "_RECOVERY_SLOTS",
        slots,
    )

    assert slots.acquire(blocking=False)

    held = True
    heartbeat_started = False

    session_id = "late-startup-recovery-exhausted"

    try:

        with ThreadPoolExecutor(max_workers=1) as pool:

            future = pool.submit(
                server.get_session,
                session_id,
            )

            try:

                assert entered.wait(timeout=3.0)

                assert len(captured) == 1

                worker = captured[0]

                with pytest.raises(
                    tt.RuntimeTurnTimeoutError
                ) as caught:

                    future.result(timeout=5.0)

                assert (
                    caught.value.phase
                    == "session_process_startup"
                )

                # The caller returned while the physical
                # start operation is still pending.

                assert not release.is_set()
                assert not physical_finished.is_set()
                assert not observed_pids

                assert session_id not in server.sessions
                assert not worker.usable
                assert not worker.cleanup_complete
                assert not worker.process_resources_released

            finally:

                release.set()

        # The real process starts after the caller
        # has already received a startup timeout.

        assert physical_finished.wait(timeout=15.0)

        assert len(observed_pids) == 1

        pid = observed_pids[0]

        assert worker._process.pid == pid

        assert not worker.usable
        assert session_id not in server.sessions

        # Recovery capacity remains unavailable.
        # Neither process disposal nor successful
        # cleanup may be falsely reported.

        assert not worker.process_resources_released
        assert not worker.cleanup_complete

        # Diagnostic references held by this test
        # do not constitute production ownership.

        with server._retired_process_lock:

            retained = (
                server._retired_process_workers.get(
                    id(worker)
                )
            )

        assert retained is worker, (
            "CP10_RED_LATE_STARTUP_RECOVERY_OWNER_MISSING"
        )

        # Restore recovery capacity. Production heartbeat
        # must complete disposal without a manual close.

        slots.release()
        held = False

        server.start_heartbeat()
        heartbeat_started = True

        wait_until(
            lambda: (
                worker.cleanup_complete
                and recovery_snapshot(server)
                == (set(), set())
            ),
            timeout=10.0,
        )

        outcome = worker.last_termination

        assert outcome is not None
        assert outcome["exit_confirmed"] is True
        assert type(outcome["exitcode"]) is int
        assert outcome["worker_pid"] == pid

        assert worker.process_resources_released
        assert worker._connection.closed
        assert not worker.usable

        assert session_id not in server.sessions
        assert server._chat_queue.empty()

        with pytest.raises(
            ValueError,
            match="^process object is closed$",
        ):

            worker._process.is_alive()

    finally:

        release.set()

        if entered.is_set():

            assert physical_finished.wait(
                timeout=15.0
            ), "Startup teardown could not safely proceed"

        if held:

            slots.release()

        if heartbeat_started:

            server.shutdown_requested.set()

            heartbeat = server._heartbeat_thread

            if heartbeat is not None:

                heartbeat.join(timeout=3.0)

                assert not heartbeat.is_alive()

        # Emergency test-only cleanup.
        # Never count this as successful recovery.

        if recovery_snapshot(server) != (
            set(), set()
        ):

            drain_recovery(server)

        for worker in captured:

            if (
                hasattr(worker, "_process")
                and not worker.cleanup_complete
            ):

                release_fixture_resources(worker)
