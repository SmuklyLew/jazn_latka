"""Synthetic real SQLite source/staging and independent checkpoint regressions."""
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
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
from latka_jazn.memory.memory_snapshot_runtime import SQLiteSnapshotSource
from latka_jazn.memory.memory_sync_backend import InMemoryMemorySyncBackend
from latka_jazn.tools.memory_restore_authority import advance_restore_authority
from latka_jazn.tools.memory_restore_history import claim_restore_history, observe_restore_history_candidate
from latka_jazn.tools.memory_restore_snapshot_evidence import (
    RestoreSnapshotEvidenceError, verify_staged_restore_snapshot,
)
from test_memory_snapshot_runtime import _create_db, _manager
from test_stage05_f01_memory_restore_history import _provision
from test_stage05_f01_memory_restore_intent import _authority_ledger, _mock_live_status


@pytest.fixture
def staged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.delenv("JAZN_RUNTIME_WORKSPACE_DIR", raising=False)
    root = tmp_path / "system"
    (root / "local_resources").mkdir(parents=True)
    registry = MemoryGenerationRegistry(root)
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    registry.reserve(expected_lineage_id="lineage-1", expected_epoch=0,
                     operation_id="prior", snapshot_manifest_sha256="b" * 64)
    registry.memory_root.mkdir(parents=True)
    (registry.memory_root / "history.txt").write_bytes(b"synthetic current history")
    _authority_ledger(registry)
    _mock_live_status(monkeypatch, root)
    source = tmp_path / "source.sqlite3"
    _create_db(source, rows=1000)
    manager = _manager(InMemoryMemorySyncBackend())
    created = manager.create_snapshot(
        stream_id="stream-1", sources=(SQLiteSnapshotSource("runtime.sqlite3", source),),
        source_memory_generation="generation-1", base_remote_seq=42, event_chain_head_sha256="a" * 64,
    )
    restored = manager.restore_snapshot(created.manifest, destination_parent=tmp_path / "staging")
    observed = observe_restore_history_candidate(root, expected_lineage_id="lineage-1", expected_epoch=1)
    anchor = _provision(tmp_path / "anchor.sqlite3", registry, observed)
    # Test-only provisioning of the reviewed exact source; never done by runtime.
    with closing(sqlite3.connect(anchor.path)) as con:
        con.execute("UPDATE memory_restore_history_anchor SET source_snapshot_id=?,snapshot_manifest_sha256=?",
                    (created.manifest.snapshot_id, created.manifest_sha256))
        con.commit()
    registry.prepare_restore(
        expected_lineage_id="lineage-1", expected_epoch=1, operation_id="restore-1",
        source_snapshot_id=created.manifest.snapshot_id, snapshot_manifest_sha256=created.manifest_sha256,
        history_checkpoint_sha256=observed.history_checkpoint_sha256,
    )
    for stage in ("QUIESCED", "FENCED"):
        advance_restore_authority(root, expected_lineage_id="lineage-1", expected_epoch=2,
                                  operation_id="restore-1", stage=stage)
    return registry, anchor, created.manifest, restored.staging_root


def _claim(staged):
    registry, anchor, _, _ = staged
    return claim_restore_history(registry.root, expected_lineage_id="lineage-1", expected_epoch=2,
                                 operation_id="restore-1", anchor=anchor)


def _verify(staged):
    registry, anchor, manifest, root = staged
    return verify_staged_restore_snapshot(registry.root, expected_lineage_id="lineage-1", expected_epoch=2,
                                          operation_id="restore-1", anchor=anchor,
                                          manifest=manifest, staging_root=root)


def _proof(staged):
    with closing(sqlite3.connect(staged[1].path)) as con:
        return con.execute("SELECT proof_json,proof_sha256 FROM memory_restore_snapshot_evidence").fetchone()


def test_source_bytes_verified_and_bound_to_existing_floor(staged):
    registry, anchor, manifest, root = staged
    _claim(staged)
    before = (root / "runtime.sqlite3").read_bytes()
    result = _verify(staged)
    raw, digest = _proof(staged)
    proof = json.loads(raw)
    assert digest == result.proof_sha256 == hashlib.sha256(raw.encode()).hexdigest()
    assert proof["binding"]["source_snapshot_id"] == manifest.snapshot_id
    assert proof["observation"]["source"]["base_remote_seq"] == 42
    assert result.source_bytes_verified and result.database_count == 1
    assert not result.history_continuity_verified and not result.reconciliation_complete and not result.publication_allowed
    assert _verify(staged) == result
    assert (root / "runtime.sqlite3").read_bytes() == before
    assert (registry.memory_root / "history.txt").read_bytes() == b"synthetic current history"
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)


def test_unclaimed_anchor_is_not_implicitly_claimed(staged):
    with pytest.raises(RestoreSnapshotEvidenceError, match="anchor_conflict"):
        _verify(staged)
    with closing(sqlite3.connect(staged[1].path)) as con:
        assert con.execute("SELECT state FROM memory_restore_history_anchor").fetchone()[0] == "reviewed"
        assert con.execute("SELECT 1 FROM sqlite_schema WHERE name='memory_restore_snapshot_evidence'").fetchone() is None


@pytest.mark.parametrize("damage", ["extra", "missing", "content", "sqlite_update", "sidecar"])
def test_staging_damage_refused(staged, damage):
    _claim(staged)
    path = staged[3] / "runtime.sqlite3"
    if damage == "extra":
        (staged[3] / "unreviewed.sqlite3").write_bytes(path.read_bytes())
    elif damage == "missing":
        path.unlink()
        (staged[3] / "other.sqlite3").write_bytes(b"unreviewed")
    elif damage == "sidecar":
        path.with_name(path.name + "-wal").write_bytes(b"synthetic stale sidecar")
    elif damage == "content":
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
    else:
        with closing(sqlite3.connect(path)) as con:
            con.execute("INSERT INTO items(payload) VALUES('new but structurally valid')")
            con.commit()
    with pytest.raises(RestoreSnapshotEvidenceError):
        _verify(staged)


def test_valid_but_different_manifest_refused(staged):
    _claim(staged)
    registry, anchor, manifest, root = staged
    with pytest.raises(RestoreSnapshotEvidenceError, match="manifest_conflict"):
        _verify((registry, anchor, replace(manifest, base_remote_seq=41), root))


def test_changed_proof_is_not_rewritten(staged):
    _claim(staged)
    _verify(staged)
    with closing(sqlite3.connect(staged[1].path)) as con:
        con.execute("UPDATE memory_restore_snapshot_evidence SET proof_sha256=?", ("c" * 64,))
        con.commit()
    before = _proof(staged)
    with pytest.raises(RestoreSnapshotEvidenceError, match="proof_conflict"):
        _verify(staged)
    assert _proof(staged) == before


def test_phase2_changes_cannot_silently_replace_evidence(staged):
    _claim(staged)
    registry = staged[0]
    directory = registry.workspace / "chatgpt_host_bridge" / "claimed"
    directory.mkdir(parents=True)
    path = directory / "synthetic.json"
    path.write_text('{"state":"indeterminate"}', encoding="utf-8")
    result = _verify(staged)
    raw, _ = _proof(staged)
    proof = json.loads(raw)
    assert proof["observation"]["authority_inventory"]["phase2_record_inventory"]["claimed"]
    assert not result.reconciliation_complete
    path.write_text('{"state":"claimed"}', encoding="utf-8")
    with pytest.raises(RestoreSnapshotEvidenceError, match="proof_conflict"):
        _verify(staged)


def test_staging_cannot_be_active_memory_or_contain_anchor(staged):
    _claim(staged)
    registry, anchor, manifest, _ = staged
    for root in (registry.memory_root, anchor.path.parent):
        with pytest.raises(RestoreSnapshotEvidenceError, match="not_independent"):
            _verify((registry, anchor, manifest, root))


def test_phase2_binding_observation_uses_canonical_store(tmp_path):
    from latka_jazn.core.chatgpt_host_pending_store import persist_pending_host_request
    from latka_jazn.tools.memory_restore_snapshot_evidence import _phase2_binding_observation
    from test_turn_settlement_authority_convergence import _bridge
    bridge = _bridge(request_id="request-1", turn_id="turn-1", trace_id="trace-1", user_text="synthetic")
    pending = persist_pending_host_request(tmp_path, bridge)
    row = {
        "request_id": "request-1", "host_turn_id": "turn-1", "host_trace_id": "trace-1",
        "host_request_contract_hash": pending["request_contract_hash"],
        "user_text_sha256": bridge["user_text_sha256"],
    }
    assert _phase2_binding_observation(tmp_path, [row]) == {"awaiting_host_finalization": 1}
    assert _phase2_binding_observation(tmp_path, [{**row, "host_trace_id": "wrong"}]) == {"unverified_binding": 1}
    assert _phase2_binding_observation(tmp_path, [{**row, "host_turn_id": None}]) == {"incomplete_binding": 1}
    assert _phase2_binding_observation(tmp_path, [{"request_id": "unknown"}]) == {"unbound": 1}


@pytest.mark.parametrize("after_commit", [False, True])
def test_source_proof_transaction_process_exit(staged, after_commit):
    registry, anchor, manifest, root = staged
    _claim(staged)
    manifest_path = anchor.path.parent / "manifest.json"
    manifest_path.write_text(json.dumps(manifest.to_dict()), encoding="utf-8")
    script = """
import os, json, sqlite3, sys
from pathlib import Path
from latka_jazn.tools import verified_memory_restore as vr
from latka_jazn.memory.memory_sync_contracts import MemorySnapshotManifest
from latka_jazn.tools.memory_restore_history import RestoreHistoryAnchor
from latka_jazn.tools.memory_restore_snapshot_evidence import verify_staged_restore_snapshot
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
manifest=MemorySnapshotManifest.from_dict(json.loads(Path(sys.argv[3]).read_text(encoding='utf-8')))
verify_staged_restore_snapshot(root,expected_lineage_id='lineage-1',expected_epoch=2,
    operation_id='restore-1',anchor=RestoreHistoryAnchor(anchor,'anchor-1'),
    manifest=manifest,staging_root=Path(sys.argv[4]))
raise AssertionError('no crash at source proof commit')
"""
    child = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, str(registry.root), str(anchor.path),
         str(manifest_path), str(root), "after" if after_commit else "before"],
        env=os.environ.copy(), capture_output=True, timeout=60,
    )
    assert child.returncode == 73, child.stderr
    # Synthetic direct inspection only; do not reclaim dead maintenance lock.
    with closing(sqlite3.connect(anchor.path)) as con:
        exists = con.execute("SELECT 1 FROM sqlite_schema WHERE name='memory_restore_snapshot_evidence'").fetchone()
        assert bool(exists) is after_commit
        assert con.execute("SELECT state,floor_epoch FROM memory_restore_history_anchor").fetchone() == ("claimed", 2)
        if after_commit:
            raw, digest = con.execute("SELECT proof_json,proof_sha256 FROM memory_restore_snapshot_evidence").fetchone()
            assert hashlib.sha256(raw.encode("utf-8")).hexdigest() == digest
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)
