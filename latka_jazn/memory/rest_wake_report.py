from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import sqlite3
import uuid

from latka_jazn.db.runtime_sqlite import connect_runtime_readonly
from latka_jazn.memory.rest_contracts import RestContinuityStatus, canonical_json, sha256_text
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.version import PACKAGE_VERSION_FULL, schema_version

SCHEMA_VERSION = schema_version("rest_wake_report")


class RestWakeReportBuilder:
    def __init__(self, store: RestCycleStore) -> None:
        self.store = store

    def build_and_persist(self, episode_id: str, *, generated_at_utc: str | None = None) -> dict[str, Any]:
        repair_id = self.store.wake_report_repair_id(episode_id)
        bundle = self.store.episode_bundle(episode_id)
        if not bundle:
            return self._empty(RestContinuityStatus.REST_NONE, "episode_not_found")
        integrity = self.store.validate()
        episode = bundle["episode"]
        cycles = bundle["cycles"]
        scenes = bundle["scenes"]
        evaluations = bundle["evaluations"]
        decisions = bundle["decisions"]
        unsettled_l2_intent_count = len(self.store.pending_l2_scene_ids(episode_id))
        if not integrity.get("ok"):
            continuity = RestContinuityStatus.REST_INTEGRITY_FAILED
        elif (episode.get("status") == "completed" and unsettled_l2_intent_count == 0
              and all(c.get("status") in {"completed", "skipped"} for c in cycles)):
            continuity = RestContinuityStatus.REST_VERIFIED
        else:
            continuity = RestContinuityStatus.REST_PARTIAL
        started_ns = int(episode.get("started_monotonic_ns") or 0)
        ended_ns = int(episode.get("ended_monotonic_ns") or 0)
        report = {
            "schema_version": SCHEMA_VERSION,
            "runtime_version": PACKAGE_VERSION_FULL,
            "rest_continuity_status": continuity.value,
            "episode_id": episode_id,
            "episode_status": episode.get("status"),
            "started_at_utc": episode.get("started_at_utc"),
            "ended_at_utc": episode.get("ended_at_utc"),
            "verified_process_elapsed_seconds": max(0.0, (ended_ns - started_ns) / 1_000_000_000) if ended_ns and started_ns else None,
            "verified_idle_window_seconds": (
                (max(0.0, (ended_ns - started_ns) / 1_000_000_000) + float(cycles[0].get("idle_seconds") or 0.0))
                if ended_ns and started_ns and cycles else None
            ),
            "cycle_count": len(cycles),
            "completed_cycle_count": sum(c.get("status") == "completed" for c in cycles),
            "failed_cycle_count": sum(c.get("status") == "failed" for c in cycles),
            "skipped_cycle_count": sum(c.get("status") == "skipped" for c in cycles),
            "replay_item_count": len(bundle["replay_items"]),
            "dream_scene_count": len(scenes),
            "evaluation_count": len(evaluations),
            "consolidation_decision_count": len(decisions),
            "materialized_l2_candidate_count": sum(bool(d.get("materialized_memory_id")) for d in decisions),
            "unsettled_l2_intent_count": unsettled_l2_intent_count,
            "simulation_kinds": sorted({str(s.get("simulation_kind")) for s in scenes}),
            "source_memory_ids": sorted({str(r.get("source_memory_id")) for r in bundle["replay_items"]}),
            "scene_hashes": [str(s.get("content_sha256")) for s in scenes],
            "integrity": integrity,
            "truth_boundary": (
                "This report proves only recorded runtime rest computation. Dream scenes are simulated internal content, "
                "not observed events, biological dreams, or factual memories."
            ),
        }
        generated = generated_at_utc or datetime.now(timezone.utc).isoformat()
        report_id = uuid.uuid4().hex
        digest = self.store.save_wake_report(
            report_id=report_id,
            episode_id=episode_id,
            generated_at_utc=generated,
            report=report,
            validation_status="valid" if continuity is not RestContinuityStatus.REST_INTEGRITY_FAILED else "invalid",
            expected_repair_id=repair_id,
        )
        return {**report, "report_id": report_id, "report_sha256": digest, "generated_at_utc": generated}

    def load_latest_verified(self) -> dict[str, Any]:
        row = self.store.latest_wake_report_row()
        if not row:
            return self._empty(RestContinuityStatus.REST_NONE, "report_missing")
        if row.get("repair_id") is not None:
            return self._empty(RestContinuityStatus.REST_PARTIAL, "report_repair_pending")
        try:
            report = json.loads(str(row["report_json"]))
        except (TypeError, ValueError, json.JSONDecodeError):
            return self._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, "report_json_invalid")
        digest = sha256_text(canonical_json(report))
        if digest != str(row["report_sha256"]) or row.get("validation_status") != "valid":
            return self._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, "report_hash_or_validation_failed")
        return {**report, "report_id": row["report_id"], "report_sha256": digest, "generated_at_utc": row["generated_at_utc"]}

    @staticmethod
    def bounded_context(report: dict[str, Any]) -> dict[str, Any]:
        return {
            "rest_continuity_status": report.get("rest_continuity_status", RestContinuityStatus.REST_NONE.value),
            "episode_id": report.get("episode_id"),
            "cycle_count": int(report.get("cycle_count") or 0),
            "dream_scene_count": int(report.get("dream_scene_count") or 0),
            "materialized_l2_candidate_count": int(report.get("materialized_l2_candidate_count") or 0),
            # Older reports lack this evidence; do not turn absence into zero.
            "unsettled_l2_intent_count": report.get("unsettled_l2_intent_count"),
            "verified_process_elapsed_seconds": report.get("verified_process_elapsed_seconds"),
            "verified_idle_window_seconds": report.get("verified_idle_window_seconds"),
            "report_sha256": report.get("report_sha256"),
            "truth_boundary": report.get("truth_boundary"),
        }

    @staticmethod
    def _empty(status: RestContinuityStatus, reason: str) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "runtime_version": PACKAGE_VERSION_FULL,
            "rest_continuity_status": status.value,
            "reason": reason,
            "cycle_count": 0,
            "dream_scene_count": 0,
            "truth_boundary": "No verified rest activity may be claimed without a valid persisted report.",
        }


def load_latest_rest_wake_report(path: str | Path) -> dict[str, Any]:
    """Read the latest report without creating or mutating the rest database."""
    target = Path(path).expanduser().resolve()
    if not target.is_file():
        return RestWakeReportBuilder._empty(RestContinuityStatus.REST_NONE, "rest_store_missing")
    try:
        con = connect_runtime_readonly(target)
        try:
            tables = {str(row[0]) for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if "rest_wake_reports" not in tables:
                return RestWakeReportBuilder._empty(RestContinuityStatus.REST_NONE, "rest_report_table_missing")
            integrity = str(con.execute("PRAGMA quick_check").fetchone()[0])
            if integrity != "ok":
                return RestWakeReportBuilder._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, f"rest_store_integrity={integrity}")
            if "rest_wake_report_repairs" in tables:
                row = con.execute(
                    """SELECT r.*,q.repair_id FROM rest_episodes e
                       LEFT JOIN rest_wake_reports r ON r.episode_id=e.episode_id
                       LEFT JOIN rest_wake_report_repairs q ON q.episode_id=e.episode_id
                       WHERE r.episode_id IS NOT NULL OR q.episode_id IS NOT NULL
                       ORDER BY e.rowid DESC LIMIT 1""",
                ).fetchone()
                if row is not None and row["repair_id"] is not None:
                    return RestWakeReportBuilder._empty(RestContinuityStatus.REST_PARTIAL, "report_repair_pending")
            else:
                # Read-only compatibility: older stores have no repair table.
                row = con.execute("SELECT * FROM rest_wake_reports ORDER BY generated_at_utc DESC,rowid DESC LIMIT 1").fetchone()
        finally:
            con.close()
    except (sqlite3.DatabaseError, OSError) as exc:
        return RestWakeReportBuilder._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, f"{type(exc).__name__}: {exc}")
    if row is None:
        return RestWakeReportBuilder._empty(RestContinuityStatus.REST_NONE, "report_missing")
    try:
        report = json.loads(str(row["report_json"]))
    except (TypeError, ValueError, json.JSONDecodeError):
        return RestWakeReportBuilder._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, "report_json_invalid")
    digest = sha256_text(canonical_json(report))
    if digest != str(row["report_sha256"]) or str(row["validation_status"]) != "valid":
        return RestWakeReportBuilder._empty(RestContinuityStatus.REST_INTEGRITY_FAILED, "report_hash_or_validation_failed")
    return {**report, "report_id": row["report_id"], "report_sha256": digest, "generated_at_utc": row["generated_at_utc"]}
