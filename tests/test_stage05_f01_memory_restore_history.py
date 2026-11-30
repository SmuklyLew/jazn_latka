"""CP9: independent history floor; synthetic roots, real SQLite and process exits."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

import pytest

from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
from latka_jazn.tools.memory_restore_authority import advance_restore_authority
from latka_jazn.tools.memory_restore_history import (
    RestoreHistoryAnchor, RestoreHistoryError, RestoreHistoryObservation,
    claim_restore_history, observe_restore_history_candidate,
)
from test_stage05_f01_memory_restore_intent import _authority_ledger, _mock_live_status


def _provision(path: Path, registry: MemoryGenerationRegistry,
               observed: RestoreHistoryObservation) -> RestoreHistoryAnchor:
    # This is deliberately test-only operator provisioning; the production
    # API never builds an anchor from its own observation.
    with closing(sqlite3.connect(path)) as con:
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute("PRAGMA synchronous=FULL")
        con.execute("PRAGMA user_version=1")
        con.execute(
            "CREATE TABLE memory_restore_history_anchor ("
            "singleton INTEGER PRIMARY KEY CHECK(singleton=1), anchor_id TEXT NOT NULL,"
            "lineage_id TEXT NOT NULL, root TEXT NOT NULL, memory_root TEXT NOT NULL,"
            "workspace TEXT NOT NULL, prior_epoch INTEGER NOT NULL,"
            "prior_reservations_sha256 TEXT NOT NULL, history_checkpoint_sha256 TEXT NOT NULL,"
            "operation_id TEXT NOT NULL, source_snapshot_id TEXT NOT NULL,"
            "snapshot_manifest_sha256 TEXT NOT NULL, state TEXT NOT NULL,"
            "floor_epoch INTEGER NOT NULL, claimed_reservations_sha256 TEXT, claimed_fence_sha256 TEXT)"
        )
        con.execute(
            "INSERT INTO memory_restore_history_anchor VALUES (1,?,?,?,?,?,?,?,?,?,?,?,'reviewed',?,NULL,NULL)",
            ("anchor-1", observed.lineage_id, str(registry.root), str(registry.memory_root),
             str(registry.workspace), observed.epoch, observed.reservations_sha256,
             observed.history_checkpoint_sha256, "restore-1", "snapshot-1", "a" * 64, observed.epoch),
        )
        con.commit()
    return RestoreHistoryAnchor(path, "anchor-1")


def _anchor_state(anchor: RestoreHistoryAnchor) -> tuple[Any, ...]:
    with closing(sqlite3.connect(anchor.path)) as con:
        return tuple(con.execute(
            "SELECT state,floor_epoch,claimed_reservations_sha256,claimed_fence_sha256 "
            "FROM memory_restore_history_anchor"
        ).fetchone())


@pytest.fixture
def prepared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    observed = observe_restore_history_candidate(
        root, expected_lineage_id="lineage-1", expected_epoch=1,
    )
    anchor = _provision(tmp_path / "anchor.sqlite3", registry, observed)
    registry.prepare_restore(
        expected_lineage_id="lineage-1", expected_epoch=1, operation_id="restore-1",
        source_snapshot_id="snapshot-1", snapshot_manifest_sha256="a" * 64,
        history_checkpoint_sha256=observed.history_checkpoint_sha256,
    )
    advance_restore_authority(root, expected_lineage_id="lineage-1", expected_epoch=2,
                              operation_id="restore-1", stage="QUIESCED")
    # Keep an actual closed synthetic SQLite copy outside the SYSTEM.
    (tmp_path / "quiesced-copy.sqlite3").write_bytes(registry.path.read_bytes())
    advance_restore_authority(root, expected_lineage_id="lineage-1", expected_epoch=2,
                              operation_id="restore-1", stage="FENCED")
    return registry, anchor, observed


def _claim(registry: MemoryGenerationRegistry, anchor: RestoreHistoryAnchor):
    return claim_restore_history(registry.root, expected_lineage_id="lineage-1",
                                 expected_epoch=2, operation_id="restore-1", anchor=anchor)


def test_claim_advances_external_floor_and_preserves_local_fence(prepared):
    registry, anchor, observed = prepared
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)
    previous = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2)
    result = _claim(registry, anchor)
    assert result.floor_epoch == 2 and result.history_checkpoint_sha256 == observed.history_checkpoint_sha256
    assert result.reservations_sha256 != observed.reservations_sha256
    assert not result.snapshot_verified and not result.reconciliation_complete and not result.publication_allowed
    assert _anchor_state(anchor) == ("claimed", 2, result.reservations_sha256, result.fence_sha256)
    assert _claim(MemoryGenerationRegistry(registry.root), anchor) == result
    assert registry.read(expected_lineage_id="lineage-1", minimum_epoch=2) == previous
    assert previous.restore_intent is not None and previous.restore_intent.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)


def test_changed_current_memory_does_not_consume_checkpoint(prepared):
    registry, anchor, _ = prepared
    (registry.memory_root / "history.txt").write_bytes(b"older synthetic history")
    with pytest.raises(RestoreHistoryError, match="checkpoint_conflict"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)


def test_equal_epoch_different_reservation_history_is_refused(prepared):
    registry, anchor, _ = prepared
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("UPDATE reservations SET manifest_sha256=? WHERE epoch=1", ("c" * 64,))
        con.commit()
    # The local registry remains structurally valid with the same epoch.
    assert registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).reserved_epoch == 2
    with pytest.raises(RestoreHistoryError, match="anchor_conflict_or_stale"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)


@pytest.mark.parametrize("column,value", [
    ("floor_epoch", 3), ("floor_epoch", 0), ("prior_epoch", 0),
    ("source_snapshot_id", "old-snapshot"), ("snapshot_manifest_sha256", "d" * 64),
    ("history_checkpoint_sha256", "e" * 64), ("operation_id", "different"),
    ("lineage_id", "different"), ("state", "claimed"),
])
def test_external_checkpoint_conflict_fails_closed(prepared, column, value):
    registry, anchor, _ = prepared
    with closing(sqlite3.connect(anchor.path)) as con:
        # Column names are from the fixed synthetic matrix above.
        con.execute(f"UPDATE memory_restore_history_anchor SET {column}=?", (value,))
        con.commit()
    before = _anchor_state(anchor)
    with pytest.raises(RestoreHistoryError, match="anchor_conflict_or_stale"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == before


def test_claimed_floor_refuses_rollback_of_prior_reservation(prepared):
    registry, anchor, _ = prepared
    result = _claim(registry, anchor)
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("UPDATE reservations SET manifest_sha256=? WHERE epoch=1", ("d" * 64,))
        con.commit()
    with pytest.raises(RestoreHistoryError, match="anchor_conflict_or_stale"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("claimed", 2, result.reservations_sha256, result.fence_sha256)


def test_missing_or_internal_anchor_never_created(prepared):
    registry, anchor, _ = prepared
    missing = replace(anchor, path=anchor.path.with_name("missing.sqlite3"))
    with pytest.raises(RestoreHistoryError):
        _claim(registry, missing)
    assert not missing.path.exists()
    inside = registry.workspace / "anchor.sqlite3"
    inside.write_bytes(anchor.path.read_bytes())
    with pytest.raises(RestoreHistoryError, match="not_independent"):
        _claim(registry, replace(anchor, path=inside))


def test_changed_admission_metadata_denies_claim(prepared):
    import json
    registry, anchor, _ = prepared
    ledger = registry.workspace / "daemon_chat_jobs.json"
    payload = json.loads(ledger.read_text(encoding="utf-8"))
    payload["active_worker_generation"] += 1
    ledger.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RestoreHistoryError, match="checkpoint_conflict"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)


def test_candidate_is_not_approval_and_pending_intent_blocks_new_candidate(prepared):
    registry, anchor, _ = prepared
    with pytest.raises(RestoreHistoryError, match="candidate_conflict"):
        observe_restore_history_candidate(registry.root, expected_lineage_id="lineage-1", expected_epoch=2)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)


@pytest.mark.parametrize("after_commit", [False, True])
def test_external_floor_transaction_process_exit(prepared, after_commit):
    registry, anchor, _ = prepared
    script = """
import os, sqlite3, sys
from pathlib import Path
from latka_jazn.tools import verified_memory_restore as vr
from latka_jazn.tools.memory_restore_history import RestoreHistoryAnchor, claim_restore_history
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
        if sys.argv[3]=='after':
            super().commit()
        os._exit(73)
def connect(database, *args, **kwargs):
    if str(database).endswith('/anchor.sqlite3?mode=rw'):
        kwargs['factory']=CrashConnection
    return original(database,*args,**kwargs)
sqlite3.connect=connect
claim_restore_history(root,expected_lineage_id='lineage-1',expected_epoch=2,
    operation_id='restore-1',anchor=RestoreHistoryAnchor(anchor,'anchor-1'))
raise AssertionError('no crash at external commit')
"""
    child = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, str(registry.root), str(anchor.path),
         "after" if after_commit else "before"],
        env=os.environ.copy(), capture_output=True, timeout=60,
    )
    assert child.returncode == 73, child.stderr
    # Direct SQLite inspection/recovery only in a synthetic test. Production
    # does not clear the dead maintenance owner or resume another operation.
    state = _anchor_state(anchor)
    assert state[:2] == (("claimed", 2) if after_commit else ("reviewed", 1))
    assert bool(state[2]) is after_commit and bool(state[3]) is after_commit
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "FENCED"
    with pytest.raises(MemoryRestoreWriteBlocked):
        require_restore_write_allowed(registry.workspace)


def test_restored_quiesced_registry_cannot_rebind_claimed_floor(prepared):
    registry, anchor, _ = prepared
    previous = _claim(registry, anchor)
    # Restore a real older closed registry copy, keeping the trusted external
    # floor and original pending witness. Synthetic fixture only.
    registry.path.write_bytes((anchor.path.parent / "quiesced-copy.sqlite3").read_bytes())
    pending = registry.read(expected_lineage_id="lineage-1", minimum_epoch=2).restore_intent
    assert pending is not None and pending.stage == "QUIESCED"
    with pytest.raises(RestoreHistoryError, match="intent_conflict"):
        _claim(registry, anchor)
    # A new observation can re-establish local FENCED, but it cannot alter
    # the exact fence binding in an already claimed independent checkpoint.
    fenced = advance_restore_authority(registry.root, expected_lineage_id="lineage-1",
                                       expected_epoch=2, operation_id="restore-1", stage="FENCED")
    assert fenced.fence_sha256 != previous.fence_sha256
    with pytest.raises(RestoreHistoryError, match="anchor_conflict_or_stale"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("claimed", 2, previous.reservations_sha256, previous.fence_sha256)


def test_current_reviewed_bytes_alone_do_not_override_changed_fence(prepared):
    import json
    registry, anchor, _ = prepared
    ledger = registry.workspace / "daemon_chat_jobs.json"
    original_bytes = ledger.read_bytes()
    # Return to the earlier synthetic QUIESCED copy, then observe a different
    # authority header at FENCED. Restore the original reviewed ledger bytes
    # before the history check. The anchor and current baseline agree, but
    # the durable FENCED evidence does not.
    registry.path.write_bytes((anchor.path.parent / "quiesced-copy.sqlite3").read_bytes())
    payload = json.loads(original_bytes)
    payload["execution_daemon_instance_id"] = "different-instance"
    ledger.write_text(json.dumps(payload), encoding="utf-8")
    advance_restore_authority(registry.root, expected_lineage_id="lineage-1",
                              expected_epoch=2, operation_id="restore-1", stage="FENCED")
    ledger.write_bytes(original_bytes)
    with pytest.raises(RestoreHistoryError, match="fence_conflict"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)


def test_corrupt_external_checkpoint_refuses_claim(prepared):
    registry, anchor, _ = prepared
    anchor.path.write_bytes(b"synthetic corrupt checkpoint")
    before = anchor.path.read_bytes()
    with pytest.raises(RestoreHistoryError, match="claim_unverified"):
        _claim(registry, anchor)
    assert anchor.path.read_bytes() == before


def test_external_checkpoint_with_trigger_is_not_used(prepared):
    registry, anchor, _ = prepared
    with closing(sqlite3.connect(anchor.path)) as con:
        con.execute("CREATE TRIGGER unsafe_anchor AFTER UPDATE ON memory_restore_history_anchor "
                    "BEGIN UPDATE memory_restore_history_anchor SET floor_epoch=0; END")
        con.commit()
    with pytest.raises(RestoreHistoryError, match="anchor_unverified"):
        _claim(registry, anchor)
    assert _anchor_state(anchor) == ("reviewed", 1, None, None)
