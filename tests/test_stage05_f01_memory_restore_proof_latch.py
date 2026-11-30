"""CP9: evidence cannot disappear silently; host/admission audit is read-only."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from latka_jazn.core.chatgpt_host_pending_store import (
    claim_pending_host_request, consume_claimed_host_request, persist_pending_host_request,
)
from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.tools.memory_restore_history import RestoreHistoryError
from latka_jazn.tools.memory_restore_phase2_audit import audit_phase2_bindings
from latka_jazn.tools.memory_restore_snapshot_evidence import RestoreSnapshotEvidenceError
from test_stage05_f01_memory_restore_snapshot_evidence import staged, _claim, _verify, _proof
from test_turn_settlement_authority_convergence import _bridge


@pytest.mark.parametrize("damage", ["drop_table", "delete_row", "rehash_proof", "clear_latch"])
def test_previously_committed_snapshot_proof_cannot_be_rebuilt(staged, damage):
    _claim(staged)
    result = _verify(staged)
    registry, anchor, _, _ = staged
    with closing(sqlite3.connect(anchor.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 2
        assert con.execute("SELECT snapshot_proof_sha256 FROM memory_restore_history_anchor").fetchone()[0] == result.proof_sha256
        if damage == "drop_table":
            con.execute("DROP TABLE memory_restore_snapshot_evidence")
        elif damage == "delete_row":
            con.execute("DELETE FROM memory_restore_snapshot_evidence")
        elif damage == "clear_latch":
            con.execute("UPDATE memory_restore_history_anchor SET snapshot_proof_sha256=NULL")
        else:
            raw = '{"replacement":true}'
            con.execute("UPDATE memory_restore_snapshot_evidence SET proof_json=?,proof_sha256=?",
                        (raw, hashlib.sha256(raw.encode()).hexdigest()))
        con.commit()
    before = anchor.path.read_bytes()
    with pytest.raises(RestoreSnapshotEvidenceError, match="proof_conflict"):
        _verify(staged)
    with pytest.raises(RestoreHistoryError, match="proof_conflict"):
        _claim(staged)
    assert anchor.path.read_bytes() == before
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)


def test_latch_and_proof_bind_same_claim(staged):
    _claim(staged)
    result = _verify(staged)
    assert _verify(staged) == result
    assert _claim(staged).floor_epoch == result.floor_epoch
    with closing(sqlite3.connect(staged[1].path)) as con:
        assert con.execute("SELECT snapshot_proof_sha256 FROM memory_restore_history_anchor").fetchone()[0] == _proof(staged)[1]


def _pending(root: Path, request_id: str = "request-1", turn_id: str = "turn-1"):
    bridge = _bridge(request_id=request_id, turn_id=turn_id, trace_id="trace-1", user_text="synthetic")
    pending = persist_pending_host_request(root, bridge)
    row = {
        "request_id": request_id, "host_turn_id": turn_id, "host_trace_id": "trace-1",
        "host_request_contract_hash": pending["request_contract_hash"],
        "user_text_sha256": bridge["user_text_sha256"], "status": "awaiting_host_finalization",
    }
    return row


def test_audit_missing_host_record(tmp_path):
    row = _pending(tmp_path)
    workspace = workspace_runtime_path(tmp_path)
    directory = workspace / "chatgpt_host_bridge" / "pending"
    next(directory.glob("*.json")).unlink()
    result = audit_phase2_bindings(tmp_path, workspace, [row])
    assert result["counts"] == {"missing_host_record": 1}
    assert result["records"][0]["replay_policy"] == "never_replay_during_restore"


def test_audit_orphan_host_record(tmp_path):
    _pending(tmp_path)
    result = audit_phase2_bindings(tmp_path, workspace_runtime_path(tmp_path), [])
    assert result["counts"] == {"orphan_host_record": 1}
    assert not result["reconciliation_complete"]


def test_audit_duplicate_host_binding(tmp_path):
    row = _pending(tmp_path)
    workspace = workspace_runtime_path(tmp_path)
    source = next((workspace / "chatgpt_host_bridge" / "pending").glob("*.json"))
    destination = workspace / "chatgpt_host_bridge" / "claimed" / source.name
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(source.read_bytes())
    result = audit_phase2_bindings(tmp_path, workspace, [row])
    assert result["counts"] == {"duplicate_host_binding": 2}


@pytest.mark.parametrize("damage", ["trace", "contract", "filename", "state"])
def test_audit_conflicting_or_malformed_host_record(tmp_path, damage):
    row = _pending(tmp_path)
    workspace = workspace_runtime_path(tmp_path)
    path = next((workspace / "chatgpt_host_bridge" / "pending").glob("*.json"))
    if damage == "trace":
        row["host_trace_id"] = "different"
        expected = "conflicting_host_binding"
    elif damage == "filename":
        path.rename(path.with_name("wrong.json"))
        expected = "malformed_host_record"
    else:
        body = json.loads(path.read_text(encoding="utf-8"))
        if damage == "contract":
            body["binding"]["timestamp_header"] = "changed"
            expected = "conflicting_host_binding"
        else:
            body["state"] = "consumed"
            expected = "conflicting_host_state"
        path.write_text(json.dumps(body), encoding="utf-8")
    result = audit_phase2_bindings(tmp_path, workspace, [row])
    assert result["counts"] == {expected: 1}


def test_consumed_without_valid_capture_never_becomes_accepted(tmp_path):
    row = _pending(tmp_path)
    claim_pending_host_request(tmp_path, turn_id="turn-1", request_contract_hash=row["host_request_contract_hash"])
    consume_claimed_host_request(tmp_path, turn_id="turn-1", request_contract_hash=row["host_request_contract_hash"])
    result = audit_phase2_bindings(tmp_path, workspace_runtime_path(tmp_path), [row])
    assert result["counts"] == {"unverified_host_settlement": 1}
    assert not result["publication_allowed"]


def test_real_accepted_capture_without_delivered_ack_remains_unresolved(tmp_path, monkeypatch):
    from test_stage05_f01_phase2_settlement_fence import _committed_job
    # The helper uses ROOT/workspace_runtime as its marker location. The
    # autouse fixture normally redirects the canonical workspace elsewhere.
    # Align both paths explicitly inside this isolated synthetic ROOT.
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", "$ROOT/workspace_runtime")
    with _committed_job(tmp_path, monkeypatch) as (server, job):
        workspace = workspace_runtime_path(tmp_path)
        assert server._chat_state_path.parent == workspace
        ledger = json.loads(server._chat_state_path.read_text(encoding="utf-8"))
        result = audit_phase2_bindings(tmp_path, workspace, ledger["jobs"])
        # Canonical committed capture is verified. Notification can be
        # pending because _committed_job directly invokes daemon ACK.
        counts = result["counts"]
        assert sum(counts.get(key, 0) for key in (
            "accepted_capture_acknowledged", "accepted_capture_projection_unresolved",
        )) == 1, counts
        assert not result["reconciliation_complete"]
        assert all(record["replay_policy"] == "never_replay_during_restore" for record in result["records"])


def test_audit_refuses_alternate_workspace(tmp_path):
    row = _pending(tmp_path)
    canonical = workspace_runtime_path(tmp_path)
    alternate = tmp_path / "alternate"
    alternate.mkdir()
    assert alternate != canonical
    with pytest.raises(ValueError, match="phase2_workspace_mismatch"):
        audit_phase2_bindings(tmp_path, alternate, [row])
