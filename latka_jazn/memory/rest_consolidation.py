from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from typing import Any
import uuid

from latka_jazn.config import JaznConfig
from latka_jazn.core.dedicated_private_context import dedicated_context_enabled
from latka_jazn.memory.memory_tier_core_store import MemoryTierCoreStore
from latka_jazn.memory.memory_promotion_gate import MemoryPromotionGate, PromotionDecision
from latka_jazn.memory.memory_tiers import (
    MemoryKind,
    MemoryTier,
    MemoryTruthStatus,
    ShortTermMemoryPolicy,
    SourceEvidence,
)
from latka_jazn.memory.rest_cycle_store import RestCycleStore
from latka_jazn.memory.rest_contracts import (
    DreamEvaluation,
    DreamScene,
    RestConsolidationDecision,
    RestConsolidationDisposition,
    RestReplayItem,
    canonical_json,
    sha256_text,
)
from latka_jazn.version import schema_version

SCHEMA_VERSION = schema_version("rest_consolidation_gate")


class RestConsolidationGate:
    """Fail-closed bridge from synthetic rest output to, at most, inferred L2."""

    def __init__(
        self, config: JaznConfig, *, shadow_mode: bool | None = None,
        intent_store: RestCycleStore | None = None,
    ) -> None:
        self.config = config
        self.intent_store = intent_store
        if intent_store is not None and intent_store.path != config.rest_cycle_db_path.resolve():
            raise ValueError("rest_l2_intent_store_path_mismatch")
        self.shadow_mode = bool(getattr(config, "rest_shadow_mode", True) if shadow_mode is None else shadow_mode)
        self.promotion_gate = MemoryPromotionGate()

    def decide(
        self,
        scene: DreamScene,
        evaluation: DreamEvaluation,
        replay_items: list[RestReplayItem],
        *,
        decided_at_utc: str | None = None,
    ) -> RestConsolidationDecision:
        if evaluation.scene_id != scene.scene_id:
            raise ValueError("rest_evaluation_scene_mismatch")
        disposition = evaluation.recommended_disposition
        promotion = self.promotion_gate.assess_rest_candidate(
            replay_items,
            target_tier=MemoryTier.SHORT_TERM.value,
            synthetic_source=True,
        )
        anchors = [item for item in replay_items if self.promotion_gate.is_verified_source_anchor(item)]
        reasons = list(evaluation.reasons)
        reasons.extend(promotion.reasons)
        target_tier: str | None = None

        if disposition in {RestConsolidationDisposition.REFLECTION_CANDIDATE, RestConsolidationDisposition.PROCEDURE_CANDIDATE}:
            if promotion.decision is PromotionDecision.DENY:
                disposition = RestConsolidationDisposition.REST_TRANSIENT
                reasons.append("candidate_denied_by_memory_promotion_gate")
            elif promotion.decision is PromotionDecision.REQUIRE_USER_REVIEW:
                disposition = RestConsolidationDisposition.USER_REVIEW_REQUIRED
                reasons.append("candidate_requires_user_review")
            elif self.shadow_mode:
                reasons.append("shadow_mode_no_memory_materialization")
            elif dedicated_context_enabled() and not self.config.memory_availability.persistent_memory_enabled:
                reasons.append("persistent_memory_disabled_no_materialization")
            else:
                target_tier = MemoryTier.SHORT_TERM.value
                reasons.append("materialized_as_inferred_short_term_candidate")

        decision = RestConsolidationDecision(
            decision_id=uuid.uuid4().hex,
            scene_id=scene.scene_id,
            disposition=disposition,
            target_tier=target_tier,
            automatic_l3_allowed=False,
            real_source_anchor_count=len(anchors),
            materialized_memory_id=None,
            reasons=tuple(reasons),
            decided_at_utc=decided_at_utc or datetime.now(timezone.utc).isoformat(),
        )
        if target_tier == MemoryTier.SHORT_TERM.value:
            # Hash the complete logical inputs, not time-of-retry metadata.
            # Schema version is release metadata, not operation identity.
            def logical(value: dict[str, Any]) -> dict[str, Any]:
                return {key: item for key, item in value.items() if key != "schema_version"}

            binding = sha256_text(canonical_json({
                "contract": "rest_l2_materialization/v1",
                "scene": logical(scene.to_dict()),
                "evaluation": logical(evaluation.to_dict()),
                "replay": [logical(item.to_dict()) for item in replay_items],
            }))
            intent_sha: str | None = None
            fresh_intent = True
            if self.intent_store is not None:
                decision, intent_sha, fresh_intent = self.intent_store.prepare_l2_intent(
                    scene, evaluation, replay_items, decision, binding,
                )
            return self._materialize_l2(
                scene, evaluation, anchors, decision, binding,
                intent_sha=intent_sha, fresh_intent=fresh_intent,
            )
        return decision

    def _materialize_l2(
        self,
        scene: DreamScene,
        evaluation: DreamEvaluation,
        anchors: list[RestReplayItem],
        decision: RestConsolidationDecision,
        binding: str,
        *,
        intent_sha: str | None = None,
        fresh_intent: bool = True,
    ) -> RestConsolidationDecision:
        if dedicated_context_enabled() and not self.config.memory_availability.persistent_memory_enabled:
            raise PermissionError("persistent_memory_disabled_no_materialization")
        evidence = tuple(
            SourceEvidence(
                source_type="rest_replay_anchor",
                source_id=item.source_memory_id,
                source_sha256=item.provenance.get("memory_record_content_sha256") or item.content_sha256,
                metadata={
                    "rest_scene_id": scene.scene_id,
                    "rest_scene_sha256": scene.content_sha256,
                    "simulation_kind": scene.simulation_kind.value,
                    "synthetic_source_is_not_factual_evidence": True,
                },
            )
            for item in anchors
        )
        kind = MemoryKind.PROCEDURAL if evaluation.recommended_disposition is RestConsolidationDisposition.PROCEDURE_CANDIDATE else MemoryKind.REFLECTION
        record = ShortTermMemoryPolicy().create(
            kind=kind,
            content=scene.content,
            domain="rest_reflection",
            mode="rest_internal_simulation",
            truth_status=MemoryTruthStatus.INFERRED,
            confidence=max(0.05, min(0.75, evaluation.groundedness * 0.65)),
            importance=max(0.05, min(0.70, evaluation.utility * 0.70)),
            evidence=evidence,
            tags=("rest", "simulated_internal", scene.simulation_kind.value, "requires_review"),
        )
        with MemoryTierCoreStore(self.config.memory_tier_db_path) as store:
            with store.transaction():
                receipt = store.con.execute(
                    "SELECT binding_sha256,decision_json,decision_sha256 FROM rest_l2_materializations WHERE scene_id=?",
                    (scene.scene_id,),
                ).fetchone()
                if receipt is not None:
                    if intent_sha is not None:
                        witness = store.con.execute(
                            "SELECT intent_sha256 FROM rest_l2_intent_bindings WHERE scene_id=?", (scene.scene_id,),
                        ).fetchone()
                        if witness is None or witness[0] != intent_sha:
                            raise ValueError("rest_l2_materialization_intent_witness_mismatch")
                    if receipt["binding_sha256"] != binding:
                        raise ValueError("rest_l2_materialization_binding_mismatch")
                    raw = str(receipt["decision_json"])
                    if sha256_text(raw) != receipt["decision_sha256"]:
                        raise ValueError("rest_l2_materialization_receipt_invalid")
                    payload = json.loads(raw)
                    if not isinstance(payload, dict):
                        raise ValueError("rest_l2_materialization_receipt_invalid")
                    payload["disposition"] = RestConsolidationDisposition(payload["disposition"])
                    payload["reasons"] = tuple(payload["reasons"])
                    settled = RestConsolidationDecision(**payload)
                    if (not settled.decision_id or not settled.decided_at_utc or not settled.materialized_memory_id
                            or canonical_json(settled.to_dict()) != raw
                            or replace(decision, decision_id=settled.decision_id,
                                       decided_at_utc=settled.decided_at_utc,
                                       materialized_memory_id=settled.materialized_memory_id,
                                       schema_version=settled.schema_version) != settled):
                        raise ValueError("rest_l2_materialization_receipt_invalid")
                    if intent_sha is not None and replace(
                        decision, materialized_memory_id=settled.materialized_memory_id,
                    ) != settled:
                        raise ValueError("rest_l2_materialization_intent_decision_mismatch")
                    # An expired/deleted record must not be recreated by
                    # replaying an already settled scene.
                    persisted = store.get_canonical_record(record)
                    if persisted is None or persisted.memory_id != settled.materialized_memory_id:
                        raise ValueError("rest_l2_materialization_record_missing")
                else:
                    if intent_sha is not None and not fresh_intent:
                        raise ValueError("rest_l2_materialization_unsettled_intent")
                    store.write_record(record)
                    persisted = store.get_canonical_record(record)
                    if persisted is None:
                        raise ValueError("rest_l2_materialization_unverified")
                    settled = replace(decision, materialized_memory_id=persisted.memory_id)
                if (persisted.tier is not MemoryTier.SHORT_TERM
                        or persisted.truth_status is not MemoryTruthStatus.INFERRED
                        or not {item.evidence_key for item in record.evidence}.issubset(
                            {item.evidence_key for item in persisted.evidence})):
                    raise ValueError("rest_l2_materialization_unverified")
                if receipt is None:
                    raw = canonical_json(settled.to_dict())
                    store.con.execute(
                        """INSERT INTO rest_l2_materializations(scene_id,binding_sha256,decision_json,decision_sha256)
                           VALUES(?,?,?,?)""",
                        (scene.scene_id, binding, raw, sha256_text(raw)),
                    )
                    if intent_sha is not None:
                        store.con.execute(
                            "INSERT INTO rest_l2_intent_bindings(scene_id,intent_sha256) VALUES(?,?)",
                            (scene.scene_id, intent_sha),
                        )
        # The receipt and memory mutation share the fenced COMMIT; a repeat
        # returns the original decision without refreshing confidence/TTL.
        return settled
