from __future__ import annotations

import time
from pathlib import Path

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import turn_timeout as tt

from latka_jazn.core.daemon_execution_authority import (
    DaemonExecutionAuthorityDenied,
)

from test_stage05_f01_execution_settlement_fence import (
    _server,
    _pickup,
)

from test_runtime_real_worker_reuse_after_dispatch_timeout import (
    _ReusableProbeSession,
    _resource_is_alive,
    _assert_resource_disposed,
    _wait_resource_exit,
    SESSION,
    REQUEST_A,
    REQUEST_B,
    REQUEST_C,
    TEXT_A,
    TEXT_B,
    TEXT_C,
    submit,
    durable_records,
    execution_records,
)


class _BlockingProbeSession(_ReusableProbeSession):
    """Spawn-safe session that can outlive its execution grant."""

    def process_user_text(self, user_text, **kwargs):
        if user_text != TEXT_B:
            return super().process_user_text(
                user_text,
                **kwargs,
            )

        context = kwargs["_turn_context"]

        assert context.request_id == REQUEST_B
        assert context.can_continue()

        authority = context.daemon_execution_authority

        assert authority is not None

        # Witness actual execution under a valid grant.
        # Never retain the authority lock while blocked.
        with authority.guard():
            (self.root / "execution-started").write_text(
                self.instance_token,
                encoding="utf-8",
            )

        # A deliberately uncooperative synthetic operation.
        # No model, network or production storage.
        release = self.root / "release-blocked-execution"

        safety_deadline = time.monotonic() + 30.0

        while not release.exists():
            if time.monotonic() >= safety_deadline:
                raise RuntimeError(
                    "Synthetic blocking operation safety limit"
                )

            time.sleep(0.01)

        # A retired thread may still reach this point.
        # Its old durable authority must be denied.
        try:
            with authority.guard():
                (
                    self.root / "unexpected-late-commit"
                ).touch()

        except DaemonExecutionAuthorityDenied:
            (
                self.root / "late-authority-denied"
            ).touch()

        # Deliberately return an otherwise successful
        # result after the parent has timed out.
        return {
            "ok": True,
            "answer_ok": True,
            "synthetic_late_result": True,
        }


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
def test_started_execution_timeout_retires_real_worker(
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

    observed_workers = []
    timeout_phases = []
    caller_requests = []

    def controlled_operation(
        worker,
        user_text,
        **kwargs,
    ):
        context = kwargs["_turn_context"]

        caller_requests.append(context.request_id)
        observed_workers.append(worker)

        assert context.can_continue()

        if context.request_id != REQUEST_B:
            return original_operation(
                worker,
                user_text,
                **kwargs,
            )

        # Warm worker: startup has already completed.
        # Restrict the existing grant without renewing it.
        context.restrict_execution_deadline(
            time.monotonic() + 5.0
        )

        try:
            return original_operation(
                worker,
                user_text,
                **kwargs,
            )

        except tt.RuntimeTurnTimeoutError as exc:
            timeout_phases.append(exc.phase)

            assert exc.phase not in {
                "worker_dispatch",
                "worker_pickup",
            }

            assert not exc.confirmed_dispatch_refusal(
                worker,
                context,
            )

            assert context.cancelled
            assert not worker.usable

            raise

    monkeypatch.setattr(
        worker_class,
        "process_user_text",
        controlled_operation,
    )

    release = tmp_path / "release-blocked-execution"
    old_resource = None

    with _server(tmp_path, monkeypatch) as server:
        server._chat_worker_generation = 1

        monkeypatch.setattr(
            server,
            "_session_factory",
            _BlockingProbeSession,
        )

        monkeypatch.setattr(
            server,
            "hard_worker_process_isolation",
            route == "process",
        )

        def process(request_id, user_text):
            job, created, error = submit(
                server,
                request_id,
                user_text,
            )

            assert job is not None
            assert created
            assert error is None
            assert _pickup(server) is job

            server._process_chat_job(
                job,
                worker_generation=1,
            )

            assert job.terminal()
            assert job.done_event.is_set()

            assert not job.execution_settlement_pending
            assert job.active_session_worker is None

            assert job.result is not None

            return job

        first = process(REQUEST_A, TEXT_A)

        assert first.status == "completed"
        assert first.result is not None
        assert first.result["ok"] is True

        old_worker = server.sessions[SESSION]

        assert type(old_worker) is worker_class
        assert old_worker.usable

        old_resource = (
            old_worker._process
            if isinstance(old_worker, tt.HardIsolatedRuntimeSessionWorker)
            else old_worker._thread
        )

        assert old_resource.is_alive()

        first_records = execution_records(tmp_path)

        assert len(first_records) == 1

        assert first_records[0]["request_id"] == REQUEST_A

        try:
            expired = process(REQUEST_B, TEXT_B)

            # The request actually entered the session.
            started = tmp_path / "execution-started"

            assert started.is_file()

            assert started.read_text(
                encoding="utf-8"
            ) == first_records[0]["session_instance"]

            assert expired.status == "execution_timeout"

            assert expired.result is not None
            assert expired.result["ok"] is False

            assert expired.result["error_code"] == (
                "execution_timeout"
            )

            assert len(timeout_phases) == 1

            assert expired.result[
                "worker_timeout_phase"
            ] == timeout_phases[0]

            assert expired.turn_context is not None
            assert expired.turn_context.cancelled

            assert not old_worker.usable

            assert SESSION not in server.sessions

            assert durable_records(server)[
                REQUEST_B
            ]["status"] == "execution_timeout"

            assert expired.result.get(
                "synthetic_late_result"
            ) is None

            old_authority = (
                expired.turn_context.daemon_execution_authority
            )

            assert old_authority is not None

            with pytest.raises(
                DaemonExecutionAuthorityDenied
            ):
                with old_authority.guard():
                    pytest.fail(
                        "Expired execution retained authority"
                    )

            assert not (
                tmp_path / "unexpected-late-commit"
            ).exists()

            assert not (
                server._chat_execution_recovery_required
            )

            if route == "process":
                # A non-cooperative child must not
                # remain a reusable execution resource.
                assert not _resource_is_alive(
                    old_worker, old_resource,
                )

            print(
                "EXECUTION TIMEOUT:",
                {
                    "route": route,
                    "phase": timeout_phases[0],
                    "old_worker_usable": old_worker.usable,
                    "old_worker_alive": _resource_is_alive(
                        old_worker, old_resource,
                    ),
                },
            )

        finally:
            # Release the synthetic operation even when
            # an assertion fails. Never kill a thread.
            release.touch()

            if old_resource is not None:
                _wait_resource_exit(
                    old_worker, old_resource, timeout=10.0,
                )

        assert old_resource is not None
        assert not _resource_is_alive(old_worker, old_resource)

        if route == "thread":
            assert (
                tmp_path / "late-authority-denied"
            ).is_file()

        assert not (
            tmp_path / "unexpected-late-commit"
        ).exists()

        # Late completion must not replace the timeout.
        assert expired.status == "execution_timeout"

        assert expired.result is not None
        assert expired.result["ok"] is False

        assert expired.result.get(
            "synthetic_late_result"
        ) is None

        assert durable_records(server)[
            REQUEST_B
        ]["status"] == "execution_timeout"

        assert execution_records(
            tmp_path
        ) == first_records

        # Canonical session selection must construct
        # a new worker for a distinct request.
        successor = process(REQUEST_C, TEXT_C)

        assert successor.status == "completed"
        assert successor.result is not None
        assert successor.result["ok"] is True

        new_worker = server.sessions[SESSION]

        assert type(new_worker) is worker_class
        assert new_worker is not old_worker
        assert new_worker.usable

        new_resource = (
            new_worker._process
            if isinstance(new_worker, tt.HardIsolatedRuntimeSessionWorker)
            else new_worker._thread
        )

        assert new_resource is not old_resource
        assert new_resource.is_alive()

        records = execution_records(tmp_path)

        assert [
            row["request_id"]
            for row in records
        ] == [REQUEST_A, REQUEST_C]

        assert records[0] == first_records[0]

        assert (
            records[0]["session_instance"]
            != records[1]["session_instance"]
        )

        assert [
            row["execution_number"]
            for row in records
        ] == [1, 1]

        assert records[1]["session_id"] == SESSION

        assert successor.turn_context is not None
        assert expired.turn_context is not None
        assert records[1]["turn_id"] == (
            successor.turn_context.turn_id
        )

        assert records[1]["trace_id"] == (
            successor.turn_context.trace_id
        )

        assert successor.turn_context.turn_id != (
            expired.turn_context.turn_id
        )

        assert observed_workers == [
            old_worker,
            old_worker,
            new_worker,
        ]

        # Historical retries never reach the worker.
        for job, text in (
            (first, TEXT_A),
            (expired, TEXT_B),
            (successor, TEXT_C),
        ):
            duplicate, created, error = submit(
                server,
                job.request_id,
                text,
            )

            assert duplicate is job
            assert not created
            assert error is None

        assert caller_requests == [
            REQUEST_A,
            REQUEST_B,
            REQUEST_C,
        ]

        assert server._chat_queue.empty()

        assert server.state.chat_job_pending_count == 0

        assert server.state.chat_job_completed_count == 2

        assert (
            server.state.chat_job_execution_timeout_count
            == 1
        )

        assert execution_records(tmp_path) == records

        durable = durable_records(server)

        assert {
            key: row["status"]
            for key, row in durable.items()
        } == {
            REQUEST_A: "completed",
            REQUEST_B: "execution_timeout",
            REQUEST_C: "completed",
        }

        assert server._rest_runtime_busy() is False

        assert not (
            tmp_path / "unexpected-late-commit"
        ).exists()

    assert old_resource is not None
    _assert_resource_disposed(old_worker, old_resource)
    _assert_resource_disposed(new_worker, new_resource)
