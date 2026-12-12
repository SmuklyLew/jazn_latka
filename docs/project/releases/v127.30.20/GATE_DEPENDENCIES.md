# Kanoniczna kolejność bramek i decyzje blokujące (DOC-001/002)

**Aktualizacja 2026-12-08:** konsolidacja docs nie jest nowym gate ani zmianą DAG. CP10.2-A.6.3.5d pozostaje PENDING mimo lokalnych fizycznych GREEN A→B i A→B→C. Pozostałe warunki CP10 oraz obowiązki T00, F01–08, F01-D.4, ST05-CLOSE i kolejne bramki rozliczać według istniejących zależności; nie wnioskować PASS z zakończenia pojedynczego testu. Stan i następne kroki: [CONSOLIDATION_STATUS](CONSOLIDATION_STATUS.md).

Stan: plan, żaden nowy gate niezaliczony na podstawie tego dokumentu. Ta tabela precyzuje IMPLEMENTATION_PLAN i ACCEPTANCE_MATRIX, nie zastępuje wymagań źródłowych.

| Gate | Wymagane poprzedniki | Warunek wyjścia |
|---|---|---|
| T00-A | bazowy ref/AGENTS | komplet źródeł i immutable kopii; rozliczenie każdego odziedziczonego wpisu z bieżącym kodem, testem i dowodem; brakujące dane jawnie UNRECONCILED |
| T00-B | T00-A | DAG bez cykli; read-only triage AUD-006 z rzeczywistych entrypoints; P0 decyzja niżej; mapowanie Stage/CP |
| T00-C | T00-B | zakres SYS-01–16; rozstrzygnięte U, w tym głos; brak nieautoryzowanych odroczeń |
| T00-D | T00-C | zamrożony plan ewaluacji, dane/metryki/progi, baseline strategy; nie stroić na holdout; zasoby i zgody |
| T00-E | T00-D | przegląd traceability, decyzji i kontraktów, akceptacja operatora; wszystkie obowiązki mają właściciela, gate, test plan; brak sprzeczności |
| CP5-B0 | T00-E | odziedziczony P0 §9: independent generation registry → durable snapshot recovery → pozostałe restore paths → wszystkie mutation sinks/lock order → rzeczywiste przerwania i recovery. Nie omijać etapów. |
| CP5-A | CP5-B0 (wyjątek containment poniżej) | AUD-006 reachability i enforcement, AUD-004/005; auth/identity/readiness negatywne i realne scenariusze |
| CP5-B | CP5-B0, CP5-A | AUD-001–003/014, spójność generacji, FTS, pozostałe dowody F01-D.4, TPA |
| CP5-C | CP5-A, CP5-B | AUD-007–012, accepted immutable, projection integrity, lineage, retry/recovery |
| ST05-CLOSE | CP5-B0, CP5-A/B/C, rozliczone Stage00–04 | F01–08, F01-D.4 CP1–9, rzeczywisty izolowany PC/Ollama OR01–06; bez otwartego P0 |
| CP6 | ST05-CLOSE | Stage06→07→08→09→10→11→12→13 w zachowanej kolejności, AUD-013/015/016; mapa i integracja |
| CP7 | CP6 | Stage14 odbiór A–F, nowszy OR-01–07, pełne CI i rollback kandydata stabilizacji; bez publikacji |
| A1 | CP7 | pogłębiony audyt dynamiczny / architektura |
| A2 | A1 | konsolidacja z równoważnością i rollback |
| A3 | A2 | MEMORY i benchmark jakości |
| A4 | A3 | NLP/reasoning |
| A5 | A4 | cognition, continuity, autonomia |
| A6 | A5 | 12 Studios parity |
| A7 | A6 | ponowny pełny odbiór finalnego SHA, wszystkie M i obowiązki, testy funkcjonalne i systemowe, zgodność migracji i pakietu; dopiero kandydat finalnego wydania |

Praca analityczna bez skutków może wyprzedzać gate, ale żaden gate nie otrzymuje PASS przed poprzednikiem. Przy zmianie późniejszego kodu ponów dotknięte wcześniejsze kontrole. Stage14 odbiór stabilizacji wykonuje się w CP7, nie CP6. A7 ponownie wykonuje aktualny zakres odbioru po modernizacji — nie jest kopiowaniem raportu CP7. Dowód historyczny można przywołać jako baseline, nie jako aktualny wynik.

## Pierwszeństwo P0
T00-B bez mutacji sprawdza realną ścieżkę AUD-006 i możliwość nieuprawnionego efektu, nie tworzy nowej kategorii P0 wyłącznie na podstawie hipotezy. Jeżeli potwierdzono aktualną osiągalną lukę o skutkach P0, wstrzymaj ryzykowną operację i uzgodnij minimalne containment; naprawa w CP5-A może poprzedzić CP5-B0 jedynie z decyzją operatora, zapisanym uzasadnieniem i testem. Następnie wróć do odziedziczonej kolejności P0 bez jej pomijania. Jeżeli nie potwierdzono lub status UNKNOWN, pozostaje weryfikacja/odmowa efektu na niezaufanej ścieżce; odziedziczony P0 ma pierwszeństwo implementacyjne. Nie zamykaj AUD-006 bez negatywnej macierzy osiągalności. Nierozliczony P0 blokuje CP7/A7. Nie instalować usług ani nie uruchamiać prywatnej produkcji w ramach triage.

## Statusy
PASS wymaga aktualnego evidence i przeglądu wszystkich poprzedników; FAIL jest wykonanym negatywnym wynikiem; BLOCKED brak przesłanki; NOT_RUN brak wykonania; PARTIAL tylko część zakresu; UNKNOWN brak wystarczającej obserwacji; SKIP jawna przyczyna. Zmiana kolejności wymaga zapisanej decyzji operatora. Wymogi T00-C/E nie dają dodatkowych uprawnień.

## Decyzja operatora 2026-12-12 — równoległy tor kandydatów Hardfixes

Operator zatwierdził przygotowywanie **rzeczywistych roboczych patchy kodu i testów** równolegle z audytem, bez przedwczesnej integracji z kodem przeznaczonym do wydania. Ta decyzja rozszerza wcześniejsze ograniczenie „praca analityczna bez skutków” wyłącznie o odizolowaną pracę kandydacką. Nie zmienia żadnego poprzednika w tabeli, priorytetu P0, warunku PASS, kolejności formalnej integracji/odbiorów ani uprawnień runtime.

Na WIP można przygotować, zastosować do kontrolowanej kopii źródeł i testować odwracalne patche. Każdy zawiera rzeczywiste zmiany kodu, przypadki regresji, podstawę techniczną, przypięte bloby i aktualne wyniki z ograniczeniami. Przy braku pełnego checkoutu i kanonicznej synchronizacji wersji zachować **unified diff** jako odrębny artefakt, nie aktywny kod SYSTEMU. Takie patche nie są wydaniem ani docs-only payload do MASTER. Nie przenosić ich w docs-only PR. Zintegrować dopiero w odpowiednim gate po spełnieniu jego poprzedników, rewalidacji na uzgodnionym SHA, zgodnej wersji, katalogu testów, metadanych i wymaganym CI. Nie przydzielać kolidującej wersji .88–.90. Lokalna .90 będzie uzgodniona po bieżącym WIP zgodnie z wcześniejszą decyzją.

Formalne statusy T00, CP10, CP5-B0/A/B/C i następnych gate pozostają bez zmian. Nie oznaczać kandydackiego GREEN jako PASS gate ani potwierdzenia produkcji. Zob. plan T00-E i [IMPLEMENTATION_PROGRESS](IMPLEMENTATION_PROGRESS.md).
