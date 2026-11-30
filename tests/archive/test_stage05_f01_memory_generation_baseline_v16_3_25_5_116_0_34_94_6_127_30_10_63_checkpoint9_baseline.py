from __future__ import annotations

from pathlib import Path
import json
import os

import pytest

from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from latka_jazn.core.runtime_root import RuntimeWorkspaceBusyError, runtime_memory_transition_lock
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
from latka_jazn.tools import memory_generation_baseline as baseline
from latka_jazn.tools.verified_memory_restore import VerifiedMemoryRestoreError


@pytest.fixture
def installation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("JAZN_MEMORY_ROOT", raising=False)
    monkeypatch.delenv("JAZN_RUNTIME_WORKSPACE_DIR", raising=False)
    (tmp_path / "local_resources").mkdir()
    memory = tmp_path / "memory"
    memory.mkdir()
    (memory / "history.txt").write_bytes(b"newer history")
    workspace = tmp_path / "workspace_runtime"
    workspace.mkdir()
    rows = [{"request_id": "request-1", "request_fingerprint": "a" * 64, "status": "completed"}]
    ledger = workspace / "daemon_chat_jobs.json"
    ledger.write_text(json.dumps({
        "jobs": rows, "persistence_contract": "daemon_chat_recovery_metadata/v2",
        "admission_identity_witness_required": True, "active_worker_generation": 8,
    }), encoding="utf-8")
    (workspace / "daemon_chat_jobs.admission-established").write_text(
        json.dumps(admission_identity_witness(rows)), encoding="utf-8",
    )
    observations: list[Path] = []

    def stopped(root: Path):
        observations.append(root)
        # Existing production stopped-state checker is not replaced in code.
        return {}

    monkeypatch.setattr(baseline, "_require_quiescent_runtime", stopped)
    return tmp_path, memory, workspace, observations


def test_observation_compares_bytes_and_does_not_enroll(installation):
    root, memory, workspace, checks = installation
    old = (memory / "history.txt").read_bytes()
    first = baseline.observe_legacy_memory_baseline(root)
    second = baseline.verify_reviewed_legacy_baseline(root, expected_baseline_sha256=first.baseline_sha256)
    assert first == second
    assert first.admission_identity_count == 1
    assert first.observed_worker_generation == 8
    assert first.memory_files[0].logical_path == "history.txt"
    assert len(first.missing_background_records) == 3
    assert "newer history" not in repr(first)
    assert checks == [root] * 4
    assert (memory / "history.txt").read_bytes() == old
    assert not MemoryGenerationRegistry(root).directory.exists()


def test_same_size_and_mtime_changed_history_rejected(installation):
    root, memory, _, _ = installation
    candidate = baseline.observe_legacy_memory_baseline(root)
    path = memory / "history.txt"
    info = path.stat()
    path.write_bytes(b"older history")
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    with pytest.raises(baseline.MemoryBaselineError, match="review_conflict"):
        baseline.verify_reviewed_legacy_baseline(root, expected_baseline_sha256=candidate.baseline_sha256)


def test_added_or_removed_history_changes_review(installation):
    root, memory, _, _ = installation
    candidate = baseline.observe_legacy_memory_baseline(root)
    extra = memory / "extra.txt"
    extra.write_bytes(b"extra")
    with pytest.raises(baseline.MemoryBaselineError, match="review_conflict"):
        baseline.verify_reviewed_legacy_baseline(root, expected_baseline_sha256=candidate.baseline_sha256)
    extra.unlink()
    assert baseline.observe_legacy_memory_baseline(root) == candidate


def test_admission_witness_conflict_refused(installation):
    root, _, workspace, _ = installation
    path = workspace / "daemon_chat_jobs.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["jobs"].append({"request_id": "request-2", "request_fingerprint": "b" * 64})
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(baseline.MemoryBaselineError, match="admission_unverified"):
        baseline.observe_legacy_memory_baseline(root)


def test_missing_admission_witness_refused_without_recreation(installation):
    root, _, workspace, _ = installation
    witness = workspace / "daemon_chat_jobs.admission-established"
    witness.unlink()
    with pytest.raises(baseline.MemoryBaselineError, match="observation_unverified"):
        baseline.observe_legacy_memory_baseline(root)
    assert not witness.exists()
    assert not MemoryGenerationRegistry(root).directory.exists()


def test_sidecar_is_not_ignored_or_removed(installation):
    root, memory, _, _ = installation
    sidecar = memory / "runtime.sqlite3-wal"
    sidecar.write_bytes(b"pending")
    with pytest.raises(baseline.MemoryBaselineError, match="sqlite_sidecar_requires_review"):
        baseline.observe_legacy_memory_baseline(root)
    assert sidecar.read_bytes() == b"pending"


def test_transition_exclusion_and_failed_quiescence(installation, monkeypatch):
    root, _, _, checks = installation
    with runtime_memory_transition_lock(root):
        with pytest.raises(RuntimeWorkspaceBusyError):
            baseline.observe_legacy_memory_baseline(root)
    assert checks == []

    def not_stopped(_root):
        raise VerifiedMemoryRestoreError("not stopped")

    monkeypatch.setattr(baseline, "_require_quiescent_runtime", not_stopped)
    with pytest.raises(VerifiedMemoryRestoreError, match="not stopped"):
        baseline.observe_legacy_memory_baseline(root)
    assert not MemoryGenerationRegistry(root).directory.exists()


def test_partial_registry_directory_blocks_legacy_review(installation):
    root, _, _, _ = installation
    registry = MemoryGenerationRegistry(root)
    registry.directory.mkdir()
    with pytest.raises(baseline.MemoryBaselineError, match="registry_already_present"):
        baseline.observe_legacy_memory_baseline(root)
    assert not registry.path.exists()


def test_background_record_change_requires_new_review(installation):
    root, _, workspace, _ = installation
    candidate = baseline.observe_legacy_memory_baseline(root)
    (workspace / "daemon_chat_jobs.background-rest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(baseline.MemoryBaselineError, match="review_conflict"):
        baseline.verify_reviewed_legacy_baseline(root, expected_baseline_sha256=candidate.baseline_sha256)
