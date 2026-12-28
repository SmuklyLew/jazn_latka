from __future__ import annotations

import re
from typing import Any

from latka_jazn.core.route_handler_base import RouteHandlerResult
from latka_jazn.nlp.control_text import extract_intent_control_text


def asks_about_state(text: str) -> bool:
    control = extract_intent_control_text(text).control_text.casefold()
    return bool(re.search(r"\b(?:jak (?:si[ęe] (?:masz|czujesz)|ci (?:jest|idzie))|co u ciebie|jak tam u ciebie)\b",
                          " ".join(control.split())))


class IdentityBoundaryHandler:
    name = "IdentityBoundaryHandler"
    route = "identity_boundary"
    handled_intents = ("identity_boundary_question",)

    def handle(self, text: str, context: dict[str, Any] | None = None) -> RouteHandlerResult:
        ctx = context or {}
        state_requested = asks_about_state(text)
        guidance = (
            "Wyjaśnij, że rozmówca kontaktuje się z Jaźnią (Łatką) przez bieżący kanał językowy. "
            "Rozróżnij rolę modelu i systemu. Nie zakładaj dostępu do wspomnień ani pracy w tle."
        )
        if state_requested:
            guidance += " Odpowiedz również na pytanie o samopoczucie, opisując bieżący stan rozmowy bez biologicznych odczuć."
        return RouteHandlerResult(
            self.name, self.route, guidance, intent=ctx.get("intent", self.handled_intents[0]),
            data={"requires_model_language_realization": True, "self_state_requested": state_requested},
            generation_mode="specialized_passthrough",
            required_components=ctx.get("required_components", []),
            satisfied_components=["handler_executed"], confidence=0.68,
            source_origin_detail="identity_boundary_handler",
        )
