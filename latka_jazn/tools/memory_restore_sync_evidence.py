"""Read-only local Memory Sync effect evidence from closed, reviewed bytes.

Reuses the canonical encrypted-event and receipt contracts, not the worker
or the network. A local receipt is evidence of a recorded acknowledgement;
it is not independent proof of current remote state, plaintext authenticity,
or materialization of every referenced record. Never resend during restore.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri
from latka_jazn.memory.memory_sync_contracts import (
    MemorySyncEvent, MemorySyncReceipt, MemorySyncReceiptStatus, canonical_json_bytes, utc_iso,
)


_REQUIRED = {
    "memory_sync_state", "memory_sync_envelopes", "memory_sync_receipts",
    "memory_sync_dispatch", "memory_outbox", "memory_sync_inbox", "memory_sync_conflicts",
}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _decode_event(raw: str) -> MemorySyncEvent:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("invalid event")
    event = MemorySyncEvent.from_dict(value)
    if canonical_json_bytes(event.to_dict()).decode("utf-8") != raw:
        raise ValueError("noncanonical event")
    return event


def _decode_receipt(raw: str) -> MemorySyncReceipt:
    value = json.loads(raw)
    if not isinstance(value, dict) or not value.get("receipt_sha256"):
        raise ValueError("missing receipt hash")
    receipt = MemorySyncReceipt.from_dict(value)
    if canonical_json_bytes(receipt.to_dict()).decode("utf-8") != raw:
        raise ValueError("noncanonical receipt")
    return receipt


def audit_closed_sync_database(path: Path) -> dict[str, Any]:
    """Independently read local envelope chain and durable receipt bindings.

    Caller must exclude writers and compare the file bytes before and after
    this observation. Reject sidecars instead of opening a live WAL database.
    No plaintext, device IDs or raw event IDs are emitted. Failure is a
    blocker, not evidence that the remote operation did not happen.
    """
    path = Path(path).absolute()
    private_database_path(path.parent, path)
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("memory_restore_sync_sidecar_unverified")
    with closing(sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        sync_tables = _REQUIRED - {"memory_outbox"}
        if not tables.intersection(sync_tables):
            return {"scope": "local_sync_effects", "state": "not_present", "remote_verified": False}
        if not _REQUIRED.issubset(tables):
            return {"scope": "local_sync_effects", "state": "incomplete_schema", "remote_verified": False}
        counts: Counter[str] = Counter()
        states = con.execute("SELECT * FROM memory_sync_state").fetchall()
        state = states[0] if len(states) == 1 and states[0]["state_id"] == 1 else None
        if len(states) > 1 or (states and state is None):
            counts["sync_state_conflict"] += 1
        events: dict[str, tuple[tuple[str, str, str, str, str, str], str]] = {}
        previous: str | None = None
        next_sequence = 1
        chain_valid = state is not None
        for row in con.execute("SELECT * FROM memory_sync_envelopes ORDER BY device_seq"):
            try:
                raw = row["envelope_json"]
                event = _decode_event(raw)
                digest = _hash(raw)
                if (digest != row["envelope_sha256"]
                        or (event.event_id, event.stream_id, event.device_id, event.device_seq,
                            event.idempotency_key, event.ciphertext_sha256) !=
                           tuple(row[key] for key in ("event_id", "stream_id", "device_id", "device_seq",
                                                      "idempotency_key", "ciphertext_sha256"))
                        or state is None or (event.stream_id, event.device_id) !=
                           (state["stream_id"], state["device_id"])):
                    raise ValueError("envelope identity")
                if event.device_seq != next_sequence or event.previous_device_event_sha256 != previous:
                    counts["device_chain_gap_or_conflict"] += 1
                    chain_valid = False
                next_sequence = event.device_seq + 1
                previous = digest
                events[event.event_id] = ((event.event_id, event.stream_id, event.idempotency_key,
                                           event.ciphertext_sha256, event.event_type, event.aggregate_id), digest)
            except (ValueError, TypeError, KeyError, OverflowError):
                counts["envelope_unverified"] += 1
                chain_valid = False
        if state is not None and (state["device_chain_head_sha256"] != previous
                                  or state["next_device_seq"] != next_sequence):
            counts["device_chain_head_conflict"] += 1
            chain_valid = False

        outbox = {row["event_id"]: row for row in con.execute(
            "SELECT event_id,idempotency_key,event_type,aggregate_id,status FROM memory_outbox"
        )}
        dispatch = {row["event_id"]: row for row in con.execute("SELECT * FROM memory_sync_dispatch")}
        receipts = {row["event_id"]: row for row in con.execute("SELECT * FROM memory_sync_receipts")}
        evidence: list[dict[str, Any]] = []
        for event_id in sorted(set(outbox) | set(events) | set(dispatch) | set(receipts)):
            out, envelope, sent, rec = outbox.get(event_id), events.get(event_id), dispatch.get(event_id), receipts.get(event_id)
            outcome = "unverified_sync_effect"
            if envelope is not None and out is not None:
                identity, digest = envelope
                if (out["idempotency_key"], out["event_type"], out["aggregate_id"]) == (
                    identity[2], identity[4], identity[5],
                ):
                    if rec is not None:
                        try:
                            receipt = _decode_receipt(rec["receipt_json"])
                            if (receipt.status not in (MemorySyncReceiptStatus.ACCEPTED, MemorySyncReceiptStatus.ALREADY_EXISTS)
                                    or (receipt.event_id, receipt.stream_id, receipt.idempotency_key, receipt.ciphertext_sha256)
                                       != identity[:4]
                                    or tuple(rec[key] for key in ("event_id", "stream_id", "idempotency_key", "status",
                                                               "remote_seq", "ciphertext_sha256", "receipt_sha256"))
                                       != (receipt.event_id, receipt.stream_id, receipt.idempotency_key, receipt.status.value,
                                           receipt.remote_seq, receipt.ciphertext_sha256, receipt.receipt_sha256)
                                    or rec["received_at_utc"] != utc_iso(receipt.received_at_utc)
                                    or rec["error_code"] != receipt.error_code
                                    or out["status"] != "processed"
                                    or sent is None or sent["state"] != "settled"
                                    or sent["settled_remote_seq"] != receipt.remote_seq
                                    or sent["envelope_sha256"] != digest):
                                raise ValueError("receipt binding")
                            outcome = "local_receipt_and_dispatch_verified"
                        except (ValueError, TypeError, KeyError, OverflowError):
                            outcome = "receipt_or_dispatch_conflict"
                    elif (sent is not None and sent["state"] == "delivery_indeterminate"
                          and sent["envelope_sha256"] == digest and sent["settled_remote_seq"] is None
                          and out["status"] in ("pending", "processing", "failed")):
                        outcome = "delivery_indeterminate"
                    elif sent is None and out["status"] in ("pending", "processing", "failed"):
                        outcome = "envelope_without_dispatch"
            elif out is not None and envelope is None and sent is None and rec is None and out["status"] in ("pending", "failed"):
                outcome = "outbox_without_envelope"
            counts[outcome] += 1
            evidence.append({"event_id_sha256": _hash(event_id), "outcome": outcome,
                             "envelope_sha256": envelope[1] if envelope is not None else None,
                             "replay_policy": "never_replay_during_restore"})
        # The canonical inbox cursor may only advance over a contiguous
        # applied prefix. Check actual event bytes and IDs, not cursor alone.
        cursor = state["local_cursor"] if state is not None else 0
        applied_prefix = 0
        for row in con.execute("SELECT * FROM memory_sync_inbox ORDER BY remote_seq"):
            try:
                event = _decode_event(row["event_json"])
                if (event.event_id, event.stream_id, event.ciphertext_sha256) != (
                    row["event_id"], row["stream_id"], row["ciphertext_sha256"]
                ) or state is None or event.stream_id != state["stream_id"]:
                    raise ValueError("inbox binding")
                if row["status"] == "applied":
                    if row["remote_seq"] != applied_prefix + 1 or row["remote_seq"] > cursor:
                        raise ValueError("inbox cursor")
                    applied_prefix += 1
                else:
                    counts["inbox_unsettled"] += 1
            except (ValueError, TypeError, KeyError, OverflowError):
                counts["inbox_unverified"] += 1
        if applied_prefix != cursor:
            counts["inbox_cursor_conflict"] += 1
        counts["open_sync_conflicts"] = con.execute(
            "SELECT COUNT(*) FROM memory_sync_conflicts WHERE resolved_at_utc IS NULL"
        ).fetchone()[0]
        return {
            "scope": "local_sync_effects", "state": "observed" if state is not None else "identity_missing",
            "device_chain_verified": chain_valid, "device_chain_head_sha256": previous,
            "applied_prefix": applied_prefix, "counts": dict(counts), "events": evidence,
            "remote_verified": False, "plaintext_authenticated": False,
            "reconciliation_complete": False, "publication_allowed": False,
        }
