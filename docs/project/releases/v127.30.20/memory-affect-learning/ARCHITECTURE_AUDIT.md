# Jaźń — audyt architektury i granice dowodu

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Źródło: pełne MRS i research §13.2, parent architektura i AGENTS. Audyt w tej redakcji dokumentacyjny/statyczny, brak dynamicznego grafu i lokalnego wykonania.
| Obszar | Stan odniesienia | Wymagany audyt |
|---|---|---|
| main-first daemon | istniejące kontrakty run.py/main.py | actual callers, jeden writer, authority/epoch, finalization i recovery |
| MRS Python-first | tools/rebuild_memory.py i protokół Test00–Final | parser coverage, no parallel importer, bounded RAM i real GUI |
| L0/FTS/LocalHash | rzeczywista treść i odrębne hashe | source readback w turze, generation/owner, baseline jakości |
| Legacy affect | emotions.py, emotion_layers.py, affective_granularity.py, affect_mixer.py, self_state_affective_bridge.py | inventory writerów i consumerów, rola adapter/advisory/realizer/superseded |
| EmotionEngine v2 | plan, nie potwierdzony cutover | jedna fasada, integrator, trace, atomic persistence |
| NLG i reasoning | A4/EV/NLG-V | state vs planning vs realization vs accepted final |
| Rest/Replay/Dream | wymagania funkcjonalne | actual cancel/restart, synthetic boundary |
| Wagi uczone | brak dowodu własnego treningu | isolated artifact, holdout, retention i rollback |
| JSS/TPA | kontrakt, nie wykonanie | parity canonical services, immutable scenarios i real Windows |

```text
oryginały read-only -> MRS -> L0 -> wersjonowane projekcje
stimulus -> pre-memory appraisal -> memory_probe_need
   -> owner/source eligibility -> retrieval -> exact source readback
   -> MemoryUseGate -> legal activation -> max 1 bounded resonance / OFF
   -> integrator/proposed state -> bounded cognition/NLG/truth
   -> canonical accepted finalization -> durable effects, trace, episode
   -> read-only projekcje JSS/MRS/Test Studio
zaakceptowane przykłady -> osobno autoryzowany offline research -> model candidate
```
Graf logiczny, nie ustalenie fizycznego flow. Audyt entrypointów CLI/MCP/JSS/MRS/worker: callsite, authority, input/output, lock order, transakcja, wyjątki, retry, shutdown, consumer i źródło dowodu. Capability ladder present→constructible→callable→reachable_from_turn→effect_observed→persistence_verified→live_verified. Każdy etap z osobnym evidence. Nie usuwać legacy na podstawie nazwy. Nie tworzyć nowego globalnego EventBus i drugiego finalizatora.
