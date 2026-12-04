from __future__ import annotations

import threading
import time
from unittest.mock import Mock

import pytest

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


def restore_cleanup(server, monkeypatch) -> None:

    monkeypatch.setattr(
        server,
        "_close_session_worker_async",
        daemon.JaznDaemonServer
        ._close_session_worker_async.__get__(server),
    )


def recovery_snapshot(server) -> tuple[set[int], set[int]]:

    with server._retired_process_lock:
        return (
            set(server._retired_process_workers),
            set(server._retired_process_inflight),
        )


def wait_until(predicate, *, timeout: float = 10.0) -> None:

    deadline = time.monotonic() + timeout

    while not predicate():

        remaining = deadline - time.monotonic()

        if remaining <= 0:
            pytest.fail(
                "Recovery did not settle within the test budget"
            )

        time.sleep(min(0.01, remaining))


def drain_recovery(server) -> None:

    def settled() -> bool:
        server._retry_retired_process_cleanup()
        return recovery_snapshot(server) == (set(), set())

    wait_until(settled, timeout=15.0)


def insert_session(server, name, worker) -> None:

    with server._sessions_lock:
        assert name not in server.sessions

        server.sessions[name] = worker

        server._session_last_used_monotonic[name] = (
            time.monotonic()
        )


def assert_complete(worker, process, connection) -> None:

    assert not worker.usable
    assert worker.cleanup_complete
    assert worker.process_resources_released

    assert worker.last_termination is not None
    assert worker.last_termination["exit_confirmed"] is True

    assert worker.last_termination["exitcode"] is not None
    assert process.closed

    connection.close.assert_called_once()


def test_recovery_capacity_rejects_admission_until_released(
    isolated_server,
    monkeypatch,
) -> None:

    server, _ = isolated_server

    restore_cleanup(server, monkeypatch)

    monkeypatch.setattr(server, "max_sessions", 1)

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt, "_RECOVERY_SLOTS", slots,
    )

    monkeypatch.setattr(
        tt, "_IPC_SLOTS", threading.BoundedSemaphore(2),
    )

    assert slots.acquire(blocking=False)

    held = True
    pairs = []

    for index in range(3):

        process = SyntheticProcess()
        process.pid = 12345 + index

        worker, connection = build_worker(process)

        pairs.append(
            (worker, process, connection)
        )

    # Inject a standalone test factory. The real
    # daemon admission and retirement paths remain intact.
    monkeypatch.setattr(
        server,
        "_session_factory",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        server,
        "hard_worker_process_isolation",
        False,
    )

    factory = Mock(
        side_effect=[
            item[0] for item in pairs
        ]
    )

    monkeypatch.setattr(
        daemon,
        "RuntimeSessionWorker",
        factory,
    )

    try:
        # The existing active limit is one. The total
        # active-plus-retired limit is therefore two.
        for index in range(2):

            worker, _ = server.get_session(
                f"capacity-{index}"
            )

            assert worker is pairs[index][0]

            server._retire_session_worker(worker)

            wait_until(
                lambda: not recovery_snapshot(server)[1]
            )

            assert id(worker) in recovery_snapshot(server)[0]
            assert not worker.cleanup_complete
            assert not worker.usable

        retained, inflight = recovery_snapshot(server)

        assert len(retained) == 2
        assert not inflight
        assert not server.sessions

        rejection_count = (
            server.state.session_limit_rejection_count
        )

        with pytest.raises(
            RuntimeError,
            match="^daemon_session_limit_reached$",
        ):
            server.get_session("capacity-overflow")

        assert factory.call_count == 2
        assert not server.sessions

        assert (
            server.state.session_limit_rejection_count
            == rejection_count + 1
        )

        slots.release()
        held = False

        drain_recovery(server)

        for worker, process, connection in pairs[:2]:
            assert_complete(
                worker, process, connection,
            )

        successor, _ = server.get_session(
            "capacity-successor"
        )

        assert successor is pairs[2][0]
        assert factory.call_count == 3

        server._retire_session_worker(successor)

        drain_recovery(server)

        assert_complete(*pairs[2])

        assert recovery_snapshot(server) == (
            set(), set()
        )

    finally:
        if held:
            slots.release()

        for worker, _, _ in pairs:
            server._retire_session_worker(worker)

        drain_recovery(server)


def test_recovery_concurrency_is_bounded_without_losing_owners(
    isolated_server,
    monkeypatch,
) -> None:

    server, _ = isolated_server

    restore_cleanup(server, monkeypatch)

    monkeypatch.setattr(server, "max_sessions", 10)

    monkeypatch.setattr(
        tt, "_RECOVERY_SLOTS", threading.BoundedSemaphore(2),
    )

    monkeypatch.setattr(
        tt, "_IPC_SLOTS", threading.BoundedSemaphore(2),
    )

    pairs = []

    for index in range(10):

        process = SyntheticProcess()
        process.pid = 12500 + index

        worker, connection = build_worker(process)

        pairs.append(
            (worker, process, connection)
        )

    release = threading.Event()
    entered_eight = threading.Event()
    activity_lock = threading.Lock()

    active = set()
    peak = 0

    original_discard = server._discard_session_worker

    def controlled_discard(worker) -> None:

        nonlocal peak

        key = id(worker)

        with activity_lock:

            assert key not in active

            active.add(key)

            peak = max(peak, len(active))

            if len(active) == 8:
                entered_eight.set()

        try:
            if not release.wait(timeout=15.0):
                raise RuntimeError(
                    "Synthetic recovery gate was not released"
                )

            original_discard(worker)

        finally:
            with activity_lock:
                active.remove(key)

    monkeypatch.setattr(
        server,
        "_discard_session_worker",
        controlled_discard,
    )

    try:
        for index, (worker, _, _) in enumerate(pairs):

            insert_session(
                server,
                f"concurrency-{index}",
                worker,
            )

            server._retire_session_worker(worker)

        assert entered_eight.wait(timeout=5.0)

        retained, inflight = recovery_snapshot(server)

        assert len(retained) == 10
        assert len(inflight) == 8

        assert retained == {
            id(worker) for worker, _, _ in pairs
        }

        # Duplicate scheduling must neither create
        # extra cleanup callers nor lose pending owners.
        for worker, _, _ in pairs:
            server._schedule_retired_process_cleanup(
                worker
            )

        assert recovery_snapshot(server) == (
            retained, inflight
        )

        assert not server.sessions

    finally:
        release.set()
        drain_recovery(server)

    assert peak <= 8

    with activity_lock:
        assert not active

    for worker, process, connection in pairs:

        assert_complete(
            worker, process, connection,
        )

        assert process.terminate_calls == 1
        assert process.kill_calls == 0


def test_ipc_capacity_exhaustion_preserves_disposal_state(
    monkeypatch,
) -> None:

    process = SyntheticProcess()
    process.exitcode = 0

    worker, connection = build_worker(process)

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt, "_IPC_SLOTS", slots,
    )

    monkeypatch.setattr(
        tt, "_RECOVERY_SLOTS", threading.BoundedSemaphore(2),
    )

    assert slots.acquire(blocking=False)

    try:
        worker.close(discard=True)

        assert not worker.usable

        assert worker.last_termination is not None

        assert (
            worker.last_termination["exit_confirmed"]
            is True
        )

        assert not worker.cleanup_complete
        assert not worker.process_resources_released
        assert not process.closed

        connection.close.assert_not_called()

    finally:
        slots.release()

        # Complete cleanup without recreating the worker.
        worker.close(discard=True)

    assert_complete(worker, process, connection)

    assert process.terminate_calls == 0
    assert process.kill_calls == 0


def test_shutdown_drains_active_and_retired_processes(
    isolated_server,
    monkeypatch,
) -> None:

    server, _ = isolated_server

    restore_cleanup(server, monkeypatch)

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt, "_RECOVERY_SLOTS", slots,
    )

    monkeypatch.setattr(
        tt, "_IPC_SLOTS", threading.BoundedSemaphore(2),
    )

    retired_process = SyntheticProcess()
    retired_process.pid = 12601

    active_process = SyntheticProcess()
    active_process.pid = 12602

    retired, retired_connection = build_worker(
        retired_process
    )

    active, active_connection = build_worker(
        active_process
    )

    assert slots.acquire(blocking=False)

    try:
        insert_session(
            server, "shutdown-retired", retired,
        )

        server._retire_session_worker(retired)

        wait_until(
            lambda: not recovery_snapshot(server)[1]
        )

        assert id(retired) in recovery_snapshot(server)[0]
        assert not retired.cleanup_complete

        insert_session(
            server, "shutdown-active", active,
        )

    finally:
        slots.release()

    # No production daemon, network request, model
    # execution or operating-system process is involved.
    server.close_sessions()

    assert server.shutdown_requested.is_set()

    assert not server.sessions

    assert server.state.status != "shutdown_degraded"

    assert recovery_snapshot(server) == (
        set(), set()
    )

    assert_complete(
        retired, retired_process, retired_connection,
    )

    assert_complete(
        active, active_process, active_connection,
    )


def test_shutdown_reports_unresolved_recovery_without_false_exit(
    isolated_server,
    monkeypatch,
) -> None:

    server, _ = isolated_server

    restore_cleanup(server, monkeypatch)

    slots = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        tt, "_RECOVERY_SLOTS", slots,
    )

    monkeypatch.setattr(
        tt, "_IPC_SLOTS", threading.BoundedSemaphore(2),
    )

    process = SyntheticProcess()

    worker, connection = build_worker(process)

    assert slots.acquire(blocking=False)

    try:
        insert_session(
            server, "shutdown-unresolved", worker,
        )

        started = time.monotonic()

        server.close_sessions()

        elapsed = time.monotonic() - started

        assert elapsed < 10.0

        assert server.shutdown_requested.is_set()
        assert server.state.status == "shutdown_degraded"

        assert not server.sessions

        assert id(worker) in recovery_snapshot(server)[0]

        assert not worker.usable
        assert not worker.cleanup_complete
        assert not worker.process_resources_released

        assert worker.last_termination is not None

        assert (
            worker.last_termination["exit_confirmed"]
            is False
        )

        assert process.is_alive()
        assert not process.closed
        assert process.terminate_calls == 0
        assert process.kill_calls == 0

    finally:
        slots.release()

        # Test-only teardown. This is not evidence that
        # recovery survives an actual interpreter exit.
        drain_recovery(server)

    assert_complete(worker, process, connection)
