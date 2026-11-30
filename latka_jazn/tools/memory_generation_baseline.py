"""Offline legacy MEMORY baseline review, never enrollment or activation.

An operator must exclude external writers and retain a separately reviewed
digest outside the potentially restored installation. This module observes
bytes and canonical admission identities, not the freshness of an entire
workspace, historical authority or semantic correctness of memories.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Iterator

from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from latka_jazn.core.dedicated_private_context import private_child
from latka_jazn.core.runtime_root import (
    active_runtime_marker_path, runtime_memory_transition_lock, workspace_runtime_path,
)
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, MemoryGenerationState,
)
from latka_jazn.memory.memory_root import resolve_memory_root
from latka_jazn.tools.verified_memory_restore import _require_quiescent_runtime


class MemoryBaselineError(RuntimeError):
    """The observation is absent, incomplete, changed or conflicting."""


@dataclass(frozen=True, slots=True)
class MemoryBaselineFile:
    logical_path: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class LegacyMemoryBaseline:
    root: str
    memory_root: str
    workspace: str
    memory_files: tuple[MemoryBaselineFile, ...]
    authority_files: tuple[MemoryBaselineFile, ...]
    missing_background_records: tuple[str, ...]
    admission_identity_count: int
    admission_identity_sha256: str
    observed_worker_generation: int
    baseline_sha256: str


_BACKGROUND_NAMES = (
    "daemon_chat_jobs.background-memory_sync.json",
    "daemon_chat_jobs.background-rest.json",
    "daemon_chat_jobs.background-rest_maintenance.json",
)
_ADMISSION_NAME = "daemon_chat_jobs.json"
_WITNESS_NAME = "daemon_chat_jobs.admission-established"
_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


# CPython on Windows can expose creation time for a path observation and
# change time for a handle observation. Compare each source with itself;
# never treat these different clocks as a cross-source identity proof.
_WINDOWS_STAT = os.name == "nt"


@dataclass(frozen=True, slots=True)
class _FileStamp:
    st_dev: int
    st_ino: int
    st_mode: int
    st_nlink: int
    st_size: int
    st_mtime_ns: int
    st_ctime_ns: int


_STAMP_FIELDS = ("st_dev", "st_ino", "st_mode", "st_nlink", "st_size",
                 "st_mtime_ns", "st_ctime_ns")


def _stamp(info: os.stat_result) -> _FileStamp:
    reparse = getattr(info, "st_file_attributes", 0) & getattr(
        stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0
    )
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or reparse:
        raise MemoryBaselineError("memory_baseline_unsafe_file")
    if info.st_ino <= 0:
        raise MemoryBaselineError("memory_baseline_file_identity_unavailable")
    return _FileStamp(info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                      info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _require_same_stamp(before: _FileStamp, after: _FileStamp, *,
                        stage: str, cross_source: bool = False) -> None:
    differences = tuple(field for field in _STAMP_FIELDS
                        if getattr(before, field) != getattr(after, field))
    rejected = tuple(field for field in differences
                     if not (_WINDOWS_STAT and cross_source and field == "st_ctime_ns"))
    if rejected:
        # Field names and observation stages are enough to diagnose the
        # discrepancy; do not expose private paths, contents or identifiers.
        raise MemoryBaselineError(
            "memory_baseline_file_changed:"
            f" stage={stage}; differing_fields={','.join(differences)};"
            f" rejected_fields={','.join(rejected)}"
        )


def _regular_file(base: Path, path: Path) -> os.stat_result:
    private_child(base, path)
    info = path.lstat()
    _stamp(info)
    return info


def _handle_stamp(fd: int) -> _FileStamp:
    return _stamp(os.fstat(fd))


def _read_file(base: Path, path: Path, *, include_bytes: bool = False) -> tuple[MemoryBaselineFile, bytes]:
    before = _stamp(_regular_file(base, path))
    digest = hashlib.sha256()
    data = bytearray()
    count = 0
    with path.open("rb") as stream:
        handle_before = _handle_stamp(stream.fileno())
        _require_same_stamp(before, handle_before, stage="path_to_open_handle",
                            cross_source=True)
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            count += len(chunk)
            if include_bytes:
                data.extend(chunk)
        handle_after = _handle_stamp(stream.fileno())
        _require_same_stamp(handle_before, handle_after, stage="handle_before_after_read")
        # Observe the pathname again while the original file is still open.
        path_after = _stamp(_regular_file(base, path))
        _require_same_stamp(before, path_after, stage="path_before_after_read")
        _require_same_stamp(path_after, handle_after, stage="path_to_read_handle",
                            cross_source=True)
        # Reopen the current path: compare two handle observations using the
        # same clock/identity semantics, including change time on Windows.
        with path.open("rb") as check:
            _require_same_stamp(handle_after, _handle_stamp(check.fileno()),
                                stage="read_handle_to_reopened_handle")
        _require_same_stamp(handle_before, _handle_stamp(stream.fileno()),
                            stage="original_handle_after_reopen")
    _require_same_stamp(before, _stamp(_regular_file(base, path)),
                        stage="path_after_close")
    if count != before.st_size:
        raise MemoryBaselineError("memory_baseline_file_changed: stage=read_size; differing_fields=st_size")
    return MemoryBaselineFile(path.relative_to(base).as_posix(), count, digest.hexdigest()), bytes(data)


def _raise_walk_error(exc: OSError) -> None:
    raise exc


def _inventory(memory: Path) -> tuple[Path, ...]:
    private_child(memory.parent, memory, directory=True)
    if not memory.is_dir():
        raise MemoryBaselineError("memory_baseline_missing_memory")
    paths: list[Path] = []
    for current, dirs, names in os.walk(memory, followlinks=False, onerror=_raise_walk_error):
        directory = Path(current)
        for name in dirs:
            private_child(memory, directory / name, directory=True)
        for name in names:
            path = directory / name
            _regular_file(memory, path)
            # A stopped daemon does not establish a clean SQLite snapshot.
            # Do not discard/checkpoint sidecars or silently ignore them.
            if name.casefold().endswith(_SQLITE_SIDECARS):
                raise MemoryBaselineError("memory_baseline_sqlite_sidecar_requires_review")
            paths.append(path)
    if not paths:
        raise MemoryBaselineError("memory_baseline_empty_memory")
    return tuple(sorted(paths, key=lambda p: p.relative_to(memory).as_posix()))


def _admission_identity(payload: Any, witness: Any) -> tuple[int, str, int]:
    if not isinstance(payload, dict) or not isinstance(witness, dict):
        raise MemoryBaselineError("memory_baseline_admission_unverified")
    rows = payload.get("jobs")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise MemoryBaselineError("memory_baseline_admission_unverified")
    ids = [row.get("request_id") for row in rows]
    if not all(isinstance(item, str) and item for item in ids) or len(set(ids)) != len(ids):
        raise MemoryBaselineError("memory_baseline_admission_unverified")
    for row in rows:
        owner = row.get("admission_owner_sha256")
        if "user_text" in row or (owner is not None and (
            not isinstance(owner, str) or re.fullmatch(r"[0-9a-f]{64}", owner) is None
        )):
            raise MemoryBaselineError("memory_baseline_admission_unverified")
    generation = payload.get("active_worker_generation")
    if (payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
            or payload.get("admission_identity_witness_required") is not True
            or type(generation) is not int or generation < 0
            or type(witness.get("identity_count")) is not int
            or witness != admission_identity_witness(rows)):
        raise MemoryBaselineError("memory_baseline_admission_unverified")
    return len(rows), str(witness["identity_sha256"]), generation


def _capture(root: Path, memory: Path, workspace: Path) -> LegacyMemoryBaseline:
    initial = _inventory(memory)
    stamps = tuple(_stamp(_regular_file(memory, path)) for path in initial)
    memory_files = tuple(_read_file(memory, path)[0] for path in initial)
    authority_files: list[MemoryBaselineFile] = []
    metadata: list[Any] = []
    for name in (_ADMISSION_NAME, _WITNESS_NAME):
        entry, raw = _read_file(workspace, workspace / name, include_bytes=True)
        authority_files.append(entry)
        metadata.append(json.loads(raw))
    count, identity_sha, generation = _admission_identity(*metadata)
    missing: list[str] = []
    for name in _BACKGROUND_NAMES:
        path = workspace / name
        private_child(workspace, path)
        if not path.exists():
            missing.append(name)
        else:
            authority_files.append(_read_file(workspace, path)[0])
    if _inventory(memory) != initial:
        raise MemoryBaselineError("memory_baseline_inventory_changed")
    for path, stamp in zip(initial, stamps, strict=True):
        _require_same_stamp(stamp, _stamp(_regular_file(memory, path)),
                            stage="inventory_before_recheck")
    # Re-read the complete MEMORY byte inventory, not just metadata.
    # This also detects stable-size edits with restored mtime between scans.
    if tuple(_read_file(memory, path)[0] for path in initial) != memory_files:
        raise MemoryBaselineError("memory_baseline_content_changed")
    if _inventory(memory) != initial:
        raise MemoryBaselineError("memory_baseline_inventory_changed")
    for path, stamp in zip(initial, stamps, strict=True):
        _require_same_stamp(stamp, _stamp(_regular_file(memory, path)),
                            stage="inventory_after_recheck")
    # Re-observe exact admission/background bytes, not timestamps alone.
    if any(_read_file(workspace, workspace / item.logical_path)[0] != item
           for item in authority_files) or any(
               (workspace / name).exists() or (workspace / name).is_symlink() for name in missing
           ):
        raise MemoryBaselineError("memory_baseline_authority_changed")
    body = {
        "schema": "jazn_legacy_memory_baseline_review/v1",
        "root": str(root), "memory_root": str(memory), "workspace": str(workspace),
        "memory_files": [[f.logical_path, f.size_bytes, f.sha256] for f in memory_files],
        "authority_files": [[f.logical_path, f.size_bytes, f.sha256] for f in authority_files],
        "missing_background_records": missing,
        "admission_identity_count": count,
        "admission_identity_sha256": identity_sha,
        "observed_worker_generation": generation,
    }
    digest = hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    return LegacyMemoryBaseline(str(root), str(memory), str(workspace), memory_files,
                                tuple(authority_files), tuple(missing), count,
                                identity_sha, generation, digest)


@contextmanager
def _review_scope(root: Path) -> Iterator[tuple[MemoryGenerationRegistry, LegacyMemoryBaseline]]:
    """Hold canonical maintenance lock through fresh review and optional binding."""
    root = Path(root).expanduser().resolve(strict=True)
    registry = MemoryGenerationRegistry(root)
    memory, workspace = registry.memory_root, registry.workspace
    if workspace.is_relative_to(memory) or registry.directory.is_relative_to(memory):
        raise MemoryBaselineError("memory_baseline_overlapping_roots")
    if active_runtime_marker_path(root).parent != workspace:
        raise MemoryBaselineError("memory_baseline_marker_workspace_mismatch")
    private_child(workspace, registry.directory, directory=True)
    if registry.directory.exists():
        raise MemoryBaselineError("memory_baseline_registry_already_present")
    # Resolve before acquiring the lock, then compare again under it.
    with runtime_memory_transition_lock(root):
        try:
            if (resolve_memory_root(root) != memory or workspace_runtime_path(root) != workspace
                    or registry.directory.exists() or registry.directory.is_symlink()):
                raise MemoryBaselineError("memory_baseline_roots_changed")
            _require_quiescent_runtime(root)
            result = _capture(root, memory, workspace)
            _require_quiescent_runtime(root)
            if (resolve_memory_root(root) != memory or workspace_runtime_path(root) != workspace
                    or registry.directory.exists() or registry.directory.is_symlink()):
                raise MemoryBaselineError("memory_baseline_roots_changed")
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            raise MemoryBaselineError("memory_baseline_observation_unverified") from exc
        yield registry, result


def observe_legacy_memory_baseline(root: Path) -> LegacyMemoryBaseline:
    """Candidate evidence only; no registry creation or MEMORY writes."""
    with _review_scope(root) as (_, observed):
        return observed


def verify_reviewed_legacy_baseline(root: Path, *, expected_baseline_sha256: str) -> LegacyMemoryBaseline:
    """Compare fresh evidence with an independently retained reviewed digest.

    Equality is not authorization, independent attestation or proof of the
    latest history. No enrollment, grant, restore or automatic retry follows.
    """
    if (not isinstance(expected_baseline_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_baseline_sha256) is None):
        raise MemoryBaselineError("memory_baseline_expected_digest_invalid")
    observed = observe_legacy_memory_baseline(root)
    if observed.baseline_sha256 != expected_baseline_sha256:
        raise MemoryBaselineError("memory_baseline_review_conflict")
    return observed


def enroll_reviewed_legacy_baseline(
    root: Path, *, lineage_id: str, approval: LegacyEnrollmentApproval,
) -> MemoryGenerationState:
    """Explicit offline first enrollment, never restore, activation or a grant.

    The external approval must have been provisioned and reviewed independently
    by an authorized operator who excluded other writers. It must not be derived
    automatically from this observation. Missing authority records remain review
    evidence, not proof of reconciliation. No runtime entrypoint calls this yet.
    """
    with _review_scope(root) as (registry, observed):
        if observed.baseline_sha256 != approval.baseline_sha256:
            raise MemoryBaselineError("memory_baseline_review_conflict")
        return registry._enroll_reviewed_legacy_locked(
            lineage_id=lineage_id, approval=approval,
            observed_baseline_sha256=observed.baseline_sha256,
        )
