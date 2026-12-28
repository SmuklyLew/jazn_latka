from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any

from latka_jazn.core.model_context_compiler import compile_model_context
from latka_jazn.core import host_response_candidate_guard
from latka_jazn.core.message_envelope import clean_model_generated_body
from latka_jazn.core.model_executor_preflight import ModelExecutorPreflight, resolve_model_executor
from latka_jazn.core.nlg_planner import build_nlg_plan
from latka_jazn.core.operational_thought_frame import build_operational_thought_frame
from latka_jazn.core.response_candidate_evaluator import evaluate_response_candidate, select_best_candidate
from latka_jazn.core.response_candidate_generator import generate_response_candidates


@dataclass(slots=True)
class ModelGuidedSynthesis:
    used: bool
    body: str
    status: str
    provider: str
    model: str
    reason: str
    sources: list[dict[str, Any]]
    source_origin: str = "runtime_fallback"
    endpoint_used: str | None = None
    adapter_response: dict[str, Any] | None = None
    candidate_validation: dict[str, Any] | None = None
    candidate_evaluations: list[dict[str, Any]] | None = None
    host_generation_context: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelGuidedResponseSynthesizer:
    """Pozwala modelowi sformułować wypowiedź, ale nie oddaje mu pamięci ani sterowania Jaźnią."""

    PROTECTED_INTENTS = {
        "runtime_exact_quote_request",
        "runtime_source_question",
        "file_operation_request",
        "external_research_request",
        "dictionary_network_lookup_request",
        "current_time_question",
        "time_awareness_question",
        "creative_text_formatting",
        "runtime_health_check",
        "runtime_health_check_after_update",
        "runtime_activation_status_question",
        "presence_check",
        "identity_presence_check",
        "identity_continuity_check",
    }

    def synthesize(
        self,
        *,
        adapter: Any,
        user_text: str,
        draft_body: str,
        detected_intent: str,
        route: str,
        cognitive_frame: dict[str, Any],
        response_policy: dict[str, Any],
        executor_preflight: ModelExecutorPreflight | None = None,
    ) -> ModelGuidedSynthesis:
        preflight = executor_preflight or resolve_model_executor(adapter)
        status = adapter.describe() if hasattr(adapter, "describe") else {"status": "unknown"}
        adapter_id = str(status.get("adapter_id") or status.get("name") or "none")
        provider = str(status.get("provider") or adapter_id)
        model = str(status.get("model") or status.get("model_name") or "none")
        if preflight.executor == "host_bridge":
            context = self._build_context(
                user_text=user_text,
                draft_body=draft_body,
                detected_intent=detected_intent,
                route=route,
                cognitive_frame=cognitive_frame,
                response_policy=response_policy,
            )
            return ModelGuidedSynthesis(
                False, draft_body, "host_visible_generation_requested", provider, model,
                preflight.reason, [], source_origin="chatgpt_host_bridge",
                host_generation_context=host_response_candidate_guard.build_host_generation_context(
                    context,
                    detected_intent=detected_intent,
                    route=route,
                ),
            )
        if preflight.executor == "unavailable":
            return ModelGuidedSynthesis(
                False, draft_body, str(status.get("status") or "not_configured"),
                provider, model, preflight.reason, [],
            )
        if detected_intent in self.PROTECTED_INTENTS or bool(response_policy.get("exact_runtime_required")):
            return ModelGuidedSynthesis(False, draft_body, "skipped", str(status.get("name") or "unknown"), str(status.get("model") or "unknown"), "intent_requires_exact_runtime_or_external_source", [])

        context = self._build_context(
            user_text=user_text,
            draft_body=draft_body,
            detected_intent=detected_intent,
            route=route,
            cognitive_frame=cognitive_frame,
            response_policy=response_policy,
        )
        if detected_intent == "identity_boundary_question" and provider == "ollama":
            context["output_instructions"].insert(
                0, "W tej turze język generuje lokalny model przez Ollamę. Nie przypisuj wypowiedzi ChatGPT."
            )
        nlg_plan = context.get("nlg_plan") or {}
        candidates = generate_response_candidates(
            adapter=adapter,
            nlg_plan=nlg_plan,
            model_context=context,
            fallback_body=draft_body,
            max_candidates=3,
            adapter_system_context=context,
        )
        evaluations = [
            evaluate_response_candidate(
                candidate=candidate,
                nlg_plan=nlg_plan,
                model_context=context,
                response_policy=response_policy,
            )
            for candidate in candidates
        ]
        selected = select_best_candidate(candidates, evaluations)
        # Diagnostics are metadata-only: never persist raw model text or memory excerpts.
        candidate_evaluations = [
            {
                "candidate_id": item.candidate_id,
                "source": next((c.source for c in candidates if c.candidate_id == item.candidate_id), "unknown"),
                "accepted": item.accepted,
                "score": item.score,
                "violations": list(item.violations),
                "selected": item.candidate_id == selected.candidate_id,
            }
            for item in evaluations
        ]
        selected_evaluation = next(
            (evaluation for evaluation in evaluations if evaluation.candidate_id == selected.candidate_id),
            None,
        )
        if selected.source != "model_adapter":
            return ModelGuidedSynthesis(
                False,
                draft_body,
                selected.status,
                selected.provider,
                selected.model,
                "selected_runtime_fallback_candidate",
                [],
                endpoint_used=selected.endpoint_used,
                adapter_response=selected.adapter_response or None,
                candidate_validation=(
                    selected_evaluation.to_dict()
                    if selected_evaluation
                    else None
                ),
                candidate_evaluations=candidate_evaluations,
            )
        body = self._clean(selected.text)
        if not body:
            return ModelGuidedSynthesis(False, draft_body, selected.status, selected.provider, selected.model, "selected_candidate_empty_after_clean", [],
                                        adapter_response=selected.adapter_response, candidate_evaluations=candidate_evaluations)
        sources = self._sources_for_candidate(selected, context)
        reason = "generated_from_grounded_memory_context" if sources else "generated_from_jazn_cognitive_context"
        return ModelGuidedSynthesis(
            True,
            body,
            selected.status,
            selected.provider,
            selected.model,
            reason,
            sources,
            source_origin=selected.source_origin,
            endpoint_used=selected.endpoint_used,
            adapter_response=selected.adapter_response or None,
            candidate_validation=selected_evaluation.to_dict() if selected_evaluation else None,
            candidate_evaluations=candidate_evaluations,
        )

    @staticmethod
    def _sources_for_candidate(candidate: Any, context: dict[str, Any]) -> list[dict[str, Any]]:
        used = {str(item_id) for item_id in getattr(candidate, "used_memory_item_ids", []) or []}
        if not used:
            return []
        sources: list[dict[str, Any]] = []
        for item in context.get("allowed_memory_items") or []:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("item_id") or "")
            if item_id in used:
                sources.append(
                    {
                        "item_id": item_id,
                        "source": item.get("source"),
                        "timestamp": item.get("timestamp"),
                        "confidence": item.get("confidence"),
                        "relevance_reason": item.get("relevance_reason"),
                    }
                )
        return sources

    @staticmethod
    def _clean(text: str) -> str:
        return clean_model_generated_body(text)

    @staticmethod
    def _build_context(
        *,
        user_text: str,
        draft_body: str,
        detected_intent: str,
        route: str,
        cognitive_frame: dict[str, Any],
        response_policy: dict[str, Any],
    ) -> dict[str, Any]:
        packets = cognitive_frame.get("cognitive_packets") or {}
        nlg_plan = build_nlg_plan(
            user_text=user_text,
            cognitive_frame=cognitive_frame,
            response_policy=response_policy,
            route=route,
            detected_intent=detected_intent,
        )
        thought_frame = build_operational_thought_frame(
            user_text=user_text,
            nlg_plan=nlg_plan,
            cognitive_frame=cognitive_frame,
            response_policy=response_policy,
        )
        packet = compile_model_context(
            user_text=user_text,
            cognitive_frame=cognitive_frame,
            nlg_plan=nlg_plan,
            thought_frame=thought_frame,
            response_policy=response_policy,
        )
        context = packet.to_dict()
        # Explicit natural-language guidance survives the bounded Ollama context
        # compiler; diagnostic tags alone do not teach the model the truth boundary.
        original_instructions = list(context.get("output_instructions") or [])
        instructions: list[str] = []
        if detected_intent == "identity_boundary_question":
            from latka_jazn.core.handlers.identity_boundary_handler import IdentityBoundaryHandler
            instructions.append(IdentityBoundaryHandler().handle(user_text).body)
        if detected_intent in {
            "self_state_question", "reciprocal_self_state_question",
            "affective_self_state_reality_check", "self_preference_question",
        }:
            instructions.append(
                "Pytanie o Twój stan: opisz naturalnie bieżący stan rozmowny i "
                "operacyjny (np. na czym skupiasz uwagę), a także wyraźnie zaznacz, "
                "że nie jest to biologiczne samopoczucie ani prywatne życie poza "
                "działającym runtime. Nie przypisuj sobie pamięci autobiograficznej "
                "bez zweryfikowanego źródła. Nie zamieniaj odpowiedzi w raport."
            )
        retry_feedback = response_policy.get("retry_validation_feedback")
        if isinstance(retry_feedback, dict) and retry_feedback.get("source") == "runtime_answer_validator":
            allowed = {"operational_state", "truth_boundary", "no_random_memory_excerpt"}
            missing = [
                item for item in retry_feedback.get("missing_required_components") or []
                if isinstance(item, str) and item in allowed
            ]
            if missing:
                instructions.append(
                    "Poprzedni kandydat został odrzucony. W nowej wypowiedzi "
                    "zrealizuj brakujące wymagania: " + ", ".join(missing) +
                    ". Użyj faktów z runtime; samo powtórzenie etykiet nie wystarczy."
                )
        # The local context compiler fits list items in order. Put truth and
        # repair requirements first so a tight budget does not drop them.
        context["output_instructions"] = list(dict.fromkeys([*instructions, *original_instructions]))
        verified_draft = response_policy.get("verified_self_state_draft")
        if (
            detected_intent in {
                "self_state_question", "reciprocal_self_state_question",
                "affective_self_state_reality_check", "self_preference_question",
            }
            and isinstance(verified_draft, dict)
            and verified_draft.get("source") == "runtime_validated_self_state_handler"
        ):
            # The bounded local compiler applies an independent allowlist,
            # privacy screen and size gate before passing this to Ollama.
            context["verified_self_state_draft"] = verified_draft
        context.update(
            {
                "user_message": user_text,
                "detected_intent": detected_intent,
                "route": route,
                "response_policy": response_policy,
                "draft_runtime_body": draft_body,
                "identity_continuity": cognitive_frame.get("identity_continuity") or {},
                "truth_boundary": cognitive_frame.get("truth_boundary") or cognitive_frame.get("truth_boundary_check") or {},
                "logical_reasoning": cognitive_frame.get("logical_reasoning") or {},
                "operational_awareness": cognitive_frame.get("operational_awareness") or {},
                "self_state_runtime": cognitive_frame.get("self_state_runtime") or {},
                "neurocognitive_cycle": cognitive_frame.get("neurocognitive_cycle") or {},
                "cognitive_packets": {
                    "dominant_packet": packets.get("dominant_packet"),
                    "packets": (packets.get("packets") or [])[:6],
                    "reply_guidance": (packets.get("reply_guidance") or [])[:8],
                },
                "polish_reasoning": cognitive_frame.get("polish_reasoning") or {},
                "knowledge_fabric": cognitive_frame.get("knowledge_fabric") or {},
                "lexical_intelligence": cognitive_frame.get("lexical_intelligence") or {},
                "cognitive_runtime_plan": cognitive_frame.get("cognitive_runtime_plan") or {},
                "dialogue_context": cognitive_frame.get("dialogue_context") or {},
            }
        )
        return context
