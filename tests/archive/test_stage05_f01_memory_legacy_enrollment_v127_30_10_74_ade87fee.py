from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from latka_jazn.core.runtime_root import RuntimeWorkspaceBusyError, runtime_memory_transition_lock
from latka_jazn.db.runtime_sqlite import connect_new_portable_sqlite
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, MemoryGenerationRegistryError,
)
from latka_jazn.tools import memory_generation_baseline as baseline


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
