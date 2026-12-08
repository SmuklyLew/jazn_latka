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

## Przekrój NLG MASTER/DEV — 2026-12-08

Źródło analityczne: `JAZN_Analiza_MASTER_DEV_NLG_2026-12-08.md`, rewizja 1.0, SHA-256 `905e2ac5aa861770fe0b03cd5c582eb91df9c9cbb44e8c105aa257929b5f531d` (oryginał dostarczony przez operatora; nie kopiować prywatnych źródeł do Git bez zgody). Odczyt refów i blobów przez GitHub potwierdził MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481` (.74) i DEV `0701f5f690a6e99f44bb66a92f88b63df679fa2a` (.87); relacja 1564 ahead / 0 behind wg wcześniejszego porównania tych samych SHA. .90 jest lokalnym kandydatem odrębnym od DEV .87. Audyt statyczny nie jest live proof, nie jest audytem całej różnicy i nie potwierdza historycznej architektury Drive. Dla źródłowego dokumentu liczba linii zależała od sposobu zliczenia końcowego separatora; nie jest miarą funkcjonalności.

Ścieżki względem `latka_jazn/core/`; pełne identyfikatory blobów ponownie sprawdzone:

| Plik | MASTER blob | DEV blob |
|---|---|---|
| response_generation_mode.py | 7de9111746231272cb3b312276e3b73b79d5607a | 7de9111746231272cb3b312276e3b73b79d5607a |
| model_guided_response_synthesizer.py | 01a72d8f0d8761a7bfb3534aff339ce86e48d8d8 | dba1584902f483f4b5ece6c6eb773d45585efc2b |
| response_pipeline.py | 39c70103633afcdc9873daae93afe55fcbccafe3 | a56403681b8540d85c979c536dac795ec1965b28 |
| model_executor_preflight.py | fa424f42763f5e878b4c58ece1e98fc32ee5c5ef | 6b5f3f1c0a58fba3b0b47624fe2b6a543175e978 |
| handlers/ordinary_dialogue_handler.py | 5abaec0d4a99838450b188f8f1ee7c8df67d14fe | 4d884c95b350724774eca01706e469a19a8cdb23 |
| host_finalization_transaction.py | 22c8def124235bded56ffccf522d4624d58c7ed7 | d52a8a77b1249df2b6877bed2ab99492de0387cb |

[MASTER core](https://github.com/SmuklyLew/jazn_latka/tree/5adef1d6e3c911f9ccd0bf884b32c0364c866481/latka_jazn/core) / [DEV core](https://github.com/SmuklyLew/jazn_latka/tree/0701f5f690a6e99f44bb66a92f88b63df679fa2a/latka_jazn/core). Zgodność jednego bloba dowodzi identyczności jednego pliku; rozmiar i liczba zmian nie dowodzą jakości. Zgodnie z analizą źródłową oba snapshoty posiadają ścieżkę generatywną obok szablonów; DEV rozbudowuje preflight, kontekst accepted turns, klasyfikację odpowiedzi i naprawę kandydatów. Nie zakładać, że wszystkie ścieżki zwykłej rozmowy są osiągalne ani że każda odpowiedź jest generatywna.

### Rozszerzenie istniejącego grafu owner/call/effect (nie nowy runtime)

| Etap | Kandydat właściciela / dowód do ustalenia |
|---|---|
| Admission i routing | Kanoniczny runtime, dokładna wiadomość, capability i authority |
| Retrieval | Kanoniczna MEMORY, rzeczywiste dozwolone treści, source locator, typ źródła, korekty, niepewność |
| Intencja i plan NLG | Runtime/syntezator: obowiązkowe fakty, zakres samoopisu, dozwolone wnioskowanie, jawne unknown; zidentyfikować faktyczny udział LLM |
| Realizacja językowa | Host bridge albo adapter modelowy; rzeczywiste wywołanie, backend/revision gdy dostępne, wynik/degradacja, bez nadania authority |
| Ocena/naprawa | Istniejący pipeline, rzeczywiste kryteria rejection/repair, zachowanie lineage i tych samych uprawnień |
| Finalizacja | Kanoniczny accepted settlement, MessageEnvelope, turn-authority receipt według obowiązującego schematu, trwały readback |
| Dostarczenie | Host jako klient; obserwacja `display_exact`, bez parafrazy zaakceptowanego tekstu |

Wykazać owner i rzeczywisty call path dla każdej krawędzi. Odróżnić tryb `runtime_template`, `runtime_dynamic`, `runtime_memory_grounded`, `runtime_model_guided`, `runtime_repair` i `cannot_answer_directly` zgodnie z kontraktem; nie ukrywać fallback jako modelowego. Nie wymuszać modelu dla każdej tury. Dla zwykłej rozmowy odnotować, czy istnieje rzeczywisty plan NLG i czy wpływa na sens wypowiedzi, czy przekazywana jest tylko instrukcja stylu. Testować na syntetycznych minimalnych kontrastach NLG-V01–08; logować jawne wejścia/wyjścia i decyzje runtime, nie wymagać prywatnego chain-of-thought modelu. Poziomy dowodu według nadrzędnych granic naukowych.

Przed CP7 dopuszczalny jest audyt read-only, natomiast naprawy tylko w zakresie już obowiązujących bramek. A1/A2 rozliczają owner/call graph; A3–A5 ewaluację zdolności; A7 pełny live odbiór. Nie tworzyć dodatkowego gate ani alternatywnego finalizatora.
