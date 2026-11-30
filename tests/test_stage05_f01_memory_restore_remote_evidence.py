"""CP9: reviewed remote prefix, real AEAD, lost ACK and proof crash boundaries."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.memory.memory_sync_contracts import MemorySyncEvent, MemorySyncPlainEvent, canonical_json_bytes
from latka_jazn.memory.memory_sync_crypto import PyNaClXChaCha20Poly1305Provider, StaticMemoryKeyProvider
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.tools.memory_restore_history import RestoreHistoryError
from latka_jazn.tools.memory_restore_remote_contract import RemoteHistoryContractError, observe_remote_prefix
from latka_jazn.tools.memory_restore_remote_evidence import compare_closed_remote_effects, verify_reviewed_remote_history
from test_memory_cloud_sync import BASE, DeterministicTestCrypto, LostAckBackend, _record_pair, _stage_runtime_event, _worker
from test_stage05_f01_memory_restore_snapshot_evidence import staged, _claim, _verify, _proof


KEYS = StaticMemoryKeyProvider({1: b"k" * 32}, active_version=1)


def _events(count: int, crypto):
    head = {}
    result = []
    for seq in range(1, count + 1):
        device = "device-" + str(seq % 2)
        previous_seq, previous_hash = head.get(device, (0, None))
        working, short = _record_pair(f"synthetic record {seq}")
        event = crypto.encrypt_event(
            MemorySyncPlainEvent(
                stream_id="stream-1", event_id=f"event-{seq}", idempotency_key=f"key-{seq}",
                device_id=device, device_seq=previous_seq + 1,
                event_type="memory.runtime_turn_staged", aggregate_id=short.memory_id,
                aggregate_revision=1, created_at_utc=BASE,
                previous_device_event_sha256=previous_hash,
                payload={"record_payload_version": 1, "working_memory_id": working.memory_id,
                         "short_term_memory_id": short.memory_id,
                         "records": [working.to_dict(), short.to_dict()]},
            ), key_provider=KEYS,
        )
        head[device] = (previous_seq + 1, hashlib.sha256(canonical_json_bytes(event.to_dict())).hexdigest())
        result.append((seq, event))
    return result


def test_candidate_prefix_binds_two_positions_and_global_order():
    events = _events(4, DeterministicTestCrypto())
    candidate = observe_remote_prefix(events, stream_id="stream-1", base_seq=2, tip_seq=4)
    shorter = observe_remote_prefix(events[:2], stream_id="stream-1", base_seq=0, tip_seq=2)
    assert candidate.base_sha256 == shorter.tip_sha256
    assert candidate.tip_sha256 != candidate.base_sha256
    assert candidate.payload_records_checked == 0  # no AEAD claim without key
    assert len(candidate.events) == 4


@pytest.mark.parametrize("damage", ["missing", "extra", "sequence", "duplicate", "wrong_stream", "device_gap"])
def test_incomplete_or_conflicting_export_fails_closed(damage):
    events = _events(4, DeterministicTestCrypto())
    if damage == "missing":
        events.pop()
    elif damage == "extra":
        events = _events(5, DeterministicTestCrypto())
    elif damage == "sequence":
        events[1], events[2] = events[2], events[1]
    elif damage == "duplicate":
        events[2] = (3, events[0][1])
    elif damage == "wrong_stream":
        with pytest.raises(RemoteHistoryContractError, match="identity_conflict"):
            observe_remote_prefix(events, stream_id="different", base_seq=2, tip_seq=4)
        return
    else:
        events = [(1, events[2][1])]
        with pytest.raises(RemoteHistoryContractError, match="device_chain_conflict"):
            observe_remote_prefix(events, stream_id="stream-1", base_seq=0, tip_seq=1)
        return
    with pytest.raises(RemoteHistoryContractError):
        observe_remote_prefix(events, stream_id="stream-1", base_seq=2, tip_seq=4)


def test_lost_ack_matched_to_real_backend_event_without_retry(tmp_path: Path):
    path = tmp_path / "memory.sqlite3"
    backend = LostAckBackend()
    with MemoryTierStore(path) as store:
        _stage_runtime_event(store)
    assert _worker(path, backend).sync_once().push_failed == 1
    assert backend.status(stream_id="stream-1").remote_seq == 1
    events = backend.pull_events(stream_id="stream-1", after_remote_seq=0)
    candidate = observe_remote_prefix(events, stream_id="stream-1", base_seq=0, tip_seq=1)
    before = path.read_bytes()
    result = compare_closed_remote_effects(path, candidate)
    assert result["counts"]["remote_commit_observed_no_local_ack"] == 1
    assert result["settlement_verified"] is False
    assert path.read_bytes() == before
    assert backend.status(stream_id="stream-1").remote_seq == 1


def test_real_aead_reads_record_payload_and_rejects_wrong_key():
    pytest.importorskip("nacl.bindings")
    events = _events(4, PyNaClXChaCha20Poly1305Provider())
    result = observe_remote_prefix(events, stream_id="stream-1", base_seq=2, tip_seq=4, key_provider=KEYS)
    assert result.payload_records_checked == 8
    wrong = StaticMemoryKeyProvider({1: b"x" * 32}, active_version=1)
    with pytest.raises(ValueError, match="authentication/decryption failed"):
        observe_remote_prefix(events, stream_id="stream-1", base_seq=2, tip_seq=4, key_provider=wrong)


@pytest.fixture
def reviewed(staged):
    pytest.importorskip("nacl.bindings")
    registry, anchor, manifest, _ = staged
    _claim(staged)
    evidence = _verify(staged)
    events = _events(43, PyNaClXChaCha20Poly1305Provider())
    candidate = observe_remote_prefix(events, stream_id=manifest.stream_id, base_seq=42, tip_seq=43)
    # Test-only provisioning. Production never creates its own approval.
    review = {"schema": "jazn_restore_remote_review/v1", "anchor_id": anchor.anchor_id,
              "lineage_id": "lineage-1", "operation_id": "restore-1", "epoch": 2,
              "snapshot_id": manifest.snapshot_id, "manifest_sha256": manifest.manifest_sha256(),
              "source_proof_sha256": evidence.proof_sha256,
              "stream_id": manifest.stream_id, "base_seq": 42, "tip_seq": 43,
              "base_sha256": candidate.base_sha256, "tip_sha256": candidate.tip_sha256}
    raw = canonical_json_bytes(review).decode("utf-8")
    with closing(sqlite3.connect(anchor.path)) as con:
        con.execute("CREATE TABLE memory_restore_remote_review ("
                    "singleton INTEGER PRIMARY KEY CHECK(singleton=1), review_json TEXT NOT NULL,"
                    "review_sha256 TEXT NOT NULL, proof_json TEXT, proof_sha256 TEXT)")
        con.execute("INSERT INTO memory_restore_remote_review VALUES(1,?,?,NULL,NULL)",
                    (raw, hashlib.sha256(raw.encode()).hexdigest()))
        con.commit()
    return staged, events


def _remote(reviewed, *, events=None, keys=KEYS):
    staged, original = reviewed
    registry, anchor, manifest, root = staged
    return verify_reviewed_remote_history(
        registry.root, expected_lineage_id="lineage-1", expected_epoch=2,
        operation_id="restore-1", anchor=anchor, manifest=manifest, staging_root=root,
        events=original if events is None else events, key_provider=keys,
    )


def test_reviewed_remote_prefix_persists_exact_proof_and_latch(reviewed):
    staged, _ = reviewed
    registry, anchor, _, _ = staged
    result = _remote(reviewed)
    assert result.reviewed_remote_seq == 43 and result.payload_records_checked == 86
    assert not result.primary_sources_verified and not result.reconciliation_complete
    assert not result.publication_allowed
    assert _remote(reviewed) == result
    assert _claim(staged).floor_epoch == 2
    assert _verify(staged).proof_sha256 == _proof(staged)[1]
    with closing(sqlite3.connect(anchor.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 3
        assert con.execute("SELECT remote_proof_sha256 FROM memory_restore_history_anchor").fetchone()[0] == result.proof_sha256
        raw, digest = con.execute("SELECT proof_json,proof_sha256 FROM memory_restore_remote_review").fetchone()
        assert hashlib.sha256(raw.encode()).hexdigest() == digest == result.proof_sha256
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)


def test_independently_reviewed_tip_rejects_other_authentic_export(reviewed):
    staged, _ = reviewed
    alternative = _events(43, PyNaClXChaCha20Poly1305Provider())
    with pytest.raises(RemoteHistoryContractError, match="commitment_conflict"):
        _remote(reviewed, events=alternative)
    with closing(sqlite3.connect(staged[1].path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 2
        assert con.execute("SELECT proof_json FROM memory_restore_remote_review").fetchone()[0] is None


@pytest.mark.parametrize("damage", ["drop_table", "clear_proof", "clear_latch"])
def test_remote_proof_loss_cannot_be_recreated(reviewed, damage):
    staged, _ = reviewed
    _remote(reviewed)
    with closing(sqlite3.connect(staged[1].path)) as con:
        if damage == "drop_table":
            con.execute("DROP TABLE memory_restore_remote_review")
        elif damage == "clear_proof":
            con.execute("UPDATE memory_restore_remote_review SET proof_json=NULL,proof_sha256=NULL")
        else:
            con.execute("UPDATE memory_restore_history_anchor SET remote_proof_sha256=NULL")
        con.commit()
    before = staged[1].path.read_bytes()
    with pytest.raises(RestoreHistoryError, match="remote_proof_conflict"):
        _remote(reviewed)
    with pytest.raises(RestoreHistoryError, match="remote_proof_conflict"):
        _claim(staged)
    assert staged[1].path.read_bytes() == before


def test_remote_review_does_not_replace_changed_staging(reviewed):
    staged, _ = reviewed
    path = staged[3] / "runtime.sqlite3"
    with closing(sqlite3.connect(path)) as con:
        con.execute("INSERT INTO items(payload) VALUES('changed staging')")
        con.commit()
    with pytest.raises(RestoreHistoryError):
        _remote(reviewed)


@pytest.mark.parametrize("after_commit", [False, True])
def test_remote_proof_actual_process_exit(reviewed, after_commit):
    staged, events = reviewed
    registry, anchor, manifest, root = staged
    data = anchor.path.parent / "remote-test.json"
    data.write_bytes(canonical_json_bytes({"manifest": manifest.to_dict(),
                                          "events": [[seq, event.to_dict()] for seq, event in events]}))
    script = """
import os, json, sqlite3, sys
from pathlib import Path
from latka_jazn.tools import verified_memory_restore as vr
from latka_jazn.memory.memory_sync_contracts import MemorySnapshotManifest, MemorySyncEvent
from latka_jazn.memory.memory_sync_crypto import StaticMemoryKeyProvider
from latka_jazn.tools.memory_restore_history import RestoreHistoryAnchor
from latka_jazn.tools.memory_restore_remote_evidence import verify_reviewed_remote_history
root=Path(sys.argv[1])
anchor=Path(sys.argv[2])
def status(_root, arguments, **kwargs):
    if arguments[0]=='supervisor-status':
        return dict(_exit_code=1,root=str(root),supervisor_active=False,supervisor_pid_alive=False,
            supervisor_identity_state='not_alive',supervisor_pid=None,supervisor_owner_record_present=False)
    return dict(_exit_code=1,root=str(root),status_scope='live_endpoint',daemon=dict(active_root=str(root),
        active_state='inactive',stopped_confirmed=True,pid_alive_os_probe=False,
        endpoint_probe_performed=True,endpoint_reachable=False))
vr._run_json=status
original=sqlite3.connect
class CrashConnection(sqlite3.Connection):
    def commit(self):
        if sys.argv[5]=='after':
            super().commit()
        os._exit(73)
def connect(database, *args, **kwargs):
    if str(database).endswith('/anchor.sqlite3?mode=rw'):
        kwargs['factory']=CrashConnection
    return original(database,*args,**kwargs)
sqlite3.connect=connect
data=json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
verify_reviewed_remote_history(root,expected_lineage_id='lineage-1',expected_epoch=2,
    operation_id='restore-1',anchor=RestoreHistoryAnchor(anchor,'anchor-1'),
    manifest=MemorySnapshotManifest.from_dict(data['manifest']),staging_root=Path(sys.argv[4]),
    events=[(seq,MemorySyncEvent.from_dict(event)) for seq,event in data['events']],
    key_provider=StaticMemoryKeyProvider({1:b'k'*32},active_version=1))
raise AssertionError('no crash at remote proof commit')
"""
    child = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, str(registry.root), str(anchor.path),
         str(data), str(root), "after" if after_commit else "before"],
        env=os.environ.copy(), capture_output=True, timeout=90,
    )
    assert child.returncode == 73, child.stderr
    # Synthetic direct inspection only; no dead lock clearing or new request.
    with closing(sqlite3.connect(anchor.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == (3 if after_commit else 2)
        raw, digest = con.execute("SELECT proof_json,proof_sha256 FROM memory_restore_remote_review").fetchone()
        if after_commit:
            assert hashlib.sha256(raw.encode()).hexdigest() == digest
            assert con.execute("SELECT remote_proof_sha256 FROM memory_restore_history_anchor").fetchone()[0] == digest
        else:
            assert raw is None and digest is None
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)
