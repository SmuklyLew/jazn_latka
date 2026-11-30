"""Read-only verification of historical Rest L2 effects, never recovery replay.

Use the same canonical receipt/intent/materialized-record verifier as normal
Rest recovery without constructing the writable Rest store. An accepted L2
receipt is not permission to create it again. Wake reports are derived
projections and their presence is not proof of completed semantic settlement.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
from typing import Any

from latka_jazn.config import JaznConfig
from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri
from latka_jazn.memory.rest_contracts import canonical_json, sha256_text
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.tools.memory_generation_baseline import _read_file


def _open_closed_database(path: Path) -> sqlite3.Connection:
    private_database_path(path.parent, path)
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("memory_restore_rest_sidecar_unverified")
    con = sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        return con
    except BaseException:
        con.close()
        raise


def audit_closed_rest_effects(config: JaznConfig, *, memory_root: Path, workspace: Path) -> dict[str, Any]:
    """Read both canonical stores under caller-owned offline fences.

    The caller must prevent external writers. Compare complete file bytes
    before and after the audit. Operational Rest outside MEMORY is observed,
    not independently approved by the existing MEMORY-only history anchor.
    """
    memory_path = private_database_path(memory_root, config.memory_tier_db_path)
    rest_path = config.rest_cycle_db_path
    if rest_path.is_relative_to(memory_root):
        rest_base, scope = memory_root, "memory"
    elif rest_path.is_relative_to(workspace):
        rest_base, scope = workspace, "workspace"
    else:
        return {"state": "rest_scope_unverified", "reconciliation_complete": False}
    private_database_path(rest_base, rest_path)
    if not rest_path.is_file() or not memory_path.is_file():
        return {"state": "missing_store", "rest_scope": scope, "reconciliation_complete": False}
    if rest_path == memory_path:
        raise ValueError("memory_restore_rest_store_alias")
    before = (_read_file(rest_base, rest_path)[0], _read_file(memory_root, memory_path)[0])
    counts: Counter[str] = Counter()
    evidence: list[dict[str, Any]] = []
    with closing(_open_closed_database(rest_path)) as rest, closing(_open_closed_database(memory_path)) as memory:
        rest.execute("BEGIN")
        memory.execute("BEGIN")
        rest_tables = {row[0] for row in rest.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        memory_tables = {row[0] for row in memory.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not {"rest_l2_intents", "rest_consolidation_decisions", "rest_episodes", "rest_cycles",
                "rest_wake_report_repairs", "rest_wake_reports", "dream_scenes",
                "dream_evaluations", "dream_source_links", "rest_replay_items"}.issubset(rest_tables) or not {
            "rest_l2_materializations", "rest_l2_intent_bindings", "memory_records",
        }.issubset(memory_tables):
            return {"state": "incomplete_schema", "rest_scope": scope, "reconciliation_complete": False}
        intents = {row[0] for row in rest.execute("SELECT scene_id FROM rest_l2_intents")}
        projected = {row["scene_id"]: row for row in rest.execute(
            """SELECT decision_id,scene_id,disposition,target_tier,automatic_l3_allowed,
               real_source_anchor_count,materialized_memory_id,reasons_json,decided_at_utc
               FROM rest_consolidation_decisions"""
        )}
        receipts = {row[0] for row in memory.execute("SELECT scene_id FROM rest_l2_materializations")}
        witnesses = {row[0] for row in memory.execute("SELECT scene_id FROM rest_l2_intent_bindings")}
        materialized_projections = {scene for scene, row in projected.items() if row["materialized_memory_id"] is not None}
        for scene in sorted(intents | receipts | witnesses | materialized_projections):
            outcome = "rest_l2_effect_unverified"
            decision_sha: str | None = None
            if scene not in intents:
                outcome = "orphan_or_legacy_rest_effect"
            else:
                try:
                    settled = RestCycleStore._verified_l2_receipt_from_connection(
                        rest, rest_path, config, scene, allow_terminal=True,
                        memory_reader=_open_closed_database,
                    )
                    if settled is None:
                        outcome = "rest_l2_receipt_missing"
                    else:
                        decision_sha = sha256_text(canonical_json(settled.to_dict()))
                        expected = (
                            settled.decision_id, settled.scene_id, settled.disposition.value,
                            settled.target_tier, 0, int(settled.real_source_anchor_count),
                            settled.materialized_memory_id, canonical_json(settled.reasons), settled.decided_at_utc,
                        )
                        if scene not in projected:
                            outcome = "rest_l2_commit_verified_projection_missing"
                        elif tuple(projected[scene]) != expected:
                            outcome = "rest_l2_projection_conflict"
                        else:
                            outcome = "rest_l2_commit_and_projection_verified"
                except (ValueError, TypeError, sqlite3.Error):
                    outcome = "rest_l2_effect_conflict"
            counts[outcome] += 1
            evidence.append({
                "scene_id_sha256": hashlib.sha256(scene.encode("utf-8")).hexdigest(),
                "decision_sha256": decision_sha, "outcome": outcome,
                "replay_policy": "never_replay_during_restore",
            })
        counts["active_rest_episodes"] = rest.execute(
            "SELECT COUNT(*) FROM rest_episodes WHERE status='active'"
        ).fetchone()[0]
        counts["running_rest_cycles"] = rest.execute(
            "SELECT COUNT(*) FROM rest_cycles WHERE status='running'"
        ).fetchone()[0]
        counts["wake_report_repairs"] = rest.execute("SELECT COUNT(*) FROM rest_wake_report_repairs").fetchone()[0]
        for report in rest.execute("SELECT report_json,report_sha256,validation_status FROM rest_wake_reports"):
            if sha256_text(report[0]) != report[1] or report[2] != "valid":
                counts["wake_report_unverified"] += 1
    if before != (_read_file(rest_base, rest_path)[0], _read_file(memory_root, memory_path)[0]):
        raise ValueError("memory_restore_rest_evidence_changed")
    return {
        "state": "observed", "rest_scope": scope, "rest_store_sha256": before[0].sha256,
        "memory_store_sha256": before[1].sha256, "counts": dict(counts), "effects": evidence,
        "reconciliation_complete": False, "publication_allowed": False,
    }
