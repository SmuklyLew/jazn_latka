from __future__ import annotations

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from pathlib import Path
import os
import sqlite3
import subprocess
import sys

import pytest

from latka_jazn.core.runtime_root import RuntimeWorkspaceBusyError, runtime_memory_transition_lock
from latka_jazn.memory.memory_generation_registry import (
    MemoryGenerationRegistry, MemoryGenerationRegistryError,
)


@pytest.fixture
def registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryGenerationRegistry:
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.delenv("JAZN_RUNTIME_WORKSPACE_DIR", raising=False)
    (tmp_path / "local_resources").mkdir()
    result = MemoryGenerationRegistry(tmp_path)
    result.initialize_empty_lineage(lineage_id="lineage-1")
    return result


def _prepare(registry, *, epoch=0, operation="restore-1", source="snapshot-1",
             manifest="a" * 64, history="b" * 64):
    return registry.prepare_restore(
        expected_lineage_id="lineage-1", expected_epoch=epoch, operation_id=operation,
        source_snapshot_id=source, snapshot_manifest_sha256=manifest,
        history_checkpoint_sha256=history,
    )


def _read(registry, floor=0):
    return registry.read(expected_lineage_id="lineage-1", minimum_epoch=floor)


def test_atomic_prepared_intent_and_exact_repeat(registry):
    prepared = _prepare(registry)
    assert prepared.stage == "PREPARED"
    assert prepared.recovery_required
    assert prepared.epoch == 1
    assert _read(registry, 1).restore_intent == prepared
    assert _prepare(MemoryGenerationRegistry(registry.root)) == prepared
    assert _read(registry, 1).reserved_epoch == 1
    assert not registry.memory_root.exists()


@pytest.mark.parametrize("changed", [
    {"operation": "other"}, {"source": "other"}, {"manifest": "c" * 64},
    {"history": "c" * 64}, {"epoch": 1},
])
def test_unresolved_intent_refuses_conflicting_prepare(registry, changed):
    original = _prepare(registry)
    with pytest.raises(MemoryGenerationRegistryError, match="memory_restore_recovery_required"):
        _prepare(registry, **changed)
    assert _read(registry, 1).restore_intent == original


def test_unresolved_intent_blocks_ordinary_reservations(registry):
    original = _prepare(registry)
    with pytest.raises(MemoryGenerationRegistryError, match="memory_restore_recovery_required"):
        registry.reserve(expected_lineage_id="lineage-1", expected_epoch=1,
                         operation_id="restore-2", snapshot_manifest_sha256="a" * 64)
    assert _read(registry, 1).restore_intent == original


def test_recovery_required_transition_is_exact_and_monotonic(registry):
    _prepare(registry)
    with pytest.raises(MemoryGenerationRegistryError, match="intent_conflict"):
        registry.mark_restore_recovery_required(expected_lineage_id="lineage-1",
            expected_epoch=1, operation_id="wrong", reason="interrupted")
    marked = registry.mark_restore_recovery_required(expected_lineage_id="lineage-1",
        expected_epoch=1, operation_id="restore-1", reason="interrupted")
    assert marked.stage == "RECOVERY_REQUIRED"
    assert marked.recovery_reason == "interrupted"
    assert _prepare(MemoryGenerationRegistry(registry.root)) == marked
    assert registry.mark_restore_recovery_required(expected_lineage_id="lineage-1",
        expected_epoch=1, operation_id="restore-1", reason="interrupted") == marked
    with pytest.raises(MemoryGenerationRegistryError, match="intent_conflict"):
        registry.mark_restore_recovery_required(expected_lineage_id="lineage-1",
            expected_epoch=1, operation_id="restore-1", reason="settlement_unverified")
    assert _read(registry, 1).restore_intent == marked


def test_prepare_refuses_historical_plain_reservation_reuse(registry):
    registry.reserve(expected_lineage_id="lineage-1", expected_epoch=0,
                     operation_id="restore-1", snapshot_manifest_sha256="a" * 64)
    with pytest.raises(MemoryGenerationRegistryError, match="operation_conflict"):
        _prepare(registry, epoch=1)
    assert _read(registry, 1).restore_intent is None
    assert _prepare(registry, epoch=1, operation="restore-2").epoch == 2


@pytest.mark.parametrize("damage", [
    "DROP TABLE restore_intent",
    "DELETE FROM restore_intent",
    "UPDATE restore_intent SET manifest_sha256='" + "c" * 64 + "'",
    "UPDATE restore_intent SET epoch=2",
])
def test_inconsistent_intent_is_not_recreated(registry, damage):
    _prepare(registry)
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute(damage)
        con.commit()
    with pytest.raises(MemoryGenerationRegistryError, match="intent_unverified"):
        _read(registry, 1)
    with pytest.raises(MemoryGenerationRegistryError, match="intent_unverified"):
        _prepare(registry)


def test_transition_lock_excludes_prepare(registry):
    with runtime_memory_transition_lock(registry.root):
        with pytest.raises(RuntimeWorkspaceBusyError):
            _prepare(registry)
    assert _read(registry).reserved_epoch == 0


@pytest.mark.parametrize("commit", [False, True])
def test_process_exit_at_prepare_commit_boundary(registry, commit):
    # Force an actual exit after the final transaction validation but before
    # COMMIT, or immediately after successful prepare returns and releases lock.
    # A dead maintenance lock is not reclaimed automatically.
    child = """
import os,sys
from pathlib import Path
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
r=MemoryGenerationRegistry(Path(sys.argv[1]))
if sys.argv[2] == 'before':
    original=r._state
    def fail(con, **kwargs):
        result=original(con, **kwargs)
        if result.restore_intent is not None:
            os._exit(73)
        return result
    r._state=fail
r.prepare_restore(expected_lineage_id='lineage-1',expected_epoch=0,
    operation_id='restore-1',source_snapshot_id='snapshot-1',
    snapshot_manifest_sha256='a'*64,history_checkpoint_sha256='b'*64)
os._exit(73)
"""
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", child,
                             str(registry.root), "after" if commit else "before"],
                            env=os.environ.copy(), capture_output=True, timeout=30)
    assert result.returncode == 73, result.stderr
    successor = MemoryGenerationRegistry(registry.root)
    if commit:
        assert _read(successor, 1).restore_intent == _prepare(successor)
        assert _read(successor, 1).reserved_epoch == 1
    else:
        # SQLite may require hot-journal recovery; a read-only connection can
        # refuse instead of returning the old state. Never repair in this test
        # through production registry or remove a dead owner lock.
        with closing(sqlite3.connect(successor.path)) as con:
            assert con.execute("SELECT reserved_epoch FROM registry").fetchone()[0] == 0
            assert con.execute("SELECT 1 FROM sqlite_schema WHERE name='restore_intent'").fetchone() is None
            assert con.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] == 0
        assert _read(successor).restore_intent is None
        with pytest.raises(RuntimeWorkspaceBusyError):
            _prepare(successor)


# CP9: real persistent fence and offline authority stages. The canonical live
# status subprocess is stubbed only for the synthetic root; OS locks, SQLite,
# witness and actual guard implementations are not replaced.
def _authority_ledger(registry):
    from latka_jazn.core.daemon_execution_authority import admission_identity_witness
    import json
    rows: list[dict[str, Any]] = []
    ledger = {
        "persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True,
        "active_worker_generation": 7,
        "execution_daemon_instance_id": "previous-daemon",
        "jobs": rows,
    }
    (registry.workspace / "daemon_chat_jobs.json").write_text(json.dumps(ledger), encoding="utf-8")
    (registry.workspace / "daemon_chat_jobs.admission-established").write_text(
        json.dumps(admission_identity_witness(rows)), encoding="utf-8",
    )


def _stopped_status(root: Path) -> dict[str, Any]:
    return {
        "daemon_status": {"_exit_code": 1, "root": str(root), "status_scope": "live_endpoint",
            "daemon": {"active_root": str(root), "active_state": "inactive", "stopped_confirmed": True,
                "pid_alive_os_probe": False, "endpoint_probe_performed": True, "endpoint_reachable": False}},
        "supervisor_status": {"_exit_code": 1, "root": str(root), "supervisor_active": False,
            "supervisor_pid_alive": False, "supervisor_identity_state": "not_alive",
            "supervisor_pid": None, "supervisor_owner_record_present": False},
    }


def _mock_live_status(monkeypatch, root, *, stopped=True):
    from latka_jazn.tools import verified_memory_restore
    evidence = _stopped_status(root)
    if not stopped:
        evidence["daemon_status"]["daemon"]["stopped_confirmed"] = False
    def run_json(_root, arguments, **_kwargs):
        return evidence["supervisor_status" if arguments[0] == "supervisor-status" else "daemon_status"]
    monkeypatch.setattr(verified_memory_restore, "_run_json", run_json)


def _advance(registry, stage):
    from latka_jazn.tools.memory_restore_authority import advance_restore_authority
    return advance_restore_authority(registry.root, expected_lineage_id="lineage-1",
        expected_epoch=1, operation_id="restore-1", stage=stage)


def test_restore_gate_denies_start_and_stays_after_registry_loss(registry):
    from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
    require_restore_write_allowed(registry.workspace)
    _prepare(registry)
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    # Loss of the registry alone must not erase the independent negative latch.
    registry.path.unlink()
    registry.directory.rmdir()
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    with pytest.raises(MemoryGenerationRegistryError):
        registry.initialize_empty_lineage(lineage_id="replacement")


def test_quiescence_requires_real_canonical_stop_predicates(registry, monkeypatch):
    from latka_jazn.tools.verified_memory_restore import VerifiedMemoryRestoreError
    _prepare(registry)
    _mock_live_status(monkeypatch, registry.root, stopped=False)
    with pytest.raises(VerifiedMemoryRestoreError):
        _advance(registry, "QUIESCED")
    assert _read(registry, 1).restore_intent.stage == "PREPARED"


def test_quiescence_and_fence_preserve_prior_authority_bytes(registry, monkeypatch):
    _authority_ledger(registry)
    ledger = registry.workspace / "daemon_chat_jobs.json"
    previous = ledger.read_bytes()
    _prepare(registry)
    _mock_live_status(monkeypatch, registry.root)
    with pytest.raises(MemoryGenerationRegistryError, match="intent_conflict"):
        _advance(registry, "FENCED")
    quiesced = _advance(registry, "QUIESCED")
    assert quiesced.stage == "QUIESCED" and quiesced.quiescence_sha256
    assert _advance(registry, "QUIESCED") == quiesced
    fenced = _advance(registry, "FENCED")
    assert fenced.stage == "FENCED" and fenced.fence_sha256 and fenced.recovery_required
    assert fenced.quiescence_sha256 == quiesced.quiescence_sha256
    assert _read(MemoryGenerationRegistry(registry.root), 1).restore_intent == fenced
    assert _advance(registry, "FENCED") == fenced
    assert ledger.read_bytes() == previous
    assert not registry.memory_root.exists()
    with pytest.raises(MemoryGenerationRegistryError, match="recovery_required"):
        registry.reserve(expected_lineage_id="lineage-1", expected_epoch=1,
            operation_id="another", snapshot_manifest_sha256="a"*64)
    marked = registry.mark_restore_recovery_required(expected_lineage_id="lineage-1",
        expected_epoch=1, operation_id="restore-1", reason="interrupted")
    assert marked.stage == "RECOVERY_REQUIRED" and marked.fence_sha256 == fenced.fence_sha256


@pytest.mark.parametrize("damage", ["proof", "witness", "missing_witness"])
def test_authority_evidence_damage_is_fail_closed(registry, monkeypatch, damage):
    from latka_jazn.core.memory_restore_fence import pending_witness_path
    _prepare(registry)
    _mock_live_status(monkeypatch, registry.root)
    _advance(registry, "QUIESCED")
    if damage == "proof":
        with closing(sqlite3.connect(registry.path)) as con:
            con.execute("UPDATE restore_intent SET quiescence_sha256=?", ("c"*64,))
            con.commit()
    elif damage == "missing_witness":
        pending_witness_path(registry.workspace).unlink()
    else:
        pending_witness_path(registry.workspace).write_text("{}", encoding="utf-8")
    with pytest.raises(MemoryGenerationRegistryError):
        _read(registry, 1)


def test_fence_refuses_missing_admission_history(registry, monkeypatch):
    _prepare(registry)
    _mock_live_status(monkeypatch, registry.root)
    _advance(registry, "QUIESCED")
    with pytest.raises(OSError):
        _advance(registry, "FENCED")
    assert _read(registry, 1).restore_intent.stage == "QUIESCED"


def test_existing_turn_grant_is_denied_by_pending_restore(registry):
    from test_stage05_f01_daemon_execution_generation_fence import _binding
    from latka_jazn.core.daemon_execution_authority import DaemonExecutionAuthorityDenied
    _, authority, _ = _binding(registry.workspace)
    with authority.guard():
        pass
    _prepare(registry)
    with pytest.raises(DaemonExecutionAuthorityDenied, match="memory_restore_recovery_required"):
        with authority.guard():
            pytest.fail("old grant entered publication")


def test_existing_background_grant_cannot_commit(registry):
    import json
    from latka_jazn.core.background_execution_authority import (
        BackgroundAuthorityDenied, BackgroundAuthorityIssuer, background_commit_guard,
    )
    from latka_jazn.core.daemon_execution_authority import admission_identity_witness
    ledger = registry.workspace / "daemon_chat_jobs.json"
    witness = registry.workspace / "daemon_chat_jobs.admission-established"
    ledger.write_text(json.dumps({"persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True, "active_worker_generation": 1,
        "execution_daemon_instance_id": "instance", "jobs": []}), encoding="utf-8")
    witness.write_text(json.dumps(admission_identity_witness([])), encoding="utf-8")
    resource = registry.workspace / "synthetic.sqlite3"
    def write_record(path: Path, value: dict[str, Any]) -> None:
        path.write_text(json.dumps(value), encoding="utf-8")

    issuer = BackgroundAuthorityIssuer(ledger_path=ledger, witness_path=witness, instance_id="instance",
        blocked=lambda _kind: False, allowed_resources={"memory_sync": (resource,)},
        write_record=write_record)
    from latka_jazn.memory.memory_tier_store import MemoryTierStore
    with MemoryTierStore(resource) as store:
        with issuer.scope("memory_sync", resources=(resource,)):
            with background_commit_guard(resource, require_resource=True):
                pass
            with pytest.raises(BackgroundAuthorityDenied, match="memory_restore_recovery_required"):
                with store.transaction():
                    store.con.execute("INSERT INTO memory_store_meta(key,value) VALUES('cp9_pending','test')")
                    _prepare(registry)
        assert store.con.execute("SELECT value FROM memory_store_meta WHERE key='cp9_pending'").fetchone() is None
    assert json.loads(issuer._path("memory_sync").read_text(encoding="utf-8"))["state"] == "active"


def test_process_exit_after_witness_before_registry_commit_is_blocked(registry):
    from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
    child = """
import os,sys
from pathlib import Path
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
r=MemoryGenerationRegistry(Path(sys.argv[1]))
original=r._establish_witness
def exit_after_witness(intent):
    original(intent)
    os._exit(73)
r._establish_witness=exit_after_witness
r.prepare_restore(expected_lineage_id='lineage-1',expected_epoch=0,
    operation_id='restore-1',source_snapshot_id='snapshot-1',
    snapshot_manifest_sha256='a'*64,history_checkpoint_sha256='b'*64)
"""
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", child, str(registry.root)],
                            env=os.environ.copy(), capture_output=True, timeout=30)
    assert result.returncode == 73, result.stderr
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    with closing(sqlite3.connect(registry.path)) as con:
        assert con.execute("SELECT reserved_epoch FROM registry").fetchone()[0] == 0
    with pytest.raises(MemoryGenerationRegistryError, match="witness_without_intent"):
        _read(registry)


@pytest.mark.parametrize("stage", ["QUIESCED", "FENCED"])
def test_authority_stage_survives_abrupt_exit_after_commit(registry, stage):
    from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
    _authority_ledger(registry)
    _prepare(registry)
    child = """
import os,sys
from pathlib import Path
from latka_jazn.tools import verified_memory_restore as vr
from latka_jazn.tools.memory_restore_authority import advance_restore_authority
root=Path(sys.argv[1])
def status(_root, arguments, **kwargs):
    if arguments[0]=='supervisor-status':
        return dict(_exit_code=1,root=str(root),supervisor_active=False,supervisor_pid_alive=False,
            supervisor_identity_state='not_alive',supervisor_pid=None,supervisor_owner_record_present=False)
    return dict(_exit_code=1,root=str(root),status_scope='live_endpoint',daemon=dict(active_root=str(root),
        active_state='inactive',stopped_confirmed=True,pid_alive_os_probe=False,
        endpoint_probe_performed=True,endpoint_reachable=False))
vr._run_json=status
def advance(stage):
    return advance_restore_authority(root,expected_lineage_id='lineage-1',expected_epoch=1,
        operation_id='restore-1',stage=stage)
advance('QUIESCED')
if sys.argv[2]=='FENCED':
    advance('FENCED')
os._exit(73)
"""
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", child, str(registry.root), stage],
                            env=os.environ.copy(), capture_output=True, timeout=30)
    assert result.returncode == 73, result.stderr
    pending = _read(MemoryGenerationRegistry(registry.root), 1).restore_intent
    assert pending is not None
    assert pending.stage == stage and pending.quiescence_sha256
    assert bool(pending.fence_sha256) == (stage == "FENCED")
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)


def test_spawned_worker_rolls_back_after_restore_fence(registry):
    from test_stage05_f01_daemon_execution_generation_fence import _binding, _worker, _wait_for, _assert_db
    context, _, _ = _binding(registry.workspace)
    worker = _worker(registry.workspace)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(worker.process_user_text, "open-transaction", _turn_context=context)
            try:
                _wait_for(registry.workspace / "worker-ready")
                _prepare(registry)
            finally:
                (registry.workspace / "worker-release").touch()
            response = result.result(timeout=30)
        assert response["ok"] is False
        assert response["outcome"]["authority_revoked"] is True
    finally:
        worker.close()
    _assert_db(registry.workspace, 0)


def test_self_consistent_but_invalid_stop_proof_is_refused(registry, monkeypatch):
    import json
    import hashlib
    _prepare(registry)
    _mock_live_status(monkeypatch, registry.root)
    _advance(registry, "QUIESCED")
    with closing(sqlite3.connect(registry.path)) as con:
        proof = json.loads(con.execute("SELECT quiescence_json FROM restore_intent").fetchone()[0])
        proof["observation"]["daemon"]["stopped_confirmed"] = False
        raw = registry._canonical_json(proof)
        con.execute("UPDATE restore_intent SET quiescence_json=?,quiescence_sha256=?",
                    (raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()))
        con.commit()
    with pytest.raises(MemoryGenerationRegistryError, match="evidence_unverified"):
        _read(registry, 1)


def test_previous_prepared_schema_requires_explicit_upgrade(registry, monkeypatch):
    from latka_jazn.core.memory_restore_fence import (
        MemoryRestoreWriteBlocked, pending_witness_path, require_restore_write_allowed,
    )
    _authority_ledger(registry)
    original = _prepare(registry)
    # Construct only a synthetic v3 fixture; no real witness is removed.
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("ALTER TABLE restore_intent RENAME TO new_intent")
        con.execute("CREATE TABLE restore_intent (singleton INTEGER PRIMARY KEY,epoch INTEGER NOT NULL,"
                    "operation_id TEXT NOT NULL,manifest_sha256 TEXT NOT NULL,source_snapshot_id TEXT NOT NULL,"
                    "history_checkpoint_sha256 TEXT NOT NULL,stage TEXT NOT NULL,recovery_reason TEXT)")
        con.execute("INSERT INTO restore_intent SELECT singleton,epoch,operation_id,manifest_sha256,"
                    "source_snapshot_id,history_checkpoint_sha256,stage,recovery_reason FROM new_intent")
        con.execute("DROP TABLE new_intent")
        con.execute("PRAGMA user_version=3")
        con.commit()
    pending_witness_path(registry.workspace).unlink()
    assert _read(registry, 1).restore_intent == original
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    _mock_live_status(monkeypatch, registry.root)
    assert _advance(registry, "QUIESCED").stage == "QUIESCED"
    assert _advance(registry, "FENCED").stage == "FENCED"
    assert pending_witness_path(registry.workspace).is_file()
