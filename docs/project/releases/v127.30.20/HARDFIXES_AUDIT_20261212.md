# Hardfixes — audyt inżynierski, checkpoint 2026-12-12

Stan: PARTIAL / RELEASE_BLOCKED. Nie jest to odbiór T00, CP10, CP5, CP7 ani A7.

## 1. Lineage, zakres i środowisko

MASTER: 5adef1d6e3c911f9ccd0bf884b32c0364c866481 (.74). Zdalny DEV update/127.30.10-to-127.30.20-wzmocnienie-ciaglosci: 09426375c3a8005193bfa910990134fa7c7f65e9 (.87), tree f8cf3f775d4b8ed98abdc3386d601350ca873bef. WIP wip/127.30.20-hardfixes-audit-20261212 służy wyłącznie zapisowi audytu bez przesuwania aktywnego DEV. Docelowy update/127.30.10-to-127.30.20-hardfixes-integrity-security-conformance pozostaje propozycją, nie zaakceptowaną bazą implementacji. Lokalna .90 16d0ba44dd3cfb5049913e4024c3eb1b6929d937 nie jest dostępna przez GitHub (historyczna odpowiedź HTTP 422); oryginalne lokalne dowody i worktree UNKNOWN. Nie powtarzać patchy .88–.90.

Operator 2026-12-12 zlecił pełny audyt i aktualizację po audycie. Praca analityczna może wyprzedzać gate zgodnie z GATE_DEPENDENCIES, nie zmienia DAG. GitHub read/push dostępne; terminal zwrócił ClientError przed wykonaniem polecenia. Niezależny Python dostępny (Linux, Python 3.13.5, SQLite 3.46.1); brak pełnego checkoutu w tej sesji, usage_unknown. Brak dowodu z lokalnego Windows. Nie uruchomiono SYSTEMU, nie czytano prywatnej MEMORY.

## 2. Inwentarz metadanych Git

Oba GET /git/trees/{sha}?recursive=1 zwróciły truncated=false. Porównanie blobów po ścieżce, SHA i mode:

| Obszar | DEV | MASTER | Nowe w DEV | Zmienione | Identyczne |
|---|---:|---:|---:|---:|---:|
| latka_jazn | 821 | 782 | 39 | 151 | 631 |
| tools | 186 | 169 | 17 | 41 | 128 |
| docs | 553 | 409 | 144 | 14 | 395 |
| tests poza tests/archive | 901 | 644 | 257 | 91 | 553 |
| tests/archive | 1813 | 1555 | 258 | 1 | 1554 |
| Pozostałe | 491 | 466 | 25 | 25 | 441 |
| Łącznie | 4765 | 4025 | 740 | 323 | 3702 |

Usunięte ścieżki: 0. Zmiana jednego bloba tests/archive wymaga sprawdzenia append-only; inwentarz nie dowodzi nieautoryzowanej zmiany. Oryginał MASTER zachować. Inwentarz nie oznacza odczytu wszystkich treści. Kolejność analizy: entrypoints i zmienione/nowe moduły, kod zależny, testy, dowody historyczne.

## 3. Triage AUD na zdalnym .87

| ID | Status tej sesji | Dowód / zakres |
|---|---|---|
| AUD-001 | STATIC + SYNTHETIC RED | vector_index.py::rebuild: różna liczba wektorów i dokumentów może dać fałszywy licznik; 2 dokumenty/1 wektor → 1 para, 2 raportowane. Walidacja wymiarów i skończoności przed mutacją wymagana. |
| AUD-002 | STATIC | hybrid_retriever.py::rebuild/search: odrębne transakcje, join po ID bez weryfikacji generacji/hasha; realne crash i parallel read NOT_RUN. |
| AUD-003 | STATIC + SQL RED | SQL z hybrid_retriever.py: pierwsza odbudowa dwóch dokumentów OK, druga i trzecia DatabaseError: database disk image is malformed w izolowanej bazie :memory:. Oryginalny moduł i regresja NOT_RUN. |
| AUD-004 | STATIC | runtime/capability_matrix.py: aktywny stan może promować core/finalization, reachable promuje transport mimo braku auth; sprawdzić sprzeczne flagi i entrypoints. |
| AUD-005 | STATIC/PARTIAL | core/process_identity.py: OpenProcess/GetExitCodeProcess failure i wyjątek zwracają False, nie tri-state; rzeczywiste Windows access-denied/PID reuse i konsumenci NOT_RUN. |
| AUD-006 | STATIC + SYNTHETIC RED | tool_access_gate.py, tool_execution_controller.py: rozdzielenie deklaracji skutku i wykonania. Próbka klasyfikacji potwierdza sprzeczność. Publiczna osiągalność, efekty, ownership i autoryzacja UNKNOWN; nie promować do potwierdzonego P0. Read-only triage T00-B, containment tylko po decyzji operatora. |
| AUD-007 | NOT_RUN | task_resume.py: pełna ponowna analiza i race test wymagane. |
| AUD-008 | NOT_RUN | task_resume.py: fault injection i klasyfikacja retry wymagane. |
| AUD-009 | NOT_RUN | finalization_projection_recovery.py: rewalidacja pełnego digest/lineage wymagana. |
| AUD-010 | STATIC/PARTIAL | epistemic_decision_ledger.py::append_assessments obcina ID do 160; test 160/161, identyczny prefix, konflikt i pozostałe ścieżki NOT_RUN. |
| AUD-011 | STATIC + SYNTHETIC RED | operational_learning_memory.py: coercion bool/string; 0.0 zastąpione 0.8, NaN może zostać przekształcone w 1.0; strict finite validation, evidence verification i negative tests. |
| AUD-012 | STATIC + SYNTHETIC RED | voice_e2e_verification.py wybiera pierwsze ID zamiast sprawdzenia konfliktu; próbka A/B maskuje B; pełne voice/MCP NOT_RUN. |
| AUD-013 | STATIC | vector_index.py::search używa fetchall + sort; koszt wymaga benchmarku 1k/10k/100k i porównania jakości. |
| AUD-014 | STATIC | hybrid_retriever.py::_fts_hits: fallback LIKE nadal oznaczony jako fts; nie odróżnia malformed query od braku FTS; escape i truthful retrieval mode. |
| AUD-015 | NOT_RUN | rzeczywisty graf entrypoints/archiwa wymagają pełnego checkoutu i trace. |
| AUD-016 | NOT_RUN | pomiary projekcji JSONL i stale index wymagane. |

11/16 ID ma aktualne statyczne ustalenia w ograniczonym zakresie (001–006, 010–014). 5/16 pozostaje NOT_RUN. Oryginalne statusy AUD pozostają bez zmian. J-001–012, F01–08, F01-D.4, OR-F01–11 i DOC-001–007 nie są domknięte. J-012/SYS-02 pozostaje nierozstrzygnięte.

## 4. Próby izolowane — rzeczywiście wykonane

Linux/Python 3.13.5/SQLite 3.46.1; wyłącznie syntetyczne dane. Odtworzono operacje ze źródeł, nie importowano repozytorium i nie wykonano pełnych funkcji. Nie przypisywać tych prób jako PASS/FAIL testów SYSTEMU dla żadnego SHA.

Python: zip kolekcji o długości 2/1 → długość wyniku 1; bool niepustego napisu false → True; 0.0 or 0.8 → 0.8; max(0.0,min(1.0,float('nan'))) → 1.0; wybór pierwszego z dwóch sprzecznych niepustych ID maskuje drugie; deklaracja read może przesłonić klasyfikację write. Bez uruchamiania callbacków i efektów zewnętrznych.

SQL: utworzono in-memory hybrid_documents i FTS5 external-content content_rowid=rowid z taką samą definicją co źródło. Każda próba wykonywała kolejno DELETE FROM hybrid_documents, DELETE FROM hybrid_documents_fts, INSERT do obu tabel. Dane 1: a/alpha,b/beta — MATCH zwróciło oczekiwane rekordy, integrity-check z rank=1 OK. Dane 2: b/gamma — DatabaseError: database disk image is malformed. Dane 3: c/delta — ten sam błąd. Domyślna transakcja sqlite3, bez rzeczywistych plików MEMORY. To reprodukcja mechanizmu SQL, nie pomiar skali utraty danych.

Kandydat regresji CP5-B: kilka odbudów z usunięciem, zmianą, zmianą rowid; integrity-check rank=1, odczyt starego indeksu po wymuszonym wyjątku, poprawny fallback. CP5-C: strict bool, finite float, zachowanie zera, null/brak, sprzeczny lineage, brak dowodu. CP5-A: niezależna weryfikacja rzeczywistej operacji i potwierdzenia, deny unknown, bez realnych efektów podczas triage.

## 5. CI i zależności

Odczytano wszystkie 45 plików .github/workflows z przypiętego DEV i wykonano ograniczony skan linii uses:, permissions: oraz pull_request_target:. Każdy ma deklarację permissions:, nie znaleziono nieprzypiętego zewnętrznego uses: w wykrytych liniach ani triggera pull_request_target: w badanym wzorcu. Lokalne reusable workflows nie są zewnętrznymi akcjami. Cztery workflow mają co najmniej jedną deklarację write: dependency-artifacts, package-distribution-cleanroom, pyright-classified-fixes-v3, release-hardening. Wymaga oceny warunków, job-level permissions, źródła SHA, checkout i wykonywanych skryptów; skan tekstowy nie jest pełną analizą YAML, bezpieczeństwa ani pochodzenia każdego action. Tag postgres:16 w service image nie jest digest pin; osobno ocenić policy i reproducibility, bez automatycznej zmiany.

Aktualny HEAD DEV ma 0 zarejestrowanych workflow runs w zapytaniu /actions/runs?head_sha=...; commit metadata zawiera [skip ci]. Nie znaczy to GREEN ani RED pełnej macierzy. Historyczny PR #487 na e05f9ba443e7178e739986a96a04e25afeab2a11: 5 SUCCESS i 2 FAILURE w odczytanych workflow. Windows 3.12 cleanroom run 48166421965 job 147835000287: daemon_startup_not_ready, timeout /live i /status-lite. Ubuntu run 48166422039: jobs 147832421617 oraz 147832422258 nie przeszły setup Python 3.12.9 na Ubuntu 26.04, testy właściwe NOT_RUN; DEV ma już warunkową wersję Python 3.12 na Linux, nie przenosić wyniku na obecny SHA. Oryginalne logi odczytane w wcześniejszej sesji.

pyproject.toml: strict_config = true jest opcją pytest 9.0, zakres test-evidence dopuszcza 8.3–<10. Reprodukcja na obu wersjach NOT_RUN; minimalna poprawka do oceny po bramkach: zgodna flaga --strict-config lub uzasadniona zmiana min. wersji, bez obniżenia rygoru. operator_executor.py: allowlist argv + shell=False pozytywne; limit widocznego tekstu nie jest limitem rozmiaru tempfiles, timeout i własność procesów potomnych do przeglądu/testu. Nie zatrzymywać produkcji w ramach audytu.

## 6. Źródła pierwotne zweryfikowane 2026-12-12

- NIST SSDF v1.1 (final): https://csrc.nist.gov/pubs/sp/800/218/final — identyfikacja przyczyn i weryfikacja, R01; v1.2 jest oznaczona jako draft (https://csrc.nist.gov/pubs/sp/800/218/r1/ipd), nie zamieniać normatywnej podstawy bez decyzji.
- NIST 800-218A (final): https://csrc.nist.gov/pubs/sp/800/218/a/final — R02.
- OWASP ASI02: https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/ i LLM03:2026 https://genai.owasp.org/llm2026/llm032026-excessive-agency/ — R03/R04, autoryzacja per operacja i minimalny zakres.
- SQLite FTS5 https://www.sqlite.org/fts5.html — R05, external content, rebuild, integrity-check; WAL https://sqlite.org/wal.html — R06, granice wielobazowej atomowości i WAL-reset. Nie zmieniać polityki WAL bez loaded version i pełnego audytu writerów.
- Python 3.12: https://docs.python.org/3.12/library/functions.html (zip strict), https://docs.python.org/3.12/library/stdtypes.html (truth value), https://docs.python.org/3.12/library/json.html (allow_nan), https://docs.python.org/3.12/library/sqlite3.html (transaction control) — R08, konkretne API; wersja syntetycznego interpretera 3.13.5.
- pytest https://docs.pytest.org/en/9.0.x/changelog.html — R16, opcje strict_config/strict_markers dla 9.0.
- GitHub https://docs.github.com/en/actions/reference/security/secure-use — R17, SHA pinning i least privilege.
- Microsoft https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getexitcodeprocess — R07, rozróżnienie niepowodzenia wywołania i kodu zakończenia.

Źródła wspierają konkretne reguły, nie dowodzą zgodności wszystkich modułów ani nie certyfikują projektu.

## 7. Dalsza praca

HA-01–24 pozostają kategoriami roboczymi audytu, nie nowym DAG. Rozliczyć wszystkie tracked pliki według roli (aktywne, testy, dokumentacja, archiwa, binaria/konfiguracja) i wskazać coverage z dowodem dla każdego; szczegółową analizę wykonywać dla wszystkich aktywnych ścieżek, historyczne bloby kontrolować pod kątem integralności i provenance. Następne kroki: (1) weryfikacja lokalnego .90/CP10 STAGE 2B.3 i dowodów, (2) uzgodnienie kanonicznych rejestrów i aktualnego HEAD, (3) T00-A/B: aktualny mutator/call graph i bezskutkowy AUD-006 reachability, pozostałe AUD-007–009/015/016 oraz odziedziczone wymagania, (4) dalsze bramki wyłącznie według GATE_DEPENDENCIES. Nie rozpoczynać Studio Pamięci/MEM-0.1 ani nowych badań integracyjnych przed uzgodnieniem. Przed każdą naprawą aktualne RED, po niej GREEN, testy negatywne, regresja, wersja i kanoniczna synchronizacja metadanych. Brak gwarancji wykrycia nieznanych defektów.

Dokumenty są static_package, więc po zmianie wymagają kanonicznej synchronizacji metadanych. W tym WIP metadata sync, git diff --check, CHECKPOINT.md/checkpoint.json tooling, pełna regresja, CI aktualnego commita i fizyczne odbiory są NOT_RUN/UNKNOWN. Nie edytowano manifestów dystrybucyjnych ręcznie. Bez publikacji, merge, runtime, zmian kodu/wersji, workflow lub prywatnych danych. RELEASE_BLOCKED. WIP ma wyłącznie zachować audyt i musi zostać uzgodniony z nowszym DEV przed dalszymi zmianami.

## 8. Drugi checkpoint — rozliczenie wszystkich 16 AUD (statyczny triage, nie odbiór)

Dalszy odczyt na niezmienionym źródle 09426375c3a8005193bfa910990134fa7c7f65e9: pełny task_resume.py (887 linii, blob f3be18db60e56db2470a2c1b8f4b3d325232f67c), finalization_projection_recovery.py (6ff80da4c8956d10b8eeecf3ebc6d796b8c2bd68), module_responsibility_map.py (df384bc0b5f9878a761246056262a3abdbc33f5c). Poniższe uzupełnia poprzednią tabelę, bez zmiany historycznych statusów.

| ID | Nowe ustalenie | Wymagany test / ograniczenie |
|---|---|---|
| AUD-007 | McpTaskStore.update blokuje zmianę terminalnego statusu, ale nie gwarantuje niezmienności terminalnego payloadu przy tym samym statusie; upsert aktualizuje wynik, błąd i inne pola. | Izolowany store, dwóch writerów, tylko identyczny retry akceptowany; zła autoryzacja odmowa. Próba syntetyczna poniżej. |
| AUD-008 | McpTaskResumeAdapter.get po ogólnym Exception zapisuje failed, także przy potencjalnie przejściowej awarii transportu; TTL opiera się na czasie UTC. | Typed retryable/unknown/terminal, stan autorytatywnego requestu, opóźnienie monotoniczne w procesie i jawna polityka durable expiry/restart, bez replayu. Fault injection i actual MCP NOT_RUN. |
| AUD-009 | _find_projection sprawdza turn/trace/text/hash/source; _confirm_event_receipt porównuje zapisany payload_sha256 i receipt, ale w tej funkcji nie przelicza materiału całego payloadu. append_visible_projection_once może zwrócić istniejący event. | Zweryfikować canonical event schema/digest i authority capture we wszystkich ścieżkach; corrupt/duplicate/changed envelope, bez naruszania accepted record. Nie stwierdzono udanej manipulacji produkcji. |
| AUD-015 | ModuleResponsibilityMap.build iteruje root.rglob('*.py'), odrzuca tylko __pycache__; klasyfikacja opiera się na nazwach ścieżek, parse errors zwracają puste listy, nie istnieje w tym module rzeczywisty call graph. | Rozdzielić tracked active, historyczne i środowisko; jawne parse failures/dynamic edges, test rzeczywistych wejść i trace. Syntetyczny folder poniżej. |
| AUD-016 | _find_projection iteruje każdy rekord każdego podanego pliku JSONL; append_visible_projection_once wykonuje kilka skanów pod wspólną blokadą. | Pomiary 1k/10k/100k i latency/lock hold time, dopiero potem decyzja o indeksie rebuildable i weryfikacja stale/corrupt/crash. Benchmark rzeczywistego modułu NOT_RUN. |

Łącznie 16/16 istniejących AUD ma aktualną statyczną obserwację na .87, nie 16 zamkniętych usterek, nie pełne T00-A ani pełny audyt 4765 plików. Dynamiczna osiągalność, wszystkie konsumujące ścieżki, testy właściwe i późniejsze lokalne poprawki pozostają do rozliczenia.

Dodatkowe próby syntetyczne Linux/Python 3.13.5/SQLite 3.46.1: (1) AUD-007, tabela in-memory i odpowiednik warunku update: terminal=true, ten sam status completed nieodrzucony, payload original → different; (2) AUD-009, ilustracyjny JSON digest (nie kanoniczny schemat eventu Jaźni): przy zmianie dialogue_state identyczny hash tekstu, zachowany zapisany receipt, recomputed payload digest różny; (3) AUD-015, tymczasowe drzewo, root.rglob z filtrem __pycache__: uwzględnia latka_jazn/core/live.py, tests/archive/old.py oraz .venv/lib/dep.py. Żadna próba nie importowała repozytorium i nie dotykała produkcji.

Dodatkowy kandydat do triage zasobów: McpTaskStore wielokrotnie używa self._connect() jako context manager; sqlite3.Connection.__exit__ zarządza transakcją, ale nie zamyka połączenia. Syntetyczna próba potwierdziła możliwość SELECT po zakończeniu with. Nie jest to dowód faktycznego wycieku w CPython, który może zwolnić obiekt przy utracie referencji. Zbadać jawne zamykanie, warning ResourceWarning i test liczby uchwytów przy długim pollingu na wszystkich platformach. Nie przydzielono nowego gate.

Archiwum: jedyny zmieniony wspólny blob w tests/archive to README.md (MASTER 450cd5b96ebb3854d5786f98407a221240bd2521, DEV 7c543fc99abe4d3cc17667c02bd03af21a92dab5); pełna treść MASTER jest dokładnym prefiksem treści DEV (4822/18185 znaków). Brak zmienionych wspólnych archiwalnych plików testów w porównaniu końcowych drzew; 258 nowych ścieżek. To rozlicza ostrzeżenie inwentarza w zakresie zmiany istniejących blobów, nie pełny audyt provenance nowych archiwów.

Źródła 2026-12-12: MCP Tasks 2026-07-28 https://tasks.extensions.modelcontextprotocol.io/specification/2026-07-28/tasks (strona wyniku wyszukiwania potwierdza lifecycle/TTL; bezpośredni ponowny odczyt sekcji zablokowany, nie deklarować pełnej zgodności), https://blog.modelcontextprotocol.io/posts/2026-07-28/ ; AWS https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ — identyczny request ID i parametry; Python https://docs.python.org/3.12/library/time.html (monotonic), https://docs.python.org/3.12/library/pathlib.html (recursive glob), https://docs.python.org/3.12/library/sqlite3.html (context manager nie zamyka połączenia). R06/R08/R10/R12 z istniejącego rejestru.

Poprzedni checkpoint GitHub 13bf42b34ea1c61bb496ed2fc5520c7adf314774 (4 pliki docs, 183 dodane linie, 0 usuniętych wg compare). W chwili kontroli brak workflow runs tego commita; źródłowy DEV i MASTER nieprzesunięte. Nadal brak pełnego checkoutu, kanonicznej synchronizacji metadanych i formalnego checkpoint tool. Testy SYSTEMU NOT_RUN; CP10 i pełny gate PENDING/BLOCKED. Nie zmieniano wersji, kodu, kontraktów, MEMORY, workflow ani ochrony gałęzi.

## 9. Dalszy ograniczony triage AUD-006: ścieżka eksportu

Wyszukiwanie GitHub Code Search na MASTER zlokalizowało aktywne kandydaty wywołań ToolExecutionController: cli_commands/export.py, cli_commands/diagnostics.py, core/engine.py, core/engine_construction.py i core/operational_work_loop.py. Jest to wynik indeksu MASTER, nie kompletny graf wywołań DEV. Potwierdzono przypiętą treść export.py (ea4ba0040a5c4558673d0a116630c995282ab059) oraz private_data_export_gate.py (da12f343355530fbd37dabfaa4f4e855604e8064); pozostałe ścieżki wymagają pełnego odczytu i weryfikacji actual entrypoints. Nie uruchomiono eksportu.

Pozytywne: export_payload stosuje niezależny PrivateDataExportGate, sprawdza blokadę source-safe i potwierdzenie profilu private, przekazuje jawny write_action=True do kontrolera. To nie dowodzi kompletnego enforcement wszystkich efektów. Kandydat do dalszego triage: atomiczność jednorazowego potwierdzenia, niezmienność powiązania zatwierdzonego planu z faktycznie zapisanym artefaktem oraz kompletność privacy classification. Wymagane izolowane syntetyczne testy współbieżności, zgodności planu i skutku, zmian źródeł oraz denial; nie wykorzystywać prywatnej MEMORY, nie wykonywać nieautoryzowanych działań, nie publikować danych. Wstępne lokalizacje w package_export.py wymagają pełnego odczytu przed wnioskiem o tej implementacji. Brak dowodu osiągalnej luki publicznej, status AUD-006 bez zmiany. Źródła OWASP ASI02/LLM03:2026, NIST SSDF, R03/R04; nie przypisywać standardom gwarancji systemu.

Nadal brak pełnego checkoutu i dowodów .90, metadane oraz formalny checkpoint tool NOT_RUN. T00-B, CP10 i pełny odbiór pozostają otwarte. WIP służy wyłącznie utrwaleniu ustaleń, nie promocji do wydania.
