from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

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
    _assert_resource_disposed,
)


REQUEST = "cp10-a625-original"
SESSION = "cp10-a625-session"
TEXT = "synthetic original input"
CLIENT = "synthetic-client"


class _RestartProbeSession:
    """Spawn-safe synthetic session with an execution witness."""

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

    def close(self):
        pass

    def process_user_text(self, user_text, **kwargs):
        # This marker must never be created by an
        # expired or recovered historical request.
        (self.root / "unexpected-execution").touch()

        return {
            "ok": False,
            "answer_ok": False,
            "error_code": "unexpected_synthetic_execution",
        }


def submit(
    server,
    *,
    request_id=REQUEST,
    user_text=TEXT,
):
    return server.submit_chat_job(
        request_id=request_id,
        user_text=user_text,
        session_id=SESSION,
        input_field="message",
        no_carryover=False,
        client=CLIENT,
    )


def ledger(server):
    return json.loads(
        server._chat_state_path.read_text(
            encoding="utf-8"
        )
    )


def original_row(server):
    return next(
        row for row in ledger(server)["jobs"]
        if row["request_id"] == REQUEST
    )


def make_worker(server, route):
    arguments = {
        "session_factory": _RestartProbeSession,
        "config": server.config,
        "session_id": SESSION,
        "no_carryover": False,
        "source_client": CLIENT,
        "command": "--chat",
        "timeout_seconds": 30.0,
    }

    if route == "process":
        return tt.HardIsolatedRuntimeSessionWorker(
            **arguments,
            startup_timeout_seconds=45.0,
        )

    return tt.RuntimeSessionWorker(**arguments)


@pytest.mark.parametrize("route", ["thread", "process"])
@pytest.mark.parametrize(
    "fault",
    ["none", "before_replace", "after_replace"],
)
def test_dispatch_timeout_recovery_never_replays(
    tmp_path,
    monkeypatch,
    route,
    fault,
):
    expected_source = (
        Path(__file__).resolve().parents[1]
        / "latka_jazn"
        / "core"
        / "runtime_daemon.py"
    )

    assert Path(daemon.__file__).resolve() == expected_source

    attempts = []
    calls = []
    refusals = []
    retired = []

    original_write = daemon.write_json_atomic

    # No production listener, model or memory.
    # Actual worker thread/process, synthetic session.
    with _server(tmp_path, monkeypatch) as first:
        first._chat_worker_generation = 1

        job, created, error = submit(first)

        assert job is not None
        assert created
        assert error is None
        assert _pickup(first) is job

        worker = make_worker(first, route)

        try:
            assert worker.usable

            if route == "process":
                assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
                assert worker._process.is_alive()
            else:
                assert isinstance(worker, tt.RuntimeSessionWorker)
                assert worker._thread.is_alive()

            original_operation = worker.process_user_text

            def operation(user_text, **kwargs):
                calls.append(user_text)

                context = kwargs["_turn_context"]

                assert context is job.turn_context
                assert context.can_continue()

                assert (
                    context.check_daemon_execution_authority()
                    is None
                )

                context.restrict_execution_deadline(
                    time.monotonic()
                )

                try:
                    return original_operation(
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

                    refusals.append(exc.phase)
                    raise

            def injected_write(
                path,
                value,
                *args,
                **kwargs,
            ):
                if path == first._chat_state_path:
                    row = next(
                        item for item in value["jobs"]
                        if item["request_id"] == REQUEST
                    )

                    if row["status"] == "execution_timeout":
                        attempts.append(fault)

                        assert (
                            job.execution_settlement_pending
                        )

                        assert not job.done_event.is_set()

                        if fault == "before_replace":
                            raise OSError(
                                "synthetic failure before replace"
                            )

                        if fault == "after_replace":
                            original_write(
                                path,
                                value,
                                *args,
                                **kwargs,
                            )

                            raise OSError(
                                "synthetic failure after replace"
                            )

                return original_write(
                    path,
                    value,
                    *args,
                    **kwargs,
                )

            with monkeypatch.context() as injection:
                injection.setattr(
                    worker,
                    "process_user_text",
                    operation,
                )

                injection.setattr(
                    first,
                    "get_session",
                    lambda *args, **kwargs: (
                        worker,
                        "synthetic_test",
                    ),
                )

                # Preserve actual registry eviction.
                # Resource closure is performed in
                # finally, deterministically.
                injection.setattr(
                    first,
                    "_close_session_worker_async",
                    retired.append,
                )

                injection.setattr(
                    daemon,
                    "write_json_atomic",
                    injected_write,
                )

                with first._sessions_lock:
                    first.sessions[SESSION] = worker

                first._process_chat_job(
                    job,
                    worker_generation=1,
                )

            assert calls == [TEXT]
            assert refusals == ["worker_dispatch"]
            assert attempts == [fault]

            assert job.terminal()
            assert job.done_event.is_set()
            assert not job.execution_settlement_pending

            assert not (
                tmp_path / "unexpected-execution"
            ).exists()

            context = job.turn_context

            assert context is not None
            assert context.cancelled

            old_authority = (
                context.daemon_execution_authority
            )

            assert old_authority is not None

            old_instance = first.daemon_instance_id
            fingerprint = job.request_fingerprint

            assert fingerprint

            if fault == "none":
                assert job.status == "execution_timeout"
                assert not retired
                assert first.sessions.get(SESSION) is worker

                assert not (
                    first._chat_execution_recovery_required
                )

            else:
                assert job.status == "failed"
                assert retired == [worker]
                assert SESSION not in first.sessions

                assert (
                    first._chat_execution_recovery_required
                )

                assert job.result is not None

                assert job.result["must_not_replay"] is True

                assert (
                    job.result["durable_revocation_verified"]
                    is False
                )

            expected_disk_status = (
                "running"
                if fault == "before_replace"
                else "execution_timeout"
            )

            assert (
                original_row(first)["status"]
                == expected_disk_status
            )

            # Do not let the original watchdog
            # repair the record before restart.
            ledger_path = first._chat_state_path
            ledger_before_restart = ledger_path.read_bytes()

        finally:
            # Remove only this test's worker from
            # the registry and close its real resources.
            with first._sessions_lock:
                if first.sessions.get(SESSION) is worker:
                    first.sessions.pop(SESSION)

                first._active_session_ids.discard(SESSION)

            worker.close()

            if route == "process":
                assert isinstance(worker, tt.HardIsolatedRuntimeSessionWorker)
                _assert_resource_disposed(worker, worker._process)
            else:
                assert isinstance(worker, tt.RuntimeSessionWorker)
                assert not worker._thread.is_alive()

    # The first server is closed. Its ledger retains
    # the exact outcome of the injected fault.
    assert ledger_path.read_bytes() == ledger_before_restart

    with _server(
        tmp_path,
        monkeypatch,
        bootstrap_background_owner=True,
    ) as second:
        assert second.daemon_instance_id != old_instance
        assert second._chat_authority_claimed
        assert not second._chat_execution_recovery_required

        assert (
            ledger(second)["execution_daemon_instance_id"]
            == second.daemon_instance_id
        )

        assert second._chat_queue.empty()

        monkeypatch.setattr(
            second,
            "get_session",
            lambda *args, **kwargs: pytest.fail(
                "Recovered request reached session dispatch"
            ),
        )

        # The old instance cannot authorize publication
        # after durable owner transfer.
        with pytest.raises(
            DaemonExecutionAuthorityDenied
        ):
            with old_authority.guard():
                pytest.fail("Old instance regained authority")

        recovered = second.get_chat_job(REQUEST)

        assert recovered is not None
        assert recovered is not job
        assert recovered.request_id == REQUEST
        assert recovered.request_fingerprint == fingerprint
        assert recovered.user_text == ""
        assert recovered.terminal()
        assert recovered.done_event.is_set()

        assert recovered.turn_context is None
        assert recovered.result is not None
        assert recovered.result["ok"] is False

        assert (
            recovered.result["automatic_replay_performed"]
            is False
        )

        assert recovered.result.get(
            "final_visible_text"
        ) in (None, "")

        if fault == "before_replace":
            assert (
                recovered.status
                == "recovered_after_restart"
            )

            assert (
                recovered.recovery_disposition
                == "failed_without_replay"
            )

        else:
            assert recovered.status == "execution_timeout"
            assert recovered.result["must_not_replay"] is True

        # Exact identity retries return the existing
        # historical receipt, never another dispatch.
        for _ in range(3):
            duplicate, created, error = submit(second)

            assert duplicate is recovered
            assert not created
            assert error is None
            assert second._chat_queue.empty()

        conflicting, created, error = submit(
            second,
            user_text="different synthetic input",
        )

        assert conflicting is None
        assert not created
        assert error is not None
        assert error["error_code"] == "request_id_conflict"

        assert second._chat_queue.empty()

        # Recovery is not a permanent ban on distinct
        # future requests under a new verified owner.
        fresh, created, error = submit(
            second,
            request_id="cp10-a625-successor",
            user_text="synthetic new request",
        )

        assert fresh is not None
        assert fresh is not recovered
        assert created
        assert error is None

        duplicate, created, error = submit(second)

        assert duplicate is recovered
        assert not created
        assert error is None

        assert _pickup(second) is fresh
        assert second._chat_queue.empty()

        # Intentionally do not execute the fresh turn.
        # This test verifies admission, not inference.
        assert calls == [TEXT]

        assert not (
            tmp_path / "unexpected-execution"
        ).exists()

        rows = ledger(second)["jobs"]

        assert sum(
            row["request_id"] == REQUEST
            for row in rows
        ) == 1

        assert sum(
            row["request_id"] == fresh.request_id
            for row in rows
        ) == 1
