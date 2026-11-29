"""Owning-daemon recovery repairs a proved commit without accepting another turn."""
from pathlib import Path
from typing import Any

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import chatgpt_host_pending_store as store
from latka_jazn.core.conversation_turn_api import RunnerOperations
from test_stage05_f01_phase2_settlement_fence import _committed_job


@pytest.mark.parametrize("case", ["complete", "historical", "wrong_hash", "wrong_request",
                                  "active_session", "partial", "failed_read"])
def test_owning_daemon_repairs_only_exact_committed_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    with _committed_job(tmp_path, monkeypatch, historical=case == "historical") as (server, job):
        assert job.host_turn_id and job.host_trace_id and job.host_request_contract_hash
        record = store.read_committed_host_request(tmp_path, turn_id=job.host_turn_id)
        expected_call = (job.host_turn_id, job.request_id)
        if case == "wrong_hash":
            record["request_contract_hash"] = "c" * 64
        if case == "wrong_request":
            record["binding"]["daemon_request_id"] = "other"
        if case == "active_session":
            server.chat_jobs["other"] = daemon.DaemonChatJob(
                request_id="other", user_text="synthetic", input_field="message",
                session_id=job.session_id, no_carryover=False, client="test", status="running",
            )

        def read(*_a: Any, **_k: Any) -> dict[str, Any]:
            if case == "failed_read":
                raise store.HostRequestStoreError("synthetic")
            return record

        calls: list[tuple[str, str]] = []

        def repair(*, config: Any, turn_id: str, request_id: str) -> dict[str, Any]:
            assert config is server.config
            calls.append((turn_id, request_id))
            return {"acceptance_state": "already_committed",
                    "capture": {"projection_status": "published"},
                    "conversation": {"ok": True}, "session": {"saved": case != "partial"}}

        monkeypatch.setattr(store, "read_committed_host_request", read)
        monkeypatch.setattr(RunnerOperations, "recover_projection", staticmethod(repair))
        before = job.status
        before_result = job.result
        with server._chat_jobs_lock:
            server._recover_committed_job_projections_locked(job)
        expected = {"complete": "published", "historical": "published",
                    "wrong_hash": "binding_mismatch", "wrong_request": "binding_mismatch",
                    "active_session": "deferred_active_session", "partial": "pending_recovery",
                    "failed_read": "pending_recovery"}[case]
        assert job.host_projection_recovery_status == expected
        assert job.status == before
        assert job.result == before_result
        assert calls == ([expected_call] if case in {"complete", "historical", "partial"} else [])
        with server._chat_jobs_lock:
            server._recover_committed_job_projections_locked(job)
        if case in {"complete", "historical"}:
            assert calls == [expected_call]
        if case == "partial":
            assert calls == [expected_call, expected_call]
