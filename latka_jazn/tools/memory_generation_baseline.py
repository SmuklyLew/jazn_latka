"""Offline legacy MEMORY baseline review, never enrollment or activation.

An operator must exclude external writers and retain a separately reviewed
digest outside the potentially restored installation. This module observes
bytes and canonical admission identities, not the freshness of an entire
workspace, historical authority or semantic correctness of memories.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

from latka_jazn.core.daemon_execution_authority import admission_identity_witness
from latka_jazn.core.dedicated_private_context import private_child
from latka_jazn.core.runtime_root import (
    active_runtime_marker_path, runtime_memory_transition_lock, workspace_runtime_path,
)
from latka_jazn.memory.memory_generation_registry import MemoryGenerationRegistry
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


def _stamp(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _regular_file(base: Path, path: Path) -> os.stat_result:
    private_child(base, path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise MemoryBaselineError("memory_baseline_unsafe_file")
    return info


def _read_file(base: Path, path: Path, *, include_bytes: bool = False) -> tuple[MemoryBaselineFile, bytes]:
    before = _regular_file(base, path)
    digest = hashlib.sha256()
    data = bytearray()
    count = 0
    with path.open("rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise MemoryBaselineError("memory_baseline_file_changed")
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            count += len(chunk)
            if include_bytes:
                data.extend(chunk)
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise MemoryBaselineError("memory_baseline_file_changed")
    if _stamp(_regular_file(base, path)) != _stamp(before) or count != before.st_size:
        raise MemoryBaselineError("memory_baseline_file_changed")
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
    if (_inventory(memory) != initial
            or tuple(_stamp(_regular_file(memory, path)) for path in initial) != stamps):
        raise MemoryBaselineError("memory_baseline_inventory_changed")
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


def observe_legacy_memory_baseline(root: Path) -> LegacyMemoryBaseline:
    """Candidate evidence only; no registry creation or MEMORY writes.

    Existing canonical stopped-state checks run inside the same transition
    lock used by startup. Scope includes all regular MEMORY files and the
    named admission/background records, not all other workspace state.
    Missing legacy authority needs explicit review, never inferred permission.
    """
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
            return result
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            raise MemoryBaselineError("memory_baseline_observation_unverified") from exc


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
