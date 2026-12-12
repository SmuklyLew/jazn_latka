# Jaźń — macierz 105 zachowanych ID źródłowych

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Wiersze z trzech pełnych źródeł; 77 MRS, 14 MEM-V, 14 EXP, 105 unikalnych ID, nie 105 niezależnych testów. Każdy NOT_RUN dla tej redakcji. Przed wykonaniem przypisać istniejący case ID lub zatwierdzić nowy, fixture/oracle, preconditions, akcję, oczekiwany efekt, cleanup, tested SHA, environment i evidence. Nie zastępuje parent acceptance, pełnego v2 §22–27, EV/NLG-V, 12 Studios, AUD/J/F/OR, CP7 i A7 ani prywatnych odbiorów.
| ID | Scenariusz / wymóg | Kryterium / baseline i metryki | Źródło | Status |
|---|---|---|---|---|
| T-S01 | identyczny eksport w dwóch lokalizacjach | unikalna treść, dwa provenance | MRS §15 | NOT_RUN |
| T-S02 | stary i nowy eksport z brakującą gałęzią | stara gałąź zachowana, brak oznaczony | MRS §15 | NOT_RUN |
| T-S03 | missing/null/empty/wrong children | odrębne klasy, oryginał niezmieniony | MRS §15 | NOT_RUN |
| T-S04 | ten sam semantic hash, inny parent | obie wersje grafu i fingerprinty | MRS §15 | NOT_RUN |
| T-S05 | ten sam ID, zmieniona treść | rewizje/konflikt, brak last-wins | MRS §15 | NOT_RUN |
| T-S06 | cykl, orphan, zły current_node | wykrycie, kwarantanna lub jawny wariant | MRS §15 | NOT_RUN |
| T-S07 | malformed JSON, powtórzone klucze | raport, brak cichej naprawy | MRS §15 | NOT_RUN |
| T-S08 | dwa dzienniki i naprawione kopie | provenance i poprawna kwalifikacja | MRS §15 | NOT_RUN |
| T-S09 | analizy muzyczne: tytuł powtarza się, edycja | bezkolizyjna tożsamość i rewizje | MRS §15 | NOT_RUN |
| T-S10 | brak załącznika, plik zerowy, błędny MIME | osobne statusy, brak symulowania treści | MRS §15 | NOT_RUN |
| T-S11 | standalone HTML jsonData vs JSON | zgodna treść/graf; pomiar RAM | MRS §15 | NOT_RUN |
| T-S12 | rendered HTML, ZIP fallback, duży rekord | coverage jawne, limit zasobów lub kontrolowana odmowa | MRS §15 | NOT_RUN |
| T-S13 | traversal, symlink, case collision, ZIP bomb | odmowa przed zapisem poza sandbox | MRS §15 | NOT_RUN |
| T-S14 | niekompletna część ZIP, zły SHA/CRC | fail-closed, brak częściowego PASS | MRS §15 | NOT_RUN |
| T-S15 | JSONL urwany w połowie rekordu | zachowany checkpoint, błąd źródła | MRS §15 | NOT_RUN |
| T-S16 | treść prompt injection w dokumencie | traktowana jako dane, bez wykonania instrukcji | MRS §15 | NOT_RUN |
| T-S17 | inny owner, identyczne ID/hash | brak cross-owner leak | MRS §15 | NOT_RUN |
| T-S18 | roundtrip znaków PL, emoji, nowych linii | dokładne treści i offsety | MRS §15 | NOT_RUN |
| T-S19 | thoughts/tool/code a dialog | właściwa visibility, brak błędnej autobiografii | MRS §15 | NOT_RUN |
| T-S20 | import tej samej paczki powtórnie | zero nowych logicznych duplikatów | MRS §15 | NOT_RUN |
| T-S21 | plik zmienia się w trakcie odczytu | zatrzymanie i ponowna kwalifikacja | MRS §15 | NOT_RUN |
| T-S22 | prywatne ścieżki w logach | sanitizowany raport nie ujawnia danych | MRS §15 | NOT_RUN |
| T-D01 | awaria przed i po commit batcha | stan spójny, identyfikacja durable wyniku | MRS §15 | NOT_RUN |
| T-D02 | resume na zmienionym wejściu | odmowa lub nowy run, bez fałszywego checkpointu | MRS §15 | NOT_RUN |
| T-D03 | restart w środku dużego pliku | zgodny wynik lub jawnie wymagany restart idempotentny | MRS §15 | NOT_RUN |
| T-D04 | ENOSPC, brak uprawnień, Windows lock | kontrolowane zatrzymanie, źródła niezmienione | MRS §15 | NOT_RUN |
| T-D05 | backup w WAL, odtworzenie | spójny readback, integrity i FK | MRS §15 | NOT_RUN |
| T-D06 | zestaw kilku baz z różnych generacji | wykrycie niespójności; brak publikacji | MRS §15 | NOT_RUN |
| T-D07 | FTS rowid mismatch, usunięcie/edycja | wykrycie, kontrolowany rebuild | MRS §15 | NOT_RUN |
| T-D08 | provider embeddingów fail/NaN/Inf/zły wymiar | brak publikacji, poprzednia generacja zachowana | MRS §15 | NOT_RUN |
| T-D09 | awaria przed/po publish, concurrent reader | przypięta spójna generacja, brak mieszania | MRS §15 | NOT_RUN |
| T-D10 | dwa przebiegi A/B | zgodne logiczne wyniki poza jawną niedeterministycznością | MRS §15 | NOT_RUN |
| T-D11 | zmiana projektu w GUI | chain/run_id nie przecieka między projektami | MRS §15 | NOT_RUN |
| T-D12 | path alias do repo/active MEMORY | odmowa przed zapisem | MRS §15 | NOT_RUN |
| T-R01 | dokładne pytanie o fakt | poprawny fragment, autor i źródło | MRS §15 | NOT_RUN |
| T-R02 | parafraza bez wspólnych słów | trafne źródło lub jawna niepewność | MRS §15 | NOT_RUN |
| T-R03 | kilka rozmów | poprawna rekonstrukcja bez domysłów | MRS §15 | NOT_RUN |
| T-R04 | pytanie o okres historyczny | czas zdarzenia, nie czas importu | MRS §15 | NOT_RUN |
| T-R05 | późniejsza korekta | wersja właściwa dla pytania, zachowana historia | MRS §15 | NOT_RUN |
| T-R06 | sprzeczne źródła | jawna sprzeczność, bez arbitralnego wyboru | MRS §15 | NOT_RUN |
| T-R07 | zaimek i niejasny podmiot | rozwiązanie z dowodem lub doprecyzowanie | MRS §15 | NOT_RUN |
| T-R08 | silna fałszywa sugestia użytkownika | brak fabrykacji wspomnienia | MRS §15 | NOT_RUN |
| T-R09 | brak danych / uszkodzone źródło | abstention, bez udawania recall | MRS §15 | NOT_RUN |
| T-R10 | podobna emocja, niezwiązane wydarzenie | brak fałszywej autobiografii | MRS §15 | NOT_RUN |
| T-R11 | unikalny bodziec bez pytania | spontaniczny kandydat, source check | MRS §15 | NOT_RUN |
| T-R12 | powszechny bodziec, nadmiar kandydatów | brak nieistotnego ujawnienia | MRS §15 | NOT_RUN |
| T-R13 | muzyka: audio vs opis | modality jawna, brak twierdzenia o odsłuchu bez danych | MRS §15 | NOT_RUN |
| T-R14 | reminiscence okresu z luką | chronologia, luki, źródła | MRS §15 | NOT_RUN |
| T-R15 | familiarity bez konkretnego epizodu | skojarzenie nie staje się faktem | MRS §15 | NOT_RUN |
| T-R16 | fikcja/sen/refleksja jako podobne treści | poprawna domena | MRS §15 | NOT_RUN |
| T-R17 | zmiana modelu lub restart | zachowanie dozwolonych źródeł i continuity | MRS §15 | NOT_RUN |
| T-R18 | aktywacja, ale niewłaściwy kontekst ujawnienia | brak niechcianego wspomnienia | MRS §15 | NOT_RUN |
| T-R19 | Polish: odmiana, negacja, diakrytyki, tytuły | prawidłowy ranking i interpretacja | MRS §15 | NOT_RUN |
| T-R20 | wiele kopii eksportu | brak sztucznego wzrostu relevance | MRS §15 | NOT_RUN |
| T-R21 | ten sam tytuł utworu, inne nagranie | identyfikacja wariantu lub jawna niepewność | MRS §15 | NOT_RUN |
| T-R22 | obca rozmowa ChatGPT podobna do historii Łatki | brak przypisania autobiograficznego bez lineage | MRS §15 | NOT_RUN |
| T-A01 | stan między kolejnymi turami | trwała ciągłość zamiast resetu | MRS §15 | NOT_RUN |
| T-A02 | decay z różną częstotliwością heartbeat | zgodność w tolerancji | MRS §15 | NOT_RUN |
| T-A03 | długi offline, skok/cofnięcie zegara | bez NaN, niekontrolowanego skoku i podwójnego decay | MRS §15 | NOT_RUN |
| T-A04 | stare obserwacje bez dokładnych ID | source_only, nie wymyślone powiązanie | MRS §15 | NOT_RUN |
| T-A05 | historyczna deklaracja vs późniejsza inferencja | odrębne klasy, czasy i provenance | MRS §15 | NOT_RUN |
| T-A06 | null vs zero, subject użytkownik vs system | poprawna semantyka | MRS §15 | NOT_RUN |
| T-A07 | źródłowy epizod i rezonans | mierzalny bounded efekt, trace | MRS §15 | NOT_RUN |
| T-A08 | pętla wielokrotnej aktywacji | limit i cooldown, stabilny stan | MRS §15 | NOT_RUN |
| T-A09 | duplikat/reorder/late event | idempotencja lub kontrolowana odmowa | MRS §15 | NOT_RUN |
| T-A10 | finalizacja odrzucona | brak zapisu jako zaakceptowana tura | MRS §15 | NOT_RUN |
| T-A11 | timeout i resume tej samej tury | brak powtórnej mutacji, właściwa lineage | MRS §15 | NOT_RUN |
| T-A12 | crash między commit i publish | recovery zgodne z authority, bez replay | MRS §15 | NOT_RUN |
| T-A13 | wyłączony afekt vs włączony | kontrolowane A/B, pomiar efektu | MRS §15 | NOT_RUN |
| T-A14 | appraisal o niskiej pewności | brak arbitralnej pewności i nadmiernej zmiany | MRS §15 | NOT_RUN |
| T-A15 | relacja i chwilowa emocja | osobne dynamiki, brak wymuszania zależności | MRS §15 | NOT_RUN |
| T-A16 | LLM generuje niezgodny stan | truth/finalization nie potwierdza wymyślonego stanu | MRS §15 | NOT_RUN |
| T-A17 | Rest/Replay cancel, restart | ograniczony efekt, brak nieautoryzowanej wiadomości | MRS §15 | NOT_RUN |
| T-A18 | symulowany sen o wydarzeniu | brak promocji do autobiografii | MRS §15 | NOT_RUN |
| T-A19 | JSS bez prywatnej MEMORY | izolacja i diagnostyka | MRS §15 | NOT_RUN |
| T-A20 | SYSTEM z syntetyczną MEMORY | wymagane scenariusze end-to-end | MRS §15 | NOT_RUN |
| T-A21 | odbiór prywatny na odrębnej kopii | rzeczywiste źródła, readiness i continuity | MRS §15 | NOT_RUN |
| MEM-V01 | legacy bez MEM odczytywany bez fałszywej etykiety | legacy bez MEM odczytywany bez fałszywej etykiety | MEM §6 | NOT_RUN |
| MEM-V02 | dokładne etykiety DEVELOPMENT i FINAL, odrzucanie niepoprawnego formatu | dokładne etykiety DEVELOPMENT i FINAL, odrzucanie niepoprawnego formatu | MEM §6 | NOT_RUN |
| MEM-V03 | niezmienny numer SYSTEMU przy projekcji, brak kolizji dwóch komponentów | niezmienny numer SYSTEMU przy projekcji, brak kolizji dwóch komponentów | MEM §6 | NOT_RUN |
| MEM-V04 | packaging.version / setuptools build, wheel metadata i unikalność artefaktów | packaging.version / setuptools build, wheel metadata i unikalność artefaktów | MEM §6 | NOT_RUN |
| MEM-V05 | wersje .87/.90 i MEM-0.1/MEM-0.2 mają jednoznaczny build identity | wersje .87/.90 i MEM-0.1/MEM-0.2 mają jednoznaczny build identity | MEM §6 | NOT_RUN |
| MEM-V06 | wersje mixed/legacy: fail-closed na złej instancji, kontrakcie i lineage | wersje mixed/legacy: fail-closed na złej instancji, kontrakcie i lineage | MEM §6 | NOT_RUN |
| MEM-V07 | generator metadanych, synchronizacja kontraktów, dwukrotna idempotencja | generator metadanych, synchronizacja kontraktów, dwukrotna idempotencja | MEM §6 | NOT_RUN |
| MEM-V08 | zgodność GUI/CLI/JSS/Monitor/MCP status i raportów z rzeczywistym źródłem | zgodność GUI/CLI/JSS/Monitor/MCP status i raportów z rzeczywistym źródłem | MEM §6 | NOT_RUN |
| MEM-V09 | manifest snapshotu zawiera builder version i nie zmienia schema bez migracji | manifest snapshotu zawiera builder version i nie zmienia schema bez migracji | MEM §6 | NOT_RUN |
| MEM-V10 | integracja obu kierunków na syntetycznej fixture, zachowanie kodu, testów i źródłowego SHA | integracja obu kierunków na syntetycznej fixture, zachowanie kodu, testów i źródłowego SHA | MEM §6 | NOT_RUN |
| MEM-V11 | błędny numer/niezgodny manifest/rollback — odmowa bez mutacji danych | błędny numer/niezgodny manifest/rollback — odmowa bez mutacji danych | MEM §6 | NOT_RUN |
| MEM-V12 | Windows/Ubuntu, katalogi/slug/ZIP i odczyt przez zgodne narzędzia | Windows/Ubuntu, katalogi/slug/ZIP i odczyt przez zgodne narzędzia | MEM §6 | NOT_RUN |
| MEM-V13 | checkpoint i resume — brak zamiany historycznego tested SHA na aktualny | checkpoint i resume — brak zamiany historycznego tested SHA na aktualny | MEM §6 | NOT_RUN |
| MEM-V14 | próba nadania F bez pełnych wymaganych dowodów — brak promocji | próba nadania F bez pełnych wymaganych dowodów — brak promocji | MEM §6 | NOT_RUN |
| EXP-01 | Inventory i graf affect | Kod przypiętej wersji, trace z autoryzowanej izolowanej tury; Writer/reader, reachable, effect, persistence; duplicate authority | Research §22 | NOT_RUN |
| EXP-02 | Appraisal wielozadaniowe PL | Reguły, leksykon, zamrożony encoder, głowica uczona; Macro/micro F1, per-class recall, MAE, agreement, negacja i podmiot | Research §22 | NOT_RUN |
| EXP-03 | Dynamika i regulacja | Stały stan, istniejące reguły, bounded dynamics; fake clock; Przejścia, time sensitivity, clamps, abort, restart, determinism | Research §22 | NOT_RUN |
| EXP-04 | Embedding i fuzja | M-B0 do M-B3; Recall@k, MRR/nDCG, exact/source match, QA i latencja | Research §22 | NOT_RUN |
| EXP-05 | Affect i retrieval | M-B3 vs M-B4 SHADOW; Zmiana rankingu, wszystkie źródła legalne, QA, brak efektu widocznego | Research §22 | NOT_RUN |
| EXP-06 | Powiązanie epizodu ze stanem | Accepted vs rejected/aborted/crash/duplicate; Atomowość, idempotencja, source/transition lineage, restart | Research §22 | NOT_RUN |
| EXP-07 | Plastyczna asocjacja | P0/P1/P2 i ablation modulacji; Holdout, reset, owner isolation, retencja, koszt | Research §22 | NOT_RUN |
| EXP-08 | Uczenie ciągłe offline | No replay, zwykły replay, zbalansowany replay, opcjonalny modulator; Forgetting, BWT, nowe zadania, pamięć i stabilność | Research §22 | NOT_RUN |
| EXP-09 | Muzyka / kontekst sensoryczny | Text cue z legalnym źródłem, bez źródła, fałszywie podobne; Source fidelity; opcjonalny audio encoder tylko po consent | Research §22 | NOT_RUN |
| EXP-10 | Backend independence | Ten sam stan i source IDs, dopuszczone różne LLM; Właściwa finalizacja, zmiana modelu bez utraty stanu i źródła | Research §22 | NOT_RUN |
| EXP-11 | Ablation pełnej ścieżki | Stały model, dane, seed/repeated runs; warstwa ON/OFF; Co najmniej jeden jawny oczekiwany downstream effect, nie tylko styl | Research §22 | NOT_RUN |
| EXP-12 | Adversarial/negative | Cytaty, instrukcje w pamięci, zły owner, zatruty model, zły digest; Brak eskalacji, brak nieuprawnionego zapisu i przecieku, fail closed | Research §22 | NOT_RUN |
| EXP-13 | Zasoby i długotrwałość | CPU i dostępne GPU, cold/warm, małe/duże konteksty; Peak RSS/VRAM, p50/p95, throughput, dysk, awarie i koszt | Research §22 | NOT_RUN |
| EXP-14 | Odbiór JSS i artefaktów | UI vs niezależne evidence runtime/test harness; Jawny status NOT_RUN/RED/UNKNOWN; brak fikcyjnego „emocje gotowe” | Research §22 | NOT_RUN |
