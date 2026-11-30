"""CP9: independently reviewed current history and monotonic restore floor.

This offline verification owner uses the existing generation registry and
canonical restore locks. The external SQLite checkpoint is provisioned and
protected by an authorized operator outside every restore scope. This module
never creates, replaces, resets or automatically trusts that checkpoint.

A claim is durable comparison evidence, NOT snapshot verification, settlement,
activation, semantic continuity or permission to write MEMORY. The local
intent remains FENCED; historical requests are not replayed or classified.
The operator must exclude external writers and preserve the one authoritative
checkpoint. Restoring/replacing that checkpoint too is outside this boundary.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import require_safe_sqlite_write, writable_sqlite_uri
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, MemoryGenerationRegistryError,
    MemoryRestoreIntent, _digest, _epoch, _identifier,
)
from latka_jazn.tools.memory_generation_baseline import LegacyMemoryBaseline, _capture
from latka_jazn.tools.memory_restore_authority import _observe_quiescence, _observe_fence


class RestoreHistoryError(MemoryGenerationRegistryError):
    """Independent history is missing, stale, conflicting or unverified."""


@dataclass(frozen=True, slots=True)
class RestoreHistoryAnchor:
    """Reference to the separately trusted store, not an authentication token."""
    path: Path
    anchor_id: str


@dataclass(frozen=True, slots=True)
class RestoreHistoryObservation:
    lineage_id: str
    epoch: int
    reservations_sha256: str
    history_checkpoint_sha256: str
    admission_identity_count: int
    admission_identity_sha256: str
    observed_worker_generation: int


@dataclass(frozen=True, slots=True)
class RestoreHistoryClaim:
    anchor_id: str
    lineage_id: str
    operation_id: str
    floor_epoch: int
    reservations_sha256: str
    history_checkpoint_sha256: str
    fence_sha256: str
    source_snapshot_id: str
    snapshot_manifest_sha256: str
    # This evidence is deliberately insufficient to enter VERIFIED.
    snapshot_verified: bool = False
    reconciliation_complete: bool = False
    publication_allowed: bool = False


_COLUMNS = (
    "singleton", "anchor_id", "lineage_id", "root", "memory_root", "workspace",
    "prior_epoch", "prior_reservations_sha256", "history_checkpoint_sha256",
    "operation_id", "source_snapshot_id", "snapshot_manifest_sha256",
    "state", "floor_epoch", "claimed_reservations_sha256", "claimed_fence_sha256",
)
_TABLE = "memory_restore_history_anchor"
_SOURCE_PROOF_TABLE = "memory_restore_snapshot_evidence"
_SOURCE_PROOF_COLUMN = "snapshot_proof_sha256"


def _reservation_digest(registry: MemoryGenerationRegistry, con: sqlite3.Connection,
                        lineage: str, epoch: int) -> str:
    """Domain-separated digest of every exact ordered reservation through epoch."""
    epoch = _epoch(epoch)
    digest = hashlib.sha256()
    digest.update(registry._canonical_json({
        "schema": "jazn_restore_reservation_prefix/v1", "lineage_id": lineage,
        "root": str(registry.root), "memory_root": str(registry.memory_root),
        "workspace": str(registry.workspace), "epoch": epoch,
    }).encode("utf-8") + b"\n")
    count = 0
    for row in con.execute(
        "SELECT epoch,operation_id,manifest_sha256 FROM reservations WHERE epoch<=? ORDER BY epoch",
        (epoch,),
    ):
        count += 1
        if _epoch(row[0]) != count:
            raise RestoreHistoryError("memory_restore_reservation_prefix_conflict")
        digest.update(registry._canonical_json([
            count, _identifier(row[1]), _digest(row[2]),
        ]).encode("utf-8") + b"\n")
    if count != epoch:
        raise RestoreHistoryError("memory_restore_reservation_prefix_conflict")
    return digest.hexdigest()


def _anchor_path(registry: MemoryGenerationRegistry, anchor: RestoreHistoryAnchor) -> Path:
    _identifier(anchor.anchor_id)
    path = Path(anchor.path).expanduser().absolute()
    try:
        # Validate lexical components before resolving/opening aliases.
        private_database_path(Path(path.anchor), path)
        if path != path.resolve(strict=True) or not path.is_file():
            raise RestoreHistoryError("memory_restore_history_anchor_unverified")
        if any(path.is_relative_to(root) for root in (
            registry.root, registry.workspace, *registry._memory_roots(),
        )):
            raise RestoreHistoryError("memory_restore_history_anchor_not_independent")
        return path
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, RestoreHistoryError):
            raise
        raise RestoreHistoryError("memory_restore_history_anchor_unverified") from exc


def _read_anchor(con: sqlite3.Connection) -> tuple[object, ...]:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    columns = (*_COLUMNS, _SOURCE_PROOF_COLUMN) if version in (2, 3) else _COLUMNS
    if version == 3:
        columns = (*columns, "remote_proof_sha256")
    if (str(con.execute("PRAGMA journal_mode").fetchone()[0]).upper() != "DELETE"
            or version not in (1, 2, 3)
            or [row[0] for row in con.execute("PRAGMA integrity_check")] != ["ok"]
            or [row[1] for row in con.execute("PRAGMA table_info(" + _TABLE + ")")] != list(columns)
            or con.execute("SELECT 1 FROM sqlite_schema WHERE type='trigger'").fetchone() is not None):
        raise RestoreHistoryError("memory_restore_history_anchor_unverified")
    rows = con.execute("SELECT " + ",".join(_COLUMNS) + " FROM " + _TABLE).fetchall()
    if len(rows) != 1 or type(rows[0][0]) is not int or rows[0][0] != 1:
        raise RestoreHistoryError("memory_restore_history_anchor_unverified")
    row = tuple(rows[0])
    # Numeric equality in Python would otherwise accept 1.0 or True.
    if type(row[6]) is not int or type(row[13]) is not int:
        raise RestoreHistoryError("memory_restore_history_anchor_unverified")
    _epoch(row[6])
    _epoch(row[13])
    if not all(isinstance(row[index], str) for index in (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12)):
        raise RestoreHistoryError("memory_restore_history_anchor_unverified")
    if any(value is not None and not isinstance(value, str) for value in row[14:]):
        raise RestoreHistoryError("memory_restore_history_anchor_unverified")
    if version in (2, 3):
        _require_snapshot_proof(con, row)
    if version == 3:
        from latka_jazn.tools.memory_restore_remote_contract import require_remote_proof
        try:
            require_remote_proof(con, row)
        except (ValueError, TypeError, sqlite3.Error) as exc:
            raise RestoreHistoryError("memory_restore_remote_proof_conflict") from exc
    return row


def _require_snapshot_proof(con: sqlite3.Connection, claim: tuple[object, ...]) -> None:
    """V2 anchor cannot be read as a valid claim without its exact proof.

    The latch and proof are committed in one database transaction. Losing
    or editing only the proof table cannot be interpreted as a fresh review.
    Rollback of the entire independently trusted anchor remains out of scope.
    """
    try:
        witness = con.execute(
            "SELECT snapshot_proof_sha256 FROM " + _TABLE + " WHERE singleton=1"
        ).fetchone()
        table = con.execute(
            "SELECT type FROM sqlite_schema WHERE name=?", (_SOURCE_PROOF_TABLE,)
        ).fetchone()
        if (claim[12] != "claimed" or witness is None or not isinstance(witness[0], str)
                or re.fullmatch(r"[0-9a-f]{64}", witness[0]) is None or table != ("table",)
                or [r[1] for r in con.execute("PRAGMA table_info(" + _SOURCE_PROOF_TABLE + ")")]
                   != ["singleton", "proof_json", "proof_sha256"]):
            raise RestoreHistoryError("memory_restore_snapshot_proof_conflict")
        rows = con.execute(
            "SELECT singleton,proof_json,proof_sha256 FROM " + _SOURCE_PROOF_TABLE
        ).fetchall()
        if (len(rows) != 1 or rows[0][0] != 1 or not isinstance(rows[0][1], str)
                or rows[0][2] != witness[0]
                or hashlib.sha256(rows[0][1].encode("utf-8")).hexdigest() != witness[0]):
            raise RestoreHistoryError("memory_restore_snapshot_proof_conflict")
        value = json.loads(rows[0][1])
        binding = {
            "schema": "jazn_memory_restore_pending/v1", "root": claim[3],
            "workspace": claim[5], "memory_root": claim[4], "lineage_id": claim[2],
            "epoch": claim[13], "operation_id": claim[9], "source_snapshot_id": claim[10],
            "snapshot_manifest_sha256": claim[11], "history_checkpoint_sha256": claim[8],
        }
        if (not isinstance(value, dict) or set(value) != {"schema", "binding", "observation"}
                or value["schema"] != "jazn_memory_restore_source_snapshot/v1"
                or MemoryGenerationRegistry._canonical_json(value["binding"])
                   != MemoryGenerationRegistry._canonical_json(binding)
                or MemoryGenerationRegistry._canonical_json(value) != rows[0][1]
                or not isinstance(value["observation"], dict)):
            raise RestoreHistoryError("memory_restore_snapshot_proof_conflict")
        observation = value["observation"]
        if (observation.get("scope") != "reviewed_manifest_plaintext_sqlite_staging"
                or observation.get("anchor_id") != claim[1]
                or observation.get("reservations_sha256") != claim[14]
                or observation.get("fence_sha256") != claim[15]
                or any(observation.get(key) is not False for key in (
                    "history_continuity_verified", "reconciliation_complete", "publication_allowed",
                ))):
            raise RestoreHistoryError("memory_restore_snapshot_proof_conflict")
    except (sqlite3.Error, ValueError, TypeError, RecursionError) as exc:
        raise RestoreHistoryError("memory_restore_snapshot_proof_conflict") from exc


def _observe(registry: MemoryGenerationRegistry, con: sqlite3.Connection,
             lineage: str, epoch: int) -> tuple[RestoreHistoryObservation, LegacyMemoryBaseline]:
    _observe_quiescence(registry)
    baseline = _capture(registry.root, registry.memory_root, registry.workspace)
    _observe_quiescence(registry)
    registry._validate_location()
    return RestoreHistoryObservation(
        lineage, epoch, _reservation_digest(registry, con, lineage, epoch),
        baseline.baseline_sha256, baseline.admission_identity_count,
        baseline.admission_identity_sha256, baseline.observed_worker_generation,
    ), baseline


def observe_restore_history_candidate(
    root: Path, *, expected_lineage_id: str, expected_epoch: int,
    legacy_approval: LegacyEnrollmentApproval | None = None,
) -> RestoreHistoryObservation:
    """Read-only pre-intent candidate for separate operator review.

    An observation does not provision an anchor or establish freshness. Never
    use its result as automatic approval. No state transition occurs.
    """
    lineage, epoch = _identifier(expected_lineage_id), _epoch(expected_epoch)
    registry = MemoryGenerationRegistry(root)
    with registry._restore_transaction() as con:
        state = registry._state(con, lineage_id=lineage, minimum_epoch=epoch,
                                legacy_approval=legacy_approval)
        if state.reserved_epoch != epoch or state.restore_intent is not None:
            raise RestoreHistoryError("memory_restore_history_candidate_conflict")
        return _observe(registry, con, lineage, epoch)[0]


def _match_fence(registry: MemoryGenerationRegistry, con: sqlite3.Connection,
                 pending: MemoryRestoreIntent, baseline: LegacyMemoryBaseline) -> str:
    # _state validated the persisted FENCED proof under the same locks.
    # Freshly observe the actual gate, owner and bytes. Time stamps are
    # observations, not identity; compare the substantive fields exactly.
    row = con.execute(
        "SELECT fence_json,fence_sha256 FROM restore_intent WHERE singleton=1"
    ).fetchone()
    if row is None:
        raise RestoreHistoryError("memory_restore_history_fence_conflict")
    saved = registry._verify_proof(pending, "fence", row[0], row[1])
    if saved is None or pending.fence_sha256 is None:
        raise RestoreHistoryError("memory_restore_history_fence_conflict")
    current = _observe_fence(registry, pending)
    keys = (
        "scope", "quiescence_sha256", "pending_witness_sha256",
        "admission_ledger_sha256", "admission_witness_sha256",
        "admission_identity_count", "admission_identity_sha256",
        "observed_daemon_instance_id", "observed_worker_generation", "background_record_sha256",
    )
    if any(saved.get(key) != current.get(key) for key in keys):
        raise RestoreHistoryError("memory_restore_history_fence_conflict")
    files = {item.logical_path: item.sha256 for item in baseline.authority_files}
    background = {
        kind: files.get("daemon_chat_jobs.background-" + kind + ".json")
        for kind in ("rest", "rest_maintenance", "memory_sync")
    }
    if (files.get("daemon_chat_jobs.json") != current["admission_ledger_sha256"]
            or files.get("daemon_chat_jobs.admission-established") != current["admission_witness_sha256"]
            or background != current["background_record_sha256"]
            or baseline.admission_identity_count != current["admission_identity_count"]
            or baseline.admission_identity_sha256 != current["admission_identity_sha256"]
            or baseline.observed_worker_generation != current["observed_worker_generation"]):
        raise RestoreHistoryError("memory_restore_history_fence_conflict")
    return _digest(pending.fence_sha256)


def _claim_locked(path: Path, expected: tuple[object, ...], *,
                  epoch: int, reservation_digest: str, fence_digest: str) -> None:
    # Never use mode=rwc, recreate a missing anchor, or silently repair it.
    uri = writable_sqlite_uri(path).removesuffix("?mode=rwc") + "?mode=rw"
    reviewed = (*expected, "reviewed", epoch - 1, None, None)
    claimed = (*expected, "claimed", epoch, reservation_digest, fence_digest)
    try:
        require_safe_sqlite_write(path)
        with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as con:
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE")
            observed = _read_anchor(con)
            # Exact retry only: the external floor cannot go backwards or
            # bind another operation even if the local state was restored.
            if observed == claimed:
                return
            if observed != reviewed:
                raise RestoreHistoryError("memory_restore_history_anchor_conflict_or_stale")
            updated = con.execute(
                "UPDATE " + _TABLE + " SET state='claimed',floor_epoch=?,"
                "claimed_reservations_sha256=?,claimed_fence_sha256=? "
                "WHERE singleton=1 AND state='reviewed' AND floor_epoch=?",
                (epoch, reservation_digest, fence_digest, epoch - 1),
            )
            if updated.rowcount != 1 or _read_anchor(con) != claimed:
                raise RestoreHistoryError("memory_restore_history_claim_unverified")
            con.commit()
    except sqlite3.Error as exc:
        # Uncertain commit must be inspected as the same request; no retry
        # of another operation, no release of the local fence.
        raise RestoreHistoryError("memory_restore_history_claim_unverified") from exc


def claim_restore_history(
    root: Path, *, expected_lineage_id: str, expected_epoch: int, operation_id: str,
    anchor: RestoreHistoryAnchor, legacy_approval: LegacyEnrollmentApproval | None = None,
) -> RestoreHistoryClaim:
    """Verify fresh local history against an independently provisioned floor.

    Compare the entire preceding reservation prefix, exact present MEMORY
    bytes and current canonical local authority with the reviewed checkpoint
    and the persisted FENCED proof. Only then advance the external floor by
    one in its own DELETE/FULL transaction. A repeat re-observes evidence.

    No remote/legacy settlement or source snapshot data verification follows.
    The existing pending witness remains, and the local state stays FENCED.
    """
    lineage, epoch, op = _identifier(expected_lineage_id), _epoch(expected_epoch), _identifier(operation_id)
    if epoch == 0:
        raise RestoreHistoryError("memory_restore_history_intent_conflict")
    registry = MemoryGenerationRegistry(root)
    with registry._restore_transaction() as con:
        state = registry._state(con, lineage_id=lineage, minimum_epoch=epoch,
                                legacy_approval=legacy_approval)
        pending = state.restore_intent
        if (pending is None or state.reserved_epoch != epoch or pending.epoch != epoch
                or pending.operation_id != op or pending.stage != "FENCED"):
            raise RestoreHistoryError("memory_restore_history_intent_conflict")
        path = _anchor_path(registry, anchor)
        observation, baseline = _observe(registry, con, lineage, epoch)
        if observation.history_checkpoint_sha256 != pending.history_checkpoint_sha256:
            raise RestoreHistoryError("memory_restore_history_checkpoint_conflict")
        fence = _match_fence(registry, con, pending, baseline)
        prior_digest = _reservation_digest(registry, con, lineage, epoch - 1)
        expected = (
            1, _identifier(anchor.anchor_id), lineage, str(registry.root),
            str(registry.memory_root), str(registry.workspace), epoch - 1, prior_digest,
            pending.history_checkpoint_sha256, op, pending.source_snapshot_id,
            pending.snapshot_manifest_sha256,
        )
        registry._validate_location()
        if _anchor_path(registry, anchor) != path:
            raise RestoreHistoryError("memory_restore_history_anchor_unverified")
        _claim_locked(path, expected, epoch=epoch, reservation_digest=observation.reservations_sha256,
                      fence_digest=fence)
        return RestoreHistoryClaim(
            anchor.anchor_id, lineage, op, epoch, observation.reservations_sha256,
            pending.history_checkpoint_sha256, fence, pending.source_snapshot_id,
            pending.snapshot_manifest_sha256,
        )
