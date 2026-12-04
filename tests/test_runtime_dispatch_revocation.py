import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from latka_jazn.core.turn_execution import TurnExecutionContext
from latka_jazn.core.turn_timeout import (
    HardIsolatedRuntimeSessionWorker, RuntimeSessionWorker, RuntimeTurnTimeoutError,
)


@pytest.mark.parametrize("worker_type", [RuntimeSessionWorker, HardIsolatedRuntimeSessionWorker])
@pytest.mark.parametrize("change", ["cancel", "shorten"])
def test_waiter_loses_dispatch_authority_without_disturbing_owner(worker_type, change):
    worker = object.__new__(worker_type)
    owner, waiter = (
        TurnExecutionContext.create(request_id=name, session_id="shared", timeout_seconds=5)
        for name in ("owner", "waiter")
    )
    worker._command = "dispatch-test"
    worker._config = SimpleNamespace()
    worker._private_scope = None
    worker._timeout_seconds = 5
    worker._cancel_grace_seconds = 0.1
    worker._closed = worker._timed_out = False
    worker.worker_pid = 123
    worker.last_turn_context = owner
    worker._cancel_event = threading.Event()
    worker._process = SimpleNamespace(is_alive=lambda: True)
    worker._requests = worker._connection = SimpleNamespace(
        put=lambda *_: pytest.fail("revoked waiter reached queue"),
        send=lambda *_: pytest.fail("revoked waiter reached pipe"),
    )
    lock = threading.Lock()
    entered = threading.Event()

    def acquire(*, timeout):
        entered.set()
        return lock.acquire(timeout=timeout)

    worker._lifecycle_lock = worker._turn_lock = SimpleNamespace(acquire=acquire, release=lock.release)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with lock:
            future = pool.submit(worker.process_user_text, "waiter", _turn_context=waiter)
            assert entered.wait(2)
            if change == "cancel":
                waiter.cancel(reason="operator cancellation")
            else:
                waiter.restrict_execution_deadline(time.monotonic() + 0.05)
            # The lock owner stays active until the waiter returns.
            with pytest.raises(RuntimeTurnTimeoutError) as error:
                future.result(timeout=0.8)
            assert error.value.confirmed_dispatch_refusal(worker, waiter)
            assert not error.value.confirmed_dispatch_refusal(worker, owner)
            assert lock.locked()
            assert owner.can_continue()
            assert worker.last_turn_context is owner
            assert not worker._cancel_event.is_set()
            assert not worker._timed_out
            assert not worker._closed
            assert waiter.execution_revocation_reason() == (
                "cancelled" if change == "cancel" else "execution_timeout"
            )
