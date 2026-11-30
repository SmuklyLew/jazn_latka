from __future__ import annotations

from contextlib import closing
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
