"""Independent reviewed remote-prefix contract for CP9.

Remote ordering is not the local device-chain head in the snapshot manifest.
A full ordered export is compared to TWO independently retained commitments.
A server-reported cursor or a commitment computed from that same untrusted
export is not approval. No network, replay, signing or secret persistence.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3
from typing import Any, Iterable

from latka_jazn.memory.memory_sync_contracts import MemorySyncEvent, canonical_json_bytes
from latka_jazn.memory.memory_sync_crypto import MemoryKeyProvider, PyNaClXChaCha20Poly1305Provider
from latka_jazn.memory.memory_tier_support import record_from_dict
from latka_jazn.memory.memory_tiers import MemoryRecord, MemoryTier

REVIEW_TABLE = "memory_restore_remote_review"
REVIEW_COLUMNS = ("singleton", "review_json", "review_sha256", "proof_json", "proof_sha256")
MAX_EVENTS = 100_000
MAX_WIRE_BYTES = 128 * 1024 * 1024


class RemoteHistoryContractError(ValueError):
    """Unverified or contradictory remote evidence."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _valid_seq(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_EVENTS


@dataclass(frozen=True, slots=True)
class RemoteRecordBinding:
    remote_seq: int
    memory_id: str
    event_type: str
    record_sha256: str


@dataclass(frozen=True, slots=True)
class RemotePrefix:
    stream_id: str
    base_seq: int
    tip_seq: int
    base_sha256: str
    tip_sha256: str
    payload_records_checked: int
    # Compact identities only. No raw payload, key, or ciphertext retained.
    events: tuple[tuple[int, str, str], ...]
    record_bindings: tuple[RemoteRecordBinding, ...] = ()


def observe_remote_prefix(
    events: Iterable[tuple[int, MemorySyncEvent]], *, stream_id: str,
    base_seq: int, tip_seq: int, key_provider: MemoryKeyProvider | None = None,
) -> RemotePrefix:
    """Consume the exact ordered export from genesis through reviewed tip.

    With no key provider this is an UNAUTHENTICATED candidate observation
    for separate review. With a key provider the canonical real AEAD
    implementation authenticates each envelope and reads record contents.
    No generic crypto-provider injection on the production verification path.
    Neither case proves primary external source bytes or domain settlement.
    """
    if (not isinstance(stream_id, str) or not stream_id.strip() or not _valid_seq(base_seq)
            or not _valid_seq(tip_seq) or base_seq > tip_seq):
        raise RemoteHistoryContractError("remote_history_bounds_invalid")
    head = _sha(canonical_json_bytes(["jazn_restore_remote_prefix/v1", stream_id]))
    base = head if base_seq == 0 else None
    ids: set[str] = set()
    keys: set[str] = set()
    devices: dict[str, tuple[int, str]] = {}
    nonces: set[tuple[int, str]] = set()
    compact: list[tuple[int, str, str]] = []
    total_bytes = 0
    record_count = 0
    record_bindings: list[RemoteRecordBinding] = []
    provider = PyNaClXChaCha20Poly1305Provider() if key_provider is not None else None
    for seq, supplied in events:
        if type(seq) is not int or seq != len(compact) + 1 or seq > tip_seq:
            raise RemoteHistoryContractError("remote_history_sequence_conflict")
        wire = canonical_json_bytes(supplied.to_dict())
        total_bytes += len(wire)
        if total_bytes > MAX_WIRE_BYTES:
            raise RemoteHistoryContractError("remote_history_wire_limit")
        event = MemorySyncEvent.from_dict(json.loads(wire))
        if (canonical_json_bytes(event.to_dict()) != wire or event.stream_id != stream_id
                or event.event_id in ids or event.idempotency_key in keys):
            raise RemoteHistoryContractError("remote_history_identity_conflict")
        previous = devices.get(event.device_id)
        if (event.device_seq != (1 if previous is None else previous[0] + 1)
                or event.previous_device_event_sha256 != (None if previous is None else previous[1])):
            raise RemoteHistoryContractError("remote_history_device_chain_conflict")
        if event.parent_event_id is not None and event.parent_event_id not in ids:
            raise RemoteHistoryContractError("remote_history_parent_unverified")
        if provider is not None and key_provider is not None:
            nonce = (event.key_version, event.nonce_bytes().hex())
            if nonce in nonces:
                raise RemoteHistoryContractError("remote_history_nonce_reuse")
            nonces.add(nonce)
            payload = provider.decrypt_event(event, key_provider=key_provider)
            records = _check_record_payload(event, payload)
            record_count += len(records)
            record_bindings.extend(
                RemoteRecordBinding(seq, record.memory_id, event.event_type,
                                    _sha(canonical_json_bytes(record.to_dict())))
                for record in records
            )
        digest = _sha(wire)
        devices[event.device_id] = (event.device_seq, digest)
        ids.add(event.event_id)
        keys.add(event.idempotency_key)
        head = _sha(bytes.fromhex(head) + canonical_json_bytes([seq, digest]))
        compact.append((seq, event.event_id, digest))
        if seq == base_seq:
            base = head
    if len(compact) != tip_seq or base is None:
        raise RemoteHistoryContractError("remote_history_incomplete")
    return RemotePrefix(stream_id, base_seq, tip_seq, base, head, record_count, tuple(compact), tuple(record_bindings))


def _check_record_payload(event: MemorySyncEvent, payload: dict[str, object]) -> tuple[MemoryRecord, ...]:
    """Parse actual plaintext through the canonical record contract.

    Promotion approval/decision/materialization and source originals are
    deliberately NOT certified here. No domain writer is called.
    """
    if type(payload.get("record_payload_version")) is not int or payload["record_payload_version"] != 1:
        raise RemoteHistoryContractError("remote_history_payload_version")
    if event.event_type == "memory.runtime_turn_staged":
        records = payload.get("records")
        if not isinstance(records, list) or len(records) != 2 or not all(isinstance(item, dict) for item in records):
            raise RemoteHistoryContractError("remote_history_record_payload")
        parsed = [record_from_dict(item) for item in records]
        if ({item.tier for item in parsed} != {MemoryTier.WORKING, MemoryTier.SHORT_TERM}
                or len({item.memory_id for item in parsed}) != 2
                or any(item.memory_id != payload.get("working_memory_id" if item.tier is MemoryTier.WORKING
                                                    else "short_term_memory_id") for item in parsed)
                or event.aggregate_id != payload.get("short_term_memory_id")):
            raise RemoteHistoryContractError("remote_history_record_binding")
        return tuple(parsed)
    if event.event_type == "memory.promotion":
        source, target = payload.get("source_record"), payload.get("long_term_record")
        if (not isinstance(source, dict) or not isinstance(payload.get("request"), dict)
                or not isinstance(payload.get("decision"), dict)):
            raise RemoteHistoryContractError("remote_history_promotion_payload")
        source_record = record_from_dict(source)
        if source_record.tier != MemoryTier.SHORT_TERM:
            raise RemoteHistoryContractError("remote_history_promotion_source")
        if target is not None:
            if not isinstance(target, dict):
                raise RemoteHistoryContractError("remote_history_promotion_target")
            target_record = record_from_dict(target)
            if target_record.tier != MemoryTier.LONG_TERM:
                raise RemoteHistoryContractError("remote_history_promotion_target")
            return source_record, target_record
        return (source_record,)
    raise RemoteHistoryContractError("remote_history_event_unsupported")


def read_review(con: sqlite3.Connection, claim: tuple[object, ...]) -> tuple[dict[str, Any], str, str | None, str | None]:
    """The protected operator must provision the review; never synthesize it."""
    table = con.execute("SELECT type FROM sqlite_schema WHERE name=?", (REVIEW_TABLE,)).fetchone()
    if table != ("table",) or tuple(row[1] for row in con.execute("PRAGMA table_info(" + REVIEW_TABLE + ")")) != REVIEW_COLUMNS:
        raise RemoteHistoryContractError("remote_history_review_missing")
    rows = con.execute("SELECT singleton,review_json,review_sha256,proof_json,proof_sha256 FROM " + REVIEW_TABLE).fetchall()
    if len(rows) != 1 or type(rows[0][0]) is not int or rows[0][0] != 1:
        raise RemoteHistoryContractError("remote_history_review_conflict")
    _, raw, digest, proof_raw, proof_digest = rows[0]
    if not isinstance(raw, str) or not _is_digest(digest) or _sha(raw.encode("utf-8")) != digest:
        raise RemoteHistoryContractError("remote_history_review_conflict")
    review = json.loads(raw)
    source = con.execute("SELECT snapshot_proof_sha256 FROM memory_restore_history_anchor WHERE singleton=1").fetchone()
    expected = {"schema": "jazn_restore_remote_review/v1", "anchor_id": claim[1],
                "lineage_id": claim[2], "operation_id": claim[9], "epoch": claim[13],
                "snapshot_id": claim[10], "manifest_sha256": claim[11],
                "source_proof_sha256": source[0] if source else None}
    extra = {"stream_id", "base_seq", "tip_seq", "base_sha256", "tip_sha256"}
    if (not isinstance(review, dict) or set(review) != set(expected) | extra
            or canonical_json_bytes(review).decode("utf-8") != raw
            or any(review.get(k) != v for k, v in expected.items())
            or type(review["epoch"]) is not int
            or not _is_digest(review["source_proof_sha256"])
            or not isinstance(review["stream_id"], str) or not review["stream_id"].strip()
            or not _valid_seq(review["base_seq"]) or not _valid_seq(review["tip_seq"])
            or review["base_seq"] > review["tip_seq"]
            or not _is_digest(review["base_sha256"]) or not _is_digest(review["tip_sha256"])):
        raise RemoteHistoryContractError("remote_history_review_conflict")
    if (proof_raw is None) != (proof_digest is None):
        raise RemoteHistoryContractError("remote_history_proof_conflict")
    if proof_raw is not None and (not isinstance(proof_raw, str) or not _is_digest(proof_digest)
                                  or _sha(proof_raw.encode("utf-8")) != proof_digest):
        raise RemoteHistoryContractError("remote_history_proof_conflict")
    return review, digest, proof_raw, proof_digest


def require_remote_proof(con: sqlite3.Connection, claim: tuple[object, ...]) -> None:
    review, digest, raw, proof_digest = read_review(con, claim)
    latch = con.execute("SELECT remote_proof_sha256 FROM memory_restore_history_anchor WHERE singleton=1").fetchone()
    if raw is None or latch != (proof_digest,) or not _is_digest(proof_digest):
        raise RemoteHistoryContractError("remote_history_proof_conflict")
    value = json.loads(raw)
    if (not isinstance(value, dict) or canonical_json_bytes(value).decode("utf-8") != raw
            or value.get("schema") != "jazn_restore_remote_evidence/v1"
            or value.get("review_sha256") != digest or value.get("review") != review
            or value.get("remote_prefix_verified") is not True
            or value.get("event_payloads_authenticated") is not True
            or any(value.get(key) is not False for key in (
                "primary_sources_verified", "history_continuity_verified",
                "reconciliation_complete", "publication_allowed",
            ))):
        raise RemoteHistoryContractError("remote_history_proof_conflict")
