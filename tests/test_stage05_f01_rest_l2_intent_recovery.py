from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied
from latka_jazn.core.rest_cycle_controller import RestCycleController
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_contracts import DreamEvaluation, DreamScene, RestReplayItem
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_reflection import RestReflectionEvaluator
from latka_jazn.memory.rest_wake_report import RestWakeReportBuilder
from test_rest_reflection_consolidation import _item, _scene
from test_stage05_f01_execution_settlement_fence import _server


def _prepare(rest: RestCycleStore) -> tuple[str, DreamScene, DreamEvaluation, RestReplayItem]:
    now = "2026-08-11T20:00:00+00:00"
    episode = rest.start_episode(
        trigger="synthetic", continuity_mode="retrieval_only", continuity_claim_allowed=False,
        shadow_mode=False, started_at_utc=now, started_monotonic_ns=1,
    )
    cycle = rest.begin_cycle(episode_id=episode, ordinal=1, idle_seconds=900,
                             started_at_utc=now, started_monotonic_ns=2)
    item, scene = _item(), replace(_scene(), cycle_id=cycle)
    evaluation = RestReflectionEvaluator().evaluate(scene, [item])
    rest.add_replay_item(cycle, item, selected_at_utc=now)
    rest.add_scene(scene, [item])
    rest.add_evaluation(evaluation)
    return episode, scene, evaluation, item


def _forbid_materialization(*args: object, **kwargs: object) -> None:
    pytest.fail("recovery attempted domain materialization")


def test_startup_projects_exact_receipt_before_terminal_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        resources = (config.rest_cycle_db_path, config.memory_tier_db_path)
        with issuer.scope("rest", resources=resources):
            with RestCycleStore(config.rest_cycle_db_path) as rest:
                episode, scene, evaluation, item = _prepare(rest)
                first = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(
                    scene, evaluation, [item],
                )
                assert first.materialized_memory_id
                assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
        with MemoryTierStore(config.memory_tier_db_path) as memory:
            original = memory.get_record(first.materialized_memory_id)
            assert original is not None
            before = original.to_dict()
        monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
        with issuer.scope("rest_maintenance", resources=(config.rest_cycle_db_path,)):
            controller = RestCycleController(
                config, defer_startup_recovery=True,
                maintenance_scope=lambda: issuer.scope("rest_maintenance", resources=(config.rest_cycle_db_path,)),
                recovery_scope=lambda scene_id: issuer.scope(
                    "rest_maintenance", resources=(config.rest_cycle_db_path,), record_id=scene_id,
                ),
            )
        try:
            controller.recover_startup()
            bundle = controller.store.episode_bundle(episode)
            assert bundle is not None
            assert bundle["episode"]["status"] == "interrupted"
            assert bundle["cycles"][0]["status"] == "failed"
            assert len(bundle["decisions"]) == 1
            assert bundle["decisions"][0]["decision_id"] == first.decision_id
            assert bundle["decisions"][0]["materialized_memory_id"] == first.materialized_memory_id
            report = controller.wake_reports.load_latest_verified()
            assert report["materialized_l2_candidate_count"] == 1
            assert report["unsettled_l2_intent_count"] == 0
            assert report["rest_continuity_status"] == "rest_partial"
            assert controller.store.pending_l2_scene_ids(episode) == []
            controller.recover_startup()
            assert controller.store.episode_bundle(episode) == bundle
        finally:
            controller.close()
        with MemoryTierStore(config.memory_tier_db_path) as memory:
            current = memory.get_record(first.materialized_memory_id)
            assert current is not None and current.to_dict() == before


@pytest.mark.parametrize("damage", ["projection", "witness", "receipt", "deleted_record"])
def test_row_recovery_refuses_conflicting_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            first = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(
                scene, evaluation, [item],
            )
            if damage == "projection":
                with rest.transaction():
                    rest.con.execute("UPDATE dream_evaluations SET utility=0 WHERE scene_id=?", (scene.scene_id,))
            else:
                with MemoryTierStore(config.memory_tier_db_path) as memory:
                    with memory.transaction():
                        if damage == "witness":
                            memory.con.execute("UPDATE rest_l2_intent_bindings SET intent_sha256=?", ("0"*64,))
                        elif damage == "receipt":
                            memory.con.execute("UPDATE rest_l2_materializations SET decision_sha256=?", ("0"*64,))
                        else:
                            memory.con.execute("DELETE FROM memory_records WHERE memory_id=?", (first.materialized_memory_id,))
            monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                with pytest.raises(ValueError, match="rest_l2_recovery_"):
                    rest.recover_l2_projection(config, scene.scene_id)
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
            bundle = rest.episode_bundle(episode)
            assert bundle is not None and not bundle["decisions"]


def test_precommit_intent_is_not_permission_to_repeat_materialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            gate = RestConsolidationGate(config, shadow_mode=False, intent_store=rest)
            def fail_before_memory(*args: object, **kwargs: object) -> None:
                raise OSError("synthetic crash before materialization")
            with monkeypatch.context() as patch:
                patch.setattr(gate, "_materialize_l2", fail_before_memory)
                with pytest.raises(OSError, match="synthetic crash"):
                    gate.decide(scene, evaluation, [item])
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
            monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                assert rest.recover_l2_projection(config, scene.scene_id) is False
            with pytest.raises(ValueError, match="rest_l2_materialization_unsettled_intent"):
                gate.decide(scene, evaluation, [item])
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
            # Even terminal metadata cannot convert unresolved intent into
            # a verified completed episode or invent a materialized candidate.
            rest.finish_cycle(
                scene.cycle_id, status="completed", ended_at_utc="now", ended_monotonic_ns=3,
                phase_reached=4, model_status=None, error=None, payload={},
            )
            rest.finish_episode(episode, status="completed", ended_at_utc="now", ended_monotonic_ns=4)
            report = RestWakeReportBuilder(rest).build_and_persist(episode)
            assert report["unsettled_l2_intent_count"] == 1
            assert report["materialized_l2_candidate_count"] == 0
            assert report["rest_continuity_status"] == "rest_partial"


def test_row_scope_rejects_other_mutators_and_revocation_rolls_back_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            first = RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(
                scene, evaluation, [item],
            )
            with pytest.raises(BackgroundAuthorityDenied, match="background_recovery_record_denied"):
                rest.recover_l2_projection(config, scene.scene_id)
            with issuer.scope("rest_maintenance", resources=(rest.path,)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_recovery_record_denied"):
                    rest.recover_l2_projection(config, scene.scene_id)
                with pytest.raises(BackgroundAuthorityDenied, match="background_rest_execution_required"):
                    RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(
                        scene, evaluation, [item],
                    )
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id="wrong-scene"):
                with pytest.raises(BackgroundAuthorityDenied, match="background_recovery_record_denied"):
                    rest.recover_l2_projection(config, scene.scene_id)
            original = rest._insert_consolidation_decision
            def revoke_after_insert(decision: object) -> None:
                original(decision)
                issuer.revoke("rest_maintenance")
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                with pytest.raises(BackgroundAuthorityDenied, match="background_record_scope_requires_recovery"):
                    rest.add_consolidation_decision(first)
                with pytest.raises(BackgroundAuthorityDenied, match="background_record_scope_requires_recovery"):
                    rest.finish_episode(episode, status="interrupted", ended_at_utc="now", ended_monotonic_ns=3)
                with monkeypatch.context() as patch:
                    patch.setattr(rest, "_insert_consolidation_decision", revoke_after_insert)
                    with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                        rest.recover_l2_projection(config, scene.scene_id)
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                assert rest.recover_l2_projection(config, scene.scene_id)
                assert rest.recover_l2_projection(config, scene.scene_id)
            assert rest.pending_l2_scene_ids(episode) == []



def test_normal_projection_requires_exact_committed_receipt(tmp_path: Path) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    with RestCycleStore(config.rest_cycle_db_path) as rest:
        episode, scene, evaluation, item = _prepare(rest)
        first = RestConsolidationGate(config, intent_store=rest).decide(scene, evaluation, [item])
        assert first.materialized_memory_id
        with pytest.raises(ValueError, match="rest_l2_intent_requires_verified_projection"):
            rest.add_consolidation_decision(first)
        with pytest.raises(ValueError, match="rest_l2_projection_receipt_mismatch"):
            rest.project_l2_decision(config, replace(first, materialized_memory_id="fabricated"))
        assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
        rest.project_l2_decision(config, first)
        rest.project_l2_decision(config, first)
        assert not rest.pending_l2_scene_ids(episode)


def test_legacy_receipt_cannot_gain_recovery_witness_after_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            first = RestConsolidationGate(config, shadow_mode=False).decide(scene, evaluation, [item])
            assert first.materialized_memory_id
            monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
            with pytest.raises(ValueError, match="rest_l2_materialization_intent_witness_mismatch"):
                RestConsolidationGate(config, shadow_mode=False, intent_store=rest).decide(scene, evaluation, [item])
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                with pytest.raises(ValueError, match="rest_l2_recovery_witness_mismatch"):
                    rest.recover_l2_projection(config, scene.scene_id)
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]


def test_revocation_after_witness_insert_preserves_intent_not_domain_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        config = server.config
        issuer = server._background_authority
        original = MemoryTierCoreStore.transaction
        reached: list[int] = []

        @contextmanager
        def revoke_before_commit(store: MemoryTierCoreStore) -> Iterator[None]:
            with original(store):
                yield
                count = int(store.con.execute("SELECT COUNT(*) FROM rest_l2_intent_bindings").fetchone()[0])
                if count:
                    reached.append(count)
                    issuer.revoke("rest")

        with RestCycleStore(config.rest_cycle_db_path) as rest:
            episode, scene, evaluation, item = _prepare(rest)
            gate = RestConsolidationGate(config, shadow_mode=False, intent_store=rest)
            with monkeypatch.context() as patch:
                patch.setattr(MemoryTierCoreStore, "transaction", revoke_before_commit)
                with issuer.scope("rest", resources=(rest.path, config.memory_tier_db_path)):
                    with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                        gate.decide(scene, evaluation, [item])
            assert reached == [1]
            assert rest.pending_l2_scene_ids(episode) == [scene.scene_id]
            with MemoryTierStore(config.memory_tier_db_path) as memory:
                assert memory.con.execute("SELECT COUNT(*) FROM rest_l2_intent_bindings").fetchone()[0] == 0
                assert memory.con.execute("SELECT COUNT(*) FROM rest_l2_materializations").fetchone()[0] == 0
                assert memory.con.execute("SELECT COUNT(*) FROM memory_records WHERE domain='rest_reflection'").fetchone()[0] == 0
            with issuer.scope("rest_maintenance", resources=(rest.path,), record_id=scene.scene_id):
                assert rest.recover_l2_projection(config, scene.scene_id) is False
            monkeypatch.setattr(MemoryTierCoreStore, "write_record", _forbid_materialization)
            with pytest.raises(ValueError, match="rest_l2_intent_conflict"):
                gate.decide(scene, evaluation, [replace(item, confidence=item.confidence / 2)])
