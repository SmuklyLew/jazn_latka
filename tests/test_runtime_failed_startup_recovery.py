from __future__ import annotations

import os
import threading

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


def test_failed_real_startup_retains_recovery_owner(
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
        20.0,
    )

    monkeypatch.setattr(
        server,
        "worker_process_cancel_grace_seconds",
        0.5,
    )

    # Keep the real heartbeat recovery path.
    # Isolate unrelated marker and time operations.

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

    captured = []
    observed_pids = []

    original_receive = (
        tt.HardIsolatedRuntimeSessionWorker._recv_message
    )

    def reject_startup(worker, *, error_code):

        captured.append(worker)

        reply = original_receive(
            worker,
            error_code=error_code,
        )

        assert reply["kind"] == "ready"

        pid = reply["pid"]

        assert type(pid) is int
        assert pid > 0
        assert pid != os.getpid()
        assert worker._process.pid == pid

        observed_pids.append(pid)

        # The real process was started.
        # Reject only the startup response.

        return {
            **reply,
            "kind": "invalid_startup_response",
        }

    monkeypatch.setattr(
        tt.HardIsolatedRuntimeSessionWorker,
        "_recv_message",
        reject_startup,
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

    session_id = "failed-startup-recovery"

    try:

        with pytest.raises(
            tt.RuntimeWorkerProcessError
        ) as caught:

            server.get_session(session_id)

        assert caught.value.error_code == (
            "runtime_worker_process_startup_failed"
        )

        assert len(captured) == 1
        assert len(observed_pids) == 1

        worker = captured[0]
        pid = observed_pids[0]

        # A failed startup must never become
        # an accepted active session.

        assert session_id not in server.sessions
        assert not worker.usable
        assert not worker.process_resources_released
        assert not worker.cleanup_complete

        # The test holds a diagnostic reference,
        # but that is not production ownership.

        with server._retired_process_lock:

            retained = (
                server._retired_process_workers.get(
                    id(worker)
                )
            )

        assert retained is worker, (
            "CP10_RED_FAILED_STARTUP_RECOVERY_OWNER_MISSING"
        )

        # Restore recovery capacity.
        # Do not manually retire or close the worker.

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

        with pytest.raises(
            ValueError,
            match="^process object is closed$",
        ):
            worker._process.is_alive()

        assert server._chat_queue.empty()

    finally:

        if held:
            slots.release()

        if heartbeat_started:

            server.shutdown_requested.set()

            heartbeat = server._heartbeat_thread

            if heartbeat is not None:
                heartbeat.join(timeout=3.0)

                assert not heartbeat.is_alive()

        # Emergency test-only teardown.
        # Never count this as successful recovery.

        if recovery_snapshot(server) != (
            set(), set()
        ):
            drain_recovery(server)

        for worker in captured:

            if not worker.cleanup_complete:
                release_fixture_resources(worker)
