from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Iterator

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_reflection import RestReflectionEvaluator
from test_rest_reflection_consolidation import _item, _scene
from test_stage05_f01_execution_settlement_fence import _server


def test_reopen_after_l2_commit_projects_same_decision_without_rewriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    item = _item()
    now = "2026-08-11T20:00:00+00:00"
    with RestCycleStore(config.rest_cycle_db_path) as rest:
        episode = rest.start_episode(
            trigger="test", continuity_mode="retrieval_only", continuity_claim_allowed=False,
            shadow_mode=False, started_at_utc=now, started_monotonic_ns=1,
        )
        cycle = rest.begin_cycle(episode_id=episode, ordinal=1, idle_seconds=900,
                                 started_at_utc=now, started_monotonic_ns=2)
        scene = replace(_scene(), cycle_id=cycle)
        evaluation = RestReflectionEvaluator().evaluate(scene, [item])
        rest.add_replay_item(cycle, item, selected_at_utc=now)
        rest.add_scene(scene, [item])
        rest.add_evaluation(evaluation)
        first = RestConsolidationGate(config).decide(scene, evaluation, [item], decided_at_utc=now)
        assert first.materialized_memory_id
        bundle = rest.episode_bundle(episode)
        assert bundle is not None
        assert not bundle["decisions"]
    with MemoryTierStore(config.memory_tier_db_path) as memory:
        original = memory.get_record(first.materialized_memory_id)
        assert original is not None
        before = original.to_dict()
    # Simulate lost result between the independent databases. A new gate
    # must recover exactly the receipt rather than merge or refresh TTL.
    def forbid_write(*args: object, **kwargs: object) -> None:
        pytest.fail("settled scene attempted another domain write")
    monkeypatch.setattr(MemoryTierCoreStore, "write_record", forbid_write)
    second = RestConsolidationGate(config).decide(
        scene, evaluation, [item], decided_at_utc="2026-08-12T20:00:00+00:00",
    )
    assert second == first
    with RestCycleStore(config.rest_cycle_db_path) as rest:
        rest.add_consolidation_decision(second)
        rest.add_consolidation_decision(second)
        with pytest.raises(ValueError, match="rest_consolidation_decision_conflict"):
            rest.add_consolidation_decision(replace(second, decision_id="different"))
        bundle = rest.episode_bundle(episode)
        assert bundle is not None
        assert len(bundle["decisions"]) == 1
        assert bundle["decisions"][0]["decision_id"] == first.decision_id
        assert rest.validate()["ok"] is True
    with MemoryTierStore(config.memory_tier_db_path) as memory:
        record = memory.get_record(first.materialized_memory_id)
        assert record is not None and record.to_dict() == before
        assert memory.con.execute("SELECT COUNT(*) FROM rest_l2_materializations").fetchone()[0] == 1
        assert memory.validate()["ok"] is True


@pytest.mark.parametrize("damage", ["binding", "receipt", "deleted_record"])
def test_settled_scene_never_rematerializes_on_conflict_or_missing_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    scene, item = _scene(), _item()
    evaluation = RestReflectionEvaluator().evaluate(scene, [item])
    first = RestConsolidationGate(config).decide(scene, evaluation, [item])
    assert first.materialized_memory_id
    with MemoryTierStore(config.memory_tier_db_path) as memory:
        with memory.transaction():
            if damage == "receipt":
                memory.con.execute("UPDATE rest_l2_materializations SET decision_sha256=?", ("0"*64,))
            elif damage == "deleted_record":
                memory.con.execute("DELETE FROM memory_records WHERE memory_id=?", (first.materialized_memory_id,))
        before = memory.con.execute("SELECT * FROM rest_l2_materializations").fetchall()
    if damage == "binding":
        evaluation = replace(evaluation, evaluation_id="other-evaluation")
    def forbid_write(*args: object, **kwargs: object) -> None:
        pytest.fail("conflicted scene attempted domain write")
    monkeypatch.setattr(MemoryTierCoreStore, "write_record", forbid_write)
    expected = {"binding": "binding_mismatch", "receipt": "receipt_invalid",
                "deleted_record": "record_missing"}[damage]
    with pytest.raises(ValueError, match="rest_l2_materialization_" + expected):
        RestConsolidationGate(config).decide(scene, evaluation, [item])
    with MemoryTierStore(config.memory_tier_db_path) as memory:
        assert memory.con.execute("SELECT * FROM rest_l2_materializations").fetchall() == before
        assert memory.validate()["ok"] is True


def test_revocation_after_receipt_insert_rolls_back_both_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        path = server.config.memory_tier_db_path
        issuer = server._background_authority
        original = MemoryTierCoreStore.transaction
        reached: list[int] = []

        @contextmanager
        def revoke_before_commit(store: MemoryTierCoreStore) -> Iterator[None]:
            with original(store):
                yield
                count = int(store.con.execute("SELECT COUNT(*) FROM rest_l2_materializations").fetchone()[0])
                if count:
                    reached.append(count)
                    issuer.revoke("rest")

        scene, item = _scene(), _item()
        evaluation = RestReflectionEvaluator().evaluate(scene, [item])
        with monkeypatch.context() as patch:
            patch.setattr(MemoryTierCoreStore, "transaction", revoke_before_commit)
            with issuer.scope("rest", resources=(server.config.rest_cycle_db_path, path)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                    RestConsolidationGate(server.config, shadow_mode=False).decide(scene, evaluation, [item])
        assert reached == [1]
        with MemoryTierStore(path) as memory:
            assert memory.con.execute("SELECT COUNT(*) FROM rest_l2_materializations").fetchone()[0] == 0
            assert memory.con.execute("SELECT COUNT(*) FROM memory_records WHERE domain='rest_reflection'").fetchone()[0] == 0
            assert memory.validate()["ok"] is True
