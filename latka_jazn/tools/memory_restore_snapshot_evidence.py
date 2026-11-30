"""Independent offline source-byte verification; not restore activation.

The reviewed manifest digest is bound to the existing external history claim.
A staging result flag, database identity supplied by the backend, or valid
SQLite file alone cannot authorize recovery. No network IO, grant, replay,
snapshot publication or mutation of the current MEMORY takes place here.

This increment records source evidence and observed local authority inventory
in the existing operator-protected anchor. It does NOT prove remote event
continuity or settle the domain stores. The local intent remains FENCED.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from latka_jazn.core.dedicated_private_context import private_child, windows_path_component_reserved
from latka_jazn.core.turn_settlement import resolve_durable_turn_settlement
from latka_jazn.tools.memory_restore_phase2_audit import audit_phase2_bindings
from latka_jazn.tools.memory_restore_sync_evidence import audit_closed_sync_database
from latka_jazn.tools.memory_restore_rest_evidence import audit_closed_rest_effects
from latka_jazn.tools.memory_restore_provenance_evidence import audit_closed_record_provenance
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri, require_safe_sqlite_write, writable_sqlite_uri
from latka_jazn.memory.memory_generation_registry import (
    LegacyEnrollmentApproval, MemoryGenerationRegistry, _digest, _epoch, _identifier,
)
from latka_jazn.memory.memory_sync_contracts import MemorySnapshotChunk, MemorySnapshotManifest
from latka_jazn.tools.memory_generation_baseline import MemoryBaselineError, _inventory, _read_file
from latka_jazn.tools.memory_restore_history import (
    RestoreHistoryAnchor, RestoreHistoryError, _anchor_path, _match_fence,
    _observe, _read_anchor, _reservation_digest,
)


class RestoreSnapshotEvidenceError(RestoreHistoryError):
    """The staged snapshot or its independent binding is unverified."""


@dataclass(frozen=True, slots=True)
class RestoreSnapshotEvidence:
    source_snapshot_id: str
    snapshot_manifest_sha256: str
    operation_id: str
    floor_epoch: int
    proof_sha256: str
    database_count: int
    source_bytes_verified: bool = True
    history_continuity_verified: bool = False
    reconciliation_complete: bool = False
    publication_allowed: bool = False


_TABLE = "memory_restore_snapshot_evidence"
_COLUMNS = ("singleton", "proof_json", "proof_sha256")
_MAX_CHUNK = 128 * 1024 * 1024


def _staging_path(registry: MemoryGenerationRegistry, staging_root: Path, anchor_path: Path) -> Path:
    path = Path(staging_root).expanduser().absolute()
    try:
        private_child(Path(path.anchor), path, directory=True)
        if path != path.resolve(strict=True) or not path.is_dir():
            raise RestoreSnapshotEvidenceError("memory_restore_staging_unverified")
        if any(path.is_relative_to(root) or root.is_relative_to(path) for root in (
            registry.root, registry.workspace, *registry._memory_roots(), anchor_path,
        )):
            raise RestoreSnapshotEvidenceError("memory_restore_staging_not_independent")
        return path
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, RestoreSnapshotEvidenceError):
            raise
        raise RestoreSnapshotEvidenceError("memory_restore_staging_unverified") from exc


def _logical_path(value: str) -> str:
    # The canonical manifest uses '/' and safe relative components. Reject
    # aliases, ADS, empty/dot components and Windows collisions on ALL hosts.
    if not isinstance(value, str) or any(
        windows_path_component_reserved(part) for part in value.split("/")
    ):
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_path_invalid")
    return value


def _sqlite_identity(path: Path) -> dict[str, Any]:
    # Immutable is allowed only for a separately isolated closed staging
    # copy; the inventory rejects every WAL/SHM/journal before and after.
    # This never opens an active database or claims a live WAL snapshot.
    with closing(sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)) as con:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        quick = [row[0] for row in con.execute("PRAGMA quick_check")]
        integrity = [row[0] for row in con.execute("PRAGMA integrity_check")]
        if quick != ["ok"] or integrity != ["ok"] or con.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_sqlite_unverified")
        return {
            "quick_check": "ok", "integrity_check": "ok", "foreign_key_error_count": 0,
            "page_count": con.execute("PRAGMA page_count").fetchone()[0],
            "page_size": con.execute("PRAGMA page_size").fetchone()[0],
            "user_version": con.execute("PRAGMA user_version").fetchone()[0],
        }


def _source_observation(staging: Path, manifest: MemorySnapshotManifest) -> dict[str, Any]:
    grouped: dict[str, list[MemorySnapshotChunk]] = {}
    seen: dict[str, str] = {}
    for chunk in manifest.chunks:
        logical = _logical_path(chunk.logical_path)
        folded = logical.casefold()
        if seen.setdefault(folded, logical) != logical:
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_path_collision")
        if (type(chunk.chunk_index) is not int or type(chunk.plaintext_size) is not int
                or not 1 <= chunk.plaintext_size <= _MAX_CHUNK):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_chunk_invalid")
        _digest(chunk.plaintext_sha256)
        grouped.setdefault(logical, []).append(chunk)
    inventory = _inventory(staging)
    if set(grouped) != set(manifest.database_identity) or {
        item.relative_to(staging).as_posix() for item in inventory
    } != set(grouped):
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_inventory_conflict")
    files: list[dict[str, Any]] = []
    for logical, chunks in sorted(grouped.items()):
        path = staging / logical
        before = _read_file(staging, path)[0]
        expected = manifest.database_identity[logical]
        if not isinstance(expected, dict):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_identity_invalid")
        # Independently consume every plaintext byte in the committed chunk
        # order, in bounded blocks, not merely a caller's verified=True flag.
        with path.open("rb") as stream:
            for index, chunk in enumerate(sorted(chunks, key=lambda item: item.chunk_index)):
                if index != chunk.chunk_index:
                    raise RestoreSnapshotEvidenceError("memory_restore_snapshot_chunk_sequence")
                remaining = chunk.plaintext_size
                digest = hashlib.sha256()
                while remaining:
                    block = stream.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_chunk_mismatch")
                    digest.update(block)
                    remaining -= len(block)
                if digest.hexdigest() != chunk.plaintext_sha256:
                    raise RestoreSnapshotEvidenceError("memory_restore_snapshot_chunk_mismatch")
            if stream.read(1):
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_chunk_mismatch")
        identity = {**_sqlite_identity(path), "sha256": before.sha256, "size_bytes": before.size_bytes}
        if (set(expected) != set(identity)
                or any(type(expected[key]) is not type(value) or expected[key] != value
                       for key, value in identity.items())
                or _read_file(staging, path)[0] != before):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_identity_conflict")
        files.append({"logical_path": logical, **identity,
                      "local_sync_evidence": audit_closed_sync_database(path),
                      "local_record_provenance": audit_closed_record_provenance(path)})
    if _inventory(staging) != inventory or any(
        _read_file(staging, staging / item["logical_path"])[0].sha256 != item["sha256"]
        for item in files
    ):
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_changed")
    return {
        "source_snapshot_id": manifest.snapshot_id, "stream_id": manifest.stream_id,
        "source_memory_generation": manifest.source_memory_generation,
        "base_remote_seq": manifest.base_remote_seq,
        "event_chain_head_sha256": manifest.event_chain_head_sha256,
        "files": files,
    }


def _verify_source_observation(staging: Path, manifest: MemorySnapshotManifest) -> dict[str, Any]:
    try:
        return _source_observation(staging, manifest)
    except (OSError, ValueError, sqlite3.Error, MemoryBaselineError) as exc:
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_source_unverified") from exc


def _phase2_binding_observation(root: Path, rows: list[dict[str, Any]]) -> dict[str, int]:
    """Compare explicit ledger bindings with canonical durable host settlement.

    Missing or incomplete bindings stay unresolved. No replay or terminal
    classification is inferred for an unbound record. This does not discover
    all orphan operations or establish full projection reconciliation.
    """
    counts: Counter[str] = Counter()
    for row in rows:
        turn = row.get("host_turn_id")
        trace = row.get("host_trace_id")
        contract = row.get("host_request_contract_hash")
        if turn is None and trace is None and contract is None:
            counts["unbound"] += 1
            continue
        if not all(isinstance(value, str) and value for value in (turn, trace, contract, row.get("user_text_sha256"))):
            counts["incomplete_binding"] += 1
            continue
        result = resolve_durable_turn_settlement(
            root, daemon_request_id=row["request_id"], expected_user_text_sha256=row["user_text_sha256"],
        )
        binding = result.get("binding")
        if (result.get("valid") is not True or not isinstance(binding, dict)
                or binding.get("turn_id") != turn or binding.get("trace_id") != trace
                or result.get("request_contract_hash") != contract):
            counts["unverified_binding"] += 1
            continue
        state = result.get("settlement_state")
        if state not in ("awaiting_host_finalization", "host_finalization_in_progress",
                         "host_finalization_indeterminate", "accepted_final_committed",
                         "host_finalization_expired"):
            counts["unverified_binding"] += 1
            continue
        counts[str(state)] += 1
        if state == "accepted_final_committed" and result.get("daemon_projection_confirmed") is not True:
            counts["accepted_projection_unconfirmed"] += 1
    return dict(counts)


def _authority_inventory(registry: MemoryGenerationRegistry) -> dict[str, Any]:
    """Inventory actual local evidence; no invented settlement classifications.

    Phase-2 records may contain private content. Only hashes, counts and
    directory states leave this function, never text or continuation secrets.
    Neither a terminal admission nor a settled grant proves a semantic commit.
    """
    workspace = registry.workspace
    _, raw = _read_file(workspace, workspace / "daemon_chat_jobs.json", include_bytes=True)
    ledger = json.loads(raw)
    statuses: Counter[str] = Counter()
    for row in ledger["jobs"]:
        status = row.get("status")
        statuses[status if status in (
            "queued", "running", "completed", "failed", "execution_timeout", "cancelled",
            "recovered_after_restart", "host_finalization_expired", "host_finalization_rejected",
            "awaiting_host_finalization", "waiting_for_host_finalization",
        ) else "unknown"] += 1
    phase2: dict[str, list[list[str]]] = {}
    for state in ("pending", "claimed", "consumed", "expired"):
        directory = private_child(workspace, workspace / "chatgpt_host_bridge" / state, directory=True)
        entries: list[list[str]] = []
        if directory.exists():
            for path in sorted(directory.iterdir()):
                if path.suffix != ".json":
                    raise RestoreSnapshotEvidenceError("memory_restore_phase2_inventory_unverified")
                entry, _ = _read_file(workspace, path)
                entries.append([hashlib.sha256(path.name.encode("utf-8")).hexdigest(), entry.sha256])
        phase2[state] = entries
    background: dict[str, Any] = {}
    for kind in ("rest", "rest_maintenance", "memory_sync"):
        path = private_child(workspace, workspace / ("daemon_chat_jobs.background-" + kind + ".json"))
        if not path.exists():
            background[kind] = {"observed_state": "missing"}
            continue
        entry, body = _read_file(workspace, path, include_bytes=True)
        value = json.loads(body)
        if (not isinstance(value, dict) or value.get("schema_version") != "daemon_background_operation_authority/v1"
                or value.get("kind") != kind or type(value.get("generation")) is not int
                or value["generation"] < 1 or value.get("state") not in ("active", "revoked", "settled")):
            raise RestoreSnapshotEvidenceError("memory_restore_background_inventory_unverified")
        background[kind] = {"observed_state": value["state"], "generation": value["generation"],
                            "sha256": entry.sha256}
    from latka_jazn.config import JaznConfig
    config = JaznConfig(root=registry.root)
    memory_db = private_child(registry.memory_root, config.memory_tier_db_path)
    sync = (audit_closed_sync_database(memory_db) if memory_db.is_file()
            else {"scope": "local_sync_effects", "state": "missing", "remote_verified": False})
    return {"admission_status_counts": dict(statuses), "phase2_record_inventory": phase2,
            "phase2_binding_counts": _phase2_binding_observation(registry.root, ledger["jobs"]),
            "background_records": background, "local_sync_evidence": sync,
            "local_record_provenance": (audit_closed_record_provenance(memory_db) if memory_db.is_file()
                                        else {"state": "missing", "external_source_bytes_verified": False}),
            "local_rest_evidence": audit_closed_rest_effects(config, memory_root=registry.memory_root,
                                                              workspace=workspace),
            "phase2_bidirectional": audit_phase2_bindings(registry.root, workspace, ledger["jobs"]),
            "settlement_verified": False}


def _read_snapshot_anchor(con: sqlite3.Connection) -> tuple[object, ...]:
    try:
        return _read_anchor(con)
    except RestoreHistoryError as exc:
        raise RestoreSnapshotEvidenceError(str(exc)) from exc


def _persist_proof(path: Path, expected_claim: tuple[object, ...], raw: str, digest: str) -> None:
    try:
        require_safe_sqlite_write(path)
        uri = writable_sqlite_uri(path).removesuffix("?mode=rwc") + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as con:
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE")
            if _read_snapshot_anchor(con) != expected_claim:
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_anchor_conflict")
            existing = con.execute(
                "SELECT type FROM sqlite_schema WHERE name=?", (_TABLE,),
            ).fetchone()
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if existing is None:
                if version != 1:
                    raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_conflict")
                con.execute(
                    "CREATE TABLE " + _TABLE + " (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
                    "proof_json TEXT NOT NULL, proof_sha256 TEXT NOT NULL)"
                )
                con.execute("INSERT INTO " + _TABLE + " VALUES (1,?,?)", (raw, digest))
            elif existing[0] != "table":
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_conflict")
            if ([row[1] for row in con.execute("PRAGMA table_info(" + _TABLE + ")")] != list(_COLUMNS)
                    or con.execute("SELECT singleton,proof_json,proof_sha256 FROM " + _TABLE).fetchall()
                    != [(1, raw, digest)]):
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_conflict")
            if version == 1:
                con.execute("ALTER TABLE memory_restore_history_anchor ADD COLUMN snapshot_proof_sha256 TEXT")
                updated = con.execute(
                    "UPDATE memory_restore_history_anchor SET snapshot_proof_sha256=? WHERE singleton=1",
                    (digest,),
                )
                if updated.rowcount != 1:
                    raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_conflict")
                con.execute("PRAGMA user_version=2")
            if _read_snapshot_anchor(con) != expected_claim:
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_conflict")
            con.commit()
    except sqlite3.Error as exc:
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_proof_unverified") from exc


def verify_staged_restore_snapshot(
    root: Path, *, expected_lineage_id: str, expected_epoch: int, operation_id: str,
    anchor: RestoreHistoryAnchor, manifest: MemorySnapshotManifest, staging_root: Path,
    legacy_approval: LegacyEnrollmentApproval | None = None,
) -> RestoreSnapshotEvidence:
    """Verify bytes against the already independently claimed manifest.

    Store deterministic evidence in the existing anchor transaction. Exact
    retry re-reads both stores and staged bytes; a changed proof is denied.
    The local intent is not advanced; continuity and settlement remain open.
    """
    lineage, epoch, op = _identifier(expected_lineage_id), _epoch(expected_epoch), _identifier(operation_id)
    if epoch == 0:
        raise RestoreSnapshotEvidenceError("memory_restore_snapshot_intent_conflict")
    registry = MemoryGenerationRegistry(root)
    with registry._restore_transaction() as con:
        state = registry._state(con, lineage_id=lineage, minimum_epoch=epoch, legacy_approval=legacy_approval)
        pending = state.restore_intent
        if (pending is None or pending.stage != "FENCED" or pending.epoch != epoch
                or state.reserved_epoch != epoch or pending.operation_id != op):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_intent_conflict")
        # Freeze the manifest into the existing canonical wire format; the
        # caller's mutable identity mapping cannot be substituted mid-check.
        manifest = MemorySnapshotManifest.from_dict(json.loads(registry._canonical_json(manifest.to_dict())))
        if (manifest.snapshot_id != pending.source_snapshot_id
                or manifest.manifest_sha256() != pending.snapshot_manifest_sha256):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_manifest_conflict")
        path = _anchor_path(registry, anchor)
        staging = _staging_path(registry, staging_root, path)
        observation, baseline = _observe(registry, con, lineage, epoch)
        if observation.history_checkpoint_sha256 != pending.history_checkpoint_sha256:
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_history_conflict")
        fence = _match_fence(registry, con, pending, baseline)
        expected = (
            1, _identifier(anchor.anchor_id), lineage, str(registry.root),
            str(registry.memory_root), str(registry.workspace), epoch - 1,
            _reservation_digest(registry, con, lineage, epoch - 1),
            pending.history_checkpoint_sha256, op, pending.source_snapshot_id,
            pending.snapshot_manifest_sha256, "claimed", epoch, observation.reservations_sha256, fence,
        )
        # Reject unclaimed/stale anchors before any potentially expensive scan.
        with closing(sqlite3.connect(readonly_sqlite_uri(path), uri=True, timeout=5.0)) as external:
            external.execute("BEGIN")
            if _read_snapshot_anchor(external) != expected:
                raise RestoreSnapshotEvidenceError("memory_restore_snapshot_anchor_conflict")
        authority = _authority_inventory(registry)
        source = _verify_source_observation(staging, manifest)
        if _authority_inventory(registry) != authority:
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_authority_changed")
        current, current_baseline = _observe(registry, con, lineage, epoch)
        if current != observation or _match_fence(registry, con, pending, current_baseline) != fence:
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_history_conflict")
        if (_anchor_path(registry, anchor) != path or _staging_path(registry, staging, path) != staging
                or _verify_source_observation(staging, manifest) != source):
            raise RestoreSnapshotEvidenceError("memory_restore_snapshot_changed")
        raw, digest = registry._proof(pending, "source_snapshot", {
            "scope": "reviewed_manifest_plaintext_sqlite_staging",
            "anchor_id": anchor.anchor_id, "reservations_sha256": observation.reservations_sha256,
            "fence_sha256": fence, "source": source, "authority_inventory": authority,
            "history_continuity_verified": False, "reconciliation_complete": False,
            "publication_allowed": False,
        })
        _persist_proof(path, expected, raw, digest)
        return RestoreSnapshotEvidence(manifest.snapshot_id, manifest.manifest_sha256(), op, epoch,
                                       digest, len(source["files"]))
