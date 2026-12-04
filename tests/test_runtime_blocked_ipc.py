import multiprocessing
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker, RuntimeTurnTimeoutError
from test_hard_process_isolation import _ProcessScenarioSession, _config


@pytest.mark.parametrize("operation", ["send", "poll", "recv"])
def test_stalled_pipe_does_not_hold_parent_consumer(operation):
    parent, peer = multiprocessing.Pipe()
    entered = threading.Event()
    unblock = threading.Event()
    worker = object.__new__(HardIsolatedRuntimeSessionWorker)
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_process", SimpleNamespace(is_alive=lambda: True, pid=42, exitcode=None))
    worker._private_scope = None
    worker._config = SimpleNamespace()
    worker._timeout_seconds = 0.3
    worker._cancel_grace_seconds = 0.05
    worker._command = "pipe-test"
    worker._closed = worker._timed_out = False
    worker._turn_lock = threading.Lock()
    setattr(worker, "_cancel_event", threading.Event())
    worker.worker_pid = 42
    worker._worker_id = "fixture-worker"
    worker._sequence = 0
    terminations = []
    worker._terminate_child = lambda *, reason: terminations.append(reason) or {}
    context = TurnExecutionContext.create(session_id="test", timeout_seconds=2)

    def send(message):
        if operation == "send":
            entered.set()
            parent.send_bytes(b"x" * (4 * 1024 * 1024))
        else:
            parent.send(message)

    def poll(timeout):
        if operation == "poll":
            entered.set()
            unblock.wait(5)
        return True

    def recv():
        entered.set()
        return parent.recv()

    setattr(worker, "_connection", SimpleNamespace(send=send, poll=poll, recv=recv, close=parent.close))
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker.process_user_text, "probe", _turn_context=context)
            try:
                assert entered.wait(1)
                with pytest.raises(RuntimeTurnTimeoutError) as caught:
                    future.result(timeout=1.5)
                assert caught.value.phase == "runtime_turn"
                assert not caught.value.confirmed_dispatch_refusal(worker, context)
                assert context.cancelled
                assert not worker.usable
                assert terminations
            finally:
                unblock.set()
                peer.close()
    finally:
        parent.close()


def test_stalled_spawn_returns_before_start_is_released(tmp_path, monkeypatch):
    entered, release, reaped = (threading.Event() for _ in range(3))
    process_type = multiprocessing.get_context("spawn").Process
    original_start = process_type.start
    original_terminate = HardIsolatedRuntimeSessionWorker._terminate_child

    def slow_start(process):
        entered.set()
        assert release.wait(6)
        original_start(process)

    def observe_reaping(worker, *, reason):
        outcome = original_terminate(worker, reason=reason)
        if not worker._process.is_alive():
            reaped.set()
        return outcome

    monkeypatch.setattr(process_type, "start", slow_start)
    monkeypatch.setattr(HardIsolatedRuntimeSessionWorker, "_terminate_child", observe_reaping)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(HardIsolatedRuntimeSessionWorker,
                             session_factory=_ProcessScenarioSession, config=_config(tmp_path),
                             session_id="startup", no_carryover=True, source_client="test",
                             command="startup", startup_timeout_seconds=1, cancel_grace_seconds=0.1)
        try:
            assert entered.wait(2)
            with pytest.raises(RuntimeTurnTimeoutError) as error:
                future.result(timeout=2.5)
            assert error.value.phase == "session_process_startup"
        finally:
            release.set()
        assert reaped.wait(6)
