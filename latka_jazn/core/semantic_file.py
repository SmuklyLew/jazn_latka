"""Cooperative publication of staged semantic JSON/JSONL records.

The same authority guard used by SQLite covers the irreversible file write
or replace. Preparation stays outside the authority lock. This does not make
several files or a file plus a database a single atomic transaction.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
import uuid

from latka_jazn.core.turn_execution import turn_semantic_commit_guard


def atomic_semantic_text(
    path: Path, text: str, *, turn_id: str | None = None, trace_id: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        for attempt in range(6):
            try:
                with turn_semantic_commit_guard(turn_id=turn_id, trace_id=trace_id):
                    os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                # A Windows sharing violation must not hold or extend the
                # execution grant: the next attempt checks it again.
                time.sleep(0.02 * (attempt + 1))
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def append_semantic_bytes(
    path: Path, data: bytes, *, durable: bool = False,
    turn_id: str | None = None, trace_id: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Include the flush/close in the guarded region, not only buffered write.
    with turn_semantic_commit_guard(turn_id=turn_id, trace_id=trace_id):
        with path.open("ab") as handle:
            handle.write(data)
            if durable:
                handle.flush()
                os.fsync(handle.fileno())
