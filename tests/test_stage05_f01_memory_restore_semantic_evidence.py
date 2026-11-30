"""Compare real authenticated event payloads with actual tier records."""
from contextlib import closing
from dataclasses import replace
import hashlib
import json
import sqlite3

import pytest

from latka_jazn.memory.memory_sync_crypto import PyNaClXChaCha20Poly1305Provider
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.tools.memory_restore_remote_contract import RemoteHistoryContractError, observe_remote_prefix
from latka_jazn.tools.memory_restore_semantic_evidence import ReviewedRemoteRecords, audit_reviewed_event_records
from test_memory_cloud_sync import _record_pair
from test_stage05_f01_memory_restore_remote_evidence import KEYS, _events


@pytest.fixture
def semantic(tmp_path):
    pytest.importorskip("nacl.bindings")
    events = _events(2, PyNaClXChaCha20Poly1305Provider())
    candidate = observe_remote_prefix(events, stream_id="stream-1", base_seq=1, tip_seq=2)
    tier = tmp_path / "tier.sqlite3"
    working, short = _record_pair("synthetic record 1")
    with MemoryTierStore(tier) as store:
        store.save_record(working)
        store.save_record(short)
    return tier, events, candidate, short.memory_id


def _review(semantic):
    tier, _, prefix, _ = semantic
    return ReviewedRemoteRecords(prefix.stream_id, prefix.base_seq, prefix.tip_seq,
                                 prefix.base_sha256, prefix.tip_sha256, 1,
                                 hashlib.sha256(tier.read_bytes()).hexdigest())


def _audit(semantic, review=None):
    tier, events, _, _ = semantic
    return audit_reviewed_event_records(tier, events=events, key_provider=KEYS,
                                        review=_review(semantic) if review is None else review)


def test_authenticated_records_compare_actual_full_records_and_base_position(semantic):
    tier = semantic[0]
    before = tier.read_bytes()
    result = _audit(semantic)
    assert result["counts"] == {"exact_active_record_match": 2, "after_reviewed_position": 2}
    assert result["event_payloads_authenticated"] and not result["causal_materialization_verified"]
    assert not result["publication_allowed"]
    assert tier.read_bytes() == before


@pytest.mark.parametrize("damage", ["missing", "changed_metadata", "inactive"])
def test_unsettled_or_different_effects_never_authorize_replay(semantic, damage):
    tier, _, _, memory_id = semantic
    with closing(sqlite3.connect(tier)) as con:
        # A missing historical record must not leave a broken relational fixture.
        con.execute("PRAGMA foreign_keys=ON")
        assert con.execute("PRAGMA foreign_keys").fetchone() == (1,)
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        if damage == "missing":
            assert con.execute("SELECT memory_id FROM short_term_memory_index WHERE memory_id=?",
                               (memory_id,)).fetchone() == (memory_id,)
            assert con.execute("DELETE FROM memory_records WHERE memory_id=?", (memory_id,)).rowcount == 1
            assert con.execute("SELECT memory_id FROM memory_evidence WHERE memory_id=?",
                               (memory_id,)).fetchone() is None
            assert con.execute("SELECT memory_id FROM short_term_memory_index WHERE memory_id=?",
                               (memory_id,)).fetchone() is None
            expected = "historical_record_missing"
        elif damage == "inactive":
            con.execute("UPDATE memory_records SET active=0 WHERE memory_id=?", (memory_id,))
            expected = "exact_record_inactive"
        else:
            raw = con.execute("SELECT record_json FROM memory_records WHERE memory_id=?", (memory_id,)).fetchone()[0]
            record = json.loads(raw)
            record["confidence"] = 0.1
            con.execute("UPDATE memory_records SET confidence=?,record_json=? WHERE memory_id=?",
                        (0.1, json.dumps(record), memory_id))
            expected = "historical_record_differs"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.commit()
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    before = tier.read_bytes()
    result = _audit(semantic)
    assert result["counts"][expected] == 1
    assert result["replay_policy"] == "never_replay_during_restore"
    assert result["event_payloads_authenticated"] is True
    assert not result["causal_materialization_verified"]
    assert not result["history_continuity_verified"]
    assert not result["publication_allowed"]
    assert not result["reconciliation_complete"]
    assert tier.read_bytes() == before


def test_semantic_evidence_rejects_orphaned_tier_index(semantic):
    tier, _, _, memory_id = semantic
    with closing(sqlite3.connect(tier)) as con:
        # Deliberately corrupt only this isolated synthetic fixture.
        con.execute("PRAGMA foreign_keys=OFF")
        assert con.execute("PRAGMA foreign_keys").fetchone() == (0,)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.execute("DELETE FROM memory_evidence WHERE memory_id=?", (memory_id,))
        assert con.execute("DELETE FROM memory_records WHERE memory_id=?", (memory_id,)).rowcount == 1
        con.commit()
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        violations = con.execute("PRAGMA foreign_key_check").fetchall()
        assert any(row[0] == "short_term_memory_index" and row[2] == "memory_records"
                   for row in violations)
    before = tier.read_bytes()
    with pytest.raises(RemoteHistoryContractError, match=r"^semantic_evidence_database_integrity$"):
        _audit(semantic)
    assert tier.read_bytes() == before


def test_wrong_independent_remote_commitment_rejected(semantic):
    with pytest.raises(RemoteHistoryContractError, match="semantic_evidence_remote_commitment"):
        _audit(semantic, replace(_review(semantic), tip_sha256="a" * 64))
