from __future__ import annotations

from contextlib import closing
from pathlib import Path
import json
import subprocess
import sys

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.db.runtime_sqlite import connect_runtime_readonly
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_wake_report import RestWakeReportBuilder, load_latest_rest_wake_report
from test_stage05_f01_execution_settlement_fence import _server
from test_stage05_f01_rest_l2_intent_recovery import _prepare, _forbid_materialization
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore


def _terminalize(rest: RestCycleStore, episode: str, cycle: str) -> None:
    now = "2026-08-11T21:00:00+00:00"
    rest.finish_cycle(cycle, status="completed", ended_at_utc=now,
                      ended_monotonic_ns=3, phase_reached=5, model_status=None,
                      error=None, payload={})
    rest.finish_episode(episode, status="completed", ended_at_utc=now, ended_monotonic_ns=4)


def test_terminal_projection_and_report_repair_preserve_episode_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            first = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(scene, evaluation, [item])
            assert first.materialized_memory_id
            _terminalize(rest, episode, scene.cycle_id)
            original = rest.episode_bundle(episode)
            assert original is not None
            before_report = RestWakeReportBuilder(rest).build_and_persist(episode)
            assert before_report["unsettled_l2_intent_count"] == 1
            now = "2026-08-12T20:00:00+00:00"
            newer = rest.start_episode(
                trigger="synthetic", continuity_mode="retrieval_only", continuity_claim_allowed=False,
                shadow_mode=False, started_at_utc=now, started_monotonic_ns=5,
            )
            rest.finish_episode(newer, status="completed", ended_at_utc=now, ended_monotonic_ns=6)
            latest = RestWakeReportBuilder(rest).build_and_persist(newer)
            monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
            # Simulate interruption after projection COMMIT and before report publication.
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                assert rest.recover_l2_projection(config, scene.scene_id)
            assert rest.pending_wake_report_repairs() == [episode]
            repaired_bundle = rest.episode_bundle(episode)
            assert repaired_bundle is not None
            assert repaired_bundle["episode"] == original["episode"]
            assert repaired_bundle["cycles"] == original["cycles"]
            assert repaired_bundle["decisions"][0]["decision_id"] == first.decision_id
            # An old episode's repair must not become the latest episode.
            assert load_latest_rest_wake_report(rest.path)["report_id"] == latest["report_id"]
        controller = server.rest_cycle_controller
        assert controller is not None
        controller.recover_startup()
        assert controller.store.pending_wake_report_repairs() == []
        assert controller.store.pending_l2_scene_ids() == []
        assert controller.wake_reports.load_latest_verified()["report_id"] == latest["report_id"]
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            row = rest.con.execute("SELECT report_json FROM rest_wake_reports WHERE episode_id=?", (episode,)).fetchone()
            repaired = json.loads(row[0])
            assert repaired["unsettled_l2_intent_count"] == 0
            assert repaired["materialized_l2_candidate_count"] == 1


def test_pending_latest_report_is_not_exposed_and_stale_repair_cannot_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            first = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(scene, evaluation, [item])
            _terminalize(rest, episode, scene.cycle_id)
            old = RestWakeReportBuilder(rest).build_and_persist(episode)
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                assert rest.recover_l2_projection(config, scene.scene_id)
            assert rest.wake_report_repair_id(episode)
            assert RestWakeReportBuilder(rest).load_latest_verified()["reason"] == "report_repair_pending"
            assert load_latest_rest_wake_report(rest.path)["reason"] == "report_repair_pending"
            with pytest.raises(ValueError, match="rest_wake_report_repair_changed"):
                rest.save_wake_report(
                    report_id=old["report_id"], episode_id=episode, generated_at_utc=old["generated_at_utc"],
                    report=old, validation_status="valid",
                )
            assert rest.pending_wake_report_repairs() == [episode]
            assert first.materialized_memory_id
            repaired = RestWakeReportBuilder(rest).build_and_persist(episode)
            assert repaired["materialized_l2_candidate_count"] == 1
            assert not rest.pending_wake_report_repairs()


_CRASH = r"""
from contextlib import contextmanager
from contextlib import closing
from pathlib import Path
import json
import os
import sys

sys.path.insert(0, str(Path.cwd() / "tests"))
from latka_jazn.config import JaznConfig
from latka_jazn.core.runtime_daemon import JaznDaemonServer, JaznDaemonHandler
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from test_stage05_f01_rest_l2_intent_recovery import _prepare
from test_stage05_f01_rest_terminal_crash_recovery import _terminalize
from latka_jazn.memory.rest_wake_report import RestWakeReportBuilder

root, boundary = Path(sys.argv[1]), sys.argv[2]
config = JaznConfig(root=root, memory_mode="off")
server = JaznDaemonServer(("127.0.0.1", 0), JaznDaemonHandler, config=config,
    marker_path=root / "workspace_runtime" / "JAZN_ACTIVE_RUNTIME.json",
    hard_worker_process_isolation=False, bootstrap_background_owner=True)
assert server._chat_authority_claimed
issuer = server._background_authority

def crash():
    # Exit the actual process, without running any finally/close/rollback handlers.
    os._exit(73)

with issuer.scope("rest", resources=(config.rest_cycle_db_path, config.memory_tier_db_path)):
    with RestCycleStore(config.rest_cycle_db_path) as rest:
        episode, scene, evaluation, item = _prepare(rest)
        (root / "cp8-crash-identities.json").write_text(json.dumps({
            "episode": episode, "scene": scene.scene_id, "instance": server.daemon_instance_id
        }), encoding="utf-8")
        gate = RestConsolidationGate(config, shadow_mode=False, intent_store=rest)
        if boundary == "intent":
            gate._materialize_l2 = lambda *a, **k: crash()
        elif boundary == "before_commit":
            original = MemoryTierCoreStore.transaction
            @contextmanager
            def interrupted(store):
                with original(store):
                    yield
                    if store.con.execute("SELECT COUNT(*) FROM rest_l2_intent_bindings").fetchone()[0]:
                        crash()
            MemoryTierCoreStore.transaction = interrupted
        decision = gate.decide(scene, evaluation, [item])
        if boundary == "after_commit":
            crash()
        if boundary == "terminal_after_commit":
            _terminalize(rest, episode, scene.cycle_id)
            RestWakeReportBuilder(rest).build_and_persist(episode)
            crash()
        rest.project_l2_decision(config, decision)
        if boundary == "after_projection":
            crash()
raise AssertionError("crash boundary not reached")
"""


@pytest.mark.parametrize("boundary,committed", [
    ("intent", False), ("before_commit", False),
    ("after_commit", True), ("after_projection", True),
    ("terminal_after_commit", True),
])
def test_abrupt_process_exit_and_canonical_successor_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str, committed: bool,
) -> None:
    child = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", _CRASH, str(tmp_path), boundary],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert child.returncode == 73, child.stdout + child.stderr
    identities = json.loads((tmp_path / "cp8-crash-identities.json").read_text(encoding="utf-8"))
    # Before starting the successor inspect durable domain evidence, not the
    # child's return value. Inspect read-only, without creating a missing DB.
    config = JaznConfig(root=tmp_path, memory_mode="off")
    with closing(connect_runtime_readonly(config.rest_cycle_db_path)) as rest:
        assert rest.execute("SELECT COUNT(*) FROM rest_l2_intents").fetchone()[0] == 1
    expected = None
    if config.memory_tier_db_path.is_file():
        with closing(connect_runtime_readonly(config.memory_tier_db_path)) as memory:
            tables = {str(row[0]) for row in memory.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if "rest_l2_materializations" in tables:
                receipts = memory.execute("SELECT decision_json FROM rest_l2_materializations").fetchall()
                assert len(receipts) == int(committed)
                assert memory.execute("SELECT COUNT(*) FROM rest_l2_intent_bindings").fetchone()[0] == int(committed)
                assert memory.execute("SELECT COUNT(*) FROM memory_records WHERE domain='rest_reflection'").fetchone()[0] == int(committed)
                expected = json.loads(receipts[0][0]) if committed else None
            else:
                assert not committed
            assert memory.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    else:
        assert not committed
    monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as successor:
        assert successor._chat_authority_claimed
        assert successor.daemon_instance_id != identities["instance"]
        controller = successor.rest_cycle_controller
        assert controller is not None
        bundle = controller.store.episode_bundle(identities["episode"])
        assert bundle is not None
        assert bundle["episode"]["status"] == (
            "completed" if boundary == "terminal_after_commit" else "interrupted"
        )
        assert len(bundle["decisions"]) == int(committed)
        if expected is not None:
            assert bundle["decisions"][0]["decision_id"] == expected["decision_id"]
            assert bundle["decisions"][0]["materialized_memory_id"] == expected["materialized_memory_id"]
        report = controller.wake_reports.load_latest_verified()
        assert report["materialized_l2_candidate_count"] == int(committed)
        assert report["unsettled_l2_intent_count"] == int(not committed)
        assert report["rest_continuity_status"] == (
            "rest_verified" if boundary == "terminal_after_commit" else "rest_partial"
        )
        assert controller.store.pending_wake_report_repairs() == []
        assert controller.store.validate()["ok"] is True



def test_startup_recovery_cannot_run_over_live_scheduler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        controller = server.rest_cycle_controller
        assert controller is not None
        controller.start()
        try:
            with pytest.raises(RuntimeError, match="rest_startup_recovery_scheduler_running"):
                controller.recover_startup()
        finally:
            controller.stop()
