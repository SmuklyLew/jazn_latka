from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import sqlite3

import pytest

from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from latka_jazn.core.memory_restore_fence import (
    MemoryRestoreWriteBlocked, pending_witness_path, require_restore_write_allowed,
)
from latka_jazn.core.runtime_root import RuntimeWorkspaceBusyError, runtime_memory_transition_lock
from latka_jazn.db.runtime_sqlite import connect_new_portable_sqlite
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, MemoryGenerationRegistryError,
)
from latka_jazn.tools import memory_generation_baseline as baseline
from latka_jazn.tools.memory_restore_authority import advance_restore_authority


def _provision(path: Path, registry: MemoryGenerationRegistry, digest: str) -> LegacyEnrollmentApproval:
    # Synthetic independent operator provisioning, never runtime auto-enrollment.
    with closing(connect_new_portable_sqlite(path)) as con:
        con.execute(
            "CREATE TABLE memory_enrollment_approval (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
            "approval_id TEXT NOT NULL, lineage_id TEXT NOT NULL, root TEXT NOT NULL, "
            "memory_root TEXT NOT NULL, workspace TEXT NOT NULL, baseline_sha256 TEXT NOT NULL, "
            "state TEXT NOT NULL CHECK(state IN ('approved','claimed')))"
        )
        con.execute("INSERT INTO memory_enrollment_approval VALUES (1,?,?,?,?,?,?, 'approved')",
                    ("approval-1", "lineage-1", str(registry.root), str(registry.memory_root),
                     str(registry.workspace), digest))
        con.commit()
    return LegacyEnrollmentApproval(path, "approval-1", digest)


@pytest.fixture
def prepared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.delenv("JAZN_RUNTIME_WORKSPACE_DIR", raising=False)
    root = tmp_path / "system"
    (root / "local_resources").mkdir(parents=True)
    registry = MemoryGenerationRegistry(root)
    registry.memory_root.mkdir(parents=True)
    (registry.memory_root / "history.txt").write_bytes(b"synthetic history")
    registry.workspace.mkdir(parents=True, exist_ok=True)
    rows = [{"request_id": "request-1", "request_fingerprint": "a" * 64, "status": "completed"}]
    (registry.workspace / "daemon_chat_jobs.json").write_text(json.dumps({
        "jobs": rows, "persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True, "active_worker_generation": 8,
    }), encoding="utf-8")
    (registry.workspace / "daemon_chat_jobs.admission-established").write_text(
        json.dumps(admission_identity_witness(rows)), encoding="utf-8",
    )
    monkeypatch.setattr(baseline, "_require_quiescent_runtime", lambda root: {})
    observed = baseline.observe_legacy_memory_baseline(root)
    external = tmp_path / "independent"
    external.mkdir()
    approval = _provision(external / "approval.sqlite3", registry, observed.baseline_sha256)
    return registry, approval


def _enroll(registry, approval):
    return baseline.enroll_reviewed_legacy_baseline(
        registry.root, lineage_id="lineage-1", approval=approval,
    )


def _approval_state(approval):
    with closing(sqlite3.connect(approval.path)) as con:
        return con.execute("SELECT state FROM memory_enrollment_approval").fetchone()[0]


def test_reviewed_history_binding_persists_and_requires_independent_approval(prepared):
    registry, approval = prepared
    state = _enroll(registry, approval)
    assert state.reserved_epoch == 0
    assert state.legacy_baseline_sha256 == approval.baseline_sha256
    assert _approval_state(approval) == "claimed"
    successor = MemoryGenerationRegistry(registry.root)
    assert successor.read(expected_lineage_id="lineage-1", minimum_epoch=0,
                          legacy_approval=approval) == state
    with pytest.raises(MemoryGenerationRegistryError, match="legacy_approval_required"):
        successor.read(expected_lineage_id="lineage-1", minimum_epoch=0)
    with pytest.raises(MemoryGenerationRegistryError, match="legacy_approval_required"):
        successor.reserve(expected_lineage_id="lineage-1", expected_epoch=0,
                          operation_id="restore-1", snapshot_manifest_sha256="b" * 64)
    assert successor.reserve(expected_lineage_id="lineage-1", expected_epoch=0,
                             operation_id="restore-1", snapshot_manifest_sha256="b" * 64,
                             legacy_approval=approval).epoch == 1
    assert (registry.memory_root / "history.txt").read_bytes() == b"synthetic history"


def test_changed_history_does_not_consume_approval(prepared):
    registry, approval = prepared
    (registry.memory_root / "history.txt").write_bytes(b"different history")
    with pytest.raises(baseline.MemoryBaselineError, match="review_conflict"):
        _enroll(registry, approval)
    assert _approval_state(approval) == "approved"
    assert not registry.directory.exists()


def test_consumed_approval_cannot_recreate_deleted_registry(prepared):
    registry, approval = prepared
    _enroll(registry, approval)
    shutil.rmtree(registry.directory)
    with pytest.raises(MemoryGenerationRegistryError, match="approval_conflict_or_consumed"):
        _enroll(MemoryGenerationRegistry(registry.root), approval)
    assert not registry.directory.exists()
    assert _approval_state(approval) == "claimed"


def test_failure_between_independent_claim_and_local_creation_is_not_replayed(prepared, monkeypatch):
    registry, approval = prepared

    def fail_after_claim(self, lineage_id, *, approval=None):
        raise OSError("injected boundary interruption")

    monkeypatch.setattr(MemoryGenerationRegistry, "_initialize_locked", fail_after_claim)
    with pytest.raises(OSError, match="boundary interruption"):
        _enroll(registry, approval)
    assert _approval_state(approval) == "claimed"
    assert not registry.directory.exists()
    with pytest.raises(MemoryGenerationRegistryError, match="approval_conflict_or_consumed"):
        _enroll(MemoryGenerationRegistry(registry.root), approval)


def _exit_before_local_registry(root, approval):
    def interrupt(self, lineage_id, *, approval):
        os._exit(75)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(baseline, "_require_quiescent_runtime", lambda root: {})
        patch.setattr(MemoryGenerationRegistry, "_initialize_locked", interrupt)
        _enroll(MemoryGenerationRegistry(root), approval)


def test_process_exit_after_approval_claim_leaves_enrollment_blocked(prepared):
    registry, approval = prepared
    protected = {path: path.read_bytes() for path in (
        registry.memory_root / "history.txt", registry.workspace / "daemon_chat_jobs.json",
        registry.workspace / "daemon_chat_jobs.admission-established",
    )}
    child = multiprocessing.get_context("spawn").Process(
        target=_exit_before_local_registry, args=(registry.root, approval),
    )
    child.start()
    try:
        child.join(timeout=30)
        assert child.exitcode == 75
        owner_pid = child.pid
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()

    successor = MemoryGenerationRegistry(registry.root)
    assert not successor.directory.exists()
    with closing(sqlite3.connect(approval.path.as_uri() + "?mode=ro", uri=True)) as con:
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute(
            "SELECT singleton, approval_id, lineage_id, root, memory_root, workspace, "
            "baseline_sha256, state FROM memory_enrollment_approval"
        ).fetchall() == [(1, approval.approval_id, "lineage-1", str(registry.root),
                          str(registry.memory_root), str(registry.workspace),
                          approval.baseline_sha256, "claimed")]
    lock = registry.workspace / ".locks" / "memory-maintenance.lock"
    lock_bytes = lock.read_bytes()
    assert json.loads(lock_bytes)["pid"] == owner_pid
    approval_bytes = approval.path.read_bytes()
    with pytest.raises(MemoryGenerationRegistryError, match="registry_missing"):
        successor.read(expected_lineage_id="lineage-1", minimum_epoch=0, legacy_approval=approval)
    with pytest.raises(MemoryGenerationRegistryError, match="registry_missing"):
        successor.reserve(expected_lineage_id="lineage-1", expected_epoch=0, operation_id="restore-1",
                          snapshot_manifest_sha256="b" * 64, legacy_approval=approval)
    with pytest.raises(RuntimeWorkspaceBusyError, match="memory-maintenance"):
        _enroll(successor, approval)
    assert not successor.directory.exists()
    assert lock.read_bytes() == lock_bytes and approval.path.read_bytes() == approval_bytes
    assert all(path.read_bytes() == data for path, data in protected.items())


def test_missing_external_approval_blocks_existing_binding(prepared):
    registry, approval = prepared
    _enroll(registry, approval)
    approval.path.unlink()
    with pytest.raises((MemoryGenerationRegistryError, FileNotFoundError)):
        registry.read(expected_lineage_id="lineage-1", minimum_epoch=0, legacy_approval=approval)
    with pytest.raises((MemoryGenerationRegistryError, FileNotFoundError)):
        registry.reserve(expected_lineage_id="lineage-1", expected_epoch=0,
                         operation_id="restore-1", snapshot_manifest_sha256="b" * 64,
                         legacy_approval=approval)
    assert registry.path.is_file()


def test_wrong_approval_identity_refused_without_claim(prepared):
    registry, approval = prepared
    with pytest.raises(MemoryGenerationRegistryError, match="approval_conflict_or_consumed"):
        _enroll(registry, replace(approval, approval_id="different-approval"))
    assert _approval_state(approval) == "approved"
    assert not registry.directory.exists()


def test_approval_inside_system_is_not_independent(prepared):
    registry, approval = prepared
    copy = registry.root / "approval.sqlite3"
    shutil.copyfile(approval.path, copy)
    with pytest.raises(MemoryGenerationRegistryError, match="approval_not_independent"):
        _enroll(registry, replace(approval, path=copy))
    assert _approval_state(approval) == "approved"
    assert not registry.directory.exists()


def test_transition_lock_covers_review_through_claim_and_creation(prepared):
    registry, approval = prepared
    with runtime_memory_transition_lock(registry.root):
        with pytest.raises(RuntimeWorkspaceBusyError):
            _enroll(registry, approval)
    assert _approval_state(approval) == "approved"
    assert not registry.directory.exists()


def test_local_binding_conflict_is_refused(prepared):
    registry, approval = prepared
    _enroll(registry, approval)
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("UPDATE legacy_binding SET baseline_sha256=?", ("c" * 64,))
        con.commit()
    with pytest.raises(MemoryGenerationRegistryError, match="legacy_binding_conflict"):
        registry.read(expected_lineage_id="lineage-1", minimum_epoch=0,
                      legacy_approval=approval)


@pytest.fixture
def legacy_v4_restore(prepared, monkeypatch):
    from test_stage05_f01_memory_restore_intent import _mock_live_status

    registry, approval = prepared
    _enroll(registry, approval)
    _mock_live_status(monkeypatch, registry.root)
    # A previous daemon incarnation already recorded its identity after enrollment.
    ledger_path = registry.workspace / "daemon_chat_jobs.json"
    ledger = json.loads(ledger_path.read_bytes())
    ledger["execution_daemon_instance_id"] = "previous-daemon"
    ledger_path.write_text(json.dumps(ledger), encoding="utf-8")

    # Write the historical PREPARED layout from ba70b765 in one transaction.
    # Starting with v2 avoids generating a modern witness and removing it.
    with closing(sqlite3.connect(registry.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone() == (2,)
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO reservations VALUES (1, ?, ?)", ("restore-1", "a" * 64))
        con.execute("UPDATE registry SET reserved_epoch=1 WHERE singleton=1")
        con.execute(
            "CREATE TABLE restore_intent (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
            "epoch INTEGER NOT NULL, operation_id TEXT NOT NULL, manifest_sha256 TEXT NOT NULL, "
            "source_snapshot_id TEXT NOT NULL, history_checkpoint_sha256 TEXT NOT NULL, "
            "stage TEXT NOT NULL CHECK(stage IN ('PREPARED','RECOVERY_REQUIRED')), recovery_reason TEXT)"
        )
        con.execute("INSERT INTO restore_intent VALUES (1,1,?,?,?,?,'PREPARED',NULL)",
                    ("restore-1", "a" * 64, "snapshot-1", "b" * 64))
        con.execute("PRAGMA user_version=4")
        con.commit()
    return registry, approval


def test_v4_restore_checks_legacy_approval_before_schema_or_witness_change(legacy_v4_restore):
    registry, approval = legacy_v4_restore
    before = registry.path.read_bytes()
    witness = pending_witness_path(registry.workspace)
    state = registry.read(expected_lineage_id="lineage-1", minimum_epoch=1, legacy_approval=approval)
    assert state.restore_intent is not None and state.restore_intent.stage == "PREPARED"
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    for supplied, error in ((None, "legacy_approval_required"),
                            (replace(approval, approval_id="another"), "approval_conflict_or_consumed")):
        with pytest.raises(MemoryGenerationRegistryError, match=error):
            advance_restore_authority(registry.root, expected_lineage_id="lineage-1", expected_epoch=1,
                                      operation_id="restore-1", stage="QUIESCED", legacy_approval=supplied)
    assert registry.path.read_bytes() == before
    assert not witness.exists()
    assert _approval_state(approval) == "claimed"


def test_v4_restore_upgrades_to_v6_once_and_retains_legacy_binding(legacy_v4_restore):
    registry, approval = legacy_v4_restore
    history = registry.memory_root / "history.txt"
    ledger = registry.workspace / "daemon_chat_jobs.json"
    protected = {p: p.read_bytes() for p in (history, ledger, approval.path)}
    def advance(stage):
        return advance_restore_authority(
            registry.root, expected_lineage_id="lineage-1", expected_epoch=1,
            operation_id="restore-1", stage=stage, legacy_approval=approval,
        )

    for stage in ("QUIESCED", "FENCED"):
        intent = advance(stage)
        assert intent.stage == stage and intent.recovery_required
        assert intent.quiescence_sha256
        assert bool(intent.fence_sha256) == (stage == "FENCED")
        assert (intent.epoch, intent.source_snapshot_id, intent.history_checkpoint_sha256) == (
            1, "snapshot-1", "b" * 64,
        )
        witness = pending_witness_path(registry.workspace)
        persisted = (registry.path.read_bytes(), witness.read_bytes())
        assert advance(stage) == intent
        assert (registry.path.read_bytes(), witness.read_bytes()) == persisted
        successor = MemoryGenerationRegistry(registry.root)
        with pytest.raises(MemoryGenerationRegistryError, match="legacy_approval_required"):
            successor.read(expected_lineage_id="lineage-1", minimum_epoch=1)
        state = successor.read(expected_lineage_id="lineage-1", minimum_epoch=1, legacy_approval=approval)
        assert state.restore_intent == intent and state.legacy_baseline_sha256 == approval.baseline_sha256
        with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
            require_restore_write_allowed(registry.workspace)
    with closing(sqlite3.connect(registry.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone() == (6,)
        assert con.execute("SELECT * FROM reservations").fetchall() == [(1, "restore-1", "a" * 64)]
    assert all(p.read_bytes() == expected for p, expected in protected.items())


def test_v4_recovery_required_remains_blocked_on_reopen(legacy_v4_restore):
    registry, approval = legacy_v4_restore
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("UPDATE restore_intent SET stage='RECOVERY_REQUIRED', recovery_reason='interrupted'")
        con.commit()
    before = registry.path.read_bytes()
    successor = MemoryGenerationRegistry(registry.root)
    state = successor.read(expected_lineage_id="lineage-1", minimum_epoch=1, legacy_approval=approval)
    assert state.restore_intent is not None and state.restore_intent.stage == "RECOVERY_REQUIRED"
    assert state.restore_intent.recovery_reason == "interrupted"
    with pytest.raises(MemoryGenerationRegistryError, match="intent_conflict"):
        advance_restore_authority(registry.root, expected_lineage_id="lineage-1", expected_epoch=1,
                                  operation_id="restore-1", stage="QUIESCED", legacy_approval=approval)
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    assert registry.path.read_bytes() == before
    assert not pending_witness_path(registry.workspace).exists()


def _exit_at_v4_upgrade(root, approval, boundary):
    from test_stage05_f01_memory_restore_intent import _mock_live_status

    with pytest.MonkeyPatch.context() as patch:
        _mock_live_status(patch, root)
        if boundary == "before_commit":
            upgrade = MemoryGenerationRegistry._upgrade_authority_restore_schema

            def exit_after_schema_change(registry, con):
                upgrade(registry, con)
                assert con.in_transaction and con.execute("PRAGMA user_version").fetchone() == (6,)
                os._exit(73)

            patch.setattr(MemoryGenerationRegistry, "_upgrade_authority_restore_schema", exit_after_schema_change)
        result = advance_restore_authority(root, expected_lineage_id="lineage-1", expected_epoch=1,
                                           operation_id="restore-1", stage="QUIESCED", legacy_approval=approval)
        assert boundary == "after_commit" and result.stage == "QUIESCED"
        os._exit(74)


@pytest.mark.parametrize("boundary", ["before_commit", "after_commit"])
def test_v4_upgrade_process_exit_preserves_approval_and_single_reservation(legacy_v4_restore, boundary):
    registry, approval = legacy_v4_restore
    approval_bytes = approval.path.read_bytes()
    child = multiprocessing.get_context("spawn").Process(
        target=_exit_at_v4_upgrade, args=(registry.root, approval, boundary),
    )
    child.start()
    try:
        child.join(timeout=30)
        assert child.exitcode == (73 if boundary == "before_commit" else 74)
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()

    # A writable open on this disposable DB allows SQLite hot-journal recovery.
    # Keep the maintenance lock left by the dead writer in place.
    with closing(sqlite3.connect(registry.path)) as con:
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        schema_version = con.execute("PRAGMA user_version").fetchone()[0]
        assert schema_version == (4 if boundary == "before_commit" else 6)
        assert con.execute("SELECT * FROM reservations").fetchall() == [(1, "restore-1", "a" * 64)]
    successor = MemoryGenerationRegistry(registry.root)
    state = successor.read(expected_lineage_id="lineage-1", minimum_epoch=1, legacy_approval=approval)
    intent = state.restore_intent
    assert intent is not None and intent.recovery_required
    assert intent.stage == ("PREPARED" if boundary == "before_commit" else "QUIESCED")
    assert bool(intent.quiescence_sha256) == (boundary == "after_commit")
    assert state.legacy_baseline_sha256 == approval.baseline_sha256
    assert pending_witness_path(registry.workspace).is_file()
    with pytest.raises(MemoryRestoreWriteBlocked, match="recovery_required"):
        require_restore_write_allowed(registry.workspace)
    assert approval.path.read_bytes() == approval_bytes
