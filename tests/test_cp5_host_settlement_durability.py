"""CP5: verify the canonical host store under synthetic write and binding faults."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from latka_jazn.core import chatgpt_host_pending_store as store
from tests.test_finalization_crash_atomicity import _request, _finalize
from tests.test_finalization_projection_recovery import _records, _recover


def test_atomic_record_flush_failure_preserves_prior_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "synthetic.json"
    store._atomic_write(path, {"state": "old"})
    before = path.read_bytes()
    def fail(_fd: int) -> None:
        raise OSError("synthetic flush failure")
    with monkeypatch.context() as fault:
        fault.setattr(store.os, "fsync", fail)
        with pytest.raises(OSError, match="synthetic flush failure"):
            store._atomic_write(path, {"state": "new"})
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("field", ["daemon_request_id", "trace_id", "session_continuity_commit_sha256"])
def test_claim_refuses_changed_binding_with_original_hash(tmp_path: Path, field: str) -> None:
    reply = _request(tmp_path)
    path = next(tmp_path.rglob("pending/*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    record["binding"][field] = "synthetic-foreign"
    path.write_text(json.dumps(record), encoding="utf-8")
    before = path.read_bytes()
    result, errors = _finalize(tmp_path, reply)
    assert result is None and errors == ["host_request:stored_host_request_binding_hash_mismatch"]
    assert path.read_bytes() == before
    assert not list(tmp_path.rglob("claimed/*.json"))
    assert not list(tmp_path.rglob("consumed/*.json"))


@pytest.mark.parametrize("field", ["daemon_request_id", "session_continuity_commit_sha256", "projection_hash"])
def test_recovery_refuses_changed_settlement_binding(tmp_path: Path, field: str) -> None:
    reply = _request(tmp_path)
    result, errors = _finalize(tmp_path, reply)
    assert result is not None and not errors
    path = next(tmp_path.rglob("consumed/*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    if field == "projection_hash":
        record["final_visible_capture"]["prepared_projection"]["client_context"]["host_request_contract_hash"] = "a" * 64
        reason = "committed_host_request_projection_binding_mismatch"
    else:
        record["binding"][field] = "synthetic-foreign"
        reason = "stored_host_request_binding_hash_mismatch"
    path.write_text(json.dumps(record), encoding="utf-8")
    before = path.read_bytes()
    count = len(_records(tmp_path))
    with pytest.raises(store.HostRequestStoreError, match=reason):
        _recover(tmp_path, reply["turn_id"])
    assert path.read_bytes() == before
    assert len(_records(tmp_path)) == count
    replay, errors = _finalize(tmp_path, reply)
    assert replay is None and errors == ["host_request:host_request_replay_detected"]


def test_failure_after_acceptance_rename_does_not_replay_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reply = _request(tmp_path)
    def fail(_source: Path, _destination: Path) -> None:
        raise OSError("synthetic post-rename sync failure")
    with monkeypatch.context() as fault:
        fault.setattr(store, "_sync_settlement_directories", fail)
        result, errors = _finalize(tmp_path, reply)
    assert result is None and errors == ["host_persistence_indeterminate:OSError"]
    path = next(tmp_path.rglob("consumed/*.json"))
    before = path.read_bytes()
    assert not list(tmp_path.rglob("claimed/*.json"))
    assert not [r for r in _records(tmp_path) if r.get("event_type") == "final_visible_assistant_reply"]
    replay, errors = _finalize(tmp_path, reply)
    assert replay is None and errors == ["host_request:host_request_replay_detected"]
    for _ in range(2):
        restored = _recover(tmp_path, reply["turn_id"])
        assert restored["acceptance_state"] == "already_committed"
        assert restored["capture"]["projection_status"] == "published"
    assert path.read_bytes() == before
    assert len([r for r in _records(tmp_path) if r.get("event_type") == "final_visible_assistant_reply"]) == 1
