"""Shutdown cannot claim success while durable execution authority is uncertain."""
from unittest.mock import Mock

import pytest

from latka_jazn.core import runtime_daemon as daemon
from test_runtime_daemon_timeout_retirement import isolated_server


@pytest.mark.parametrize(
    "latched, verified, degraded",
    [
        (False, True, False),
        (False, False, True),
        (True, False, True),
        (True, True, True),
    ],
    ids=["confirmed", "persist-failed", "revocation-failed", "latched-recovery"],
)
def test_shutdown_requires_durable_execution_settlement(
    isolated_server, monkeypatch, latched, verified, degraded,
):
    server, _ = isolated_server
    job = daemon.DaemonChatJob(
        request_id="shutdown-revocation-fixture",
        user_text="synthetic test",
        input_field="user_text",
        session_id="isolated",
        no_carryover=False,
        client="test",
        status="running",
        execution_settlement_pending=True,
    )
    server.chat_jobs[job.request_id] = job
    server.state.status = "running"
    server.state.chat_job_pending_count = 1
    server._chat_execution_recovery_required = latched
    persist = Mock(return_value=verified)
    revoke = Mock(return_value=verified)
    monkeypatch.setattr(server, "_persist_chat_jobs_locked", persist)
    monkeypatch.setattr(server, "_revoke_latched_execution_locked", revoke)
    server.close_sessions()
    if latched:
        revoke.assert_called_once_with(job)
        persist.assert_not_called()
    else:
        persist.assert_called_once_with(stage="shutdown_execution_revoked")
        revoke.assert_not_called()
    assert job.status == "cancelled" and job.done_event.is_set()
    assert not job.execution_settlement_pending
    assert job.result is not None
    assert job.result["must_not_replay"] is True
    assert job.result["must_not_resubmit_user_message"] is True
    assert server.state.chat_job_pending_count == 0
    if latched or not verified:
        assert server._chat_execution_recovery_required
        assert job.result["recovery_required"] is True
        assert job.result["durable_revocation_verified"] is verified
    assert (server.state.status == "shutdown_degraded") is degraded


def test_shutdown_preserves_recovery_latch_without_running_jobs(isolated_server):
    server, _ = isolated_server
    server.state.status = "running"
    server._chat_execution_recovery_required = True
    assert not server.chat_jobs
    server.close_sessions()
    assert server._chat_execution_recovery_required
    assert server.state.status == "shutdown_degraded"
