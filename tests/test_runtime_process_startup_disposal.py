from __future__ import annotations

import os
import time

import pytest

from latka_jazn.core import turn_timeout as tt

from test_hard_process_isolation import (
    _ProcessScenarioSession,
    _config,
)


def release_fixture_resources(worker) -> None:
    # Emergency teardown of this test's own child only.
    # This runs after the production assertions and is
    # never counted as successful production cleanup.

    process = worker._process

    assert worker._termination_lock.acquire(timeout=10.0)

    try:
        try:
            alive = process.is_alive()

        except ValueError as exc:
            assert str(exc) == "process object is closed"

        else:
            if alive:
                process.terminate()
                process.join(timeout=3.0)

            if process.is_alive():
                process.kill()
                process.join(timeout=3.0)

            assert not process.is_alive()

            process.close()

    finally:
        worker._termination_lock.release()

    if not worker._connection.closed:
        worker._connection.close()


@pytest.mark.parametrize(
    "fault, expected_error",
    [
        (
            "invalid_kind",
            "runtime_worker_process_startup_failed",
        ),
        (
            "invalid_lineage",
            "runtime_worker_process_lineage_mismatch",
        ),
    ],
    ids=[
        "invalid-kind",
        "invalid-lineage",
    ],
)
def test_rejected_startup_releases_real_process_resources(
    tmp_path,
    monkeypatch,
    fault,
    expected_error,
) -> None:

    captured = []
    observed_pids = []

    original_receive = (
        tt.HardIsolatedRuntimeSessionWorker._recv_message
    )

    def reject_startup(worker, *, error_code):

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

        captured.append(worker)
        observed_pids.append(pid)

        # The real child successfully started.
        # Alter only its parent-side startup response.
        if fault == "invalid_kind":
            return {
                **reply,
                "kind": "invalid_startup_response",
            }

        return {
            **reply,
            "lineage": {},
        }

    monkeypatch.setattr(
        tt.HardIsolatedRuntimeSessionWorker,
        "_recv_message",
        reject_startup,
    )

    try:
        with pytest.raises(
            tt.RuntimeWorkerProcessError
        ) as caught:

            tt.HardIsolatedRuntimeSessionWorker(
                session_factory=_ProcessScenarioSession,
                config=_config(tmp_path),
                session_id="startup-disposal-test",
                no_carryover=True,
                source_client="isolated-test",
                command="startup-disposal-test",
                timeout_seconds=5.0,
                cancel_grace_seconds=1.0,
                startup_timeout_seconds=20.0,
            )

        assert caught.value.error_code == expected_error

        assert len(captured) == 1
        assert len(observed_pids) == 1

        worker = captured[0]

        assert not worker.usable

        # Permit a bounded asynchronous cleanup.
        # Do not call close() or recovery from the test.
        deadline = time.monotonic() + 5.0

        while not worker.cleanup_complete:
            remaining = deadline - time.monotonic()

            if remaining <= 0:
                break

            time.sleep(min(0.01, remaining))

        outcome = worker.last_termination

        assert outcome is not None
        assert outcome["exit_confirmed"] is True
        assert type(outcome["exitcode"]) is int
        assert outcome["worker_pid"] == observed_pids[0]

        assert worker._connection.closed

        assert (
            worker.process_resources_released
            and worker.cleanup_complete
        ), "CP10_RED_STARTUP_PROCESS_RESOURCES_NOT_RELEASED"

        # Verify the real CPython handle lifecycle,
        # not only the runtime's bookkeeping.
        with pytest.raises(
            ValueError,
            match="^process object is closed$",
        ):
            worker._process.is_alive()

    finally:
        for worker in captured:
            release_fixture_resources(worker)
