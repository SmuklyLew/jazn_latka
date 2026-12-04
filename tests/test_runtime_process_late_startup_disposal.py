from __future__ import annotations

import multiprocessing
import os
import threading
import time

from concurrent.futures import ThreadPoolExecutor

import pytest

from latka_jazn.core import turn_timeout as tt

from test_hard_process_isolation import (
    _ProcessScenarioSession,
    _config,
)

from test_runtime_process_startup_disposal import (
    release_fixture_resources,
)


def test_late_real_process_start_releases_owned_resources(
    tmp_path,
    monkeypatch,
) -> None:

    entered = threading.Event()
    release = threading.Event()
    physical_finished = threading.Event()

    observed_pids = []
    observed_workers = []

    worker_type = tt.HardIsolatedRuntimeSessionWorker

    process_type = multiprocessing.get_context(
        "spawn"
    ).Process

    original_start = process_type.start
    original_init = worker_type.__init__
    original_bounded = tt._bounded_operation

    def capture_worker(worker, *args, **kwargs):

        observed_workers.append(worker)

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

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:

            future = pool.submit(
                worker_type,
                session_factory=_ProcessScenarioSession,
                config=_config(tmp_path),
                session_id="late-startup-disposal",
                no_carryover=True,
                source_client="isolated-test",
                command="late-startup-disposal",
                timeout_seconds=5.0,
                startup_timeout_seconds=1.0,
                cancel_grace_seconds=0.5,
            )

            try:
                assert entered.wait(timeout=3.0)

                assert len(observed_workers) == 1

                worker = observed_workers[0]

                with pytest.raises(
                    tt.RuntimeTurnTimeoutError
                ) as caught:

                    future.result(timeout=3.0)

                assert (
                    caught.value.phase
                    == "session_process_startup"
                )

                # The caller has returned, but the
                # actual Process.start() is still held.
                assert not release.is_set()
                assert not physical_finished.is_set()
                assert not observed_pids
                assert not worker.usable

                # Never claim resource disposal while
                # a physical start can still occur.
                assert not worker.process_resources_released

            finally:
                release.set()

        assert physical_finished.wait(timeout=15.0), (
            "Physical startup operation did not settle"
        )

        assert len(observed_pids) == 1

        pid = observed_pids[0]

        deadline = time.monotonic() + 5.0

        # Observe production recovery only. Do not call
        # worker.close() or any cleanup method here.
        while not worker.cleanup_complete:

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                break

            time.sleep(min(0.01, remaining))

        outcome = worker.last_termination

        assert outcome is not None
        assert outcome["exit_confirmed"] is True
        assert type(outcome["exitcode"]) is int
        assert outcome["worker_pid"] == pid

        assert not worker.usable
        assert worker._connection.closed

        assert (
            worker.process_resources_released
            and worker.cleanup_complete
        ), "CP10_RED_LATE_START_PROCESS_RESOURCES_NOT_RELEASED"

        # Verify the actual CPython process object.
        with pytest.raises(
            ValueError,
            match="^process object is closed$",
        ):
            worker._process.is_alive()

    finally:

        release.set()

        # Never dispose test handles while the injected
        # physical startup operation is still running.
        if entered.is_set():

            assert physical_finished.wait(
                timeout=15.0
            ), "Startup teardown could not safely proceed"

        # Emergency teardown of this test's own worker.
        # It is deliberately outside the acceptance
        # assertions and cannot establish a PASS.
        for worker in observed_workers:

            if (
                hasattr(worker, "_process")
                and not worker.cleanup_complete
            ):
                release_fixture_resources(worker)
