"""Scoped daemon background grants; reuse the admission ledger fence.

Trusted cooperating Python callers only. No user text or memory content is
stored. The operation record and daemon ownership are checked under the
same ledger lock used by owner transfer. Never take job/session/owner locks
or call a network service from the commit guard.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable, Iterator
import uuid

from latka_jazn.core.daemon_execution_authority import (
    EXECUTION_FENCE_TIMEOUT_MS, admission_identity_witness,
)
from latka_jazn.core.memory_restore_fence import MemoryRestoreWriteBlocked, require_restore_write_allowed
from latka_jazn.core.process_identity import process_fingerprint, process_fingerprint_matches
from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard


class BackgroundAuthorityDenied(RuntimeError):
    """No current authority to publish a background operation."""


_KINDS = frozenset({"rest", "rest_maintenance", "memory_sync"})
_SCHEMA = "daemon_background_operation_authority/v1"


@dataclass(frozen=True, slots=True)
class _Grant:
    issuer: BackgroundAuthorityIssuer
    kind: str
    generation: int
    operation_id: str
    resources: tuple[str, ...]
    thread_id: int
    record_id: str | None = None

    def record(self, state: str) -> dict[str, Any]:
        return {
            "schema_version": _SCHEMA, "kind": self.kind,
            "daemon_instance_id": self.issuer.instance_id,
            "daemon_pid": self.issuer.pid,
            "daemon_identity_token": self.issuer.identity_token,
            "generation": self.generation, "operation_id": self.operation_id,
            "resources": list(self.resources), "state": state,
            **({"record_id": self.record_id} if self.record_id is not None else {}),
        }


_current: ContextVar[_Grant | None] = ContextVar("jazn_background_authority", default=None)


class BackgroundAuthorityIssuer:
    def __init__(
        self, *, ledger_path: Path, witness_path: Path, instance_id: str,
        blocked: Callable[[str], bool],
        allowed_resources: dict[str, tuple[Path, ...]],
        write_record: Callable[[Path, dict[str, Any]], None],
    ) -> None:
        self.ledger_path = ledger_path
        self.witness_path = witness_path
        self.instance_id = instance_id
        self.pid = os.getpid()
        identity = process_fingerprint(self.pid)
        self.identity_token = str(identity.get("identity_token") or "")
        self._blocked = blocked
        self._allowed_resources = {
            kind: frozenset(str(path.resolve()) for path in paths)
            for kind, paths in allowed_resources.items()
        }
        self._write_record = write_record
        self._failed = False
        self._generation_floor: dict[str, int] = {}

    def _path(self, kind: str) -> Path:
        if kind not in _KINDS:
            raise BackgroundAuthorityDenied("background_kind_invalid")
        return self.ledger_path.with_name("daemon_chat_jobs.background-" + kind + ".json")

    @contextmanager
    def _fence(self) -> Iterator[None]:
        with ExitStack() as stack:
            try:
                stack.enter_context(runtime_sqlite_write_guard(
                    self.ledger_path, timeout_ms=EXECUTION_FENCE_TIMEOUT_MS,
                ))
            except (OSError, sqlite3.Error) as exc:
                raise BackgroundAuthorityDenied("background_fence_unavailable") from exc
            yield

    def _owner_locked(self) -> list[dict[str, Any]]:
        try:
            require_restore_write_allowed(self.ledger_path.parent)
        except MemoryRestoreWriteBlocked as exc:
            raise BackgroundAuthorityDenied(str(exc)) from exc
        try:
            payload = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            witness = json.loads(self.witness_path.read_text(encoding="utf-8"))
            rows = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError("invalid rows")
            ids = [row.get("request_id") for row in rows]
            if not all(isinstance(value, str) and value for value in ids) or len(set(ids)) != len(ids):
                raise ValueError("invalid identities")
            for row in rows:
                owner = row.get("admission_owner_sha256")
                if ("user_text" in row or (owner is not None and (
                        not isinstance(owner, str) or re.fullmatch(r"[0-9a-f]{64}", owner) is None))):
                    raise ValueError("invalid admission row")
            if (payload.get("persistence_contract") != "daemon_chat_recovery_metadata/v2"
                    or payload.get("admission_identity_witness_required") is not True
                    or payload.get("execution_daemon_instance_id") != self.instance_id
                    or type(payload.get("active_worker_generation")) is not int
                    or payload["active_worker_generation"] < 0
                    or not isinstance(witness, dict)
                    or type(witness.get("identity_count")) is not int
                    or witness != admission_identity_witness(rows)):
                raise ValueError("invalid owner or witness")
            expected = {"available": bool(self.identity_token), "pid": self.pid,
                        "identity_token": self.identity_token}
            if os.getpid() != self.pid or process_fingerprint_matches(
                    expected, process_fingerprint(self.pid)) is not True:
                raise ValueError("unverified process")
            return rows
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            raise BackgroundAuthorityDenied("background_owner_unverified") from exc

    def _check_policy_locked(self, kind: str, rows: list[dict[str, Any]]) -> None:
        # Callback is a lock-free snapshot of local daemon flags. Explicit
        # revoke() and durable owner/admission changes share this fence.
        if self._failed or self._blocked(kind):
            raise BackgroundAuthorityDenied("background_execution_blocked")
        if kind == "rest" and any(row.get("status") in {"queued", "running"} for row in rows):
            raise BackgroundAuthorityDenied("background_rest_dialogue_active")

    def _read_locked(self, kind: str) -> dict[str, Any] | None:
        try:
            value = json.loads(self._path(kind).read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            if kind in self._generation_floor:
                raise BackgroundAuthorityDenied("background_grant_missing") from exc
            return None
        except (OSError, ValueError, RecursionError) as exc:
            raise BackgroundAuthorityDenied("background_grant_unreadable") from exc
        if (not isinstance(value, dict) or value.get("schema_version") != _SCHEMA
                or value.get("kind") != kind or type(value.get("generation")) is not int
                or value["generation"] < max(1, self._generation_floor.get(kind, 1))
                or value.get("state") not in {"active", "revoked", "settled"}
                or not isinstance(value.get("operation_id"), str)
                or not value.get("operation_id")
                or not isinstance(value.get("daemon_instance_id"), str)
                or type(value.get("daemon_pid")) is not int
                or value["daemon_pid"] <= 0
                or not isinstance(value.get("daemon_identity_token"), str)
                or not value["daemon_identity_token"]
                or not isinstance(value.get("resources"), list)
                or not all(isinstance(item, str) and item for item in value["resources"])
                or ("record_id" in value and (
                    kind != "rest_maintenance" or not isinstance(value["record_id"], str)
                    or not value["record_id"].strip() or len(value["record_id"]) > 256
                    or len(value["resources"]) != 1
                ))):
            raise BackgroundAuthorityDenied("background_grant_invalid")
        return value

    def _write_locked(self, kind: str, value: dict[str, Any]) -> None:
        try:
            self._write_record(self._path(kind), value)
            if self._read_locked(kind) != value:
                raise BackgroundAuthorityDenied("background_grant_readback_failed")
            self._generation_floor[kind] = int(value["generation"])
        except (OSError, ValueError, TypeError, sqlite3.Error, BackgroundAuthorityDenied) as exc:
            self._failed = True
            raise BackgroundAuthorityDenied("background_grant_persistence_unverified") from exc

    @contextmanager
    def scope(
        self, kind: str, *, resources: tuple[Path, ...], record_id: str | None = None,
    ) -> Iterator[None]:
        if _current.get() is not None:
            raise BackgroundAuthorityDenied("nested_background_scope")
        self._path(kind)
        resource_ids = tuple(sorted({str(path.resolve()) for path in resources}))
        if not resource_ids:
            raise BackgroundAuthorityDenied("background_resource_missing")
        if record_id is not None and (
            kind != "rest_maintenance" or len(resource_ids) != 1
            or not isinstance(record_id, str) or not record_id.strip() or len(record_id) > 256
        ):
            raise BackgroundAuthorityDenied("background_record_scope_invalid")
        if not set(resource_ids).issubset(self._allowed_resources.get(kind, frozenset())):
            raise BackgroundAuthorityDenied("background_resource_denied")
        with self._fence():
            rows = self._owner_locked()
            self._check_policy_locked(kind, rows)
            previous = self._read_locked(kind)
            if (previous is not None and previous.get("daemon_instance_id") == self.instance_id
                    and previous.get("state") == "active"):
                raise BackgroundAuthorityDenied("background_grant_already_active")
            generation = 1 if previous is None else int(previous["generation"]) + 1
            grant = _Grant(self, kind, generation, uuid.uuid4().hex,
                           resource_ids, threading.get_ident(), record_id)
            self._write_locked(kind, grant.record("active"))
        token = _current.set(grant)
        try:
            yield
        finally:
            _current.reset(token)
            # Never repair or overwrite the successor owner's grant.
            with self._fence():
                try:
                    self._owner_locked()
                except BackgroundAuthorityDenied:
                    pass
                else:
                    if self._read_locked(kind) == grant.record("active"):
                        self._write_locked(kind, grant.record("settled"))

    def revoke(self, kind: str) -> None:
        """Explicit revocation linearizes with the guarded COMMIT."""
        with self._fence():
            self._owner_locked()
            value = self._read_locked(kind)
            if (value is not None and value.get("daemon_instance_id") == self.instance_id
                    and value.get("state") == "active"):
                self._write_locked(kind, {**value, "state": "revoked"})

    @contextmanager
    def guard(self, grant: _Grant, *, resource: Path | None, require_resource: bool) -> Iterator[None]:
        if grant.issuer is not self or threading.get_ident() != grant.thread_id:
            raise BackgroundAuthorityDenied("background_caller_unverified")
        if (require_resource and resource is None) or (
                resource is not None and str(resource.resolve()) not in grant.resources):
            raise BackgroundAuthorityDenied("background_resource_denied")
        with self._fence():
            rows = self._owner_locked()
            self._check_policy_locked(grant.kind, rows)
            if self._read_locked(grant.kind) != grant.record("active"):
                raise BackgroundAuthorityDenied("background_grant_revoked")
            yield


def background_scope_active() -> bool:
    return _current.get() is not None


@contextmanager
def background_commit_guard(resource: Path | None = None, *, require_resource: bool = False) -> Iterator[None]:
    grant = _current.get()
    if grant is None:
        # Existing explicitly local/operator and turn scopes retain their own
        # contracts. Auditing every direct entrypoint remains necessary.
        yield
        return
    with grant.issuer.guard(grant, resource=resource, require_resource=require_resource):
        yield


def check_background_authority() -> None:
    with background_commit_guard():
        pass



def check_rest_record_scope(scene_id: str | None = None) -> None:
    """Row-scoped recovery is not authority for ordinary Rest mutators.

    This is a trusted-caller boundary; the existing COMMIT guard independently
    checks durable owner, process, grant generation, scope and resource.
    """
    grant = _current.get()
    if scene_id is None:
        if grant is not None and grant.record_id is not None:
            raise BackgroundAuthorityDenied("background_record_scope_requires_recovery")
    elif (grant is None or grant.kind != "rest_maintenance"
          or grant.record_id != scene_id):
        raise BackgroundAuthorityDenied("background_recovery_record_denied")



def check_rest_execution_scope() -> None:
    """Managed execution may create intents; maintenance may only reconcile."""
    grant = _current.get()
    if grant is not None and grant.kind != "rest":
        raise BackgroundAuthorityDenied("background_rest_execution_required")



def require_memory_sync_owner(instance_id: str) -> None:
    """Verify a bound daemon's current execution grant, not its device secret."""
    grant = _current.get()
    if grant is None or grant.kind != "memory_sync" or grant.issuer.instance_id != instance_id:
        raise BackgroundAuthorityDenied("background_memory_sync_instance_required")
    check_background_authority()
