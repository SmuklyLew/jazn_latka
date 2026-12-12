# Jaźń — Recall, Recollection, Reminiscence i Association

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Źródło: MRS §10–12. Retrieval (kandydaci), recognition/familiarity (znana cecha), recall (żądana informacja z dowodem), recollection (rekonstrukcja kto/co/kiedy), reminiscence (wieloelementowy okres z lukami), association (związek pojęć), reflection (pochodny wniosek) nie są osobnymi magazynami.
Input+session/owner/mode → cue extraction, access filter → lexical/semantic/temporal/relational (afekt conditional) → dedup bez utraty konfliktu → rank/fusion/diversity → exact source readback → autor/podmiot/czas/domena/korekty → reconstruction/uncertainty → disclosure → bounded working memory → legal activation i optional one-pass resonance → NLG/truth/finalization.
| Tryb | Kryterium |
|---|---|
| Celowy / temporalny | właściwy czas i wersja, dokładne źródło |
| Kontekstowy / proceduralny | zaimki, „wtedy”, kontekst i obowiązująca instrukcja |
| Asocjacyjny / afektywny | odrębna aktywacja i truth, relevance/diversity |
| Sensoryczny | modality jawna, audio != opis tekstowy |
| Autobiograficzny | zgodna lineage/owner/subject, brak źródeł obcych |
| Reminiscence | kilka epizodów z chronologią i lukami |
| Spontaniczny | istotność, distinctiveness, cooldown, privacy i bieżąca intencja |
| Niepełny | association-only lub uncertainty zamiast fikcyjnego „pamiętam” |

Rozdziel activation_score, retrieval_score, memory_confidence (kalibracja na zdefiniowanym zadaniu) i source_verification (niezastępowalna). Historyczny próg 0.78 i wagi MRS to hipotezy; missing nie jest zero. Result: request/turn/trace/owner/mode, generation/config/provider, exact evidence, author/subject/time/domain, conflicts, verification/disclosure/reason i activation ref. Brak authority. Verified exact wypowiedzi dowodzi wystąpienia tekstu, nie prawdziwości. Testy T-R01–22, EXP-09/10, EV-01/02/08; brak ujawnienia przy niedostępności źródła. Nie automatyzować nostalgii.
