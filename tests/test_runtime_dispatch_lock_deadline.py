from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import time

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt

from test_stage05_f01_execution_settlement_fence import (
    _server,
    _pickup,
)

from test_runtime_real_worker_reuse_after_dispatch_timeout import (
    _ReusableProbeSession,
    SESSION,
    REQUEST_A,
    REQUEST_B,
    TEXT_A,
    TEXT_B,
    submit,
    durable_records,
    execution_records,
)


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
def test_dispatch_lock_wait_respects_execution_deadline(
    tmp_path,
    monkeypatch,
    route,
):
    root = Path(__file__).resolve().parents[1]

    assert Path(daemon.__file__).resolve() == (
        root / "latka_jazn/core/runtime_daemon.py"
    )

    assert Path(tt.__file__).resolve() == (
        root / "latka_jazn/core/turn_timeout.py"
    )

    worker_class = (
        tt.HardIsolatedRuntimeSessionWorker
        if route == "process"
        else tt.RuntimeSessionWorker
    )

    original_operation = worker_class.process_user_text

    entered = threading.Event()
    operation_finished = threading.Event()

    phases = []
    observed = {}

    def controlled_operation(
        worker,
        user_text,
        **kwargs,
    ):
        context = kwargs["_turn_context"]

        if context.request_id != REQUEST_B:
            return original_operation(
                worker,
                user_text,
                **kwargs,
            )

        assert context.can_continue()

        assert (
            context.check_daemon_execution_authority()
            is None
        )

        context.restrict_execution_deadline(
            time.monotonic() + 0.5
        )

        observed["deadline"] = (
            context.deadline_monotonic
        )

        entered.set()

        try:
            return original_operation(
                worker,
                user_text,
                **kwargs,
            )

        except tt.RuntimeTurnTimeoutError as exc:
            phases.append(exc.phase)
            raise

        finally:
            observed["operation_finished_at"] = (
                time.monotonic()
            )

            operation_finished.set()

    monkeypatch.setattr(
        worker_class,
        "process_user_text",
        controlled_operation,
    )

    with _server(tmp_path, monkeypatch) as server:
        server._chat_worker_generation = 1

        monkeypatch.setattr(
            server,
            "_session_factory",
            _ReusableProbeSession,
        )

        monkeypatch.setattr(
            server,
            "hard_worker_process_isolation",
            route == "process",
        )

        first, created, error = submit(
            server,
            REQUEST_A,
            TEXT_A,
        )

        assert first is not None
        assert created
        assert error is None
        assert _pickup(server) is first

        server._process_chat_job(
            first,
            worker_generation=1,
        )

        assert first.status == "completed"
        assert first.done_event.is_set()

        worker = server.sessions[SESSION]

        assert type(worker) is worker_class
        assert worker.usable

        records_before = execution_records(tmp_path)

        assert len(records_before) == 1
        assert records_before[0]["request_id"] == REQUEST_A

        job, created, error = submit(
            server,
            REQUEST_B,
            TEXT_B,
        )

        assert job is not None
        assert created
        assert error is None
        assert _pickup(server) is job

        lock = (
            worker._turn_lock
            if isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            else worker._lifecycle_lock
        )

        def process():
            server._process_chat_job(
                job,
                worker_generation=1,
            )

        with ThreadPoolExecutor(max_workers=1) as pool:
            # Hold the real dispatch lock in a different
            # thread from the request consumer.
            assert lock.acquire(blocking=False)

            try:
                future = pool.submit(process)

                assert entered.wait(10.0), (
                    "Request did not reach dispatch boundary"
                )

                # The execution budget is 0.5 seconds.
                # Allow additional scheduling tolerance.
                # Do not release the lock during observation.
                finished_while_locked = (
                    operation_finished.wait(3.0)
                )

                assert lock.locked()

                observed["finished_while_locked"] = (
                    finished_while_locked
                )

                observed["deadline_expired"] = (
                    time.monotonic()
                    >= observed["deadline"]
                )

                observed["job_done_while_locked"] = (
                    job.done_event.is_set()
                )

                assert execution_records(
                    tmp_path
                ) == records_before

                print(
                    "DISPATCH LOCK BOUNDARY:",
                    {
                        "route": route,
                        **observed,
                    },
                )

            finally:
                # Always release the lock before waiting
                # for consumer cleanup.
                lock.release()

            future.result(timeout=30.0)

        assert operation_finished.is_set()

        assert job.terminal()
        assert job.done_event.is_set()
        assert not job.execution_settlement_pending

        assert job.status == "execution_timeout"
        assert job.result is not None

        assert job.result["error_code"] == (
            "execution_timeout"
        )

        assert len(phases) == 1

        assert job.turn_context is not None
        assert job.turn_context.cancelled

        assert durable_records(server)[REQUEST_B][
            "status"
        ] == "execution_timeout"

        # No execution or replay of the expired request.
        assert execution_records(
            tmp_path
        ) == records_before

        duplicate, created, error = submit(
            server,
            REQUEST_B,
            TEXT_B,
        )

        assert duplicate is job
        assert not created
        assert error is None
        assert server._chat_queue.empty()

        observed["timeout_phase"] = phases[0]

        observed["deadline_overrun_seconds"] = round(
            observed["operation_finished_at"]
            - observed["deadline"],
            6,
        )

        print(
            "DISPATCH LOCK FINAL:",
            {
                "route": route,
                **observed,
            },
        )

        # Decisive assertion: the operation must not
        # require external lock release to time out.
        assert observed[
            "finished_while_locked"
        ] is True, (
            "Dispatch lock wait exceeded execution budget "
            "until external lock release: "
            + repr(observed)
        )
