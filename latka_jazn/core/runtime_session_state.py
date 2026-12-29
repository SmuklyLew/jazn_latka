from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
import hashlib
import json
import os
import re
import sqlite3
import uuid

from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard

from latka_jazn.core.admission_owner_context import is_public_session_id
from latka_jazn.core.json_types import mapping_object
from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.core.turn_execution import TurnPublicationDenied, turn_publication_guard
from latka_jazn.version import schema_version

SCHEMA_VERSION = schema_version("runtime_session_state")
CONTINUITY_SCHEMA_VERSION = schema_version("runtime_session_continuity")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _fsync_directory(path: Path) -> None:
    """Best-effort directory sync after an atomic replacement.

    Windows does not expose a portable directory fsync through Python, while
    POSIX systems do. Failing this durability enhancement must not turn a
    successfully replaced checkpoint into a false failure.
    """
    flags = getattr(os, "O_RDONLY", 0)
    directory_fd: int | None = None
    try:
        directory_fd = os.open(path, flags)
        os.fsync(directory_fd)
    except (AttributeError, OSError):
        return
    finally:
        if directory_fd is not None:
            os.close(directory_fd)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        with turn_publication_guard(session_id=str(payload.get("session_id") or "")):
            os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


@dataclass(slots=True)
class RuntimeSessionState:
    session_id: str
    created_at: str
    last_turn_at: str | None = None
    last_user_text: str | None = None
    last_visible_text: str | None = None
    last_intent: str | None = None
    last_route: str | None = None
    task_state: dict[str, Any] = field(default_factory=dict)
    source_client: str = "unknown"
    expires_at: str | None = None
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def create(
        cls,
        *,
        session_id: str | None = None,
        source_client: str = "unknown",
        ttl_seconds: int = 21600,
    ) -> "RuntimeSessionState":
        now = datetime.now(timezone.utc)
        return cls(
            session_id=session_id or str(uuid.uuid4()),
            created_at=now.isoformat(),
            source_client=source_client,
            expires_at=(now + timedelta(seconds=ttl_seconds)).isoformat(),
        )

    def update(
        self,
        *,
        user_text: str,
        visible_text: str | None = None,
        intent: str | None = None,
        route: str | None = None,
        task_state: Mapping[str, Any] | None = None,
    ) -> None:
        self.last_turn_at = datetime.now(timezone.utc).isoformat()
        self.last_user_text = user_text
        self.last_visible_text = visible_text
        self.last_intent = intent
        self.last_route = route
        if task_state is not None:
            self.task_state = dict(task_state)

    def clear_carryover(self) -> None:
        self.last_turn_at = None
        self.last_user_text = None
        self.last_visible_text = None
        self.last_intent = None
        self.last_route = None
        self.task_state = {}


class RuntimeSessionStateStore:
    """Atomic, hash-bound persistence for runtime conversation continuity.

    The per-session checkpoint is the canonical record. A second atomically
    replaced pointer in the selected session directory keeps
    the newest eligible session discoverable after a process restart when the
    caller does not provide ``--session-id``.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        from latka_jazn.memory.local_profile import session_directory
        self.workspace_root = session_directory(self.root) or workspace_runtime_path(self.root)
        self.latest_path = self.workspace_root / "runtime_session_state.json"
        self.path = self.latest_path
        self.carryover_enabled = True
        self.loaded_continuity: dict[str, Any] | None = None
        self.last_load_metadata: dict[str, Any] = self._new_load_metadata()
        self.last_save_status: dict[str, Any] = {
            "session_state_saved": False,
            "session_state_path": str(self.path),
            "latest_session_pointer_saved": False,
            "continuity_checkpoint_written": False,
        }

    @staticmethod
    def _new_load_metadata() -> dict[str, Any]:
        return {
            "session_loaded_from": "new",
            "session_reused": False,
            "session_resurrected_from_disk": False,
            "restart_continuity_verified": False,
            "restart_continuity_status": "new_session",
            "session_carryover_blocked": False,
        }

    def _path_for_session(self, session_id: str | None) -> Path:
        if not session_id:
            return self.latest_path
        raw = str(session_id)
        if len(raw.encode("utf-8")) > 512:
            raise ValueError("session_id_too_long")
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._") or "session"
        safe = safe[:80].rstrip("._") or "session"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return self.workspace_root / "runtime_sessions" / f"{safe}-{digest}.json"

    @staticmethod
    def _state_from_payload(payload: Mapping[str, Any]) -> RuntimeSessionState:
        def text_field(name: str, *, required: bool = False, default: str | None = None) -> str | None:
            value = payload.get(name, default)
            if value is None and not required:
                return None
            if not isinstance(value, str):
                raise TypeError(f"{name}_must_be_string")
            return value

        task_state_raw = payload.get("task_state")
        task_state = dict(task_state_raw) if isinstance(task_state_raw, Mapping) else {}
        return RuntimeSessionState(
            session_id=text_field("session_id", required=True) or "",
            created_at=text_field("created_at", required=True) or "",
            last_turn_at=text_field("last_turn_at"),
            last_user_text=text_field("last_user_text"),
            last_visible_text=text_field("last_visible_text"),
            last_intent=text_field("last_intent"),
            last_route=text_field("last_route"),
            task_state=task_state,
            source_client=text_field("source_client", default="unknown") or "unknown",
            expires_at=text_field("expires_at"),
            schema_version=text_field("schema_version", default=SCHEMA_VERSION) or SCHEMA_VERSION,
        )

    @staticmethod
    def _checkpoint_hash_material(checkpoint: Mapping[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"}

    def _validate_payload(self, payload: Any) -> tuple[RuntimeSessionState | None, dict[str, Any] | None, str | None]:
        if not isinstance(payload, dict):
            return None, None, "session_state_not_object"
        try:
            state = self._state_from_payload(payload)
        except (TypeError, ValueError) as exc:
            return None, None, f"session_state_schema_error:{type(exc).__name__}"
        if not state.session_id or not state.created_at:
            return None, None, "session_state_required_fields_missing"

        checkpoint = payload.get("_continuity")
        if checkpoint is None:
            return state, None, None
        if not isinstance(checkpoint, dict):
            return None, None, "continuity_checkpoint_not_object"
        state_sha = _sha256_json(state.to_dict())
        if str(checkpoint.get("state_sha256") or "") != state_sha:
            return None, checkpoint, "continuity_state_hash_mismatch"
        stored_checkpoint_sha = str(checkpoint.get("checkpoint_sha256") or "")
        computed_checkpoint_sha = _sha256_json(self._checkpoint_hash_material(checkpoint))
        if not stored_checkpoint_sha or stored_checkpoint_sha != computed_checkpoint_sha:
            return None, checkpoint, "continuity_checkpoint_hash_mismatch"
        if str(checkpoint.get("session_id") or "") != state.session_id:
            return None, checkpoint, "continuity_session_id_mismatch"
        return state, dict(checkpoint), None

    def _load_path(self, path: Path) -> tuple[RuntimeSessionState | None, dict[str, Any] | None, str | None]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return None, None, f"session_state_read_error:{type(exc).__name__}"
        return self._validate_payload(payload)

    @staticmethod
    def _is_expired(state: RuntimeSessionState) -> bool:
        expires = _parse_utc(state.expires_at)
        return bool(expires is not None and datetime.now(timezone.utc) >= expires)

    def load_or_create(
        self,
        session_id: str | None = None,
        *,
        source_client: str = "unknown",
        no_carryover: bool = False,
    ) -> RuntimeSessionState:
        requested_path = self._path_for_session(session_id)
        self.path = requested_path
        self.carryover_enabled = not no_carryover
        self.loaded_continuity = None
        self.last_load_metadata = self._new_load_metadata()

        errors: list[dict[str, str]] = []
        if not no_carryover:
            candidates = [requested_path]
            if session_id and self.latest_path != requested_path and not is_public_session_id(session_id):
                candidates.append(self.latest_path)
            for candidate in candidates:
                if not candidate.is_file():
                    continue
                state, checkpoint, error = self._load_path(candidate)
                if error is not None or state is None:
                    errors.append({"path": str(candidate), "error": error or "unknown_load_error"})
                    continue
                if session_id is None and is_public_session_id(state.session_id):
                    # An unscoped caller cannot inherit a public session from
                    # a stale shared pointer (including one left by older code).
                    errors.append({"path": str(candidate), "error": "public_session_requires_explicit_scope"})
                    continue
                if session_id is not None and state.session_id != session_id:
                    errors.append({"path": str(candidate), "error": "requested_session_id_mismatch"})
                    continue
                if self._is_expired(state):
                    errors.append({"path": str(candidate), "error": "session_state_expired"})
                    continue
                self.path = self._path_for_session(state.session_id)
                self.loaded_continuity = checkpoint
                self.last_load_metadata = {
                    "session_loaded_from": (
                        "latest_session_pointer" if candidate == self.latest_path else "session_checkpoint"
                    ),
                    "session_state_source_path": str(candidate),
                    "session_reused": True,
                    "session_resurrected_from_disk": True,
                    "restart_continuity_verified": False,
                    "restart_continuity_status": (
                        "checkpoint_integrity_valid" if checkpoint is not None else "legacy_checkpoint_unverified"
                    ),
                    "session_carryover_blocked": False,
                    "continuity_checkpoint_present": checkpoint is not None,
                    "continuity_generation": int((checkpoint or {}).get("generation") or 0),
                    "continuity_turn_count": int((checkpoint or {}).get("turn_count") or 0),
                }
                if errors:
                    self.last_load_metadata["ignored_checkpoint_errors"] = errors
                return state

        if errors:
            self.last_load_metadata.update(
                restart_continuity_status="checkpoint_rejected",
                session_carryover_blocked=True,
                ignored_checkpoint_errors=errors,
            )
        state = RuntimeSessionState.create(session_id=session_id, source_client=source_client)
        self.path = self._path_for_session(state.session_id)
        return state

    @staticmethod
    def _wake_context(status: Any) -> dict[str, Any]:
        if status is None:
            return {}
        if hasattr(status, "to_dict") and callable(status.to_dict):
            raw = mapping_object(status.to_dict())
        elif isinstance(status, Mapping):
            raw = mapping_object(status)
        else:
            return {}
        return {
            "status": raw.get("status"),
            "ok": bool(raw.get("ok")),
            "snapshot_id": raw.get("snapshot_id"),
            "snapshot_sha256": raw.get("snapshot_sha256"),
            "source_run_id": raw.get("source_run_id"),
            "validation_status": raw.get("validation_status"),
        }

    def verify_loaded_continuity(self, state: RuntimeSessionState, wake_state_status: Any) -> dict[str, Any]:
        if not self.last_load_metadata.get("session_resurrected_from_disk"):
            status = {
                "status": "new_session",
                "verified": False,
                "carryover_allowed": True,
                "checkpoint_present": False,
            }
            self.last_load_metadata.update(
                restart_continuity_status=status["status"],
                restart_continuity_verified=False,
            )
            return status

        checkpoint = self.loaded_continuity
        if checkpoint is None:
            status = {
                "status": "legacy_checkpoint_unverified",
                "verified": False,
                "carryover_allowed": False,
                "checkpoint_present": False,
                "truth_boundary": (
                    "Legacy session state was loaded only for migration metadata. It is not hash-bound to "
                    "wake-state, so previous text, route and intent are not eligible for carryover."
                ),
            }
            state.clear_carryover()
            self.last_load_metadata.update(
                session_reused=False,
                restart_continuity_status=status["status"],
                restart_continuity_verified=False,
                session_carryover_blocked=True,
            )
            return status

        current_wake = self._wake_context(wake_state_status)
        stored_wake = mapping_object(checkpoint.get("wake_state"))
        stored_id = str(stored_wake.get("snapshot_id") or "")
        stored_sha = str(stored_wake.get("snapshot_sha256") or "")
        current_id = str(current_wake.get("snapshot_id") or "")
        current_sha = str(current_wake.get("snapshot_sha256") or "")
        stored_wake_verified = bool(stored_wake.get("ok") is True and stored_id and stored_sha)
        current_wake_verified = bool(current_wake.get("ok") is True and current_id and current_sha)
        wake_matches = bool(
            stored_wake_verified
            and current_wake_verified
            and stored_id == current_id
            and stored_sha == current_sha
        )
        if wake_matches:
            status = {
                "status": "verified",
                "verified": True,
                "session_checkpoint_verified": True,
                "wake_binding_verified": True,
                "memory_continuity_claim_allowed": True,
                "carryover_allowed": True,
                "checkpoint_present": True,
                "generation": int(checkpoint.get("generation") or 0),
                "checkpoint_sha256": checkpoint.get("checkpoint_sha256"),
                "wake_snapshot_id": current_id,
                "wake_snapshot_sha256": current_sha,
            }
            self.last_load_metadata.update(
                restart_continuity_status="verified",
                restart_continuity_verified=True,
                session_checkpoint_integrity_verified=True,
                wake_binding_verified=True,
                continuity_checkpoint_sha256=checkpoint.get("checkpoint_sha256"),
                continuity_generation=int(checkpoint.get("generation") or 0),
            )
            return status

        # A hash-valid dialogue/task checkpoint and a wake-memory snapshot are
        # distinct continuity claims. When wake memory is unavailable rather
        # than contradicted, preserve the independently verified session state
        # but explicitly forbid any claim of wake/memory continuity.
        if not stored_wake_verified or not current_wake_verified:
            status = {
                "status": "checkpoint_verified_wake_unavailable",
                "verified": False,
                "session_checkpoint_verified": True,
                "wake_binding_verified": False,
                "memory_continuity_claim_allowed": False,
                "carryover_allowed": True,
                "checkpoint_present": True,
                "generation": int(checkpoint.get("generation") or 0),
                "checkpoint_sha256": checkpoint.get("checkpoint_sha256"),
                "stored_wake_status": stored_wake.get("status"),
                "current_wake_status": current_wake.get("status"),
                "truth_boundary": (
                    "The dialogue/task checkpoint passed its own hash and session-id checks, so its local "
                    "conversation state may continue. Wake-state is unavailable, therefore no autobiographical "
                    "memory-continuity claim is allowed until a verified wake snapshot is available."
                ),
            }
            self.last_load_metadata.update(
                restart_continuity_status=status["status"],
                restart_continuity_verified=False,
                session_checkpoint_integrity_verified=True,
                wake_binding_verified=False,
                session_carryover_blocked=False,
                continuity_checkpoint_sha256=checkpoint.get("checkpoint_sha256"),
                continuity_generation=int(checkpoint.get("generation") or 0),
            )
            return status

        # Two independently verified wake snapshots that disagree are a real
        # binding conflict. Keep the existing fail-closed behavior.
        state.clear_carryover()
        status = {
            "status": "wake_state_binding_mismatch",
            "verified": False,
            "session_checkpoint_verified": True,
            "wake_binding_verified": False,
            "memory_continuity_claim_allowed": False,
            "carryover_allowed": False,
            "checkpoint_present": True,
            "stored_wake_snapshot_id": stored_id or None,
            "current_wake_snapshot_id": current_id or None,
            "stored_wake_snapshot_sha256": stored_sha or None,
            "current_wake_snapshot_sha256": current_sha or None,
            "truth_boundary": (
                "The persisted conversation checkpoint is bound to a different verified wake-state. "
                "Previous user text, route, intent and task state were cleared instead of being replayed."
            ),
        }
        self.last_load_metadata.update(
            session_reused=False,
            restart_continuity_status=status["status"],
            restart_continuity_verified=False,
            session_checkpoint_integrity_verified=True,
            wake_binding_verified=False,
            session_carryover_blocked=True,
            continuity_blocked_reason="wake_state_binding_mismatch",
        )
        return status

    def _previous_checkpoint(self, path: Path, session_id: str) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        state, checkpoint, error = self._load_path(path)
        if error is None and state is not None and state.session_id == session_id and checkpoint is not None:
            return checkpoint
        return None

    def _build_payload(
        self,
        state: RuntimeSessionState,
        *,
        continuity_context: Any = None,
        turn_count: int | None = None,
        projection_binding: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        state_payload = state.to_dict()
        previous = self._previous_checkpoint(self.path, state.session_id)
        generation = int((previous or {}).get("generation") or 0) + 1
        wake_state = self._wake_context(continuity_context)
        wake_binding_available = bool(
            wake_state.get("ok") is True
            and wake_state.get("snapshot_id")
            and wake_state.get("snapshot_sha256")
        )
        checkpoint: dict[str, Any] = {
            "schema_version": CONTINUITY_SCHEMA_VERSION,
            "session_id": state.session_id,
            "saved_at_utc": datetime.now(timezone.utc).isoformat(),
            "generation": generation,
            "turn_count": max(0, int(turn_count or 0)),
            "state_sha256": _sha256_json(state_payload),
            "previous_checkpoint_sha256": (previous or {}).get("checkpoint_sha256"),
            "wake_state": wake_state,
            "wake_binding_available": wake_binding_available,
            "truth_boundary": (
                "This checkpoint always proves the integrity of its hash-bound dialogue/task-state payload. "
                "When wake_binding_available is true it is additionally bound to that verified wake snapshot. "
                "When wake binding is unavailable it does not prove autobiographical memory continuity, complete "
                "memory recovery, or that a process remained alive."
            ),
        }
        if projection_binding is not None:
            checkpoint["host_finalization_projection"] = dict(projection_binding)
        checkpoint["checkpoint_sha256"] = _sha256_json(self._checkpoint_hash_material(checkpoint))
        return {**state_payload, "_continuity": checkpoint}, checkpoint

    def _should_replace_latest(self, payload: Mapping[str, Any]) -> tuple[bool, str]:
        if not self.latest_path.is_file():
            return True, "latest_pointer_missing"
        try:
            existing = json.loads(self.latest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return True, "latest_pointer_unreadable"
        candidate_time = _parse_utc(str(payload.get("last_turn_at") or payload.get("created_at") or ""))
        existing_time = _parse_utc(str(existing.get("last_turn_at") or existing.get("created_at") or ""))
        if candidate_time is None:
            return False, "candidate_turn_time_missing"
        if existing_time is None:
            return True, "existing_turn_time_missing"
        if candidate_time < existing_time:
            return False, "existing_latest_pointer_is_newer"
        return True, "candidate_is_not_older"

    def save(
        self,
        state: RuntimeSessionState,
        *,
        continuity_context: Any = None,
        turn_count: int | None = None,
        projection_binding: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Shared pointer and per-session checkpoints are one cooperating writer
        # domain. This lock is re-entrant for the host projection CAS.
        try:
            with runtime_sqlite_write_guard(self.latest_path, timeout_ms=2000):
                return self._save_locked(state, continuity_context=continuity_context,
                                         turn_count=turn_count, projection_binding=projection_binding)
        except (sqlite3.Error, OSError) as exc:
            self.last_save_status = {
                "session_state_saved": False, "continuity_checkpoint_written": False,
                "latest_session_pointer_saved": False, "session_state_save_error_type": type(exc).__name__,
            }
            return dict(self.last_save_status)

    def repair_committed_projection_pointer(
        self, state: RuntimeSessionState, checkpoint: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Re-publish an exact validated checkpoint, without advancing its generation.

        The caller holds the shared checkpoint writer guard and has verified
        the immutable host-finalization binding. Never overwrite another valid
        or indeterminate primary checkpoint.
        """
        primary = self._path_for_session(state.session_id)
        payload = {**state.to_dict(), "_continuity": dict(checkpoint)}
        if primary.is_file():
            existing, existing_checkpoint, error = self._load_path(primary)
            if error or existing is None or existing_checkpoint != dict(checkpoint):
                return {"session_state_saved": False, "status": "primary_projection_conflict"}
        else:
            _atomic_write_json(primary, payload)
        if is_public_session_id(state.session_id):
            return {"session_state_saved": True, "status": "isolated_primary_published",
                    "continuity_checkpoint_sha256": checkpoint.get("checkpoint_sha256")}
        if self.latest_path.is_file():
            latest, latest_checkpoint, error = self._load_path(self.latest_path)
            if error or latest is None:
                return {"session_state_saved": False, "status": "latest_projection_unverified"}
            if latest_checkpoint == dict(checkpoint):
                return {"session_state_saved": True, "status": "already_published",
                        "continuity_checkpoint_sha256": checkpoint.get("checkpoint_sha256")}
            candidate_time = _parse_utc(state.last_turn_at or state.created_at)
            latest_time = _parse_utc(latest.last_turn_at or latest.created_at)
            if candidate_time is None or latest_time is None:
                return {"session_state_saved": False, "status": "latest_projection_time_unverified"}
            if latest_time >= candidate_time:
                return {"session_state_saved": True, "status": "newer_pointer_preserved",
                        "continuity_checkpoint_sha256": checkpoint.get("checkpoint_sha256")}
        _atomic_write_json(self.latest_path, payload)
        return {"session_state_saved": True, "status": "pointer_recovered",
                "continuity_checkpoint_sha256": checkpoint.get("checkpoint_sha256")}

    def _save_locked(
        self, state: RuntimeSessionState, *, continuity_context: Any = None,
        turn_count: int | None = None, projection_binding: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        primary = self._path_for_session(state.session_id)
        self.path = primary
        payload, checkpoint = self._build_payload(
            state,
            continuity_context=continuity_context,
            turn_count=turn_count,
            projection_binding=projection_binding,
        )
        primary_saved = False
        latest_saved = False
        errors: list[str] = []
        publication_authority_error: str | None = None
        try:
            _atomic_write_json(primary, payload)
            primary_saved = True
        except TurnPublicationDenied as exc:
            publication_authority_error = exc.reason
            errors.append(f"primary:{type(exc).__name__}:{exc}")
        except OSError as exc:
            errors.append(f"primary:{type(exc).__name__}:{exc}")

        latest_required = self.carryover_enabled and not is_public_session_id(state.session_id)
        latest_pointer_reason = (
            "public_session_isolated" if is_public_session_id(state.session_id) else "carryover_disabled"
        )
        if primary_saved and latest_required:
            replace_latest, latest_pointer_reason = self._should_replace_latest(payload)
            if replace_latest:
                try:
                    _atomic_write_json(self.latest_path, payload)
                    latest_saved = True
                except TurnPublicationDenied as exc:
                    publication_authority_error = exc.reason
                    errors.append(f"latest:{type(exc).__name__}:{exc}")
                except OSError as exc:
                    errors.append(f"latest:{type(exc).__name__}:{exc}")

        # A deliberately preserved newer pointer is a successful continuity
        # outcome even though this session did not replace the shared pointer.
        latest_requirement_satisfied = latest_saved or latest_pointer_reason == "existing_latest_pointer_is_newer"
        saved = primary_saved and (latest_requirement_satisfied or not latest_required)
        self.last_save_status = {
            "session_state_saved": saved,
            "session_state_path": str(primary),
            "latest_session_pointer_path": str(self.latest_path),
            "latest_session_pointer_saved": latest_saved,
            "latest_session_pointer_required": latest_required,
            "latest_session_pointer_reason": latest_pointer_reason,
            "continuity_checkpoint_written": primary_saved,
            "continuity_checkpoint_sha256": checkpoint.get("checkpoint_sha256") if primary_saved else None,
            "continuity_generation": checkpoint.get("generation") if primary_saved else None,
            "continuity_wake_snapshot_id": (checkpoint.get("wake_state") or {}).get("snapshot_id"),
            "continuity_wake_snapshot_sha256": (checkpoint.get("wake_state") or {}).get("snapshot_sha256"),
            "atomic_replace_used": True,
        }
        if publication_authority_error is not None:
            self.last_save_status["publication_authority_error"] = publication_authority_error
        if errors:
            self.last_save_status.update(
                session_state_save_error_type="CheckpointWriteError",
                session_state_save_error="; ".join(errors),
                truth_boundary=(
                    "The runtime session may continue in process memory, but durable restart continuity "
                    "was not fully confirmed."
                ),
            )
        return dict(self.last_save_status)
