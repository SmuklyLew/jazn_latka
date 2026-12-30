from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from latka_jazn.core.local_observations import timed_step
import hashlib
import json
import os
import re
import sqlite3
import uuid

from latka_jazn.db.runtime_sqlite import runtime_sqlite_write_guard

from latka_jazn.core.runtime_root import workspace_runtime_path
from latka_jazn.core.turn_execution import TurnPublicationDenied, turn_publication_guard
from latka_jazn.version import schema_version

SCHEMA_VERSION = schema_version("conversation_state_store")
PROJECTION_SCHEMA_VERSION = schema_version("conversation_context_projection")
DEFAULT_MAX_TURNS = 24
DEFAULT_MAX_CHARS = 12000


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _safe_component(value: str, *, fallback: str) -> str:
    raw = str(value or "").strip()
    safe = re.sub(r"[^0-9A-Za-z_.-]+", "_", raw).strip("._")[:80]
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{safe or fallback}-{digest}"


def _fsync_directory(path: Path) -> None:
    fd: int | None = None
    try:
        fd = os.open(path, getattr(os, "O_RDONLY", 0))
        os.fsync(fd)
    except (AttributeError, OSError):
        return
    finally:
        if fd is not None:
            os.close(fd)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(dict(payload), handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        with turn_publication_guard(
            session_id=str(payload.get("session_id") or ""),
            turn_id=str(payload.get("turn_id") or ""),
            trace_id=str(payload.get("trace_id") or ""),
        ):
            os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


@dataclass(slots=True, frozen=True)
class ConversationTurnRecord:
    session_id: str
    turn_id: str
    trace_id: str
    user_text: str
    assistant_text: str
    accepted_at_utc: str
    source: str
    user_text_sha256: str
    assistant_text_sha256: str
    schema_version: str = SCHEMA_VERSION

    @classmethod
    def build(
        cls,
        *,
        session_id: str,
        turn_id: str,
        trace_id: str,
        user_text: str,
        assistant_text: str,
        source: str,
        accepted_at_utc: str | None = None,
    ) -> "ConversationTurnRecord":
        resolved_session = str(session_id or "").strip()
        resolved_turn = str(turn_id or "").strip()
        resolved_trace = str(trace_id or "").strip()
        if not resolved_session:
            raise ValueError("session_id_required")
        if not resolved_turn:
            raise ValueError("turn_id_required")
        if not resolved_trace:
            raise ValueError("trace_id_required")
        visible = str(assistant_text or "")
        if not visible.strip():
            raise ValueError("assistant_text_required")
        user = str(user_text or "")
        accepted_at = datetime.now(timezone.utc)
        if accepted_at_utc is not None:
            accepted_at = datetime.fromisoformat(accepted_at_utc.replace("Z", "+00:00"))
            if accepted_at.utcoffset() is None:
                raise ValueError("accepted_at_timezone_missing")
            accepted_at = accepted_at.astimezone(timezone.utc)
        return cls(
            session_id=resolved_session,
            turn_id=resolved_turn,
            trace_id=resolved_trace,
            user_text=user,
            assistant_text=visible,
            accepted_at_utc=accepted_at.isoformat(),
            source=str(source or "runtime").strip() or "runtime",
            user_text_sha256=hashlib.sha256(user.encode("utf-8")).hexdigest(),
            assistant_text_sha256=hashlib.sha256(visible.encode("utf-8")).hexdigest(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ConversationStateStore:
    """Durable, local-first short-term conversation state.

    Each accepted turn is stored as its own hash-bound JSON record under
    ``workspace_runtime``.  The store never deletes or rewrites older accepted
    turns during context compaction.  Model-facing context is a bounded
    projection over these canonical records.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        from latka_jazn.memory.local_profile import session_directory
        self.storage_root = (session_directory(self.root) or workspace_runtime_path(self.root)) / "conversation_state"

    def _session_dir(self, session_id: str) -> Path:
        raw = str(session_id or "").strip()
        if not raw:
            raise ValueError("session_id_required")
        if len(raw.encode("utf-8")) > 512:
            raise ValueError("session_id_too_long")
        return self.storage_root / _safe_component(raw, fallback="session")

    def _turn_path(self, session_id: str, turn_id: str) -> Path:
        return self._session_dir(session_id) / f"{_safe_component(turn_id, fallback='turn')}.json"

    def _lock_path(self, session_id: str, turn_id: str) -> Path:
        path = self._turn_path(session_id, turn_id)
        return path.with_suffix(path.suffix + ".lock")

    @staticmethod
    def _record_payload(record: ConversationTurnRecord) -> dict[str, Any]:
        payload = record.to_dict()
        payload["record_sha256"] = _sha256(payload)
        payload["truth_boundary"] = (
            "This record proves one accepted visible conversation turn and its source hashes. "
            "It is short-term conversation state, not automatic long-term canon or an autobiographical claim."
        )
        return payload

    @staticmethod
    def _validate_payload(payload: Any) -> tuple[dict[str, Any] | None, str | None]:
        if not isinstance(payload, dict):
            return None, "turn_record_not_object"
        required = (
            "session_id",
            "turn_id",
            "trace_id",
            "user_text",
            "assistant_text",
            "accepted_at_utc",
            "source",
            "user_text_sha256",
            "assistant_text_sha256",
            "record_sha256",
        )
        missing = [key for key in required if key not in payload]
        if missing:
            return None, f"turn_record_missing:{','.join(missing)}"
        unsigned = {key: value for key, value in payload.items() if key not in {"record_sha256", "truth_boundary"}}
        if str(payload.get("record_sha256") or "") != _sha256(unsigned):
            return None, "turn_record_hash_mismatch"
        user = str(payload.get("user_text") or "")
        assistant = str(payload.get("assistant_text") or "")
        if str(payload.get("user_text_sha256") or "") != hashlib.sha256(user.encode("utf-8")).hexdigest():
            return None, "user_text_hash_mismatch"
        if str(payload.get("assistant_text_sha256") or "") != hashlib.sha256(assistant.encode("utf-8")).hexdigest():
            return None, "assistant_text_hash_mismatch"
        return dict(payload), None

    def append_finalized_turn(
        self,
        *,
        session_id: str,
        turn_id: str,
        trace_id: str,
        user_text: str,
        assistant_text: str,
        source: str,
        lock_timeout_seconds: float = 2.0,
        accepted_at_utc: str | None = None,
    ) -> dict[str, Any]:
        record = ConversationTurnRecord.build(
            session_id=session_id,
            turn_id=turn_id,
            trace_id=trace_id,
            user_text=user_text,
            assistant_text=assistant_text,
            source=source,
            accepted_at_utc=accepted_at_utc,
        )
        payload = self._record_payload(record)
        path = self._turn_path(record.session_id, record.turn_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Use an OS-held, cross-process lock rather than file existence as
        # ownership. A killed writer cannot strand the next recovery forever.
        # The persistent sidecar must not be unlinked: another process may
        # already be waiting on the same inode.
        try:
            with runtime_sqlite_write_guard(path, timeout_ms=max(50, int(lock_timeout_seconds * 1000))):
                if path.is_file():
                    try:
                        existing_raw = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                        return {
                            "ok": False,
                            "status": "existing_turn_unreadable",
                            "error_type": type(exc).__name__,
                            "path": str(path),
                            "session_id": record.session_id,
                            "turn_id": record.turn_id,
                        }
                    existing, error = self._validate_payload(existing_raw)
                    if error is not None or existing is None:
                        return {
                            "ok": False,
                            "status": "existing_turn_invalid",
                            "error": error,
                            "path": str(path),
                            "session_id": record.session_id,
                            "turn_id": record.turn_id,
                        }
                    same_binding = all(
                        str(existing.get(key) or "") == str(payload.get(key) or "")
                        for key in (
                            "session_id",
                            "turn_id",
                            "trace_id",
                            "user_text_sha256",
                            "assistant_text_sha256",
                        )
                    )
                    return {
                        "ok": same_binding,
                        "status": "already_committed" if same_binding else "turn_commit_conflict",
                        "idempotent": same_binding,
                        "path": str(path),
                        "session_id": record.session_id,
                        "turn_id": record.turn_id,
                        "trace_id": record.trace_id,
                        "record_sha256": existing.get("record_sha256"),
                    }
                _atomic_write_json(path, payload)
                from latka_jazn.core.local_observations import event
                event(self.storage_root, "committed")
                return {
                    "ok": True,
                    "status": "committed",
                    "idempotent": False,
                    "path": str(path),
                    "session_id": record.session_id,
                    "turn_id": record.turn_id,
                    "trace_id": record.trace_id,
                    "record_sha256": payload["record_sha256"],
                }
        except TurnPublicationDenied as exc:
            return {"ok": False, "status": "turn_publication_denied",
                    "publication_authority_error": exc.reason,
                    "path": str(path), "session_id": record.session_id,
                    "turn_id": record.turn_id, "trace_id": record.trace_id}
        except sqlite3.OperationalError:
            return {"ok": False, "status": "turn_commit_lock_timeout",
                    "path": str(path), "session_id": record.session_id, "turn_id": record.turn_id}

    def verify_turn_binding(
        self, *, session_id: str, turn_id: str, trace_id: str,
        user_text_sha256: str, assistant_text: str, record_sha256: str,
    ) -> bool:
        """Read only the exact durable record; do not use a compacted projection."""
        if not all((session_id, turn_id, trace_id, user_text_sha256, assistant_text, record_sha256)):
            return False
        try:
            path = self._turn_path(session_id, turn_id)
            if (self.storage_root.is_symlink() or path.parent.is_symlink()
                    or path.is_symlink() or not path.is_file()):
                return False
            # Match the bounded Studio protocol, with space for record metadata.
            with path.open("rb") as stream:
                raw = stream.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                return False
            record, error = self._validate_payload(json.loads(raw))
        except (OSError, UnicodeError, ValueError, TypeError):
            return False
        return bool(
            error is None and record is not None
            and record.get("session_id") == session_id
            and record.get("turn_id") == turn_id
            and record.get("trace_id") == trace_id
            and record.get("user_text_sha256") == user_text_sha256
            and record.get("assistant_text") == assistant_text
            and record.get("record_sha256") == record_sha256
        )

    def load_context_projection(
        self,
        session_id: str,
        *,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_chars: int = DEFAULT_MAX_CHARS,
    ) -> dict[str, Any]:
        try:
            turn_limit = max(0, int(max_turns))
        except (TypeError, ValueError):
            turn_limit = DEFAULT_MAX_TURNS
        try:
            char_limit = max(0, int(max_chars))
        except (TypeError, ValueError):
            char_limit = DEFAULT_MAX_CHARS
        session_dir = self._session_dir(session_id)
        records: list[dict[str, Any]] = []
        invalid_count = 0
        if session_dir.is_dir():
            for path in session_dir.glob("*.json"):
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    invalid_count += 1
                    continue
                record, error = self._validate_payload(raw)
                if error is not None or record is None:
                    invalid_count += 1
                    continue
                if str(record.get("session_id") or "") != str(session_id):
                    invalid_count += 1
                    continue
                records.append(record)
        records.sort(key=lambda item: (str(item.get("accepted_at_utc") or ""), str(item.get("turn_id") or "")))
        selected_reverse: list[dict[str, Any]] = []
        selected_chars = 0
        for record in reversed(records):
            if len(selected_reverse) >= turn_limit:
                break
            user_text = str(record.get("user_text") or "")
            assistant_text = str(record.get("assistant_text") or "")
            cost = len(user_text) + len(assistant_text)
            if selected_reverse and selected_chars + cost > char_limit:
                break
            if not selected_reverse and cost > char_limit and char_limit > 0:
                remaining = max(0, char_limit)
                user_budget = min(len(user_text), remaining // 2)
                assistant_budget = max(0, remaining - user_budget)
                user_text = user_text[-user_budget:] if user_budget else ""
                assistant_text = assistant_text[-assistant_budget:] if assistant_budget else ""
                cost = len(user_text) + len(assistant_text)
            selected_reverse.append(
                {
                    "turn_id": str(record.get("turn_id") or ""),
                    "trace_id": str(record.get("trace_id") or ""),
                    "user_text": user_text,
                    "assistant_text": assistant_text,
                    "accepted_at_utc": str(record.get("accepted_at_utc") or ""),
                    "source": str(record.get("source") or "runtime"),
                }
            )
            selected_chars += cost
        selected = list(reversed(selected_reverse))
        omitted = max(0, len(records) - len(selected))
        projection: dict[str, Any] = {
            "schema_version": PROJECTION_SCHEMA_VERSION,
            "session_id": str(session_id),
            "turns": selected,
            "total_turn_count": len(records),
            "selected_turn_count": len(selected),
            "omitted_turn_count": omitted,
            "invalid_record_count": invalid_count,
            "max_turns": turn_limit,
            "max_chars": char_limit,
            "selected_chars": selected_chars,
            "compaction_mode": "bounded_non_destructive_projection",
            "source_of_truth": "workspace_runtime/conversation_state per-turn accepted records",
            "truth_boundary": (
                "Older accepted turns are omitted only from the model-facing projection. "
                "Their durable records are not deleted, summarized into canon, or rewritten."
            ),
        }
        projection["projection_sha256"] = _sha256(projection)
        return projection

    def lookup_accepted_turn(
        self,
        session_id: str,
        *,
        selector: str = "first",
        ordinal: int | None = None,
        turn_id: str | None = None,
        max_chars: int = 4096,
    ) -> dict[str, Any]:
        """Read one *accepted* turn by source position or stable turn ID.

        Unlike load_context_projection, this scans the canonical session records.
        Nothing is written, compacted, reclassified as autobiography or replayed.
        On any corrupt candidate record it fails closed rather than shifting the
        apparent first/last position to a different conversation turn.
        """
        choice = str(selector or "")
        if choice not in {"first", "last", "ordinal", "turn_id"}:
            return {"ok": False, "status": "invalid_selector"}
        if choice == "ordinal" and (
            isinstance(ordinal, bool) or not isinstance(ordinal, int) or not 1 <= ordinal <= 10000
        ):
            return {"ok": False, "status": "invalid_ordinal"}
        if choice == "turn_id" and not str(turn_id or "").strip():
            return {"ok": False, "status": "invalid_turn_id"}
        try:
            limit = int(max_chars)
        except (TypeError, ValueError, OverflowError):
            return {"ok": False, "status": "invalid_limit"}
        if not 1 <= limit <= 4096:
            return {"ok": False, "status": "invalid_limit"}

        records, error = self._verified_records(session_id)
        if error:
            return {"ok": False, "status": error}
        selected: dict[str, Any] | None = None
        if choice == "first" and records:
            selected = records[0]
        elif choice == "last" and records:
            selected = records[-1]
        elif choice == "ordinal" and ordinal is not None and ordinal <= len(records):
            selected = records[ordinal - 1]
        elif choice == "turn_id":
            matches = [item for item in records if item.get("turn_id") == turn_id]
            if len(matches) > 1:
                return {"ok": False, "status": "integrity_error"}
            if matches:
                selected = matches[0]
        if selected is None:
            return {"ok": False, "status": "not_found", "total_turn_count": len(records)}
        if len(str(selected["user_text"])) + len(str(selected["assistant_text"])) > limit:
            return {"ok": False, "status": "record_too_large", "total_turn_count": len(records)}
        return {
            "ok": True,
            "status": "found",
            "source": "accepted_session_turn_record",
            "session_id": session_id,
            "selector": choice,
            "total_turn_count": len(records),
            "record": dict(selected),
        }

    def _verified_records(self, session_id: str) -> tuple[list[dict[str, Any]], str | None]:
        session_dir = self._session_dir(session_id)
        records: list[dict[str, Any]] = []
        if session_dir.is_symlink():
            return [], "integrity_error"
        if session_dir.is_dir():
            for index, path in enumerate(sorted(session_dir.glob("*.json"))):
                if index >= 10000:
                    return [], "record_limit_exceeded"
                try:
                    if path.is_symlink() or not path.is_file() or path.stat().st_size > 131072:
                        return [], "integrity_error"
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    return [], "integrity_error"
                record, error = self._validate_payload(raw)
                if error or record is None or record.get("session_id") != session_id:
                    return [], "integrity_error"
                records.append(record)

        records.sort(key=lambda item: (
            str(item.get("accepted_at_utc") or ""), str(item.get("turn_id") or "")
        ))
        return records, None

    @timed_step("lookup")
    def lookup_session_fact(self, session_id: str, request: tuple[str, str]) -> dict[str, Any]:
        from latka_jazn.core.session_fact import resolve_fact

        records, error = self._verified_records(session_id)
        if error:
            return {"ok": False, "status": error}
        from latka_jazn.core.local_observations import event
        result = resolve_fact(request, records)
        if records:
            event(self.storage_root, "read")
        if result.get("ok"):
            event(self.storage_root, "found")
        return result
