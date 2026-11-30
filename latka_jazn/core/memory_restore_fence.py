"""Fail-closed local restore fence, not generation or publication authority.

The pending witness is deliberately outside the registry directory and MEMORY.
Its existence denies writes even if the registry is lost or a transaction
fails after creating it. No API in this increment clears the witness.
Cooperating callers serialize the decision with restore preparation using the
canonical lifecycle/maintenance or admission/phase-2 fences.
"""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from latka_jazn.core.dedicated_private_context import private_child, private_database_path
from latka_jazn.db.runtime_sqlite import connect_runtime_readonly

REGISTRY_DIRECTORY_NAME = "memory-generation-authority"
PENDING_WITNESS_NAME = "memory-restore-pending.json"


class MemoryRestoreWriteBlocked(ValueError):
    """The local restore fence is present or its absence cannot be verified."""


def pending_witness_path(workspace: Path) -> Path:
    return workspace / PENDING_WITNESS_NAME


def _present(path: Path) -> bool:
    # Do not silently interpret access errors or dangling links as absence.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def read_pending_witness(workspace: Path) -> dict[str, object] | None:
    path = pending_witness_path(workspace)
    try:
        if not _present(path):
            return None
        private_child(workspace, path)
        if not path.is_file() or path.stat().st_size > 32768:
            raise ValueError("invalid witness file")
        raw = path.read_text(encoding="utf-8")
        value = json.loads(raw)
        if not isinstance(value, dict) or _canonical_json(value) != raw:
            raise ValueError("invalid witness body")
        return value
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise MemoryRestoreWriteBlocked("memory_restore_witness_unverified") from exc


def establish_pending_witness(workspace: Path, binding: dict[str, object]) -> None:
    """Create once under the canonical fences; ambiguity is never cleared.

    An incomplete file still denies startup and publication. File fsync and
    POSIX directory fsync follow the existing local durability boundary;
    no claim is made about power loss on every filesystem.
    """
    existing = read_pending_witness(workspace)
    if existing is not None:
        if _canonical_json(existing) != _canonical_json(binding):
            raise MemoryRestoreWriteBlocked("memory_restore_witness_conflict")
        return
    path = private_child(workspace, pending_witness_path(workspace))
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(binding, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if _canonical_json(read_pending_witness(workspace)) != _canonical_json(binding):
            raise MemoryRestoreWriteBlocked("memory_restore_witness_unverified")
    except (OSError, ValueError, TypeError) as exc:
        raise MemoryRestoreWriteBlocked("memory_restore_witness_unverified") from exc


def require_restore_write_allowed(workspace: Path) -> None:
    """Deny even a valid old grant while local restore is unresolved.

    Pre-registry installations retain their existing contract. For an enrolled
    installation, only known pre-restore schema versions with no intent are
    eligible. This is a negative gate, not independent lineage verification.
    Never open or create a writable database on this path.
    """
    workspace = Path(workspace).absolute()
    try:
        if _present(pending_witness_path(workspace)):
            raise MemoryRestoreWriteBlocked("memory_restore_recovery_required")
        directory = workspace / REGISTRY_DIRECTORY_NAME
        if not _present(directory):
            return
        private_child(workspace, directory, directory=True)
        path = private_database_path(workspace, directory / "registry.sqlite3")
        with closing(connect_runtime_readonly(path, timeout_ms=1000)) as con:
            con.execute("BEGIN")
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version not in (1, 2):
                raise MemoryRestoreWriteBlocked("memory_restore_recovery_required")
            if (str(con.execute("PRAGMA journal_mode").fetchone()[0]).upper() != "DELETE"
                    or con.execute("SELECT 1 FROM sqlite_schema WHERE name='restore_intent'").fetchone()
                    is not None
                    or con.execute("SELECT COUNT(*) FROM registry").fetchone()[0] != 1):
                raise MemoryRestoreWriteBlocked("memory_restore_registry_unverified")
    except MemoryRestoreWriteBlocked:
        raise
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        raise MemoryRestoreWriteBlocked("memory_restore_registry_unverified") from exc
