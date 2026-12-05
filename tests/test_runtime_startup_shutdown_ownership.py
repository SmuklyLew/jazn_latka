"""Physical startup ownership across failure, capacity pressure and shutdown."""
from __future__ import annotations

import json
import multiprocessing
import os
import threading
from multiprocessing.context import get_spawning_popen
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt
from test_hard_process_isolation import _ProcessScenarioSession
from test_runtime_daemon_timeout_retirement import isolated_server
from test_runtime_process_recovery_capacity_shutdown import recovery_snapshot, restore_cleanup, wait_until
from test_runtime_process_startup_disposal import release_fixture_resources


@pytest.fixture
def process_server(isolated_server, monkeypatch):
    server, _ = isolated_server
    restore_cleanup(server, monkeypatch)
    monkeypatch.setattr(server, "_session_factory", _ProcessScenarioSession)
    monkeypatch.setattr(server, "hard_worker_process_isolation", True)
    captured = []
    original = tt.HardIsolatedRuntimeSessionWorker.__init__

    def observe(worker, *args, **kwargs):
        captured.append(worker)
        original(worker, *args, **kwargs)

    monkeypatch.setattr(tt.HardIsolatedRuntimeSessionWorker, "__init__", observe)
    try:
        yield server, captured
    finally:
        for worker in captured:
            if not worker.cleanup_complete:
                release_fixture_resources(worker)


@pytest.mark.parametrize("phase", ["before_spawn", "after_spawn", "receive"])
def test_startup_exception_releases_process_object(process_server, monkeypatch, phase):
    server, captured = process_server
    process_type = multiprocessing.get_context("spawn").Process
    original = process_type.start
    pids = []

    def start(process):
        if phase != "before_spawn":
            original(process)
            pids.append(process.pid)
        if phase != "receive":
            raise OSError("injected Process.start failure")

    def receive(worker, *, error_code):
        raise tt.RuntimeWorkerProcessError(error_code=error_code, message="injected receive failure")

    monkeypatch.setattr(process_type, "start", start)
    monkeypatch.setattr(tt.HardIsolatedRuntimeSessionWorker, "_recv_message", receive)
    if phase == "receive":
        with pytest.raises(tt.RuntimeWorkerProcessError) as caught:
            server.get_session(phase)
        assert caught.value.error_code == "runtime_worker_process_startup_failed"
    else:
        with pytest.raises(OSError, match="injected Process.start failure"):
            server.get_session(phase)
    worker, = captured
    assert not server.sessions and not worker.usable
    assert worker.process_resources_released and worker._connection.closed
    outcome = worker.last_termination or {}
    if pids:
        assert worker.cleanup_complete
        assert outcome["worker_pid"] == pids[0] != os.getpid()
        assert outcome["exit_confirmed"] is True and type(outcome["exitcode"]) is int
    else:
        assert not outcome.get("exit_confirmed")
    with pytest.raises(ValueError, match="process object is closed"):
        worker._process.is_alive()


def test_shutdown_while_constructor_waits(process_server, monkeypatch):
    server, captured = process_server
    process_type = multiprocessing.get_context("spawn").Process
    original = process_type.start
    entered, release = threading.Event(), threading.Event()

    def start(process):
        entered.set()
        assert release.wait(15)
        original(process)

    monkeypatch.setattr(process_type, "start", start)
    monkeypatch.setattr(server, "worker_process_startup_timeout_seconds", 30.0)
    with ThreadPoolExecutor(3) as pool:
        admission = pool.submit(server.get_session, "in-progress")
        try:
            assert entered.wait(3)
            closures = [pool.submit(server.close_sessions) for _ in range(2)]
            for closure in closures:
                closure.result(timeout=5)
            assert server.state.status == "shutdown_degraded"
            assert not captured[0].cleanup_complete and not server.sessions
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="daemon_shutdown"):
            admission.result(timeout=10)
    wait_until(lambda: captured[0].cleanup_complete)
    # Each shutdown may enqueue a wakeup for the synthetic idle chat worker.
    while not server._chat_queue.empty():
        assert server._chat_queue.get_nowait() is None
    assert not server.sessions and server._chat_queue.empty()
    with pytest.raises(RuntimeError, match="daemon_shutdown"):
        server.get_session("after-shutdown")
    assert len(captured) == 1


def test_serialization_failure_preserves_native_child_evidence(process_server, monkeypatch):
    server, captured = process_server
    observed = []

    class UnserializableFactory:
        def __reduce__(self):
            # Windows creates the native process before serializing its arguments.
            observed.append(getattr(get_spawning_popen(), "pid", None))
            raise ValueError("fixture cannot be serialized")

    monkeypatch.setattr(server, "_session_factory", UnserializableFactory())
    with pytest.raises(ValueError, match="fixture cannot be serialized"):
        server.get_session("spawn-serialization")
    worker, = captured
    pid, = observed
    assert worker.cleanup_complete and worker._connection.closed
    outcome = worker.last_termination or {}
    if os.name == "nt":
        assert isinstance(pid, int) and pid != os.getpid()
        assert outcome.get("worker_pid") == pid and outcome.get("exit_confirmed") is True
        assert isinstance(outcome["exitcode"], int)
    else:
        assert pid is None and not outcome.get("exit_confirmed")


def test_shutdown_reaps_real_children_after_capacity_returns(process_server, monkeypatch):
    server, _ = process_server
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(tt, "_RECOVERY_SLOTS", slots)
    workers = [server.get_session(f"pressure-{i}")[0] for i in range(2)]
    pids = {w.worker_pid for w in workers}
    assert len(pids) == 2 and os.getpid() not in pids
    assert slots.acquire(blocking=False)
    try:
        server.close_sessions()
        assert server.state.status == "shutdown_degraded"
        assert recovery_snapshot(server)[0] == {id(w) for w in workers}
        assert all(not w.cleanup_complete for w in workers)
    finally:
        slots.release()
    wait_until(lambda: all(w.cleanup_complete for w in workers) and not any(recovery_snapshot(server)))
    for worker in workers:
        assert worker.last_termination["exit_confirmed"] is True
        assert worker.last_termination["worker_pid"] == worker.worker_pid
        assert worker._connection.closed
        with pytest.raises(ValueError, match="process object is closed"):
            worker._process.is_alive()


def test_timed_out_physical_startup_receive_fences_handle_disposal(process_server, monkeypatch):
    server, captured = process_server
    entered, release = threading.Event(), threading.Event()
    original_recv = tt.HardIsolatedRuntimeSessionWorker._recv_message

    def held_recv(worker, *, error_code):
        response = original_recv(worker, error_code=error_code)
        entered.set()
        assert release.wait(15)
        return response

    monkeypatch.setattr(server, "worker_process_startup_timeout_seconds", 2.0)
    monkeypatch.setattr(tt.HardIsolatedRuntimeSessionWorker, "_recv_message", held_recv)
    with ThreadPoolExecutor(1) as pool:
        admission = pool.submit(server.get_session, "in-progress-receive")
        try:
            assert entered.wait(5)
            with pytest.raises(tt.RuntimeTurnTimeoutError) as caught:
                admission.result(timeout=6)
            assert caught.value.phase == "session_process_startup"
            worker, = captured
            assert not worker._connection.closed and not worker.cleanup_complete
            assert not worker.process_resources_released
            assert id(worker) in recovery_snapshot(server)[0]
            assert not server.sessions
        finally:
            release.set()
    wait_until(lambda: worker.cleanup_complete and not any(recovery_snapshot(server)))
    assert worker.last_termination["exit_confirmed"] and worker._connection.closed


def _run_final_marker_scenario(tmp_path, monkeypatch, *, degraded, fail_terminal_write=False):
    # No server or token may exist before the real predecessor admission gate.
    config = daemon.JaznConfig(root=tmp_path, memory_mode="off",
                               rest_cycle_enabled=False, memory_sync_mode="off")
    marker_path = daemon.resolve_active_runtime_marker_path(config.root)
    monkeypatch.setattr(daemon, "verify_package_integrity_manifest", lambda *_: {"ok": True})
    monkeypatch.setattr(daemon, "read_source_provenance", lambda *a, **k: SimpleNamespace(
        to_dict=lambda: {"status": "verified_export_without_git_history"}))
    for name in ("build_runtime_write_access_status", "write_active_runtime_marker", "_emit_visible_daemon_event"):
        monkeypatch.setattr(daemon, name, lambda *a, **k: None)

    original_server = daemon.JaznDaemonServer
    original_write = daemon.write_json_atomic
    reached = []
    servers = []

    def build_server(*args, **kwargs):
        server = original_server(*args, **kwargs)
        servers.append(server)
        reached.append("constructed")
        monkeypatch.setattr(server, "memory_sync_controller", None)

        def publish_running_marker():
            original_write(marker_path, {
                "daemon_status": "running", "runtime_daemon": {"status": "running"},
            })

        def serve_forever(*a, **k):
            reached.append("serving")

        def close_sessions():
            reached.append("closed")
            server.state.status = "shutdown_degraded" if degraded else "running"

        monkeypatch.setattr(server, "write_marker", publish_running_marker)
        monkeypatch.setattr(server, "serve_forever", serve_forever)
        monkeypatch.setattr(server, "close_sessions", close_sessions)
        for name in ("start_heartbeat", "refresh_timestamp_contract"):
            monkeypatch.setattr(server, name, lambda *a, **k: None)
        return server

    def write_json(path, payload, **kwargs):
        if (fail_terminal_write and path == marker_path
                and payload.get("daemon_status") == daemon.DAEMON_MARKER_STATUS_STOPPED):
            reached.append("terminal_write_failed")
            raise OSError("injected terminal marker publication failure")
        return original_write(path, payload, **kwargs)

    monkeypatch.setattr(daemon, "JaznDaemonServer", build_server)
    monkeypatch.setattr(daemon, "write_json_atomic", write_json)
    try:
        result = daemon.run_daemon(config, port=0, marker_output=marker_path)
    finally:
        for server in servers:
            server.server_close()
    expected = ["constructed", "serving", "closed"]
    if fail_terminal_write:
        expected.append("terminal_write_failed")
    assert reached == expected
    return result, json.loads(marker_path.read_text(encoding="utf-8"))


def test_final_marker_preserves_degraded_shutdown(tmp_path, monkeypatch):
    result, marker = _run_final_marker_scenario(tmp_path, monkeypatch, degraded=True)
    assert marker["daemon_status"] == marker["runtime_daemon"]["status"] == "shutdown_degraded"
    assert marker["active_state"] != "active" and not marker["heartbeat_fresh"]
    assert result != 0


def test_final_marker_records_clean_shutdown(tmp_path, monkeypatch):
    result, marker = _run_final_marker_scenario(tmp_path, monkeypatch, degraded=False)
    assert result == 0
    assert marker["daemon_status"] == marker["runtime_daemon"]["status"] == daemon.DAEMON_MARKER_STATUS_STOPPED
    assert marker["active_state"] == "inactive" and not marker["heartbeat_fresh"]
    assert marker["stopped_at_utc"]


def test_final_marker_write_failure_cannot_report_success(tmp_path, monkeypatch):
    result, marker = _run_final_marker_scenario(tmp_path, monkeypatch, degraded=False, fail_terminal_write=True)
    assert marker["daemon_status"] == marker["runtime_daemon"]["status"] == "running"
    assert "stopped_at_utc" not in marker
    assert result != 0
