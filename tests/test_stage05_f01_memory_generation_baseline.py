from __future__ import annotations

from dataclasses import replace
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


def test_windows_path_handle_clock_difference_preserves_full_review(installation, monkeypatch):
    root, memory, _, _ = installation
    expected = baseline.observe_legacy_memory_baseline(root)
    original = baseline._handle_stamp

    def different_clock(fd: int):
        stamp = original(fd)
        return replace(stamp, st_ctime_ns=stamp.st_ctime_ns + 1000000000)

    monkeypatch.setattr(baseline, "_WINDOWS_STAT", True)
    monkeypatch.setattr(baseline, "_handle_stamp", different_clock)
    assert baseline.verify_reviewed_legacy_baseline(
        root, expected_baseline_sha256=expected.baseline_sha256,
    ) == expected
    assert (memory / "history.txt").read_bytes() == b"newer history"
    assert not MemoryGenerationRegistry(root).directory.exists()


@pytest.mark.parametrize("field", ["st_dev", "st_ino", "st_mode", "st_nlink", "st_size", "st_mtime_ns"])
def test_windows_cross_source_other_mismatches_are_not_ignored(installation, monkeypatch, field):
    root, _, _, _ = installation
    original = baseline._handle_stamp

    def different_identity(fd: int):
        stamp = original(fd)
        return replace(stamp, **{field: getattr(stamp, field) + 1})

    monkeypatch.setattr(baseline, "_WINDOWS_STAT", True)
    monkeypatch.setattr(baseline, "_handle_stamp", different_identity)
    with pytest.raises(baseline.MemoryBaselineError, match=f"stage=path_to_open_handle;.*rejected_fields={field}"):
        baseline.observe_legacy_memory_baseline(root)


def test_same_source_change_time_still_rejected_on_windows(installation, monkeypatch):
    root, _, _, _ = installation
    original = baseline._handle_stamp
    calls = 0

    def changing_handle(fd: int):
        nonlocal calls
        calls += 1
        stamp = original(fd)
        return replace(stamp, st_ctime_ns=stamp.st_ctime_ns + calls * 1000000000)

    monkeypatch.setattr(baseline, "_WINDOWS_STAT", True)
    monkeypatch.setattr(baseline, "_handle_stamp", changing_handle)
    with pytest.raises(baseline.MemoryBaselineError,
                       match="stage=handle_before_after_read;.*rejected_fields=st_ctime_ns"):
        baseline.observe_legacy_memory_baseline(root)


def test_posix_cross_source_change_time_mismatch_is_rejected(installation, monkeypatch):
    _, memory, _, _ = installation
    stamp = baseline._stamp((memory / "history.txt").stat())
    monkeypatch.setattr(baseline, "_WINDOWS_STAT", False)
    with pytest.raises(baseline.MemoryBaselineError, match="rejected_fields=st_ctime_ns"):
        baseline._require_same_stamp(
            stamp, replace(stamp, st_ctime_ns=stamp.st_ctime_ns + 1),
            stage="path_to_open_handle", cross_source=True,
        )


def test_reopened_handle_must_match_original(installation, monkeypatch):
    root, _, _, _ = installation
    original = baseline._handle_stamp
    calls = 0

    def substituted_reopen(fd: int):
        nonlocal calls
        calls += 1
        stamp = original(fd)
        return replace(stamp, st_ino=stamp.st_ino + 1) if calls == 3 else stamp

    monkeypatch.setattr(baseline, "_handle_stamp", substituted_reopen)
    with pytest.raises(baseline.MemoryBaselineError,
                       match="stage=read_handle_to_reopened_handle;.*rejected_fields=st_ino"):
        baseline.observe_legacy_memory_baseline(root)


def test_same_metadata_content_change_during_capture_is_rejected(installation, monkeypatch):
    root, memory, _, _ = installation
    path = memory / "history.txt"
    original_read = baseline._read_file
    original_stamp = baseline._stamp
    initial = original_stamp(path.stat())
    changed = False

    def stable_stamp(info):
        # Simulate a filesystem exposing unchanged metadata for the edit.
        # Only the re-observation of actual bytes can catch it.
        stamp = original_stamp(info)
        if (stamp.st_dev, stamp.st_ino) == (initial.st_dev, initial.st_ino):
            return initial
        return stamp

    def mutate_after_read(base, target, *, include_bytes=False):
        nonlocal changed
        result = original_read(base, target, include_bytes=include_bytes)
        if target == path and not changed:
            changed = True
            path.write_bytes(b"older history")
        return result

    monkeypatch.setattr(baseline, "_stamp", stable_stamp)
    monkeypatch.setattr(baseline, "_read_file", mutate_after_read)
    with pytest.raises(baseline.MemoryBaselineError, match="memory_baseline_content_changed"):
        baseline.observe_legacy_memory_baseline(root)
    assert changed
    assert path.read_bytes() == b"older history"
    assert not MemoryGenerationRegistry(root).directory.exists()


def test_hardlink_alias_is_rejected(installation):
    root, memory, _, _ = installation
    os.link(memory / "history.txt", memory / "alias.txt")
    with pytest.raises(baseline.MemoryBaselineError, match="observation_unverified|unsafe_file"):
        baseline.observe_legacy_memory_baseline(root)
    assert (memory / "history.txt").read_bytes() == b"newer history"
    assert not MemoryGenerationRegistry(root).directory.exists()
