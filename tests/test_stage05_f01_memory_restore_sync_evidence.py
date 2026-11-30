"""Actual local sync effects and device-chain evidence; no network during audit."""
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.tools.memory_restore_sync_evidence import audit_closed_sync_database
from test_memory_cloud_sync import LostAckBackend, _stage_runtime_event, _worker


@pytest.fixture
def settled(tmp_path: Path):
    path = tmp_path / "memory.sqlite3"
    with MemoryTierStore(path) as store:
        event_id, _ = _stage_runtime_event(store)
    assert _worker(path, InMemoryMemorySyncBackend()).sync_once().push_accepted == 1
    return path, event_id


def test_local_receipt_is_verified_from_actual_envelope_and_dispatch(settled):
    path, _ = settled
    before = path.read_bytes()
    result = audit_closed_sync_database(path)
    assert result["device_chain_verified"]
    assert result["counts"]["local_receipt_and_dispatch_verified"] == 1
    assert result["events"][0]["replay_policy"] == "never_replay_during_restore"
    assert not result["remote_verified"] and not result["reconciliation_complete"]
    assert path.read_bytes() == before


def test_lost_ack_not_inferred_to_be_failed_or_replayed(tmp_path):
    path = tmp_path / "memory.sqlite3"
    backend = LostAckBackend()
    with MemoryTierStore(path) as store:
        _stage_runtime_event(store)
    assert _worker(path, backend).sync_once().push_failed == 1
    before = path.read_bytes()
    result = audit_closed_sync_database(path)
    assert result["counts"]["delivery_indeterminate"] == 1
    assert result["device_chain_verified"]
    assert backend.status(stream_id="stream-1").remote_seq == 1
    assert path.read_bytes() == before


@pytest.mark.parametrize("damage", ["receipt_hash", "dispatch_seq", "outbox_status", "envelope_hash", "chain_head"])
def test_corrupt_local_evidence_never_confirms_all_effects(settled, damage):
    path, event_id = settled
    with closing(sqlite3.connect(path)) as con:
        if damage == "receipt_hash":
            con.execute("UPDATE memory_sync_receipts SET receipt_sha256=? WHERE event_id=?", ("a" * 64, event_id))
        elif damage == "dispatch_seq":
            con.execute("UPDATE memory_sync_dispatch SET settled_remote_seq=2 WHERE event_id=?", (event_id,))
        elif damage == "outbox_status":
            con.execute("UPDATE memory_outbox SET status='failed' WHERE event_id=?", (event_id,))
        elif damage == "envelope_hash":
            con.execute("UPDATE memory_sync_envelopes SET envelope_sha256=? WHERE event_id=?", ("a" * 64, event_id))
        else:
            con.execute("UPDATE memory_sync_state SET device_chain_head_sha256=?", ("a" * 64,))
        con.commit()
    result = audit_closed_sync_database(path)
    if damage in ("envelope_hash", "chain_head"):
        assert not result["device_chain_verified"]
    else:
        assert result["counts"]["receipt_or_dispatch_conflict"] == 1
    assert not result["reconciliation_complete"]
    assert not result["publication_allowed"]


def test_sidecar_is_never_ignored(settled):
    path, _ = settled
    path.with_name(path.name + "-wal").write_bytes(b"synthetic stale sidecar")
    with pytest.raises(ValueError, match="sidecar_unverified"):
        audit_closed_sync_database(path)
