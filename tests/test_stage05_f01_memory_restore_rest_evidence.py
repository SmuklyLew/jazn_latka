"""Real Rest L2 materialization evidence, with no replay or writable audit."""
from contextlib import closing
import sqlite3

import pytest

from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.tools.memory_restore_rest_evidence import audit_closed_rest_effects
from test_stage05_f01_execution_settlement_fence import _server
from test_stage05_f01_rest_l2_intent_recovery import _prepare


@pytest.fixture
def materialized(tmp_path, monkeypatch, request):
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        resources = (config.rest_cycle_db_path, config.memory_tier_db_path)
        with issuer.scope("rest", resources=resources):
            with RestCycleStore(config.rest_cycle_db_path) as rest:
                _, scene, evaluation, item = _prepare(rest)
                decision = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(
                    scene, evaluation, [item],
                )
                assert decision.materialized_memory_id
                assert rest.pending_l2_scene_ids() == [scene.scene_id]
                if getattr(request, "param", False):
                    # Normal projection belongs to the active episode and
                    # authorized Rest scope, before daemon shutdown.
                    rest.project_l2_decision(config, decision)
                    assert rest.pending_l2_scene_ids() == []
    return config, scene, decision


def _audit(config):
    before = (config.rest_cycle_db_path.read_bytes(), config.memory_tier_db_path.read_bytes())
    result = audit_closed_rest_effects(config, memory_root=config.memory_root, workspace=config.runtime_workspace_dir)
    assert (config.rest_cycle_db_path.read_bytes(), config.memory_tier_db_path.read_bytes()) == before
    assert not result["reconciliation_complete"]
    return result


def test_committed_l2_without_projection_is_not_replayed(materialized):
    config, _, _ = materialized
    result = _audit(config)
    assert result["counts"]["rest_l2_commit_verified_projection_missing"] == 1
    assert result["effects"][0]["replay_policy"] == "never_replay_during_restore"


@pytest.mark.parametrize("materialized", [True], indirect=True)
def test_projected_l2_checks_canonical_decision_and_actual_record(materialized):
    config, _, _ = materialized
    assert _audit(config)["counts"]["rest_l2_commit_and_projection_verified"] == 1


@pytest.mark.parametrize(
    ("damage", "materialized"),
    [("receipt", False), ("witness", False), ("record", False), ("projection", True), ("orphan", False)],
    indirect=["materialized"],
)
def test_rest_conflicts_preserve_history_and_do_not_replay(materialized, damage):
    config, scene, decision = materialized
    if damage == "projection":
        with closing(sqlite3.connect(config.rest_cycle_db_path)) as con:
            updated = con.execute(
                "UPDATE rest_consolidation_decisions SET reasons_json=? WHERE scene_id=?",
                ('["synthetic corrupted projection"]', scene.scene_id),
            )
            assert updated.rowcount == 1
            con.commit()
        expected = "rest_l2_projection_conflict"
    elif damage == "orphan":
        with closing(sqlite3.connect(config.rest_cycle_db_path)) as con:
            con.execute("DELETE FROM rest_l2_intents WHERE scene_id=?", (scene.scene_id,))
            con.commit()
        expected = "orphan_or_legacy_rest_effect"
    else:
        with closing(sqlite3.connect(config.memory_tier_db_path)) as con:
            if damage == "receipt":
                con.execute("UPDATE rest_l2_materializations SET decision_sha256=? WHERE scene_id=?", ("a" * 64, scene.scene_id))
            elif damage == "witness":
                con.execute("DELETE FROM rest_l2_intent_bindings WHERE scene_id=?", (scene.scene_id,))
            else:
                con.execute("UPDATE memory_records SET active=0 WHERE memory_id=?", (decision.materialized_memory_id,))
            con.commit()
        expected = "rest_l2_effect_conflict"
    assert _audit(config)["counts"][expected] == 1
