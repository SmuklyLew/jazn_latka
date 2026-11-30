"""Durable daemon execution authority for cooperating turn-owned storage sinks.

The existing admission ledger is the source of truth. Its writer and each
guarded publication share a cross-process file lock. No user text or model
output is stored here. This is not a sandbox against arbitrary Python code.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
from typing import Any, ContextManager, Iterator

from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.core.process_identity import process_fingerprint, process_fingerprint_matches
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard


EXECUTION_FENCE_TIMEOUT_MS = 5000


class DaemonExecutionAuthorityDenied(RuntimeError):
    """The original executor is no longer durably authorized."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def admission_identity_witness(rows: list[dict[str, Any]]) -> dict[str, Any]:
    identities = [
        [row["request_id"], row.get("request_fingerprint")]
        + ([row["admission_owner_sha256"]] if row.get("admission_owner_sha256") is not None else [])
        for row in sorted(rows, key=lambda row: row["request_id"])
    ]
    encoded = json.dumps(identities, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return {
        "schema_version": "daemon_chat_admission_established/v2",
        "identity_count": len(identities),
        "identity_sha256": hashlib.sha256(encoded).hexdigest(),
    }


@dataclass(frozen=True, slots=True)
class DaemonExecutionAuthority:
    """Spawn-safe metadata binding, never a self-issued grant."""

    ledger_path: Path
    witness_path: Path
    request_id: str
    request_fingerprint: str
    daemon_instance_id: str
    worker_generation: int
    turn_id: str
    trace_id: str
    session_id: str
    daemon_pid: int
    daemon_identity_token: str

    def _validate_locked(self, *, allow_settled_for_revocation: bool = False) -> None:
        try:
            require_restore_write_allowed(self.ledger_path.parent)
        except MemoryRestoreWriteBlocked as exc:
            raise DaemonExecutionAuthorityDenied(str(exc)) from exc
        try:
            payload = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            witness = json.loads(self.witness_path.read_text(encoding="utf-8"))
            rows = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError("invalid rows")
            ids = [row.get("request_id") for row in rows]
            if not all(isinstance(item, str) and item for item in ids) or len(set(ids)) != len(ids):
                raise ValueError("invalid identities")
            for row in rows:
                owner = row.get("admission_owner_sha256")
                if ("user_text" in row or (owner is not None and (
                        not isinstance(owner, str) or re.fullmatch(r"[0-9a-f]{64}", owner) is None))):
                    raise ValueError("invalid admission row")
            if (payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
                    or payload.get("admission_identity_witness_required") is not True
                    or not isinstance(witness, dict)
                    or type(witness.get("identity_count")) is not int
                    or witness != admission_identity_witness(rows)):
                raise ValueError("invalid admission witness")
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            raise DaemonExecutionAuthorityDenied("daemon_execution_ledger_unverified") from exc

        active_generation = payload.get("active_worker_generation")
        if (payload.get("execution_daemon_instance_id") != self.daemon_instance_id
                or type(active_generation) is not int
                or active_generation < 0
                or type(self.worker_generation) is not int
                or self.worker_generation < 0):
            raise DaemonExecutionAuthorityDenied("daemon_execution_generation_revoked")
        matching = [row for row in rows if row.get("request_id") == self.request_id]
        if len(matching) != 1:
            raise DaemonExecutionAuthorityDenied("daemon_execution_request_unverified")
        row = matching[0]
        status = row.get("status")
        # A daemon may re-establish durability of an already non-running row,
        # but a normal execution guard must NEVER accept that row.
        settled = allow_settled_for_revocation and status in (
            "completed", "failed", "execution_timeout", "cancelled",
            "recovered_after_restart", "host_finalization_expired",
            "host_finalization_rejected", "awaiting_host_finalization",
        )
        # The execution guard and a repair of a still-running row both
        # require the current generation. Only a proven non-running row
        # may be repaired after a later generation within the SAME owner.
        if (active_generation != self.worker_generation
                and not (settled and active_generation > self.worker_generation)):
            raise DaemonExecutionAuthorityDenied("daemon_execution_generation_revoked")
        if ((status != "running" and not settled)
                or not self.request_fingerprint
                or row.get("request_fingerprint") != self.request_fingerprint
                or row.get("execution_daemon_instance_id") != self.daemon_instance_id
                or type(row.get("worker_generation")) is not int
                or row.get("worker_generation") != self.worker_generation
                or row.get("execution_turn_id") != self.turn_id
                or row.get("execution_trace_id") != self.trace_id
                or row.get("execution_session_id") != self.session_id):
            raise DaemonExecutionAuthorityDenied("daemon_execution_request_revoked")
        expected = {"available": bool(self.daemon_identity_token),
                    "pid": self.daemon_pid, "identity_token": self.daemon_identity_token}
        if process_fingerprint_matches(expected, process_fingerprint(self.daemon_pid)) is not True:
            raise DaemonExecutionAuthorityDenied("daemon_execution_process_unverified")

    def serialization_guard(self) -> ContextManager[None]:
        """Same lock as the ledger writer; also used to signal revocation."""
        return runtime_sqlite_write_guard(
            self.ledger_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
        )

    @contextmanager
    def guard(self) -> Iterator[None]:
        # Only the actual publication/COMMIT and validation use this lock.
        # The daemon writes the same ledger under this exact sidecar lock.
        with ExitStack() as stack:
            try:
                stack.enter_context(self.serialization_guard())
            except (OSError, sqlite3.Error) as exc:
                raise DaemonExecutionAuthorityDenied("daemon_execution_fence_unavailable") from exc
            self._validate_locked()
            yield

    @contextmanager
    def revocation_repair_guard(self) -> Iterator[None]:
        """Daemon-only metadata repair; never grants semantic publication.

        Require the same owner, generation, process identity, witness and
        exact lineage even if the earlier uncertain replacement already
        changed the row to a recognized non-running state. A later generation
        is permitted only for that already non-running row of the same owner.
        """
        if os.getpid() != self.daemon_pid:
            raise DaemonExecutionAuthorityDenied("daemon_revocation_repair_caller_unverified")
        with ExitStack() as stack:
            try:
                stack.enter_context(self.serialization_guard())
            except (OSError, sqlite3.Error) as exc:
                raise DaemonExecutionAuthorityDenied("daemon_execution_fence_unavailable") from exc
            self._validate_locked(allow_settled_for_revocation=True)
            yield
