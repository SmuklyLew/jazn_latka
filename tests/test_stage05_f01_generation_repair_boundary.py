"""F01-D.4: monotonic generations, historical revocation and phase-2 owner boundary."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from latka_jazn.core import runtime_daemon as daemon
from latka_jazn.core import chatgpt_host_pending_store as host_store
from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthorityDenied
from latka_jazn.memory.memory_sync_contracts import MemorySyncMode
from latka_jazn.memory.memory_sync_controller import MemorySyncController
from test_memory_sync_controller import _FakeSyncRuntime, _cfg
from test_stage05_f01_daemon_execution_generation_fence import _binding
from test_stage05_f01_execution_settlement_fence import _server, _submit, _pickup
from test_stage05_f01_phase2_settlement_fence import _pending


def test_terminal_persistence_preserves_durable_generation_without_running_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job, created, error = _submit(server, "generation")
        assert job is not None and created and error is None
        assert _pickup(server) is job

        class Session:
            state = SimpleNamespace(session_id=job.session_id)

            def process_user_text(self, user_text: str, **kwargs: Any) -> dict[str, Any]:
                data = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
                assert data["active_worker_generation"] == 7
                return {"ok": True, "answer_ok": True, "final_visible_text": "synthetic"}

        monkeypatch.setattr(server, "get_session", lambda *_a, **_k: (Session(), "payload"))
        server._process_chat_job(job, worker_generation=7)
        assert job.status == "completed"
        settled = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        assert settled["active_worker_generation"] == 7
        other, created, error = _submit(server, "unrelated")
        assert other is not None and created and error is None
        after = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        assert after["active_worker_generation"] == 7
        assert job.turn_context is not None and job.turn_context.daemon_execution_authority is not None
        with pytest.raises(DaemonExecutionAuthorityDenied):
            with job.turn_context.daemon_execution_authority.guard():
                pytest.fail("completed row authorized execution")


@pytest.mark.parametrize("status", ["completed", "awaiting_host_finalization"])
def test_historical_repair_requires_no_running_authority(tmp_path: Path, status: str) -> None:
    _, authority, payload = _binding(tmp_path)
    payload["jobs"][0]["status"] = status
    payload["active_worker_generation"] += 1
    daemon.write_json_atomic(authority.ledger_path, payload, durable=True)
    before = authority.ledger_path.read_bytes()
    with authority.revocation_repair_guard():
        pass
    with pytest.raises(DaemonExecutionAuthorityDenied):
        with authority.guard():
            pytest.fail("historical repair authorized execution")
    assert authority.ledger_path.read_bytes() == before


@pytest.mark.parametrize("fault", [
    "owner", "row_owner", "process", "generation_regression", "running_old",
    "row_generation", "trace", "witness",
])
def test_historical_repair_denies_unverified_owner_or_lineage(tmp_path: Path, fault: str) -> None:
    _, authority, payload = _binding(tmp_path)
    row = payload["jobs"][0]
    row["status"] = "completed"
    payload["active_worker_generation"] += 1
    if fault == "owner":
        payload["execution_daemon_instance_id"] = "replacement"
    elif fault == "row_owner":
        row["execution_daemon_instance_id"] = "replacement"
    elif fault == "process":
        authority = replace(authority, daemon_identity_token="wrong")
    elif fault == "generation_regression":
        payload["active_worker_generation"] = authority.worker_generation - 1
    elif fault == "running_old":
        row["status"] = "running"
    elif fault == "row_generation":
        row["worker_generation"] += 1
    elif fault == "trace":
        row["execution_trace_id"] = "wrong"
    elif fault == "witness":
        daemon.write_json_atomic(authority.witness_path, {}, durable=True)
    daemon.write_json_atomic(authority.ledger_path, payload, durable=True)
    before = authority.ledger_path.read_bytes()
    with pytest.raises(DaemonExecutionAuthorityDenied):
        with authority.revocation_repair_guard():
            pytest.fail("unverified historical repair")
    assert authority.ledger_path.read_bytes() == before


def test_phase2_old_owner_denied_before_host_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch)
        payload = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        payload["execution_daemon_instance_id"] = "replacement"
        daemon.write_json_atomic(server._chat_state_path, payload, durable=True)
        before = server._chat_state_path.read_bytes()
        monkeypatch.setattr(host_store, "host_request_lifecycle_state",
                            lambda *_a, **_k: pytest.fail("old owner entered host store"))
        result = server.finalize_public_host_candidate(
            authority={"request_id": job.request_id, "daemon_instance_id": server.daemon_instance_id,
                       "turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                       "host_request_contract_hash": job.host_request_contract_hash},
            candidate={"turn_id": job.host_turn_id, "trace_id": job.host_trace_id,
                       "host_request_contract_hash": job.host_request_contract_hash},
            chat_bridge_meta={}, contract={}, host_action_evidence=[],
        )["result"]
        assert result["accepted"] is False
        assert result["error_code"] == "phase2_durable_owner_unverified"
        assert result["recovery_required"] is True
        assert result["must_not_replay"] is True
        assert "final_visible_text" not in result
        assert server._chat_state_path.read_bytes() == before


@pytest.mark.parametrize("force", [False, True])
def test_memory_sync_recovery_cannot_be_bypassed_by_force(tmp_path: Path, force: bool) -> None:
    fake = _FakeSyncRuntime(MemorySyncMode.BACKUP)
    controller = MemorySyncController(
        _cfg(tmp_path, mode="backup"), sync_runtime=fake,
        recovery_blocked=lambda: True,
    )
    assert controller.tick(force=force) is None
    assert fake.calls == 0
    assert controller.status_payload()["state"] == "paused_runtime_busy"
