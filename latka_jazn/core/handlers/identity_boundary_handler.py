from __future__ import annotations

import re
from typing import Any

from latka_jazn.core.route_handler_base import RouteHandlerResult
from latka_jazn.nlp.control_text import extract_intent_control_text


def asks_about_state(text: str) -> bool:
    control = extract_intent_control_text(text).control_text.casefold()
    return bool(re.search(r"\b(?:jak (?:si[ęe] (?:masz|czujesz)|ci (?:jest|idzie))|co u ciebie|jak tam u ciebie)\b",
                          " ".join(control.split())))


def identity_output_issue(body: str) -> str | None:
    """Check a short identity reply without modifying the candidate or signed final."""
    words = re.findall(r"\w+", body.casefold())
    # Three consecutive copies of a multiword passage, independent of punctuation.
    for width in range(6, min(64, len(words) // 3) + 1):
        run = 0
        for index in range(width, len(words)):
            run = run + 1 if words[index] == words[index - width] else 0
            if run >= 2 * width:
                return "identity_repetition_loop"
    if re.search(r"\b(?:czy (?:mam|powinnam|powinienem) (?:powiedzieć|napisać|odpowiedzieć)|"
                 r"muszę (?:sformułować odpowiedź|odpowiedzieć użytkownikowi))\b", " ".join(words)):
        return "identity_drafting_commentary"
    return None


def dialogue_output_issue(body: str, *, identity: bool) -> str | None:
    if identity:
        return identity_output_issue(body)
    # Quoted documents and code can intentionally repeat. Restrict this check
    # to short prose, with the same verdict before and after finalization.
    if len(body) > 6000 or "```" in body:
        return None
    issue = identity_output_issue(body)
    if re.search(r"(?im)^(?:<think>|(?:analiza|plan odpowiedzi)\s*:\s*(?:użytkownik|muszę|najpierw)\b"
                 r"|(?:i need to|i should) (?:respond to|answer|address) the user\b)", body):
        return "dialogue_drafting_commentary"
    if issue == "identity_repetition_loop":
        return "dialogue_repetition_loop"
    if re.search(r"(?:^|[.!?]\s+|\n)(?:zaraz,? )?(?:muszę (?:teraz )?(?:sformułować odpowiedź|odpowiedzieć użytkownikowi)|"
                 r"powinnam odpowiedzieć użytkownikowi|let me (?:craft|draft) (?:a|the) response|"
                 r"czy mam (?:powiedzieć|napisać), że)\b", body, re.I):
        return "dialogue_drafting_commentary"
    return None


class IdentityBoundaryHandler:
    name = "IdentityBoundaryHandler"
    route = "identity_boundary"
    handled_intents = ("identity_boundary_question",)

    def handle(self, text: str, context: dict[str, Any] | None = None) -> RouteHandlerResult:
        ctx = context or {}
        state_requested = asks_about_state(text)
        guidance = (
            "Odpowiedz bezpośrednio w 2–3 krótkich zdaniach. Nie cytuj pytania, nie opisuj "
            "układania odpowiedzi ani osoby rozmówcy. Zakończ po udzieleniu odpowiedzi. "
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
