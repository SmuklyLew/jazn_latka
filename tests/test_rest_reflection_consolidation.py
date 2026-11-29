from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from latka_jazn.config import JaznConfig
from latka_jazn.core.background_execution_authority import BackgroundAuthorityDenied
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore
from latka_jazn.memory.memory_tier_support import WriteSummary
from latka_jazn.memory.memory_tiers import MemoryRecord
from test_stage05_f01_execution_settlement_fence import _server
from latka_jazn.memory.memory_tier_store import MemoryTierStore
from latka_jazn.memory.memory_tiers import MemoryTier, MemoryTruthStatus
from latka_jazn.memory.rest_consolidation import RestConsolidationGate
from latka_jazn.memory.rest_contracts import (
    DreamEvaluation,
    DreamScene,
    RestConsolidationDisposition,
    RestReplayItem,
    SimulationTruthStatus,
    sha256_text,
)
from latka_jazn.memory.rest_reflection import RestReflectionEvaluator


def _item() -> RestReplayItem:
    text = "Audytowalny proces odpoczynku ma zachowywać źródła i nie udawać faktów."
    return RestReplayItem(
        source_memory_id="source-1", source_tier="short_term", kind="reflection",
        truth_status="user_confirmed", content=text, content_sha256=sha256_text(text),
        domain="project", confidence=0.95, importance=0.9, score=0.91,
        provenance={
            "source_table": "verified_test_sources",
            "source_row_id": "source-1",
            "memory_record_content_sha256": sha256_text(text),
        },
    )


def _scene() -> DreamScene:
    text = "Audytowalny proces odpoczynku może zachowywać źródła i oznaczać wewnętrzną symulację."
    return DreamScene(
        scene_id="scene-1", cycle_id="cycle-1", simulation_kind=SimulationTruthStatus.ASSOCIATIVE,
        content=text, content_sha256=sha256_text(text), source_memory_ids=("source-1",),
        generator_provider="test", generator_model="test", generator_status="completed",
        created_at_utc="2026-08-11T20:00:00+00:00",
    )


def test_reflection_evaluator_requires_real_anchor_for_candidate() -> None:
    evaluation = RestReflectionEvaluator().evaluate(_scene(), [_item()])
    assert evaluation.real_source_anchor_count == 1
    assert evaluation.recommended_disposition is RestConsolidationDisposition.REFLECTION_CANDIDATE
    inferred_item = _item().__class__(**{**_item().to_dict(), "truth_status": "inferred"})
    no_anchor = RestReflectionEvaluator().evaluate(_scene(), [inferred_item])
    assert no_anchor.recommended_disposition is RestConsolidationDisposition.REST_TRANSIENT


def test_shadow_mode_never_materializes_memory(tmp_path) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=True)
    evaluation = RestReflectionEvaluator().evaluate(_scene(), [_item()])
    decision = RestConsolidationGate(config).decide(_scene(), evaluation, [_item()])
    assert decision.materialized_memory_id is None
    assert decision.target_tier is None
    assert decision.automatic_l3_allowed is False


def test_non_shadow_mode_materializes_only_inferred_l2(tmp_path) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    evaluation = DreamEvaluation(
        evaluation_id="eval-1", scene_id="scene-1", groundedness=0.8, source_consistency=0.8,
        novelty=0.4, utility=0.8, uncertainty=0.2, self_reference_risk=0.0,
        real_source_anchor_count=1, recommended_disposition=RestConsolidationDisposition.REFLECTION_CANDIDATE,
        reasons=("test",), created_at_utc=datetime.now(timezone.utc).isoformat(),
    )
    decision = RestConsolidationGate(config).decide(_scene(), evaluation, [_item()])
    assert decision.target_tier == "short_term"
    assert decision.materialized_memory_id
    assert decision.automatic_l3_allowed is False
    with MemoryTierStore(config.memory_tier_db_path) as store:
        record = store.get_record(decision.materialized_memory_id)
        assert record is not None
        assert record.tier is MemoryTier.SHORT_TERM
        assert record.truth_status is MemoryTruthStatus.INFERRED
        assert "requires_review" in record.tags


def test_rest_l2_returns_canonical_id_after_merging_new_evidence(tmp_path: Path) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    gate = RestConsolidationGate(config)
    first_item = _item()
    first_scene = _scene()
    first = gate.decide(first_scene, RestReflectionEvaluator().evaluate(first_scene, [first_item]), [first_item])
    assert first.materialized_memory_id
    second_item = replace(first_item, source_memory_id="source-2",
                          provenance={**first_item.provenance, "source_row_id": "source-2"})
    second_scene = replace(first_scene, scene_id="scene-2", source_memory_ids=("source-2",))
    second_evaluation = RestReflectionEvaluator().evaluate(second_scene, [second_item])
    second = gate.decide(second_scene, second_evaluation, [second_item])
    assert second.materialized_memory_id == first.materialized_memory_id
    assert not second.automatic_l3_allowed
    with MemoryTierStore(config.memory_tier_db_path) as store:
        records = store.list_records(tier=MemoryTier.SHORT_TERM)
        assert len(records) == 1
        assert records[0].memory_id == second.materialized_memory_id
        assert records[0].truth_status is MemoryTruthStatus.INFERRED
        assert {e.source_id for e in records[0].evidence} == {"source-1", "source-2"}
        assert store.validate()["ok"] is True


def test_rest_l2_rejects_mismatched_evaluation_before_opening_store(tmp_path: Path) -> None:
    config = JaznConfig(root=tmp_path, rest_shadow_mode=False)
    scene = _scene()
    evaluation = replace(RestReflectionEvaluator().evaluate(scene, [_item()]), scene_id="other-scene")
    with pytest.raises(ValueError, match="rest_evaluation_scene_mismatch"):
        RestConsolidationGate(config).decide(scene, evaluation, [_item()])
    assert not config.memory_tier_db_path.exists()


def test_rest_l2_revocation_after_domain_write_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _server(tmp_path, monkeypatch, bootstrap_background_owner=True) as server:
        path = server.config.memory_tier_db_path
        issuer = server._background_authority
        with MemoryTierStore(path) as store:
            before = store.stats()
        scene = _scene()
        evaluation = RestReflectionEvaluator().evaluate(scene, [_item()])
        original = MemoryTierCoreStore.write_record
        reached_write: list[str] = []

        def revoke_after_write(self: MemoryTierCoreStore, record: MemoryRecord) -> WriteSummary:
            result = original(self, record)
            reached_write.append(record.memory_id)
            assert result.records_written == 1
            assert self.get_canonical_record(record) is not None
            issuer.revoke("rest")
            return result

        with monkeypatch.context() as patch:
            patch.setattr(MemoryTierCoreStore, "write_record", revoke_after_write)
            with issuer.scope("rest", resources=(server.config.rest_cycle_db_path, path)):
                with pytest.raises(BackgroundAuthorityDenied, match="background_grant_revoked"):
                    RestConsolidationGate(server.config, shadow_mode=False).decide(scene, evaluation, [_item()])
        assert len(reached_write) == 1
        with MemoryTierStore(path) as store:
            assert store.get_record(reached_write[0]) is None
            assert store.stats() == before
            assert store.validate()["ok"] is True
