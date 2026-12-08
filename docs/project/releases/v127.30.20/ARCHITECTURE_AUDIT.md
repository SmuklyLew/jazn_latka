# Audyt architektury i osiągalności

## Zakres
Audyt red.1 jest PARTIAL_AUDIT, nie kompletnym grafem. Źródłowy .72: 84454d1066788e5ce187594fed83bd23cf8846e2; porównanie .74: 1bde4846a25535b35806568a9fc6ff5d71eec867; master podczas porównania: 5adef1d6e3c911f9ccd0bf884b32c0364c866481. Wówczas .74 było 1460 commitów przed master, 0 za. 619 różniących się ścieżek poza archiwami (307 dodanych, 312 zmienionych); 11 ścieżek zmienionych .72→.74. Bezpośrednie moduły AUD niezmienione .72→.74. To inwentarz, nie miara jakości.
 
## Docelowa mapa właścicieli (do zweryfikowania)
| Granica | Kanoniczny właściciel do audytu | Zakaz |
|---|---|---|
| Lifecycle | run.py/main.py, CLI, runtime_daemon/supervisor/runtime_root | drugi daemon w kliencie, status wywnioskowany z PID |
| Admission/routing | runtime operation_registry, ingress policy, daemon authority, public owner | implicit replay, zmianę route po admit |
| Generowanie | odpowiedni adapter/model + kontrakt phase-1 | LLM samodzielnie autoryzuje/finalizuje |
| Finalizacja | host_finalization_transaction, finalization_service, pending_store, MessageEnvelope | równoległy finalizer w Studio/host |
| Persistence | runtime stores, SQLite/JSONL, canonical settlement, projections | projekcja jako nowe źródło autorstwa |
| MEMORY | memory root/gateway, tier, generation registry, restore/sync | cross-owner read/write, fallback prywatnej treści |
| Poznanie | engine/cognitive coordinator, NLP/reasoning/affect, learning/rest | przypisywanie wpływu na podstawie importu |
| Narzędzia | access gate + execution controller i autoryzowany registry | callback spoza scope |
| Studio | kanoniczne usługi CLI, RunStore/TPA | drugi business layer |
 
## Metoda
T00 i CP6: wylistować tracked pliki konkretnego Git tree, wykluczyć archive/archives/.archives, venv, cache, build, vendor. Zidentyfikować entrypoints, plugin rejestracje, importy AST, lazy import, dynamiczne dispatch/callback, subprocess, IO i mutation sinks; nie utożsamiać import graph z call graph. Dla każdej krawędzi źródło/symbol/linia, typ sync/async/IPC, stan/capability i zaufanie. Oznaczyć dynamiczną nierozstrzygniętą krawędź UNKNOWN; instrumentacja realnych syntetycznych tur potwierdza osiągalność. Wyznaczyć SCC/cykle, unreachable candidates, zduplikowane odpowiedzialności; nie usuwać bez dowodu nieosiągalności i zachowania kontraktów. Zbudować mapę read/write/lock order, owner i provenance. Szczególne ryzyka: KnowledgeFabric() bez retrievera w engine_construction, voice adapters deklaratywne, role NLP adapter/resource, ModuleResponsibilityMap skanuje rglob. 
Hierarchia: present → constructible → callable → reachable_from_turn → effect_observed → persistence_verified → live_verified. Poziom N wymaga dowodu adekwatnego do funkcji; jeżeli persistence nie dotyczy, oznacz jawne N/A z uzasadnieniem, nie dopisuj faktu. A1/A2: porównać wynik audytu i zestawić alternatywy, test ablation on/off na stałym modelu/danych/seed; usunięcie tylko przy zachowaniu zachowania i odwracalności.
 
## Artefakty do wytworzenia
Graph nodes/edges JSON z wersją schematu, inventory CSV, owner map, unresolved dynamic edges, trace IDs (synthetic), lock/mutation map, test evidence, benchmark. Nie tworzyć osobnego autorytetu runtime. Każdy artifact związany z SHA i środowiskiem. AUD-015 zakończony dopiero gdy canonical entries i faktyczne trace potwierdzają graph, a pozostałe niepewności są jawne. AUD-013/016 wymagają benchmarków z ACCEPTANCE_MATRIX, nie intuicji.

## Rewizja 2 — rozliczenie osiągalności i decyzji
Każdy node i edge grafu ma stabilny ID, source SHA, symbol, kind, owner, capability, evidence level; runtime trace wiąże case i lineage. Węzły nieosiągalne są kandydatami do przeglądu, nie automatycznego usunięcia. T00-A rejestr wymagań rozlicza źródła, CP6 graf integracyjny, A1 pogłębioną ewaluację dynamiczną, A2 zmiany dopiero po równoważności. Wykorzystać [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) i [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md); nie wprowadzać równoległego rejestru wykonawczego. AUD-006 triage przed zmianami P0; wybór indeksu ADR-002 po CP5-B0. Moduły autonomii wymagają mapy scheduler/goal→authority→effect→settlement, także gdy model niedostępny.
