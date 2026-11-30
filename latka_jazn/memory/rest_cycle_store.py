from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterator, TYPE_CHECKING
import json
import sqlite3

from latka_jazn.core.background_execution_authority import check_rest_execution_scope, check_rest_record_scope
from latka_jazn.core.dedicated_private_context import dedicated_context_enabled
from latka_jazn.db.semantic_sqlite import semantic_sqlite_transaction
from latka_jazn.db.runtime_sqlite import connect_runtime_readonly, connect_runtime_writable, runtime_sqlite_write_guard
import threading
import uuid

from latka_jazn.memory.rest_contracts import (
    DreamScene, DreamEvaluation, RestReplayItem, RestConsolidationDecision,
    canonical_json, sha256_text, decode_rest_l2_decision,
)
from latka_jazn.version import PACKAGE_VERSION_FULL, schema_version

if TYPE_CHECKING:
    from latka_jazn.config import JaznConfig

SCHEMA_VERSION = schema_version("rest_cycle_store")

SCHEMA_SQL = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS rest_meta(
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rest_episodes(
  episode_id TEXT PRIMARY KEY,
  status TEXT NOT NULL CHECK(status IN ('active','completed','interrupted','failed')),
  trigger TEXT NOT NULL,
  runtime_version TEXT NOT NULL,
  continuity_mode TEXT NOT NULL,
  continuity_claim_allowed INTEGER NOT NULL,
  shadow_mode INTEGER NOT NULL,
  started_at_utc TEXT NOT NULL,
  ended_at_utc TEXT,
  started_monotonic_ns INTEGER NOT NULL,
  ended_monotonic_ns INTEGER,
  cycle_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_rest_single_active_episode
  ON rest_episodes(status) WHERE status='active';
CREATE TABLE IF NOT EXISTS rest_cycles(
  cycle_id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL,
  ordinal INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('running','completed','skipped','failed')),
  idle_seconds REAL NOT NULL,
  started_at_utc TEXT NOT NULL,
  ended_at_utc TEXT,
  started_monotonic_ns INTEGER NOT NULL,
  ended_monotonic_ns INTEGER,
  phase_reached INTEGER NOT NULL DEFAULT 0,
  model_status TEXT,
  error TEXT,
  payload_sha256 TEXT,
  UNIQUE(episode_id,ordinal),
  FOREIGN KEY(episode_id) REFERENCES rest_episodes(episode_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_rest_cycles_episode ON rest_cycles(episode_id,ordinal);
CREATE TABLE IF NOT EXISTS rest_replay_items(
  cycle_id TEXT NOT NULL,
  source_memory_id TEXT NOT NULL,
  source_tier TEXT NOT NULL,
  kind TEXT NOT NULL,
  truth_status TEXT NOT NULL,
  content_sha256 TEXT NOT NULL,
  domain TEXT NOT NULL,
  score REAL NOT NULL CHECK(score BETWEEN 0.0 AND 1.0),
  provenance_json TEXT NOT NULL,
  selected_at_utc TEXT NOT NULL,
  PRIMARY KEY(cycle_id,source_memory_id),
  FOREIGN KEY(cycle_id) REFERENCES rest_cycles(cycle_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_rest_replay_memory ON rest_replay_items(source_memory_id,selected_at_utc DESC);
CREATE TABLE IF NOT EXISTS dream_scenes(
  scene_id TEXT PRIMARY KEY,
  cycle_id TEXT NOT NULL UNIQUE,
  simulation_kind TEXT NOT NULL CHECK(simulation_kind IN ('simulated_internal','counterfactual','rehearsal','associative')),
  content TEXT NOT NULL,
  content_sha256 TEXT NOT NULL,
  generator_provider TEXT NOT NULL,
  generator_model TEXT NOT NULL,
  generator_status TEXT NOT NULL,
  created_at_utc TEXT NOT NULL,
  factual_claim_allowed INTEGER NOT NULL DEFAULT 0 CHECK(factual_claim_allowed=0),
  FOREIGN KEY(cycle_id) REFERENCES rest_cycles(cycle_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS dream_source_links(
  scene_id TEXT NOT NULL,
  source_memory_id TEXT NOT NULL,
  source_content_sha256 TEXT NOT NULL,
  relation TEXT NOT NULL,
  PRIMARY KEY(scene_id,source_memory_id),
  FOREIGN KEY(scene_id) REFERENCES dream_scenes(scene_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS dream_evaluations(
  evaluation_id TEXT PRIMARY KEY,
  scene_id TEXT NOT NULL UNIQUE,
  groundedness REAL NOT NULL,
  source_consistency REAL NOT NULL,
  novelty REAL NOT NULL,
  utility REAL NOT NULL,
  uncertainty REAL NOT NULL,
  self_reference_risk REAL NOT NULL,
  real_source_anchor_count INTEGER NOT NULL,
  recommended_disposition TEXT NOT NULL,
  reasons_json TEXT NOT NULL,
  created_at_utc TEXT NOT NULL,
  FOREIGN KEY(scene_id) REFERENCES dream_scenes(scene_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS rest_consolidation_decisions(
  decision_id TEXT PRIMARY KEY,
  scene_id TEXT NOT NULL UNIQUE,
  disposition TEXT NOT NULL,
  target_tier TEXT,
  automatic_l3_allowed INTEGER NOT NULL DEFAULT 0 CHECK(automatic_l3_allowed=0),
  real_source_anchor_count INTEGER NOT NULL,
  materialized_memory_id TEXT,
  reasons_json TEXT NOT NULL,
  decided_at_utc TEXT NOT NULL,
  FOREIGN KEY(scene_id) REFERENCES dream_scenes(scene_id) ON DELETE CASCADE
);
-- Intent is committed before the independent memory-tier transaction.
-- Do not duplicate source text or reconstruct missing replay fields.
CREATE TABLE IF NOT EXISTS rest_l2_intents(
  scene_id TEXT PRIMARY KEY REFERENCES dream_scenes(scene_id) ON DELETE CASCADE,
  binding_sha256 TEXT NOT NULL CHECK(length(binding_sha256)=64),
  projection_sha256 TEXT NOT NULL CHECK(length(projection_sha256)=64),
  planned_decision_json TEXT NOT NULL,
  intent_sha256 TEXT NOT NULL UNIQUE CHECK(length(intent_sha256)=64)
);
-- Durable obligation: a historical decision or terminalization may have
-- committed even if the derived report has not yet been published.
CREATE TABLE IF NOT EXISTS rest_wake_report_repairs(
  episode_id TEXT PRIMARY KEY REFERENCES rest_episodes(episode_id) ON DELETE CASCADE,
  repair_id TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS rest_wake_reports(
  report_id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL UNIQUE,
  generated_at_utc TEXT NOT NULL,
  report_json TEXT NOT NULL,
  report_sha256 TEXT NOT NULL,
  validation_status TEXT NOT NULL CHECK(validation_status IN ('valid','invalid')),
  FOREIGN KEY(episode_id) REFERENCES rest_episodes(episode_id) ON DELETE CASCADE
);
"""


class RestCycleStore:
    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 30_000, synchronous: str = "FULL") -> None:
        check_rest_record_scope()
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.busy_timeout_ms = max(1000, int(busy_timeout_ms))
        self.con = connect_runtime_writable(
            self.path,
            timeout_ms=self.busy_timeout_ms,
            synchronous=synchronous,
            isolation_level=None,
            check_same_thread=False,
        )
        try:
            with runtime_sqlite_write_guard(self.path, timeout_ms=self.busy_timeout_ms):
                with semantic_sqlite_transaction(self.con, schema=SCHEMA_SQL, resource_path=self.path):
                    self.con.execute("INSERT OR REPLACE INTO rest_meta(key,value) VALUES('schema_version',?)", (SCHEMA_VERSION,))
                    self.con.execute("INSERT OR REPLACE INTO rest_meta(key,value) VALUES('runtime_version',?)", (PACKAGE_VERSION_FULL,))
                    self.con.execute(
                        "INSERT OR REPLACE INTO rest_meta(key,value) VALUES('truth_boundary',?)",
                        ("Synthetic rest content is isolated from factual memory and cannot auto-promote to L3.",),
                    )
        except BaseException:
            self.con.close()
            raise

    @contextmanager
    def transaction(self, *, recovery_scene_id: str | None = None) -> Iterator[None]:
        check_rest_record_scope(recovery_scene_id)
        with self._lock, runtime_sqlite_write_guard(self.path, timeout_ms=self.busy_timeout_ms):
            if self.con.in_transaction:
                raise RuntimeError("nested rest-cycle transactions are forbidden")
            with semantic_sqlite_transaction(self.con, resource_path=self.path):
                yield

    def close(self) -> None:
        with runtime_sqlite_write_guard(self.path, timeout_ms=self.busy_timeout_ms):
            self.con.close()

    def __enter__(self) -> "RestCycleStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def active_episode(self) -> dict[str, Any] | None:
        row = self.con.execute("SELECT * FROM rest_episodes WHERE status='active' ORDER BY started_at_utc DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def start_episode(
        self,
        *,
        trigger: str,
        continuity_mode: str,
        continuity_claim_allowed: bool,
        shadow_mode: bool,
        started_at_utc: str,
        started_monotonic_ns: int,
    ) -> str:
        existing = self.active_episode()
        if existing:
            return str(existing["episode_id"])
        episode_id = uuid.uuid4().hex
        with self.transaction():
            self.con.execute(
                """INSERT INTO rest_episodes(
                   episode_id,status,trigger,runtime_version,continuity_mode,continuity_claim_allowed,shadow_mode,
                   started_at_utc,started_monotonic_ns) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    episode_id,
                    "active",
                    trigger,
                    PACKAGE_VERSION_FULL,
                    continuity_mode,
                    int(bool(continuity_claim_allowed)),
                    int(bool(shadow_mode)),
                    started_at_utc,
                    int(started_monotonic_ns),
                ),
            )
        return episode_id

    def finish_episode(
        self,
        episode_id: str,
        *,
        status: str,
        ended_at_utc: str,
        ended_monotonic_ns: int,
        error: str | None = None,
    ) -> None:
        if status not in {"completed", "interrupted", "failed"}:
            raise ValueError("invalid terminal rest episode status")
        with self.transaction():
            cursor = self.con.execute(
                """UPDATE rest_episodes SET status=?,ended_at_utc=?,ended_monotonic_ns=?,last_error=?
                   WHERE episode_id=? AND status='active'""",
                (status, ended_at_utc, int(ended_monotonic_ns), error, episode_id),
            )
            if cursor.rowcount == 1:
                self._require_wake_report_repair(episode_id)

    def recover_open_episode(
        self, *, ended_at_utc: str, ended_monotonic_ns: int,
        reason: str = "daemon_restart_or_unclean_rest_shutdown",
    ) -> str | None:
        # Recovery is terminal metadata only, never replays a cycle or
        # materializes a scene. Preserve already committed phases and payloads.
        with self.transaction():
            active = self.active_episode()
            if not active:
                return None
            episode_id = str(active["episode_id"])
            self.con.execute(
                """UPDATE rest_cycles SET status='failed',ended_at_utc=?,ended_monotonic_ns=?,error=?
                   WHERE episode_id=? AND status='running'""",
                (ended_at_utc, int(ended_monotonic_ns), reason, episode_id),
            )
            self.con.execute(
                """UPDATE rest_episodes SET status='interrupted',ended_at_utc=?,ended_monotonic_ns=?,
                   last_error=?,cycle_count=(SELECT COUNT(*) FROM rest_cycles WHERE episode_id=?)
                   WHERE episode_id=? AND status='active'""",
                (ended_at_utc, int(ended_monotonic_ns), reason, episode_id, episode_id),
            )
            self._require_wake_report_repair(episode_id)
            return episode_id

    def next_cycle_ordinal(self, episode_id: str) -> int:
        row = self.con.execute("SELECT COALESCE(MAX(ordinal),0)+1 FROM rest_cycles WHERE episode_id=?", (episode_id,)).fetchone()
        return int(row[0])

    def begin_cycle(
        self,
        *,
        episode_id: str,
        ordinal: int,
        idle_seconds: float,
        started_at_utc: str,
        started_monotonic_ns: int,
    ) -> str:
        cycle_id = sha256_text(f"{episode_id}|{ordinal}")
        with self.transaction():
            self.con.execute(
                """INSERT INTO rest_cycles(
                   cycle_id,episode_id,ordinal,status,idle_seconds,started_at_utc,started_monotonic_ns)
                   VALUES(?,?,?,?,?,?,?)""",
                (cycle_id, episode_id, int(ordinal), "running", float(idle_seconds), started_at_utc, int(started_monotonic_ns)),
            )
        return cycle_id

    def update_cycle_phase(self, cycle_id: str, phase_reached: int, *, model_status: str | None = None) -> None:
        with self.transaction():
            self.con.execute(
                "UPDATE rest_cycles SET phase_reached=MAX(phase_reached,?),model_status=COALESCE(?,model_status) WHERE cycle_id=?",
                (int(phase_reached), model_status, cycle_id),
            )

    def finish_cycle(
        self,
        cycle_id: str,
        *,
        status: str,
        ended_at_utc: str,
        ended_monotonic_ns: int,
        phase_reached: int,
        model_status: str | None,
        error: str | None,
        payload: dict[str, Any],
    ) -> None:
        if status not in {"completed", "skipped", "failed"}:
            raise ValueError("invalid terminal rest cycle status")
        digest = sha256_text(canonical_json(payload))
        with self.transaction():
            self.con.execute(
                """UPDATE rest_cycles SET status=?,ended_at_utc=?,ended_monotonic_ns=?,phase_reached=?,
                   model_status=?,error=?,payload_sha256=? WHERE cycle_id=?""",
                (status, ended_at_utc, int(ended_monotonic_ns), int(phase_reached), model_status, error, digest, cycle_id),
            )
            self.con.execute(
                "UPDATE rest_episodes SET cycle_count=(SELECT COUNT(*) FROM rest_cycles WHERE episode_id=rest_episodes.episode_id) "
                "WHERE episode_id=(SELECT episode_id FROM rest_cycles WHERE cycle_id=?)",
                (cycle_id,),
            )

    def add_replay_item(self, cycle_id: str, item: Any, *, selected_at_utc: str) -> None:
        with self.transaction():
            self.con.execute(
                """INSERT OR REPLACE INTO rest_replay_items(
                   cycle_id,source_memory_id,source_tier,kind,truth_status,content_sha256,domain,score,provenance_json,selected_at_utc)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    cycle_id,
                    item.source_memory_id,
                    item.source_tier,
                    item.kind,
                    item.truth_status,
                    item.content_sha256,
                    item.domain,
                    float(item.score),
                    canonical_json(item.provenance),
                    selected_at_utc,
                ),
            )

    def recent_replay_memory_ids(self, *, limit_cycles: int = 4) -> set[str]:
        rows = self.con.execute(
            """SELECT DISTINCT source_memory_id FROM rest_replay_items WHERE cycle_id IN (
               SELECT cycle_id FROM rest_cycles ORDER BY started_at_utc DESC LIMIT ?)
            """,
            (max(1, int(limit_cycles)),),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def add_scene(self, scene: Any, replay_items: list[Any]) -> None:
        with self.transaction():
            self.con.execute(
                """INSERT INTO dream_scenes(
                   scene_id,cycle_id,simulation_kind,content,content_sha256,generator_provider,generator_model,
                   generator_status,created_at_utc,factual_claim_allowed) VALUES(?,?,?,?,?,?,?,?,?,0)""",
                (
                    scene.scene_id,
                    scene.cycle_id,
                    scene.simulation_kind.value,
                    scene.content,
                    scene.content_sha256,
                    scene.generator_provider,
                    scene.generator_model,
                    scene.generator_status,
                    scene.created_at_utc,
                ),
            )
            for item in replay_items:
                self.con.execute(
                    """INSERT INTO dream_source_links(scene_id,source_memory_id,source_content_sha256,relation)
                       VALUES(?,?,?,?)""",
                    (scene.scene_id, item.source_memory_id, item.content_sha256, "replay_source"),
                )

    def add_evaluation(self, evaluation: Any) -> None:
        with self.transaction():
            self.con.execute(
                """INSERT INTO dream_evaluations(
                   evaluation_id,scene_id,groundedness,source_consistency,novelty,utility,uncertainty,
                   self_reference_risk,real_source_anchor_count,recommended_disposition,reasons_json,created_at_utc)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    evaluation.evaluation_id,
                    evaluation.scene_id,
                    float(evaluation.groundedness),
                    float(evaluation.source_consistency),
                    float(evaluation.novelty),
                    float(evaluation.utility),
                    float(evaluation.uncertainty),
                    float(evaluation.self_reference_risk),
                    int(evaluation.real_source_anchor_count),
                    evaluation.recommended_disposition.value,
                    canonical_json(evaluation.reasons),
                    evaluation.created_at_utc,
                ),
            )

    def _l2_projection(self, scene_id: str, *, allow_terminal: bool = False) -> dict[str, Any]:
        return self._l2_projection_from_connection(self.con, scene_id, allow_terminal=allow_terminal)

    @staticmethod
    def _l2_projection_from_connection(con: sqlite3.Connection, scene_id: str, *, allow_terminal: bool = False) -> dict[str, Any]:
        scene = con.execute("SELECT * FROM dream_scenes WHERE scene_id=?", (scene_id,)).fetchone()
        evaluation = con.execute("SELECT * FROM dream_evaluations WHERE scene_id=?", (scene_id,)).fetchone()
        if scene is None or evaluation is None:
            raise ValueError("rest_l2_projection_missing")
        cycle = con.execute(
            """SELECT c.cycle_id,c.episode_id,c.status,e.status,e.shadow_mode
               FROM rest_cycles c JOIN rest_episodes e ON e.episode_id=c.episode_id
               WHERE c.cycle_id=?""", (scene["cycle_id"],),
        ).fetchone()
        if cycle is None or cycle[4] != 0:
            raise ValueError("rest_l2_projection_episode_not_eligible")
        if cycle[3] != "active" and not (
            allow_terminal and cycle[3] in {"completed", "interrupted", "failed"}
        ):
            raise ValueError("rest_l2_projection_episode_not_active")
        replay = [dict(row) for row in con.execute(
            "SELECT * FROM rest_replay_items WHERE cycle_id=? ORDER BY source_memory_id", (scene["cycle_id"],),
        )]
        links = [dict(row) for row in con.execute(
            "SELECT * FROM dream_source_links WHERE scene_id=? ORDER BY source_memory_id", (scene_id,),
        )]
        # Cycle status may move from running to failed before recovery; bind its
        # identity, not mutable lifecycle metadata.
        return {"episode_id": str(cycle[1]), "scene": dict(scene),
                "evaluation": dict(evaluation), "replay": replay, "links": links}

    @staticmethod
    def _intent_digest(scene_id: str, binding: str, projection: str, planned: str) -> str:
        return sha256_text(canonical_json({
            "contract": "rest_l2_intent/v1", "scene_id": scene_id,
            "binding_sha256": binding, "projection_sha256": projection,
            "planned_decision_json": planned,
        }))

    def prepare_l2_intent(
        self, scene: DreamScene, evaluation: DreamEvaluation, replay_items: list[RestReplayItem],
        decision: RestConsolidationDecision, binding: str,
    ) -> tuple[RestConsolidationDecision, str, bool]:
        check_rest_execution_scope()
        if (scene.scene_id != evaluation.scene_id or scene.scene_id != decision.scene_id
                or tuple(item.source_memory_id for item in replay_items) != scene.source_memory_ids
                or len(set(scene.source_memory_ids)) != len(replay_items)
                or decision.materialized_memory_id is not None):
            raise ValueError("rest_l2_intent_inputs_mismatch")
        raw = canonical_json(decision.to_dict())
        decode_rest_l2_decision(raw)
        with self.transaction():
            projection = self._l2_projection(scene.scene_id)
            if self.con.execute(
                "SELECT status FROM rest_cycles WHERE cycle_id=?", (scene.cycle_id,),
            ).fetchone()[0] != "running":
                raise ValueError("rest_l2_intent_cycle_not_running")
            expected_scene = scene.to_dict()
            for field in ("schema_version", "truth_boundary", "source_memory_ids"):
                expected_scene.pop(field)
            expected_scene["factual_claim_allowed"] = 0
            expected_evaluation = evaluation.to_dict()
            for field in ("schema_version", "truth_boundary"):
                expected_evaluation.pop(field)
            expected_evaluation["reasons_json"] = canonical_json(expected_evaluation.pop("reasons"))
            for field in ("groundedness", "source_consistency", "novelty", "utility", "uncertainty", "self_reference_risk"):
                expected_evaluation[field] = float(expected_evaluation[field])
            ordered = sorted(replay_items, key=lambda item: item.source_memory_id)
            expected_replay = [{
                "cycle_id": scene.cycle_id, "source_memory_id": item.source_memory_id,
                "source_tier": item.source_tier, "kind": item.kind, "truth_status": item.truth_status,
                "content_sha256": item.content_sha256, "domain": item.domain, "score": float(item.score),
                "provenance_json": canonical_json(item.provenance),
            } for item in ordered]
            expected_links = [{
                "scene_id": scene.scene_id, "source_memory_id": item.source_memory_id,
                "source_content_sha256": item.content_sha256, "relation": "replay_source",
            } for item in ordered]
            if (projection["scene"] != expected_scene or projection["evaluation"] != expected_evaluation
                    or [{k: v for k, v in row.items() if k != "selected_at_utc"}
                        for row in projection["replay"]] != expected_replay
                    or projection["links"] != expected_links):
                raise ValueError("rest_l2_intent_projection_mismatch")
            projection_digest = sha256_text(canonical_json(projection))
            old = self.con.execute(
                "SELECT * FROM rest_l2_intents WHERE scene_id=?", (scene.scene_id,),
            ).fetchone()
            if old is not None:
                previous_raw = str(old["planned_decision_json"])
                previous = decode_rest_l2_decision(previous_raw)
                digest = self._intent_digest(scene.scene_id, binding, projection_digest, previous_raw)
                if (old["binding_sha256"] != binding or old["projection_sha256"] != projection_digest
                        or old["intent_sha256"] != digest or previous.materialized_memory_id is not None
                        or replace(decision, decision_id=previous.decision_id,
                                   decided_at_utc=previous.decided_at_utc,
                                   schema_version=previous.schema_version) != previous):
                    raise ValueError("rest_l2_intent_conflict")
                return previous, digest, False
            if self.con.execute(
                "SELECT 1 FROM rest_consolidation_decisions WHERE scene_id=?", (scene.scene_id,),
            ).fetchone() is not None:
                raise ValueError("rest_l2_intent_already_projected")
            digest = self._intent_digest(scene.scene_id, binding, projection_digest, raw)
            self.con.execute(
                """INSERT INTO rest_l2_intents(scene_id,binding_sha256,projection_sha256,
                   planned_decision_json,intent_sha256) VALUES(?,?,?,?,?)""",
                (scene.scene_id, binding, projection_digest, raw, digest),
            )
            return decision, digest, True

    def pending_l2_scene_ids(self, episode_id: str | None = None) -> list[str]:
        return [str(row[0]) for row in self.con.execute(
            """SELECT i.scene_id FROM rest_l2_intents i
               JOIN dream_scenes s ON s.scene_id=i.scene_id
               JOIN rest_cycles c ON c.cycle_id=s.cycle_id
               JOIN rest_episodes e ON e.episode_id=c.episode_id
               LEFT JOIN rest_consolidation_decisions d ON d.scene_id=i.scene_id
               WHERE (? IS NULL OR c.episode_id=?) AND d.scene_id IS NULL
               ORDER BY e.rowid,c.ordinal""", (episode_id, episode_id),
        )]

    def _verified_l2_receipt(
        self, config: JaznConfig, scene_id: str, *, allow_terminal: bool = False,
    ) -> RestConsolidationDecision | None:
        return self._verified_l2_receipt_from_connection(
            self.con, self.path, config, scene_id, allow_terminal=allow_terminal,
        )

    @classmethod
    def _verified_l2_receipt_from_connection(
        cls, con: sqlite3.Connection, path: Path, config: JaznConfig, scene_id: str, *,
        allow_terminal: bool = False,
        memory_reader: Callable[[Path], sqlite3.Connection] | None = None,
    ) -> RestConsolidationDecision | None:
        """Shared canonical read evidence; caller owns a consistent transaction."""
        if not con.in_transaction:
            raise RuntimeError("rest_l2_projection_requires_transaction")
        if path != config.rest_cycle_db_path.resolve():
            raise ValueError("rest_l2_recovery_store_path_mismatch")
        if dedicated_context_enabled() and not config.memory_availability.persistent_memory_enabled:
            raise PermissionError("persistent_memory_disabled_no_materialization")
        projection = cls._l2_projection_from_connection(con, scene_id, allow_terminal=allow_terminal)
        intent = con.execute(
            "SELECT * FROM rest_l2_intents WHERE scene_id=?", (scene_id,),
        ).fetchone()
        if intent is None:
            raise ValueError("rest_l2_recovery_intent_missing")
        binding = str(intent["binding_sha256"])
        projection_digest = sha256_text(canonical_json(projection))
        raw = str(intent["planned_decision_json"])
        digest = cls._intent_digest(scene_id, binding, projection_digest, raw)
        planned = decode_rest_l2_decision(raw)
        if (intent["projection_sha256"] != projection_digest or intent["intent_sha256"] != digest
                or planned.scene_id != scene_id or planned.materialized_memory_id is not None):
            raise ValueError("rest_l2_recovery_intent_invalid")
        # No writable open or schema bootstrap of MEMORY in recovery.
        memory_path = config.memory_tier_db_path
        if memory_path.resolve() == path:
            raise ValueError("rest_l2_recovery_memory_path_mismatch")
        if not memory_path.is_file():
            return None
        with closing((memory_reader or connect_runtime_readonly)(memory_path)) as memory:
            memory.execute("BEGIN")
            tables = {str(row[0]) for row in memory.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if "rest_l2_materializations" not in tables:
                return None
            receipt = memory.execute(
                "SELECT * FROM rest_l2_materializations WHERE scene_id=?", (scene_id,),
            ).fetchone()
            if receipt is None:
                return None
            if "rest_l2_intent_bindings" not in tables:
                raise ValueError("rest_l2_recovery_witness_missing")
            witness = memory.execute(
                "SELECT intent_sha256 FROM rest_l2_intent_bindings WHERE scene_id=?", (scene_id,),
            ).fetchone()
            if witness is None or witness[0] != digest or receipt["binding_sha256"] != binding:
                raise ValueError("rest_l2_recovery_witness_mismatch")
            settled_raw = str(receipt["decision_json"])
            if sha256_text(settled_raw) != receipt["decision_sha256"]:
                raise ValueError("rest_l2_recovery_receipt_invalid")
            settled = decode_rest_l2_decision(settled_raw)
            if (not settled.materialized_memory_id
                    or replace(planned, materialized_memory_id=settled.materialized_memory_id) != settled):
                raise ValueError("rest_l2_recovery_receipt_invalid")
            # Conservative: absence/changes of the target record require
            # operator reconciliation; never recreate expired/deleted L2.
            persisted = memory.execute(
                """SELECT tier,truth_status,domain,mode,content,content_sha256,active
                   FROM memory_records WHERE memory_id=?""", (settled.materialized_memory_id,),
            ).fetchone()
            if (persisted is None or tuple(persisted) != (
                "short_term", "inferred", "rest_reflection", "rest_internal_simulation",
                projection["scene"]["content"], projection["scene"]["content_sha256"], 1,
            )):
                raise ValueError("rest_l2_recovery_record_unverified")
        # The read snapshot is closed before the fenced Rest COMMIT.
        # The receipt is immutable in normal execution; snapshot/restore
        # coordination is a distinct, still-open acceptance obligation.
        return settled

    def recover_l2_projection(self, config: JaznConfig, scene_id: str) -> bool:
        """Project one proven historical COMMIT, never invoke the materializer."""
        check_rest_record_scope(scene_id)
        with self.transaction(recovery_scene_id=scene_id):
            settled = self._verified_l2_receipt(config, scene_id, allow_terminal=True)
            if settled is None:
                return False
            exists = self.con.execute(
                "SELECT 1 FROM rest_consolidation_decisions WHERE scene_id=?", (scene_id,),
            ).fetchone()
            self._insert_consolidation_decision(settled)
            # Do not change historical episode/cycle terminal metadata. Only
            # invalidate the associated derived report on a new projection.
            if exists is None:
                episode = self.con.execute(
                    """SELECT e.episode_id,e.status FROM dream_scenes s
                       JOIN rest_cycles c ON c.cycle_id=s.cycle_id
                       JOIN rest_episodes e ON e.episode_id=c.episode_id
                       WHERE s.scene_id=?""", (scene_id,),
                ).fetchone()
                if episode is None:
                    raise ValueError("rest_l2_recovery_episode_missing")
                if episode["status"] != "active":
                    self._require_wake_report_repair(str(episode["episode_id"]))
            return True

    def project_l2_decision(self, config: JaznConfig, decision: RestConsolidationDecision) -> None:
        """Normal execution uses the same durable proof as recovery."""
        check_rest_execution_scope()
        with self.transaction():
            settled = self._verified_l2_receipt(config, decision.scene_id)
            if settled is None or settled != decision:
                raise ValueError("rest_l2_projection_receipt_mismatch")
            self._insert_consolidation_decision(settled)

    def add_consolidation_decision(self, decision: Any) -> None:
        with self.transaction():
            if self.con.execute(
                "SELECT 1 FROM rest_l2_intents WHERE scene_id=?", (decision.scene_id,),
            ).fetchone() is not None:
                raise ValueError("rest_l2_intent_requires_verified_projection")
            self._insert_consolidation_decision(decision)

    def _insert_consolidation_decision(self, decision: Any) -> None:
        if decision.automatic_l3_allowed or decision.target_tier == "long_term":
            raise ValueError("rest_consolidation_l3_forbidden")
        values = (
            decision.decision_id, decision.scene_id, decision.disposition.value,
            decision.target_tier, 0, int(decision.real_source_anchor_count),
            decision.materialized_memory_id, canonical_json(decision.reasons),
            decision.decided_at_utc,
        )
        existing = self.con.execute(
            """SELECT decision_id,scene_id,disposition,target_tier,automatic_l3_allowed,
               real_source_anchor_count,materialized_memory_id,reasons_json,decided_at_utc
               FROM rest_consolidation_decisions WHERE scene_id=?""",
            (decision.scene_id,),
        ).fetchone()
        if existing is not None:
            if tuple(existing) != values:
                raise ValueError("rest_consolidation_decision_conflict")
            return
        self.con.execute(
            """INSERT INTO rest_consolidation_decisions(
               decision_id,scene_id,disposition,target_tier,automatic_l3_allowed,real_source_anchor_count,
               materialized_memory_id,reasons_json,decided_at_utc) VALUES(?,?,?,?,?,?,?,?,?)""",
            values,
        )

    def episode_bundle(self, episode_id: str) -> dict[str, Any] | None:
        episode = self.con.execute("SELECT * FROM rest_episodes WHERE episode_id=?", (episode_id,)).fetchone()
        if episode is None:
            return None
        cycles = [dict(row) for row in self.con.execute("SELECT * FROM rest_cycles WHERE episode_id=? ORDER BY ordinal", (episode_id,))]
        cycle_ids = [str(row["cycle_id"]) for row in cycles]
        if not cycle_ids:
            replay: list[dict[str, Any]] = []
            scenes: list[dict[str, Any]] = []
            evaluations: list[dict[str, Any]] = []
            decisions: list[dict[str, Any]] = []
        else:
            placeholders = ",".join("?" for _ in cycle_ids)
            replay = [dict(row) for row in self.con.execute(
                f"SELECT * FROM rest_replay_items WHERE cycle_id IN ({placeholders}) ORDER BY selected_at_utc", cycle_ids
            )]
            scenes = [dict(row) for row in self.con.execute(
                f"SELECT * FROM dream_scenes WHERE cycle_id IN ({placeholders}) ORDER BY created_at_utc", cycle_ids
            )]
            scene_ids = [str(row["scene_id"]) for row in scenes]
            if scene_ids:
                s_ph = ",".join("?" for _ in scene_ids)
                evaluations = [dict(row) for row in self.con.execute(
                    f"SELECT * FROM dream_evaluations WHERE scene_id IN ({s_ph}) ORDER BY created_at_utc", scene_ids
                )]
                decisions = [dict(row) for row in self.con.execute(
                    f"SELECT * FROM rest_consolidation_decisions WHERE scene_id IN ({s_ph}) ORDER BY decided_at_utc", scene_ids
                )]
            else:
                evaluations, decisions = [], []
        return {
            "episode": dict(episode),
            "cycles": cycles,
            "replay_items": replay,
            "scenes": scenes,
            "evaluations": evaluations,
            "decisions": decisions,
        }

    def _require_wake_report_repair(self, episode_id: str) -> None:
        if not self.con.in_transaction:
            raise RuntimeError("rest_report_repair_requires_transaction")
        self.con.execute(
            """INSERT INTO rest_wake_report_repairs(episode_id,repair_id) VALUES(?,?)
               ON CONFLICT(episode_id) DO UPDATE SET repair_id=excluded.repair_id""",
            (episode_id, uuid.uuid4().hex),
        )

    def wake_report_repair_id(self, episode_id: str) -> str | None:
        row = self.con.execute(
            "SELECT repair_id FROM rest_wake_report_repairs WHERE episode_id=?", (episode_id,),
        ).fetchone()
        return str(row[0]) if row is not None else None

    def pending_wake_report_repairs(self) -> list[str]:
        return [str(row[0]) for row in self.con.execute(
            """SELECT e.episode_id FROM rest_episodes e JOIN rest_wake_report_repairs r
               ON r.episode_id=e.episode_id WHERE e.status<>'active' ORDER BY e.rowid""",
        )]

    def save_wake_report(
        self,
        *,
        report_id: str,
        episode_id: str,
        generated_at_utc: str,
        report: dict[str, Any],
        validation_status: str,
        expected_repair_id: str | None = None,
    ) -> str:
        raw = canonical_json(report)
        digest = sha256_text(raw)
        with self.transaction():
            if self.wake_report_repair_id(episode_id) != expected_repair_id:
                raise ValueError("rest_wake_report_repair_changed")
            self.con.execute(
                """INSERT OR REPLACE INTO rest_wake_reports(
                   report_id,episode_id,generated_at_utc,report_json,report_sha256,validation_status)
                   VALUES(?,?,?,?,?,?)""",
                (report_id, episode_id, generated_at_utc, raw, digest, validation_status),
            )
            if expected_repair_id is not None and validation_status == "valid":
                self.con.execute(
                    "DELETE FROM rest_wake_report_repairs WHERE episode_id=? AND repair_id=?",
                    (episode_id, expected_repair_id),
                )
        return digest

    def latest_wake_report_row(self) -> dict[str, Any] | None:
        row = self.con.execute(
            """SELECT r.*,q.repair_id FROM rest_episodes e
               LEFT JOIN rest_wake_reports r ON r.episode_id=e.episode_id
               LEFT JOIN rest_wake_report_repairs q ON q.episode_id=e.episode_id
               WHERE r.episode_id IS NOT NULL OR q.episode_id IS NOT NULL
               ORDER BY e.rowid DESC LIMIT 1""",
        ).fetchone()
        return dict(row) if row else None

    def validate(self) -> dict[str, Any]:
        integrity = str(self.con.execute("PRAGMA integrity_check").fetchone()[0])
        fk = self.con.execute("PRAGMA foreign_key_check").fetchall()
        factual_scenes = int(self.con.execute("SELECT COUNT(*) FROM dream_scenes WHERE factual_claim_allowed<>0").fetchone()[0])
        auto_l3 = int(self.con.execute("SELECT COUNT(*) FROM rest_consolidation_decisions WHERE automatic_l3_allowed<>0 OR target_tier='long_term'").fetchone()[0])
        return {
            "ok": integrity == "ok" and not fk and factual_scenes == 0 and auto_l3 == 0,
            "integrity_check": integrity,
            "foreign_key_error_count": len(fk),
            "factual_scene_violation_count": factual_scenes,
            "automatic_l3_violation_count": auto_l3,
            "path": str(self.path),
            "schema_version": SCHEMA_VERSION,
        }
