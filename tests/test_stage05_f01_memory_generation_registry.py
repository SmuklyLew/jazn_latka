from __future__ import annotations

from contextlib import closing
import multiprocessing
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
    return MemoryGenerationRegistry(tmp_path)


def _reserve(registry: MemoryGenerationRegistry, epoch: int, operation: str,
             digest: str = "a" * 64):
    return registry.reserve(expected_lineage_id="lineage-1", expected_epoch=epoch,
                            operation_id=operation, snapshot_manifest_sha256=digest)


def test_missing_registry_is_not_created_by_read_or_reserve(registry):
    with pytest.raises(MemoryGenerationRegistryError, match="registry_missing"):
        registry.read(expected_lineage_id="lineage-1", minimum_epoch=0)
    with pytest.raises(MemoryGenerationRegistryError, match="registry_missing"):
        _reserve(registry, 0, "restore-1")
    assert not registry.workspace.exists()


def test_explicit_enrollment_rejects_existing_memory_and_workspace(registry):
    registry.memory_root.mkdir()
    (registry.memory_root / "history.sqlite3").write_bytes(b"synthetic")
    with pytest.raises(MemoryGenerationRegistryError, match="existing_memory_requires_migration"):
        registry.initialize_empty_lineage(lineage_id="lineage-1")
    assert not registry.path.exists()
    (registry.memory_root / "history.sqlite3").unlink()
    registry.workspace.mkdir(exist_ok=True)
    (registry.workspace / "daemon_chat_jobs.json").write_text("{}", encoding="utf-8")
    with pytest.raises(MemoryGenerationRegistryError, match="existing_workspace_requires_migration"):
        registry.initialize_empty_lineage(lineage_id="lineage-1")
    assert not registry.path.exists()


def test_reservations_monotonic_and_exact_recovery_only(registry):
    assert registry.initialize_empty_lineage(lineage_id="lineage-1").reserved_epoch == 0
    assert not registry.directory.is_relative_to(registry.memory_root)
    first = _reserve(registry, 0, "restore-1")
    assert first.epoch == 1
    assert _reserve(registry, 0, "restore-1") == first
    with pytest.raises(MemoryGenerationRegistryError, match="operation_conflict"):
        _reserve(registry, 0, "restore-1", "b" * 64)
    with pytest.raises(MemoryGenerationRegistryError, match="epoch_conflict"):
        _reserve(registry, 0, "restore-2")
    successor = MemoryGenerationRegistry(registry.root)
    assert _reserve(successor, 1, "restore-2").epoch == 2
    assert _reserve(successor, 0, "restore-1") == first
    assert successor.read(expected_lineage_id="lineage-1", minimum_epoch=2).reserved_epoch == 2
    with pytest.raises(MemoryGenerationRegistryError, match="lineage_mismatch"):
        successor.read(expected_lineage_id="another-lineage", minimum_epoch=0)


def test_memory_replacement_does_not_replace_registry(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    registry.memory_root.mkdir()
    (registry.memory_root / "historical").write_text("newer", encoding="utf-8")
    _reserve(registry, 0, "restore-1")
    before = registry.path.read_bytes()
    registry.memory_root.rename(registry.root / "backup-memory")
    registry.memory_root.mkdir()
    (registry.memory_root / "historical").write_text("older", encoding="utf-8")
    assert MemoryGenerationRegistry(registry.root).read(
        expected_lineage_id="lineage-1", minimum_epoch=1
    ).reserved_epoch == 1
    assert registry.path.read_bytes() == before


def test_missing_or_damaged_registry_does_not_reset_lineage(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    _reserve(registry, 0, "restore-1")
    registry.path.unlink()
    with pytest.raises(MemoryGenerationRegistryError, match="registry_missing"):
        _reserve(registry, 1, "restore-2")
    with pytest.raises(MemoryGenerationRegistryError, match="existing_workspace"):
        registry.initialize_empty_lineage(lineage_id="lineage-1")
    assert not registry.path.exists()
    registry.path.write_bytes(b"corrupt")
    with pytest.raises(MemoryGenerationRegistryError, match="registry_unreadable"):
        registry.read(expected_lineage_id="lineage-1", minimum_epoch=1)
    assert registry.path.read_bytes() == b"corrupt"


def test_inconsistent_rows_and_independent_floor_rejected(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    _reserve(registry, 0, "restore-1")
    with pytest.raises(MemoryGenerationRegistryError, match="history_unverified"):
        registry.read(expected_lineage_id="lineage-1", minimum_epoch=2)
    with closing(sqlite3.connect(registry.path)) as con:
        con.execute("DELETE FROM reservations")
        con.commit()
    with pytest.raises(MemoryGenerationRegistryError, match="history_unverified"):
        _reserve(registry, 1, "restore-2")


def test_transition_lock_excludes_registry_reservation(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    with runtime_memory_transition_lock(registry.root):
        with pytest.raises(RuntimeWorkspaceBusyError):
            _reserve(registry, 0, "restore-1")
    assert registry.read(expected_lineage_id="lineage-1", minimum_epoch=0).reserved_epoch == 0


def _exit_before_reservation_commit(root):
    append = MemoryGenerationRegistry._append_reservation

    def interrupt(con, **kwargs):
        assert append(con, **kwargs) == 2
        assert con.in_transaction
        os._exit(76)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MemoryGenerationRegistry, "_append_reservation", staticmethod(interrupt))
        _reserve(MemoryGenerationRegistry(root), 1, "restore-2")


def test_uncommitted_reservation_leaves_previous_epoch_after_process_exit(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    first = _reserve(registry, 0, "restore-1")
    child = multiprocessing.get_context("spawn").Process(
        target=_exit_before_reservation_commit, args=(registry.root,),
    )
    child.start()
    try:
        child.join(timeout=30)
        assert child.exitcode == 76
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()

    # Allow SQLite to recover its journal on this disposable registry.
    with closing(sqlite3.connect(registry.path.as_uri() + "?mode=rw", uri=True)) as con:
        assert con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert con.execute("SELECT * FROM reservations").fetchall() == [
            (first.epoch, first.operation_id, first.snapshot_manifest_sha256),
        ]
    successor = MemoryGenerationRegistry(registry.root)
    assert successor.read(expected_lineage_id="lineage-1", minimum_epoch=1).reserved_epoch == 1
    with pytest.raises(RuntimeWorkspaceBusyError, match="memory-maintenance"):
        _reserve(successor, 1, "restore-2")


def test_committed_reservation_survives_abrupt_process_exit(registry):
    registry.initialize_empty_lineage(lineage_id="lineage-1")
    child = (
        "import os,sys; from pathlib import Path; "
        "from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry; "
        "r=MemoryGenerationRegistry(Path(sys.argv[1])); "
        "r.reserve(expected_lineage_id='lineage-1',expected_epoch=0,"
        "operation_id='restore-1',snapshot_manifest_sha256='a'*64); os._exit(73)"
    )
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", child, str(registry.root)],
                            env=os.environ.copy(), capture_output=True, timeout=30)
    assert result.returncode == 73, result.stderr
    successor = MemoryGenerationRegistry(registry.root)
    assert successor.read(expected_lineage_id="lineage-1", minimum_epoch=1).reserved_epoch == 1
    assert _reserve(successor, 0, "restore-1").epoch == 1
    assert _reserve(successor, 1, "restore-2").epoch == 2


def test_rejects_registry_inside_memory_before_creating_lock(registry, monkeypatch):
    monkeypatch.setenv("JAZN_MEMORY_ROOT", str(registry.root / "memory"))
    monkeypatch.setenv("JAZN_RUNTIME_WORKSPACE_DIR", str(registry.root / "memory" / "workspace"))
    overlapping = MemoryGenerationRegistry(registry.root)
    with pytest.raises(MemoryGenerationRegistryError, match="overlaps_memory"):
        overlapping.initialize_empty_lineage(lineage_id="lineage-1")
    assert not overlapping.memory_root.exists()
