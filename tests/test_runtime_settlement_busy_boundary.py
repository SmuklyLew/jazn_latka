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
    _assert_resource_disposed,
    SESSION,
    REQUEST_A,
    REQUEST_B,
    TEXT_A,
    TEXT_B,
    submit,
    durable_records,
    execution_records,
)


class _SettlementLockBoundary:
    """Pause one consumer before acquiring its final settlement lock."""

    def __init__(
        self,
        original,
        job,
        consumer_ids,
        entered,
        release,
    ):
        self.original = original
        self.job = job
        self.consumer_ids = consumer_ids
        self.entered = entered
        self.release = release
        self.interceptions = 0

    def __getattr__(self, name):
        return getattr(self.original, name)

    def __enter__(self):
        if (
            threading.get_ident() in self.consumer_ids
            and self.job.status in {
                "completed",
                "execution_timeout",
            }
            and self.job.execution_settlement_pending
            and not self.job.done_event.is_set()
            and self.interceptions == 0
        ):
            self.interceptions += 1
            self.entered.set()

            if not self.release.wait(timeout=20):
                raise TimeoutError(
                    "Synthetic settlement barrier not released"
                )

        return self.original.__enter__()

    def __exit__(self, *args):
        return self.original.__exit__(*args)


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
@pytest.mark.parametrize(
    "outcome",
    ["completed", "execution_timeout"],
)
def test_runtime_stays_busy_until_durable_settlement(
    tmp_path,
    monkeypatch,
    route,
    outcome,
):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn/core/runtime_daemon.py"
    )

    assert Path(daemon.__file__).resolve() == (
        expected_source
    )

    worker_class = (
        tt.HardIsolatedRuntimeSessionWorker
        if route == "process"
        else tt.RuntimeSessionWorker
    )

    original_operation = worker_class.process_user_text

    refusals = []

    def controlled_operation(
        worker,
        user_text,
        **kwargs,
    ):
        context = kwargs["_turn_context"]

        if (
            context.request_id == REQUEST_B
            and outcome == "execution_timeout"
        ):
            assert context.can_continue()

            context.restrict_execution_deadline(
                time.monotonic()
            )

            try:
                return original_operation(
                    worker,
                    user_text,
                    **kwargs,
                )

            except tt.RuntimeTurnTimeoutError as exc:
                assert exc.phase == "worker_dispatch"

                assert exc.confirmed_dispatch_refusal(
                    worker,
                    context,
                )

                refusals.append(context.request_id)
                raise

        return original_operation(
            worker,
            user_text,
            **kwargs,
        )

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

        # Warm the real worker through canonical session
        # construction and a successfully settled request.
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
        assert not first.execution_settlement_pending

        worker = server.sessions[SESSION]

        assert type(worker) is worker_class
        assert worker.usable

        resource = (
            worker._process
            if isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            else worker._thread
        )

        assert resource.is_alive()

        assert server._rest_runtime_busy() is False

        job, created, error = submit(
            server,
            REQUEST_B,
            TEXT_B,
        )

        assert job is not None
        assert created
        assert error is None
        assert _pickup(server) is job

        assert server._rest_runtime_busy() is True

        entered = threading.Event()
        release = threading.Event()

        consumer_ids = []

        boundary = _SettlementLockBoundary(
            server._chat_jobs_lock,
            job,
            consumer_ids,
            entered,
            release,
        )

        def process():
            consumer_ids.append(
                threading.get_ident()
            )

            server._process_chat_job(
                job,
                worker_generation=1,
            )

        observed = {}

        with monkeypatch.context() as injection:
            injection.setattr(
                server,
                "_chat_jobs_lock",
                boundary,
            )

            with ThreadPoolExecutor(
                max_workers=1
            ) as pool:
                future = pool.submit(process)

                try:
                    assert entered.wait(15), (
                        "Final settlement boundary not reached"
                    )

                    assert boundary.interceptions == 1

                    # The execution result is provisional.
                    assert job.status == outcome
                    assert job.execution_settlement_pending
                    assert not job.done_event.is_set()

                    assert not future.done()

                    snapshot = job.snapshot()

                    assert snapshot["done"] is False
                    assert snapshot["ok"] is False

                    assert snapshot[
                        "execution_settlement_pending"
                    ] is True

                    assert "result" not in snapshot

                    assert durable_records(server)[
                        REQUEST_B
                    ]["status"] == "running"

                    assert server.sessions.get(
                        SESSION
                    ) is worker

                    assert resource.is_alive()

                    # Existing predecessor gate must
                    # still recognize the unsettled job.
                    with server._chat_jobs_lock:
                        predecessor = (
                            server._latest_unsettled_session_job_locked(
                                session_id=SESSION,
                                exclude_request_id="synthetic-future",
                            )
                        )

                        assert predecessor is job

                    with server._sessions_lock:
                        observed["session_active"] = (
                            SESSION in server._active_session_ids
                        )

                    observed["busy_before_settlement"] = (
                        server._rest_runtime_busy()
                    )

                    observed["settlement_pending"] = (
                        job.execution_settlement_pending
                    )

                    observed["durable_status"] = (
                        durable_records(server)[
                            REQUEST_B
                        ]["status"]
                    )

                    print(
                        "SETTLEMENT BOUNDARY:",
                        observed,
                    )

                finally:
                    # Always release the consumer,
                    # including when an assertion fails.
                    release.set()

                future.result(timeout=30)

        assert job.status == outcome
        assert job.done_event.is_set()
        assert not job.execution_settlement_pending
        assert job.active_session_worker is None

        assert durable_records(server)[
            REQUEST_B
        ]["status"] == outcome

        assert server.sessions.get(SESSION) is worker
        assert worker.usable
        assert resource.is_alive()

        assert not server._chat_execution_recovery_required
        assert server.state.chat_job_pending_count == 0
        assert server._chat_queue.empty()

        records = execution_records(tmp_path)

        if outcome == "execution_timeout":
            assert refusals == [REQUEST_B]

            assert [
                row["request_id"]
                for row in records
            ] == [REQUEST_A]

            assert job.result is not None
            assert job.result[
                "worker_timeout_phase"
            ] == "worker_dispatch"

        else:
            assert refusals == []

            assert [
                row["request_id"]
                for row in records
            ] == [REQUEST_A, REQUEST_B]

        # The runtime may report idle only after
        # verified settlement, not while it is pending.
        assert server._rest_runtime_busy() is False

        # Perform the decisive assertion after cleanup
        # of the synchronization boundary.
        assert observed[
            "busy_before_settlement"
        ] is True, (
            "Runtime reported idle before durable settlement: "
            + repr(observed)
        )

    _assert_resource_disposed(worker, resource)
