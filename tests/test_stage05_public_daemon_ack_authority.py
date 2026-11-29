"""A public daemon ACK requires an intact committed capture, not a claimed outcome."""
from pathlib import Path
from typing import Any

import pytest

from latka_jazn.core import runtime_daemon
from latka_jazn.core import chatgpt_host_pending_store as store
from latka_jazn.version import PACKAGE_VERSION_FULL
from test_stage05_f01_execution_settlement_fence import _server
from test_stage05_f01_phase2_settlement_fence import _pending


@pytest.mark.parametrize("case", ["valid", "missing", "wrong_request", "wrong_turn", "wrong_trace", "wrong_hash", "unknown_job"])
def test_public_accepted_ack_requires_durable_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    # Keep the focused capture fault injection, but use real admission/owner.
    with _server(tmp_path, monkeypatch) as server:
        job = _pending(server, monkeypatch, runtime_version=PACKAGE_VERSION_FULL)
        assert job.host_turn_id is not None and job.host_trace_id is not None
        assert job.host_request_contract_hash is not None
        digest = job.host_request_contract_hash
        request_id = "unknown" if case == "unknown_job" else job.request_id
        binding = {"daemon_request_id": job.request_id, "turn_id": job.host_turn_id,
                   "trace_id": job.host_trace_id}
        record: dict[str, Any] = {"binding": binding, "request_contract_hash": digest}
        if case == "wrong_request":
            binding["daemon_request_id"] = "other"
        elif case == "wrong_turn":
            binding["turn_id"] = "other"
        elif case == "wrong_trace":
            binding["trace_id"] = "other"
        elif case == "wrong_hash":
            record["request_contract_hash"] = "b" * 64

        def read(*_a: Any, **_k: Any) -> dict[str, Any]:
            if case == "missing":
                raise store.HostRequestStoreError("committed_host_request_missing")
            return record

        calls: list[dict[str, Any]] = []

        def settle(**kwargs: Any) -> tuple[runtime_daemon.DaemonChatJob, None]:
            calls.append(kwargs)
            return job, None

        monkeypatch.setattr(store, "read_committed_host_request", read)
        monkeypatch.setattr(server, "note_host_finalization", settle)
        result, error = server.note_public_host_finalization(
            request_id=request_id, turn_id=job.host_turn_id, trace_id=job.host_trace_id,
            request_contract_hash=digest, outcome="accepted", reason="synthetic", terminal=True,
        )
        if case == "valid":
            assert error is None and result is job
            assert len(calls) == 1
            assert calls[0]["request_id"] == job.request_id
        else:
            assert error is not None
            assert error["ok"] is False
            assert not calls
            assert job.status == "awaiting_host_finalization"
            assert job.host_finalization_attempt_count == 0
