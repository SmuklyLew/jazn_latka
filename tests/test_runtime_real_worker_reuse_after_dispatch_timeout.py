from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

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


def _resource_is_alive(
    worker: tt.RuntimeSessionWorker | tt.HardIsolatedRuntimeSessionWorker,
    resource: Any,
) -> bool:
    if isinstance(worker, tt.HardIsolatedRuntimeSessionWorker):
        assert resource is worker._process

        # Serialize observation against actual process disposal.
        if not worker._termination_lock.acquire(timeout=5.0):
            raise AssertionError(
                "Process lifecycle observation lock unavailable"
            )

        try:
            if worker.process_resources_released:
                outcome = worker.last_termination

                assert outcome is not None
                assert outcome["exit_confirmed"] is True
                assert type(outcome["exitcode"]) is int
                assert outcome["worker_pid"] == worker.worker_pid
                assert not worker.usable

                # Verify the actual CPython resource state.
                # An arbitrary ValueError is not sufficient.
                with pytest.raises(
                    ValueError,
                    match="^process object is closed$",
                ):
                    resource.is_alive()

                return False

            # An open process still requires its original
            # physical liveness check.
            alive = resource.is_alive()

            if not alive:
                assert resource.exitcode is not None

            return bool(alive)

        finally:
            worker._termination_lock.release()

    assert isinstance(worker, tt.RuntimeSessionWorker)
    assert resource is worker._thread
    return bool(resource.is_alive())


def _assert_resource_disposed(
    worker: tt.RuntimeSessionWorker | tt.HardIsolatedRuntimeSessionWorker,
    resource: Any,
) -> None:
    assert not _resource_is_alive(worker, resource)

    if isinstance(worker, tt.HardIsolatedRuntimeSessionWorker):
        assert worker.process_resources_released
        assert worker.cleanup_complete
        assert not worker.usable


def _wait_resource_exit(
    worker: tt.RuntimeSessionWorker | tt.HardIsolatedRuntimeSessionWorker,
    resource: Any,
    *,
    timeout: float,
) -> None:
    if isinstance(worker, tt.RuntimeSessionWorker):
        resource.join(timeout=timeout)
        return

    # Process.join() is invalid after disposal.
    # Preserve bounded waiting without touching a closed handle.
    deadline = time.monotonic() + timeout

    while _resource_is_alive(worker, resource):
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            raise AssertionError(
                "Retired process did not exit within cleanup budget"
            )

        time.sleep(min(0.01, remaining))


SESSION = "cp10-a631-session"
CLIENT = "synthetic-client"

REQUEST_A = "cp10-a631-first"
REQUEST_B = "cp10-a631-expired"
REQUEST_C = "cp10-a631-successor"

TEXT_A = "synthetic first input"
TEXT_B = "synthetic expired input"
TEXT_C = "synthetic successor input"


class _ReusableProbeSession:
    """Spawn-safe session with independent execution evidence."""

    def __init__(
        self,
        config,
        *,
        session_id,
        no_carryover,
        source_client,
    ):
        self.root = config.root

        self.state = SimpleNamespace(
            session_id=session_id,
        )

        self.instance_token = uuid.uuid4().hex
        self.executions = 0

    def close(self):
        pass

    def process_user_text(self, user_text, **kwargs):
        context = kwargs["_turn_context"]

        assert context.session_id == self.state.session_id
        assert context.can_continue()

        authority = context.daemon_execution_authority

        assert authority is not None

        # Use the real durable grant in the executing
        # thread/process, not the parent's receipt.
        with authority.guard():
            self.executions += 1

            record = {
                "user_text": user_text,
                "request_id": context.request_id,
                "turn_id": context.turn_id,
                "trace_id": context.trace_id,
                "session_id": context.session_id,
                "worker_generation": authority.worker_generation,
                "daemon_instance_id": authority.daemon_instance_id,
                "session_instance": self.instance_token,
                "execution_number": self.executions,
                "pid": os.getpid(),
                "thread_id": threading.get_ident(),
            }

            # Synthetic test evidence only.
            # No production memory or conversation write.
            with (
                self.root / "synthetic-executions.jsonl"
            ).open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(record) + "\n"
                )

        return {
            "ok": True,
            "answer_ok": True,
            "synthetic_probe": record,
        }


def submit(
    server,
    request_id,
    user_text,
):
    return server.submit_chat_job(
        request_id=request_id,
        user_text=user_text,
        session_id=SESSION,
        input_field="message",
        no_carryover=False,
        client=CLIENT,
    )


def execution_records(root):
    path = root / "synthetic-executions.jsonl"

    if not path.exists():
        return []

    return [
        json.loads(line)
        for line in path.read_text(
            encoding="utf-8"
        ).splitlines()
    ]


def durable_records(server):
    payload = json.loads(
        server._chat_state_path.read_text(
            encoding="utf-8"
        )
    )

    return {
        row["request_id"]: row
        for row in payload["jobs"]
    }


@pytest.mark.parametrize(
    "route",
    ["thread", "process"],
)
def test_real_worker_reused_after_confirmed_dispatch_refusal(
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
    refusals = []
    caller_requests = []

    def controlled_operation(
        worker,
        user_text,
        **kwargs,
    ):
        context = kwargs["_turn_context"]

        observed_workers.append(worker)
        caller_requests.append(context.request_id)

        assert context.can_continue()

        assert (
            context.check_daemon_execution_authority()
            is None
        )

        if context.request_id != REQUEST_B:
            return original_operation(
                worker,
                user_text,
                **kwargs,
            )

        # Expire after durable pickup and session
        # selection, but before actual worker dispatch.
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

            assert worker.usable
            assert context.cancelled

            refusals.append(context.request_id)
            raise

    monkeypatch.setattr(
        worker_class,
        "process_user_text",
        controlled_operation,
    )

    with _server(tmp_path, monkeypatch) as server:
        server._chat_worker_generation = 1

        # Keep the canonical get_session method.
        # Only the actual session factory is synthetic.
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
            assert job.turn_context is not None

            assert not (
                server._chat_execution_recovery_required
            )

            assert server._chat_queue.empty()
            assert server.state.chat_job_pending_count == 0

            return job

        first = process(
            REQUEST_A,
            TEXT_A,
        )

        assert first.status == "completed"
        assert first.result is not None
        assert first.result["ok"] is True

        worker = server.sessions[SESSION]

        assert type(worker) is worker_class
        assert worker.usable

        if route == "process":
            assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            resource = worker._process
            assert resource.is_alive()

            initial_identity = resource.pid

            assert initial_identity != os.getpid()

        else:
            assert isinstance(worker, tt.RuntimeSessionWorker)
            resource = worker._thread
            assert resource.is_alive()

            initial_identity = resource.ident

            assert initial_identity != threading.get_ident()

        before = execution_records(tmp_path)

        assert len(before) == 1
        assert before[0]["request_id"] == REQUEST_A
        assert before[0]["execution_number"] == 1

        expired = process(
            REQUEST_B,
            TEXT_B,
        )

        assert expired.status == "execution_timeout"

        assert expired.result is not None
        assert expired.result["ok"] is False
        assert expired.result["error_code"] == (
            "execution_timeout"
        )

        assert expired.result["worker_timeout_phase"] == (
            "worker_dispatch"
        )

        assert expired.turn_context is not None
        assert expired.turn_context.cancelled

        assert server.sessions.get(SESSION) is worker
        assert worker.usable

        assert execution_records(tmp_path) == before

        assert durable_records(server)[REQUEST_B][
            "status"
        ] == "execution_timeout"

        old_authority = (
            expired.turn_context.daemon_execution_authority
        )

        assert old_authority is not None

        with pytest.raises(
            DaemonExecutionAuthorityDenied
        ):
            with old_authority.guard():
                pytest.fail(
                    "Expired request retained durable authority"
                )

        successor = process(
            REQUEST_C,
            TEXT_C,
        )

        assert successor.status == "completed"
        assert successor.result is not None
        assert successor.result["ok"] is True

        assert server.sessions.get(SESSION) is worker
        assert worker.usable

        assert observed_workers == [
            worker,
            worker,
            worker,
        ]

        if route == "process":
            assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
            assert worker._process is resource
            assert resource.is_alive()
            assert worker._process.pid == initial_identity
        else:
            assert isinstance(worker, tt.RuntimeSessionWorker)
            assert worker._thread is resource
            assert resource.is_alive()
            assert resource.ident == initial_identity

        records = execution_records(tmp_path)

        assert len(records) == 2

        assert records[0] == before[0]

        assert [
            row["request_id"]
            for row in records
        ] == [REQUEST_A, REQUEST_C]

        assert [
            row["user_text"]
            for row in records
        ] == [TEXT_A, TEXT_C]

        assert [
            row["execution_number"]
            for row in records
        ] == [1, 2]

        assert (
            records[0]["session_instance"]
            == records[1]["session_instance"]
        )

        assert records[0]["pid"] == records[1]["pid"]

        assert (
            records[0]["thread_id"]
            == records[1]["thread_id"]
        )

        for record, job in (
            (records[0], first),
            (records[1], successor),
        ):
            context = job.turn_context

            assert record["request_id"] == job.request_id

            assert context is not None
            assert record["turn_id"] == context.turn_id
            assert record["trace_id"] == context.trace_id

            assert record["session_id"] == SESSION

            assert record["worker_generation"] == 1

            assert record["daemon_instance_id"] == (
                server.daemon_instance_id
            )

            assert job.result is not None
            assert job.result["synthetic_probe"] == record

        assert first.turn_context is not None
        assert expired.turn_context is not None
        assert successor.turn_context is not None
        contexts = [
            first.turn_context,
            expired.turn_context,
            successor.turn_context,
        ]

        assert len({
            context.turn_id
            for context in contexts
        }) == 3

        assert len({
            context.trace_id
            for context in contexts
        }) == 3

        for context in contexts:
            authority = context.daemon_execution_authority

            assert authority is not None

            with pytest.raises(
                DaemonExecutionAuthorityDenied
            ):
                with authority.guard():
                    pytest.fail(
                        "Terminal request regained authority"
                    )

        # Repeated admission returns historical jobs
        # without another worker dispatch.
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

        assert refusals == [REQUEST_B]
        assert server._chat_queue.empty()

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

        assert (
            server.state.chat_job_completed_count
            == 2
        )

        assert (
            server.state.chat_job_execution_timeout_count
            == 1
        )

    # The canonical test server shutdown must close
    # the actual worker resources.
    _assert_resource_disposed(worker, resource)
