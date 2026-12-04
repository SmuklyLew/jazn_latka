import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from latka_jazn.core.turn_timeout import HardIsolatedRuntimeSessionWorker


def test_contended_termination_returns_unconfirmed_without_claiming_exit():
    worker = object.__new__(HardIsolatedRuntimeSessionWorker)
    worker._termination_lock = threading.Lock()
    # Deliberately inject test doubles into a constructor-free worker.
    setattr(worker, "_process", SimpleNamespace(pid=123, exitcode=None, is_alive=lambda: True))
    worker._cancel_grace_seconds = 0.05
    with ThreadPoolExecutor(max_workers=1) as pool:
        with worker._termination_lock:
            future = pool.submit(worker._terminate_child, reason="retirement")
            outcome = future.result(timeout=0.8)
            assert outcome["worker_reusable"] is False
            assert outcome["exit_confirmed"] is False
            assert outcome["terminated"] is False
            assert outcome["killed"] is False
