"""Bounded literal facts from declarative statements in accepted session turns."""
from __future__ import annotations

import re
from typing import Any

from latka_jazn.core.message_envelope import strip_recognized_visible_envelope


# Restrict deterministic extraction to questions about a single named field.
# A field with a qualifier ("nazwa projektu" vs "nazwa miasta") is distinct.
_FIELD = r"(?:nazw[aę]|hasł[oa]|kod|numer|liczb[ęa]|termin|kolor|miejsce)"
_QUERY = re.compile(
    rf"(?:jak(?:i|ą|ie|iego)|któr(?:y|ą|e))\s+(?P<field>{_FIELD}(?:\s+\w+){{0,3}}?)\s+"
    r"(?:ci\s+)?(?:wcześniej\s+|przed chwilą\s+)?"
    r"(?P<verb>(?:poda|napisa|wymieni|zaproponowa|wybra|ustali)ł(?:am|em|aś|eś|iśmy|yśmy))"
    r"(?:\s+(?:wcześniej|w tej rozmowie|w tej sesji))?\s*[?.!]?", re.I,
)
_REMINDER = re.compile(
    rf"(?:przypomnij(?: mi)?|podaj) (?:moj[ąe] )?(?P<field>{_FIELD}(?: [\w-]+){{0,3}}?)"
    r"(?: (?:zapisane|podan[ąey]|ustalon[ąey]))? (?:z tej (?:rozmowy|sesji)|w tej (?:rozmowie|sesji))[.?!]?", re.I,
)
_FORMAT = re.compile(r"(?:odpowiedz|podaj|napisz) (?:tylko|sam[ąo]) (?:liczb[ąę]|nazw[ąę]|hasł(?:o|em)|kod(?:em)?)[.!]?$", re.I)
_CONDITION = re.compile(
    r"(?:jeżeli|jeśli|gdy) nie pamiętasz[, ]+(?:to )?(?:powiedz|napisz|odpowiedz)"
    r"[\s,:„\"']+nie pamiętam[”\"'.! ]*$", re.I,
)
_NOMINATIVE = {"nazwę": "nazwa", "liczbę": "liczba", "hasła": "hasło"}
UNKNOWN = "Nie mam jednoznacznego zapisu tej informacji w tej sesji."
CONFLICT = "W tej sesji padły różne wartości. Którą wypowiedź masz na myśli?"


def without_conditional_absence(text: str) -> str:
    return _CONDITION.sub("", text.strip()).strip()


_PROJECT = re.compile(
    r"(?:(?:chciał(?:a)?bym,?\s+żebyś\s+)?(?:zapamięta(?:j|ła|ł)|zapisz|zanotuj)\s*[:,]?\s*(?:że\s+)?)?"
    r"(?:(?:mój|nasz|ten)\s+)?(?:nowy\s+)?(?:projekt\s+(?:nosi nazwę|nazywa się|ma nazwę|to)|nazwa projektu\s*(?:to|:))"
    r"\s+[„«\"]?(?P<name>[\w-]+(?: [\w-]+){0,7})[”»\"]?", re.I,
)
_CODE = re.compile(r"(?:jego )?(?:kod|numer(?: identyfikacyjny)?|identyfikator)(?: projektu)?"
                   r"\s*(?:to|:|=|wynosi)\s*(?P<value>[\w-]{1,48})", re.I)
_DATE = re.compile(r"(?:rozpoczęcie prac|początek prac|start(?: projektu)?)"
                   r"(?: zaplanowa[łl](?:em|am)| zaplanowano| planujemy| przypada)? (?:na |to )?"
                   r"(\d{1,2}) ([a-ząćęłńóśźż]+) (\d{4})(?: roku| r)?", re.I)
_MONTHS: dict[str, int] = {name: index for index, name in enumerate(
    "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split(), 1
)}
_OWNER = re.compile(r"za (dokumentację|testy) odpowiada ([^\W\d_]+(?:-[^\W\d_]+)?)", re.I)
_FIELDS = ("nazwa projektu", "kod projektu", "termin projektu", "dokumentacja", "testy")


def project_facts(text: str) -> list[dict[str, str]]:
    """Bind explicit fields to a single declaration. Never join separate turns."""
    from datetime import date
    if re.search(r"\bnie (?:zapamięt\w*|zapis\w*|notuj|zachowuj)\b", text, re.I):
        return []
    projects: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw in re.split(r"(?<=[.!?])\s+|\n", text):
        sentence = " ".join(raw.split()).rstrip(".!")
        if not sentence or sentence.endswith("?"):
            current = None
            continue
        parts = re.split(r"\s*[,;]\s*(?:(?:a|i|natomiast|oraz) )?|\s+(?:i|oraz) (?=(?:jego |kod |numer |za ))",
                         re.sub(r"^((?:chciał(?:a)?bym,? żebyś )?zapamięta(?:j|ła|ł)|zapisz|zanotuj), (?:że )?", r"\1 ", sentence, flags=re.I),
                         flags=re.I)
        # Keep the optional comma in "chciałbym, żebyś".
        if len(parts) > 1 and parts[0].casefold() in ("chciałbym", "chciałabym"):
            parts[:2] = [parts[0] + " " + parts[1]]
        if match := _PROJECT.fullmatch(parts[0]):
            current = {_FIELDS[0]: match["name"]}
            projects.append(current)
            parts.pop(0)
        if current is None:
            continue
        for part in parts:
            if code := _CODE.fullmatch(part):
                field, value = _FIELDS[1], code["value"]
            elif when := _DATE.fullmatch(part):
                day, month, year = when.groups()
                try:
                    date(int(year), _MONTHS.get(month.lower(), 0), int(day))
                except ValueError:
                    continue
                field, value = _FIELDS[2], f"{day} {month} {year}"
            elif owner := _OWNER.fullmatch(part):
                field = _FIELDS[3] if owner[1].lower() == "dokumentację" else _FIELDS[4]
                value = owner[2]
            else:
                current = None
                break
            if field in current and current[field] != value:
                current[field] = ""
            else:
                current[field] = value
    return [p for p in projects if p.get(_FIELDS[1])]


def project_statements(text: str) -> list[tuple[str, str]]:
    return [(p[_FIELDS[0]], p[_FIELDS[1]]) for p in project_facts(text)]


def project_query(question: str) -> str | None:
    q = " ".join(question.lower().split()).rstrip("?.!")
    # Only route complete requests. An extra instruction or a different
    # project must never be silently discarded by the exact fact path.
    if re.fullmatch(
        r"(?:podaj|przypomnij(?: mi)?|wymień) (?:wszystkie )?(?:szczegóły|dane) (?:naszego |tego )?projektu"
        r"(?:[.:] (?:jak się nazywa|jak nazywa się projekt), jaki ma (?:numer|kod|identyfikator)"
        r"(?: identyfikacyjny)?, kiedy (?:rozpoczynamy|zaczynamy) prac[ęe] (?:i|oraz) kto za co odpowiada)?", q
    ):
        return "szczegóły projektu"
    if re.fullmatch(r"(?:podaj|przypomnij(?: mi)?) (?:nazwę|nazwę projektu),? (?:i )?"
                    r"(?:kod|numer(?: identyfikacyjny)?)(?: projektu)?,? (?:i )?(?:datę|termin)"
                    r"(?: rozpoczęcia prac| startu)? (?:i|oraz) (?:osoby odpowiedzialne|podział obowiązków)", q):
        return "szczegóły projektu"
    if q in ("podaj wszystkie dane projektu", "przypomnij mi szczegóły projektu", "podaj szczegóły projektu"):
        return "szczegóły projektu"
    if re.fullmatch(r"(?:podaj|jaki jest) (?:numer(?: identyfikacyjny)?|identyfikator) projektu", q):
        return _FIELDS[1]
    if re.fullmatch(r"(?:kiedy (?:rozpoczynają się prace|rusza projekt|zaczynamy prace)|"
                    r"na kiedy zaplanowałem rozpoczęcie prac|podaj termin projektu)", q):
        return _FIELDS[2]
    if re.fullmatch(r"kto odpowiada za dokumentację(?:(?: i |, a kto za | oraz )(?:za )?testy)?", q):
        return "zespół projektu" if q.endswith("testy") else _FIELDS[3]
    if q == "kto odpowiada za testy":
        return _FIELDS[4]
    return None


def project_value(project: dict[str, str], field: str) -> str:
    if field == "nazwa i kod projektu":
        return project[_FIELDS[0]] + " — " + project[_FIELDS[1]]
    if field in ("szczegóły projektu", "zespół projektu"):
        keys = _FIELDS if field == "szczegóły projektu" else _FIELDS[3:]
        if all(project.get(k) for k in keys):
            return ", ".join(f"{k} – {project[k]}" for k in keys)
        return ""
    return project.get(field, "")


def fact_request(text: str) -> tuple[str, str] | None:
    question = without_conditional_absence(text)
    question = re.sub(r"^łatko[,!]?\s+", "", question, flags=re.I)
    question = re.sub(r"^(przypomnij(?: mi)?|podaj|wymień),?\s+proszę,?\s+", r"\1 ", question, flags=re.I)
    question = re.sub(r"^(?:proszę,? |czy możesz |możesz )", "", question, flags=re.I)
    question = re.sub(r"^przypomnieć ", "przypomnij ", question, flags=re.I)
    if re.search(r"\b(?:wczoraj\w*|inn(?:ej|ą) sesj\w*|poprzedni\w* czat\w*|sprzed)\b", question, re.I):
        return None
    if re.fullmatch(r"(?:co|jaki pomysł) (?:mi )?(?:wcześniej |przed chwilą )?zaproponowałaś[?.!]?", question, re.I):
        return "propozycja", "assistant"
    question = _FORMAT.sub("", question).strip()
    if re.fullmatch(r"co (?:wcześniej |w tej rozmowie )?(?:ustaliliśmy|postanowiliśmy)[?.!]?", question, re.I):
        return "ustalenie", "user"
    if re.fullmatch(r"(?:podaj|przypomnij(?: mi)?|wymień) (?:nazwę i kod|kod i nazwę) projektu[.!?]?"
                    r"|jak (?:się nazywa|nazywa się) (?:nasz )?projekt i jaki (?:jest jego|ma) kod[?]?", question, re.I):
        return "nazwa i kod projektu", "user"
    if re.fullmatch(r"(?:podaj|przypomnij(?: mi)?) (?:mi )?kod projektu[.!?]?|jaki jest kod projektu\??", question, re.I):
        return "kod projektu", "user"
    if re.fullmatch(r"(?:podaj|przypomnij(?: mi)?) nazwę projektu[.!?]?|jak (?:się nazywa|nazywa się) (?:nasz )?projekt\??", question, re.I):
        return "nazwa projektu", "user"
    if field := project_query(question):
        return field, "user"
    match = _QUERY.fullmatch(question) or _REMINDER.fullmatch(question)
    if not match:
        return None
    words = match["field"].casefold().split()
    words[0] = _NOMINATIVE.get(words[0], words[0])
    role = "assistant" if (match.groupdict().get("verb") or "").casefold().endswith(("aś", "eś")) else "user"
    return " ".join(words), role


def _declarations(source: str) -> list[str]:
    """Split only before a second explicit field. Preserve quoted and negative text."""
    result = []
    for raw in re.split(r"(?<=[.!?])\s+|\n", source):
        sentence = raw.strip()
        if _PROJECT.fullmatch(sentence):
            continue
        if not sentence.endswith("?"):
            sentence = re.sub(r"^(?:zapamiętaj|zapisz|zanotuj)\s*[:,]?\s*(?:że\s+)?", "", sentence, flags=re.I)
        # Do not turn a negated instruction or a hypothetical example into a fact.
        if re.match(rf"^(?:(?:mój|moja|nasz|nasza)\s+)?{_FIELD}\b", sentence, re.I):
            result.extend(re.split(rf"(?:, ?(?:a |i )?|; ?| i )(?={_FIELD}(?: \w+){{0,3}}? (?:to|jest) )",
                                   sentence, flags=re.I))
        else:
            result.append(sentence)
    return result


def resolve_fact(request: tuple[str, str], records: list[dict[str, Any]]) -> dict[str, Any]:
    field, role = request
    declaration = re.compile(
        rf"(?P<correction>(?:poprawka|korekta)\s*[:,]\s*)?(?:moj[ae]|mój|nasz[ae]?)?\s*{re.escape(field)}"
        r"(?:\s*[:=]\s*|\s+(?:to|jest)\s+)(?P<value>[^?!\r\n]{1,160}?)\.?", re.I,
    )
    candidates: dict[str, tuple[str, dict[str, Any]]] = {}
    for record in records:
        source = str(record.get(f"{role}_text") or "")
        if role == "user" and field in (*_FIELDS, "nazwa i kod projektu", "szczegóły projektu", "zespół projektu"):
            for project in project_facts(source):
                value = project_value(project, field)
                if value:
                    candidates[value.casefold()] = (value, record)
        if role == "assistant":
            source = strip_recognized_visible_envelope(source)
        sentences = _declarations(source) if role == "user" else re.split(r"(?<=[.!?])\s+|\n", source)
        for sentence in sentences:
            match = declaration.fullmatch(sentence.strip())
            if not match and field == "propozycja":
                match = re.fullmatch(r"(?P<correction>poprawka:\s*)?(?:proponuję|zaproponowałam)\s+(?P<value>[^.!?\r\n]{1,160})\.?", sentence.strip(), re.I)
            if not match and field == "ustalenie":
                match = re.fullmatch(r"(?P<correction>poprawka:\s*)?(?:ustaliliśmy|postanowiliśmy)(?:,? że)?\s+(?P<value>[^.!?\r\n]{1,160})\.?", sentence.strip(), re.I)
            if match:
                if match["correction"]:
                    candidates.clear()
                value = match["value"].strip()
                candidates[value.casefold()] = (value, record)
    metadata = {"request": {"role": role, "fragment": "field_value"}}
    if len(candidates) != 1:
        return {**metadata, "ok": False, "status": "ambiguous" if candidates else "not_found"}
    value, record = next(iter(candidates.values()))
    return {**metadata, "ok": True, "status": "found", "text": value,
            "source": "accepted_session_turn_record", "turn_id": record["turn_id"],
            "trace_id": record["trace_id"], "record_sha256": record.get("record_sha256")}


def fact_answer(result: dict[str, Any]) -> str:
    if result.get("ok"):
        return str(result["text"])
    return CONFLICT if result.get("status") == "ambiguous" else UNKNOWN
