"""CP9: compare authenticated historical event records with actual tier bytes.

Exact equality is strong evidence of a matching record, not proof of causal
materialization. A mismatch may be a legitimate merge, expiration, promotion
or eviction; do not infer a conflict is safe to overwrite. No domain writer,
receipt reconstruction or replay is permitted by this observation.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterable

from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri
from latka_jazn.memory.memory_sync_contracts import MemorySyncEvent, canonical_json_bytes
from latka_jazn.memory.memory_sync_crypto import MemoryKeyProvider
from latka_jazn.memory.memory_tier_support import record_from_dict
from latka_jazn.tools.memory_generation_baseline import _read_file
from latka_jazn.tools.memory_restore_provenance_evidence import audit_closed_record_provenance
from latka_jazn.tools.memory_restore_remote_contract import RemoteHistoryContractError, observe_remote_prefix


@dataclass(frozen=True, slots=True)
class ReviewedRemoteRecords:
    """Independent review commitments, not authority to change the database."""
    stream_id: str
    base_seq: int
    tip_seq: int
    base_sha256: str
    tip_sha256: str
    through_seq: int
    tier_sha256: str


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def audit_reviewed_event_records(
    tier: Path, *, review: ReviewedRemoteRecords,
    events: Iterable[tuple[int, MemorySyncEvent]], key_provider: MemoryKeyProvider,
) -> dict[str, Any]:
    """Reauthenticate exact reviewed prefix and inspect every bound record.

    through_seq is an independently reviewed comparison position (e.g.
    snapshot base). Events later than that position are excluded explicitly,
    not considered missing. No event is treated as settled from row presence.
    Caller must exclude writers and independently retain the review.
    """
    if key_provider is None:
        raise RemoteHistoryContractError("semantic_evidence_key_required")
    if type(review.through_seq) is not int or not 0 <= review.through_seq <= review.tip_seq:
        raise RemoteHistoryContractError("semantic_evidence_position_conflict")
    tier = Path(tier).absolute()
    private_database_path(Path(tier.anchor), tier)
    if tier != tier.resolve(strict=True) or not tier.is_file():
        raise RemoteHistoryContractError("semantic_evidence_path_unverified")
    if any(tier.with_name(tier.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise RemoteHistoryContractError("semantic_evidence_sidecar")
    before = _read_file(tier.parent, tier)[0]
    if before.sha256 != review.tier_sha256:
        raise RemoteHistoryContractError("semantic_evidence_tier_commitment")
    prefix = observe_remote_prefix(
        events, stream_id=review.stream_id, base_seq=review.base_seq,
        tip_seq=review.tip_seq, key_provider=key_provider,
    )
    if (prefix.base_sha256, prefix.tip_sha256) != (review.base_sha256, review.tip_sha256):
        raise RemoteHistoryContractError("semantic_evidence_remote_commitment")
    local = audit_closed_record_provenance(tier)
    counts = local.get("counts", {})
    if (local.get("state") != "observed" or counts.get("record_or_source_binding_conflict", 0)
            or counts.get("orphan_source_rows", 0) or counts.get("source_metadata_differs", 0)):
        raise RemoteHistoryContractError("semantic_evidence_local_provenance")
    outcomes: Counter[str] = Counter()
    digest = hashlib.sha256(b"jazn_remote_record_observation/v1\n")
    with closing(sqlite3.connect(readonly_sqlite_uri(tier) + "&immutable=1", uri=True, timeout=5.0)) as con:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        if ([row[0] for row in con.execute("PRAGMA integrity_check")] != ["ok"]
                or con.execute("PRAGMA foreign_key_check").fetchone() is not None):
            raise RemoteHistoryContractError("semantic_evidence_database_integrity")
        for binding in prefix.record_bindings:
            if binding.remote_seq > review.through_seq:
                outcomes["after_reviewed_position"] += 1
                continue
            row = con.execute(
                "SELECT record_json,active FROM memory_records WHERE memory_id=?", (binding.memory_id,),
            ).fetchone()
            observed_sha: str | None = None
            if row is None:
                outcome = "historical_record_missing"
            else:
                value = json.loads(row[0])
                record = record_from_dict(value)
                canonical = canonical_json_bytes(record.to_dict())
                observed_sha = _hash(canonical)
                if (record.memory_id != binding.memory_id or canonical_json_bytes(value) != canonical
                        or observed_sha != binding.record_sha256):
                    outcome = "historical_record_differs"
                elif row[1] != 1:
                    outcome = "exact_record_inactive"
                elif binding.event_type == "memory.promotion":
                    outcome = "exact_promotion_record_decision_unresolved"
                else:
                    outcome = "exact_active_record_match"
            outcomes[outcome] += 1
            digest.update(canonical_json_bytes([
                binding.remote_seq, _hash(binding.memory_id.encode("utf-8")), binding.event_type,
                binding.record_sha256, observed_sha, outcome,
            ]) + b"\n")
    if (_read_file(tier.parent, tier)[0] != before
            or any(tier.with_name(tier.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))):
        raise RemoteHistoryContractError("semantic_evidence_local_changed")
    return {
        "schema": "jazn_remote_record_observation/v1", "stream_id_sha256": _hash(prefix.stream_id.encode("utf-8")),
        "base_sha256": prefix.base_sha256, "tip_sha256": prefix.tip_sha256, "through_seq": review.through_seq,
        "tier_sha256": before.sha256, "counts": dict(outcomes), "binding_sha256": digest.hexdigest(),
        "event_payloads_authenticated": True, "causal_materialization_verified": False,
        "history_continuity_verified": False, "reconciliation_complete": False,
        "publication_allowed": False, "replay_policy": "never_replay_during_restore",
    }
