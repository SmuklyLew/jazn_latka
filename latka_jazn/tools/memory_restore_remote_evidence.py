"""Persist independently reviewed remote history without replaying it.

No remote calls occur under local restore locks. The caller supplies a full
read-only export, and the trusted operator must separately provision its
review commitments. A stable remote writer fence and full source/settlement
evidence remain required for the actual restore state transitions.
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

from latka_jazn.config import JaznConfig
from latka_jazn.core.dedicated_private_context import private_child
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri, require_safe_sqlite_write, writable_sqlite_uri
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, _epoch, _identifier,
)
from latka_jazn.memory.memory_sync_contracts import MemorySnapshotManifest, MemorySyncEvent, canonical_json_bytes
from latka_jazn.memory.memory_sync_crypto import MemoryKeyProvider
from latka_jazn.tools.memory_generation_baseline import _read_file
from latka_jazn.tools.memory_restore_history import (
    RestoreHistoryAnchor, RestoreHistoryError, _anchor_path, _match_fence,
    _observe, _read_anchor, _reservation_digest,
)
from latka_jazn.tools.memory_restore_remote_contract import (
    REVIEW_TABLE, RemoteHistoryContractError, RemotePrefix, observe_remote_prefix, read_review,
)
from latka_jazn.tools.memory_restore_snapshot_evidence import (
    _authority_inventory, _staging_path, _verify_source_observation,
)


@dataclass(frozen=True, slots=True)
class RestoreRemoteEvidence:
    proof_sha256: str
    reviewed_remote_seq: int
    payload_records_checked: int
    remote_prefix_verified: bool = True
    primary_sources_verified: bool = False
    reconciliation_complete: bool = False
    publication_allowed: bool = False


def compare_closed_remote_effects(path: Path, prefix: RemotePrefix) -> dict[str, Any]:
    """Read actual local inbox/envelope/dispatch evidence versus reviewed export.

    Missing ACK plus exact remote envelope is evidence of remote commit at
    the reviewed tip, never a new receipt or permission to replay. The
    caller checks stable bytes and separately verifies local receipt bindings.
    """
    before = _read_file(path.parent, path)[0]
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise RemoteHistoryContractError("remote_history_local_sidecar")
    by_id = {eid: (seq, digest) for seq, eid, digest in prefix.events}
    by_seq = {seq: (eid, digest) for seq, eid, digest in prefix.events}
    counts: Counter[str] = Counter()
    with closing(sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)) as con:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        required = {"memory_sync_state", "memory_sync_envelopes", "memory_sync_receipts",
                    "memory_sync_dispatch", "memory_sync_inbox"}
        if not tables.intersection(required):
            result: dict[str, Any] = {"state": "not_present"}
        elif not required.issubset(tables):
            result = {"state": "incomplete_schema"}
        else:
            states = con.execute("SELECT stream_id,local_cursor FROM memory_sync_state").fetchall()
            if len(states) != 1 or states[0][0] != prefix.stream_id or type(states[0][1]) is not int:
                result = {"state": "identity_unverified"}
            else:
                cursor = states[0][1]
                if not 0 <= cursor <= prefix.tip_seq:
                    counts["cursor_outside_review"] += 1
                for seq, eid, raw in con.execute("SELECT remote_seq,event_id,event_json FROM memory_sync_inbox"):
                    if by_seq.get(seq) != (eid, hashlib.sha256(raw.encode("utf-8")).hexdigest()):
                        counts["inbox_remote_conflict"] += 1
                    else:
                        counts["inbox_envelope_matches"] += 1
                for eid, raw, stored_digest, receipt_seq, dispatch_state in con.execute(
                    """SELECT e.event_id,e.envelope_json,e.envelope_sha256,r.remote_seq,d.state
                       FROM memory_sync_envelopes e
                       LEFT JOIN memory_sync_receipts r ON r.event_id=e.event_id
                       LEFT JOIN memory_sync_dispatch d ON d.event_id=e.event_id"""
                ):
                    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                    remote = by_id.get(eid)
                    if digest != stored_digest or (remote is not None and remote[1] != digest):
                        counts["outgoing_remote_conflict"] += 1
                    elif receipt_seq is not None:
                        counts["receipt_remote_sequence_matches" if remote == (receipt_seq, digest)
                               else "receipt_remote_conflict"] += 1
                    elif remote is not None and dispatch_state == "delivery_indeterminate":
                        counts["remote_commit_observed_no_local_ack"] += 1
                    elif remote is not None:
                        counts["remote_event_without_matching_local_receipt"] += 1
                    else:
                        counts["outgoing_absent_at_reviewed_tip"] += 1
                result = {"state": "observed", "cursor": cursor, "counts": dict(counts)}
    if _read_file(path.parent, path)[0] != before:
        raise RemoteHistoryContractError("remote_history_local_changed")
    return {**result, "replay_policy": "never_replay_during_restore", "settlement_verified": False}


def verify_reviewed_remote_history(
    root: Path, *, expected_lineage_id: str, expected_epoch: int, operation_id: str,
    anchor: RestoreHistoryAnchor, manifest: MemorySnapshotManifest, staging_root: Path,
    events: Iterable[tuple[int, MemorySyncEvent]], key_provider: MemoryKeyProvider,
    legacy_approval: LegacyEnrollmentApproval | None = None,
) -> RestoreRemoteEvidence:
    """Commit a bound remote proof in the existing protected anchor.

    Re-observe current MEMORY, staging bytes, FENCED and local domain audit
    evidence. The review must already exist and bind the source proof. No
    automatic review, local stage advance, repair, publication or replay.
    """
    lineage, epoch, op = _identifier(expected_lineage_id), _epoch(expected_epoch), _identifier(operation_id)
    if key_provider is None:
        raise RemoteHistoryContractError("remote_history_key_provider_required")
    registry = MemoryGenerationRegistry(root)
    manifest = MemorySnapshotManifest.from_dict(json.loads(canonical_json_bytes(manifest.to_dict())))
    path = _anchor_path(registry, anchor)
    # First read independent review and claim, then consume the potentially
    # expensive caller-supplied export OUTSIDE local/external write locks.
    with closing(sqlite3.connect(readonly_sqlite_uri(path), uri=True, timeout=5.0)) as external:
        external.execute("BEGIN")
        claim = _read_anchor(external)
        if (claim[1:6] != (anchor.anchor_id, lineage, str(registry.root),
                           str(registry.memory_root), str(registry.workspace))
                or claim[9:14] != (op, manifest.snapshot_id, manifest.manifest_sha256(), "claimed", epoch)
                or external.execute("PRAGMA user_version").fetchone()[0] not in (2, 3)):
            raise RemoteHistoryContractError("remote_history_claim_conflict")
        review, review_digest, _, _ = read_review(external, claim)
    if review["stream_id"] != manifest.stream_id or review["base_seq"] != manifest.base_remote_seq:
        raise RemoteHistoryContractError("remote_history_snapshot_position_conflict")
    prefix = observe_remote_prefix(events, stream_id=manifest.stream_id,
                                   base_seq=review["base_seq"], tip_seq=review["tip_seq"],
                                   key_provider=key_provider)
    if prefix.base_sha256 != review["base_sha256"] or prefix.tip_sha256 != review["tip_sha256"]:
        raise RemoteHistoryContractError("remote_history_commitment_conflict")
    with registry._restore_transaction() as local:
        state = registry._state(local, lineage_id=lineage, minimum_epoch=epoch, legacy_approval=legacy_approval)
        pending = state.restore_intent
        if (pending is None or pending.stage != "FENCED" or pending.epoch != epoch
                or state.reserved_epoch != epoch or pending.operation_id != op
                or pending.source_snapshot_id != manifest.snapshot_id
                or pending.snapshot_manifest_sha256 != manifest.manifest_sha256()):
            raise RemoteHistoryContractError("remote_history_intent_conflict")
        if _anchor_path(registry, anchor) != path:
            raise RemoteHistoryContractError("remote_history_anchor_changed")
        staging = _staging_path(registry, staging_root, path)
        observation, baseline = _observe(registry, local, lineage, epoch)
        fence = _match_fence(registry, local, pending, baseline)
        expected = (
            1, anchor.anchor_id, lineage, str(registry.root), str(registry.memory_root), str(registry.workspace),
            epoch - 1, _reservation_digest(registry, local, lineage, epoch - 1),
            pending.history_checkpoint_sha256, op, pending.source_snapshot_id,
            pending.snapshot_manifest_sha256, "claimed", epoch, observation.reservations_sha256, fence,
        )
        if claim != expected or observation.history_checkpoint_sha256 != pending.history_checkpoint_sha256:
            raise RemoteHistoryContractError("remote_history_claim_conflict")
        authority = _authority_inventory(registry)
        source = _verify_source_observation(staging, manifest)
        _, source_digest = registry._proof(pending, "source_snapshot", {
            "scope": "reviewed_manifest_plaintext_sqlite_staging",
            "anchor_id": anchor.anchor_id, "reservations_sha256": observation.reservations_sha256,
            "fence_sha256": fence, "source": source, "authority_inventory": authority,
            "history_continuity_verified": False, "reconciliation_complete": False,
            "publication_allowed": False,
        })
        if source_digest != review["source_proof_sha256"]:
            raise RemoteHistoryContractError("remote_history_source_proof_changed")
        db = private_child(registry.memory_root, JaznConfig(root=registry.root).memory_tier_db_path)
        local_effects = (compare_closed_remote_effects(db, prefix) if db.is_file()
                         else {"state": "missing", "settlement_verified": False})
        staged_effects = {name: compare_closed_remote_effects(staging / name, prefix)
                          for name in sorted(manifest.database_identity)}
        current, current_baseline = _observe(registry, local, lineage, epoch)
        if (current != observation or _match_fence(registry, local, pending, current_baseline) != fence
                or _authority_inventory(registry) != authority
                or _verify_source_observation(staging, manifest) != source
                or _anchor_path(registry, anchor) != path):
            raise RemoteHistoryContractError("remote_history_local_changed")
        proof = {
            "schema": "jazn_restore_remote_evidence/v1", "review": review, "review_sha256": review_digest,
            "remote_prefix_verified": True, "event_payloads_authenticated": True,
            "payload_records_checked": prefix.payload_records_checked,
            "local_effects": local_effects, "staged_effects": staged_effects,
            "primary_sources_verified": False, "history_continuity_verified": False,
            "reconciliation_complete": False, "publication_allowed": False,
        }
        raw = canonical_json_bytes(proof).decode("utf-8")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        _persist_remote_proof(path, claim, review, review_digest, raw, digest)
        return RestoreRemoteEvidence(digest, prefix.tip_seq, prefix.payload_records_checked)


def _persist_remote_proof(path: Path, claim: tuple[object, ...], review: dict[str, Any],
                          review_digest: str, raw: str, digest: str) -> None:
    require_safe_sqlite_write(path)
    uri = writable_sqlite_uri(path).removesuffix("?mode=rwc") + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as con:
        con.execute("PRAGMA synchronous=FULL")
        con.execute("BEGIN IMMEDIATE")
        if _read_anchor(con) != claim:
            raise RemoteHistoryContractError("remote_history_claim_conflict")
        existing_review, existing_digest, old_raw, old_digest = read_review(con, claim)
        if existing_review != review or existing_digest != review_digest:
            raise RemoteHistoryContractError("remote_history_review_changed")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version == 3:
            if (old_raw, old_digest) != (raw, digest):
                raise RemoteHistoryContractError("remote_history_proof_conflict")
            return
        if version != 2 or old_raw is not None or old_digest is not None:
            raise RemoteHistoryContractError("remote_history_proof_conflict")
        changed = con.execute("UPDATE " + REVIEW_TABLE + " SET proof_json=?,proof_sha256=? WHERE singleton=1",
                              (raw, digest))
        if changed.rowcount != 1:
            raise RemoteHistoryContractError("remote_history_proof_conflict")
        con.execute("ALTER TABLE memory_restore_history_anchor ADD COLUMN remote_proof_sha256 TEXT")
        con.execute("UPDATE memory_restore_history_anchor SET remote_proof_sha256=? WHERE singleton=1", (digest,))
        con.execute("PRAGMA user_version=3")
        if _read_anchor(con) != claim:
            raise RemoteHistoryContractError("remote_history_proof_conflict")
        con.commit()
