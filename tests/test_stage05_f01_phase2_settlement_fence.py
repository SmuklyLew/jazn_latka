"""F01-D.4: phase-2 notification and successor release require durable evidence."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import chatgpt_host_pending_store as host_store
from test_host_finalization_gate import _host_pending_result
from test_stage05_f01_execution_settlement_fence import _server, _submit, _pickup


def _pending(
    server: daemon.JaznDaemonServer, monkeypatch: pytest.MonkeyPatch,
    *, runtime_version: str | None = None,
) -> daemon.DaemonChatJob:
    job, created, error = _submit(server, "phase2", host=True)
    assert job is not None and created and error is None
    assert _pickup(server) is job

    class Session:
        state = SimpleNamespace(session_id=job.session_id)

        def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
            result = _host_pending_result(user_text, turn_context=kwargs["_turn_context"])
            if runtime_version is not None:
                # The actual phase-1 publisher calculates the immutable binding.
                # Never edit a stored binding or rehash a persisted request.
                result["runtime_version"] = runtime_version
                result["final_response_contract"]["runtime_version"] = runtime_version
            return result

    monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (Session(), "payload"))
    server._process_chat_job(job, worker_generation=1)
    assert job.phase_result_ready()
    return job


def _notify(server: daemon.JaznDaemonServer, job: daemon.DaemonChatJob, outcome: str):
    return server.note_host_finalization(
        request_id=job.request_id, turn_id=str(job.host_turn_id),
        trace_id=str(job.host_trace_id), request_contract_hash=str(job.host_request_contract_hash),
        outcome=outcome, reason="synthetic", terminal=outcome in {"accepted", "expired"},
    )


@pytest.mark.parametrize("outcome", [
    "accepted", "expired", "rejected", "regeneration_requested", "hash_rejected", "replay_rejected",
])
@pytest.mark.parametrize("fault", ["before_replace", "after_replace"])
def test_all_phase2_notifications_require_verified_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str, fault: str,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        original_write = daemon.write_json_atomic
        before = server._chat_state_path.read_bytes()
        attempts: list[str] = []

        def injected(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                attempts.append(fault)
                if fault == "before_replace":
                    raise OSError("synthetic phase2 failure before replace")
                original_write(path, value, *args, **kwargs)
                raise OSError("synthetic phase2 failure after replace")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", injected)
            result, error = _notify(server, job, outcome)
        assert attempts == [fault]
        assert result is job and error is not None
        assert error["error_code"] == "host_finalization_job_persist_failed"
        assert error["recovery_required"] is True
        assert server._chat_execution_recovery_required
        assert job.host_settlement_unverified
        assert not job.phase_result_ready()
        snapshot = job.snapshot()
        assert snapshot["ok"] is False
        assert snapshot["job_status"] == "failed"
        assert snapshot["result"]["must_not_replay"] is True
        assert snapshot["result"]["must_not_claim_runtime_voice"] is True
        assert "final_visible_text" not in snapshot["result"]
        if fault == "before_replace":
            assert server._chat_state_path.read_bytes() == before
        # A status poll and repeated notification cannot acknowledge the
        # ambiguous transition or initiate another phase-2 attempt.
        assert server.get_chat_job(job.request_id) is job
        assert job.snapshot()["ok"] is False
        _, retry_error = _notify(server, job, outcome)
        assert retry_error is not None and retry_error["recovery_required"] is True
        denied, created, error = _submit(server, "fresh")
        assert denied is None and not created and error is not None
        assert error["error_code"] == "daemon_chat_execution_recovery_required"


def test_invalid_notification_does_not_change_attempt_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        before = server._chat_state_path.read_bytes()
        attempts = job.host_finalization_attempt_count
        reason = job.host_finalization_reason
        _, error = _notify(server, job, "invalid")
        assert error is not None and error["error_code"] == "host_finalization_outcome_invalid"
        assert job.host_finalization_attempt_count == attempts
        assert job.host_finalization_reason == reason
        assert server._chat_state_path.read_bytes() == before
        assert job.phase_result_ready()


def test_failed_predecessor_ack_does_not_release_waiting_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        successor, created, error = server.submit_chat_job(
            request_id="successor", user_text="synthetic", session_id=job.session_id,
            input_field="message", no_carryover=False, client="chatgpt_daemon_bridge",
        )
        assert successor is not None and created and error is None
        assert successor.status == daemon.DAEMON_CHAT_JOB_HOST_WAIT_STATE
        assert server._chat_queue.empty()
        original_write = daemon.write_json_atomic

        def fail(path: Path, value: Any, *args: Any, **kwargs: Any) -> Any:
            if path == server._chat_state_path:
                raise OSError("synthetic predecessor ACK failure")
            return original_write(path, value, *args, **kwargs)

        with monkeypatch.context() as injection:
            injection.setattr(daemon, "write_json_atomic", fail)
            _, error = _notify(server, job, "accepted")
        assert error is not None
        assert server._chat_execution_recovery_required
        assert successor.status == daemon.DAEMON_CHAT_JOB_HOST_WAIT_STATE
        assert server._chat_queue.empty()


def test_phase2_cannot_enter_store_while_recovery_is_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        server._chat_execution_recovery_required = True
        monkeypatch.setattr(host_store, "host_request_lifecycle_state",
                            lambda *_a, **_k: pytest.fail("unverified phase2 entered host store"))
        result = server.finalize_public_host_candidate(
            authority={"request_id": job.request_id, "daemon_instance_id": server.daemon_instance_id,
                       "turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                       "host_request_contract_hash": job.host_request_contract_hash},
            candidate={"turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                       "host_request_contract_hash": job.host_request_contract_hash},
            chat_bridge_meta={}, contract={}, host_action_evidence=[],
        )["result"]
        assert result["accepted"] is False
        assert result["error_code"] == "phase2_daemon_recovery_required"
        assert result["recovery_required"] is True
        assert result["must_not_replay"] is True
        assert "final_visible_text" not in result


@contextmanager
def _committed_job(
    root: Path, monkeypatch: pytest.MonkeyPatch, *, historical: bool = False,
) -> Iterator[tuple[daemon.JaznDaemonServer, daemon.DaemonChatJob]]:
    from latka_jazn.version import PACKAGE_VERSION_FULL
    from latka_jazn.tools.chatgpt_host_bridge_helper import build_chatgpt_host_visible_reply_payload
    from test_finalization_crash_atomicity import _finalize

    with ExitStack() as stack:
        server = stack.enter_context(_server(root, monkeypatch))
        job = _pending(server, monkeypatch, runtime_version=PACKAGE_VERSION_FULL)
        assert job.result is not None and job.host_turn_id is not None
        candidate, missing = build_chatgpt_host_visible_reply_payload(
            job.result, final_text="Rozumiem Twoją wiadomość.",
        )
        assert candidate is not None and not missing
        result, errors = _finalize(root, candidate)
        assert result is not None and not errors
        settled, error = _notify(server, job, "accepted")
        assert settled is job and error is None and job.status == "completed"
        if historical:
            server = stack.enter_context(_server(root, monkeypatch))
            job = server.chat_jobs[job.request_id]
            assert job.status == "recovered_after_restart"
            assert job.recovery_disposition == "completed_request_result_unavailable"
        assert server._chat_authority_claimed
        yield server, job
