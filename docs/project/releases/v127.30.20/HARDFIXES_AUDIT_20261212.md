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

## 10. Wznowienie T00 — rewalidacja rejestrów i decyzja operatora (2026-12-12)

Operator doprecyzował: lokalna wersja nie będzie dostępna do czasu zakończenia obecnej aktualizacji/WIP. Aktualny audyt zdalnego .87 kontynuować bez uzależniania jego ukończenia od udostępnienia .90. Poprzednie sformułowania o kolejności wznowienia w §7–9 i wpisach postępu należy czytać z tą korektą. Nie oznacza to udostępnienia .90, zrzeczenia się CP10, akceptacji fizycznej ani upoważnienia do powielania istniejących lokalnych patchy. Po WIP uzgodnić .90 przed zależną integracją i odbiorem. DAG pozostaje bez zmian: analityka przed bramkami dopuszczona; implementacja według T00-E i CP5-B0, brak wyjątku P0.

Baza kodu 09426375c3a8005193bfa910990134fa7c7f65e9, WIP przed tym wpisem 373877c6bb3c882ea135314c064035fd7cd4454e, MASTER 5adef1d6e3c911f9ccd0bf884b32c0364c866481. PR #487 open, head e05f9ba443e7178e739986a96a04e25afeab2a11, niezatwierdzony. GitHub API potwierdził 422 dla lokalnego .90, zgodnie z oczekiwaniem operatora. Próba odczytu zdalnego ref przez terminal: ClientError przed procesem, nie dowód braku repo. Praca przez GitHub API, usage_unknown.

### 10.1. Delta źródeł i dowodów

Porównano całe istniejące rejestry JSON i aktualne nietruncated drzewo Git po ścieżce i dokładnym blob SHA. Nie nadpisano historycznych rejestrów T00. Wyniki w EVIDENCE_MANIFEST, klucz hardfixes_audit_20261212_t00_reconciliation, w tym pełna lista zmienionych referencji i 70 dotkniętych ID.

| Rejestr | Porównanie | Wynik |
|---|---|---|
| T00_A_SOURCE_INVENTORY_03 | 781 ścieżek Python z wcześniejszego źródła | 772 identyczne, 9 zmienionych, 0 brakujących; 2 nowe .py; 783 obecnie |
| T00_A_RESOLUTION_OVERLAY — kod | 507 referencji / 100 unikalnych ścieżek | 437 identycznych referencji, 70 zmienionych; 95/5 unikalnych |
| T00_A_RESOLUTION_OVERLAY — testy | 413 referencji / 100 unikalnych ścieżek | 369 identycznych, 44 zmienione; 96/4 unikalnych |
| T00_A_RESOLUTION_OVERLAY | 165 pozycji | 70 dotkniętych zmianą co najmniej jednej referencji, 95 bez zmiany wymienionych kandydatów |
| Register 06 — checkpointy | 100 pozycji, 191 referencji | 18 pozycji wymaga ponownego przypięcia |
| Register 06 — dokumenty | 38 ścieżek | 20 identycznych, 18 zmienionych, 0 brakujących |
| T00-B AUD-006 | 18 przypiętych blobów | 17 identycznych; cli.py zmieniony |
| Inherited v127.30.10 | 10 dokumentów | 10/10 identyczne z indeksem oryginalnych blobów |

Wcześniejszy inwentarz dotyczył wyłącznie .py. Zasobów nie klasyfikować jako 40 nowych modułów Python. Zgodność SHA wskazuje możliwość ponownego użycia wcześniejszej obserwacji statycznej na tym blobie, nie aktualny PASS całej ścieżki. Nowsze decyzje SYS-14 O, SYS-13 M, kandydackie EV bez freeze zachować; stary overlay nie jest źródłem najnowszych decyzji. J-012/SYS-02 pozostaje otwarte.

Zmienione ścieżki wcześniejszego inwentarza Python:

| Ścieżka | Stary blob (skrót) | Aktualny blob (skrót) |
|---|---|---|
| latka_jazn/cli.py | `56ba45006e2c` | `b7c324728210` |
| latka_jazn/core/chat_command_contract.py | `eef7c7827ee9` | `b7329753b2c2` |
| latka_jazn/core/runtime_daemon.py | `6975c6e7d01d` | `af7016ee8cf7` |
| latka_jazn/core/runtime_lifecycle.py | `1198808413e2` | `c2e76e42525a` |
| latka_jazn/core/turn_authority_runtime_overlay.py | `6ab24c446ac0` | `e118da9689e7` |
| latka_jazn/core/turn_execution.py | `bb9d817d6281` | `f8ac35057206` |
| latka_jazn/core/turn_timeout.py | `c7c67620d6a9` | `c39ebbdd2ae0` |
| latka_jazn/tools/active_extraction_cache.py | `d10a78f6a8b6` | `ece0a02b0a1e` |
| latka_jazn/version.py | `4de35588d48c` | `0ab201f6d58e` |

Nowe moduły Python: latka_jazn/core/daemon_handoff.py i latka_jazn/core/worker_owner_guard.py. Pełne bloby odczytano. W pierwszym zaobserwowano exclusive-create receipts, fsync, binding i HMAC; runtime_daemon.py:6523–6547 wymaga grant przy zwykłym handoff, osobna ścieżka rollback, rewaliduje predecessor stop i brak PID/auth residue; 6244–6258 konsumpcja przed inicjalizacją write layer, 6917 rezerwacja spawn. runtime_lifecycle.py:367–395 wiąże grant z prestart i startem. W drugim kod Windows Job Object oraz POSIX observer z ograniczoną grupą procesu; turn_timeout.py:1144–1153 przypisanie Job przed zwolnieniem bramki, 1027 wejście worker guard. Odczytane lokalizacje są dowodem statycznym, nie pełnym grafem ani wykonaniem. Testy test_handoff_rollback_terminal_evidence.py są fault injection na podstawionych portach, nie realny proces; test_worker_native_owner_guard.py zawiera rzeczywiste syntetyczne scenariusze procesów przy native GIL hold i kontrolę niezależnego procesu, ale ich uruchomienie w tej sesji NOT_RUN. Do odbioru odrębne testy .87, następnie uzgodnionego SHA: partial receipt/crash po fsync, replay/foreign grant, rollback, native owner loss, niezależne procesy, durability i nieprzenoszenie uprawnień. Nie uruchomiono runtime ani procesów produkcyjnych.

### 10.2. F01-D.4 — rozliczenie 18 wcześniej niepowiązanych bloków

Odczytano oryginalne zakresy z immutable F01_D4_MUTATOR_AUDIT.md, blob 8e67088364b2abb0ee3ef7457f64c0214a137877. Klasyfikacja: 6 nagłówków, 3 historyczne konteksty, 2 grupy źródeł i 7 mieszanych bloków zawierających obowiązki. Każdy zachowuje oryginalny zakres; nie usuwamy obowiązków, nie promujemy 130 wcześniejszych candidate range links do pokrycia. Wyodrębniono 8 grup nawigacyjnych, w tym 20 wierszy historycznej tabeli 17–36. To pierwszy rozdział obowiązków od kontekstu, nie pełna atomizacja.

| Linie oryginału | Obowiązek | Kandydaci istniejącego rejestru | Brakujący dowód |
|---|---|---|---|
| 17–19 | Durable owner, generation, cancellation and terminal settlement; metadata repair not semantic write authority | M04, R04-04, LK04-09 | actual current daemon paths, independent settlement and physical recovery |
| 20–22, 52, 61–62, 67, 73 | Independent phase-2 claim/ACK/projection, successor authority and lock order | M02, M21, R04-01, R04-04, LK04-06, LK04-07 | revalidate changed daemon/turn owner paths and crash/recovery |
| 23–25 | SQLite opening, per-resource write/commit fencing and rollback | MU-01, MU-02, MU-03, R04-01, M03 | all raw commits, schema writes and independent callers |
| 26–29 | Tier, session save, startup/cleanup/wake and attach writes | MU-04, MU-05, MU-07, MU-15, M28, MF05-02 | exact actual callers, startup scope, session save/cleanup and wake hydration |
| 30–31, 53, 63, 75 | Rest transaction scope, terminal cleanup, L2 settlement and in-flight revocation | M03, M05, M07, M09, M10, MU-09, MU-22, MF05-13 | constructor, stop and all phase writes; actual committed records |
| 32–36, 53, 64, 75 | Sync controller/worker/outbox/inbox/materialization and remote/cloud restore effects | M01, M03, M06, M08, M11, M12, M22, MU-08, R04-11, R04-13 | direct and forced paths, remote effect/ACK, lease, retry and restore |
| 21, 60–61, 75 | Read-only observation vs explicit expiry/claim/rename/repair authority | M02, R04-04 | every expiry caller, poll/summary/waiter/abandon and direct path |
| 47, 54, 65, 67, 75 | Do not close F01-D.4/F01; preserve earlier assertions and full mutator/lock coverage | F01-D.4, F01, CP5-B0, ST05-CLOSE | complete active-tree graph, exact oracles and physical acceptance |

Potwierdzono nazwy konkretnych testów w pięciu plikach F01, a także w dwóch plikach handoff/owner (dokładne ścieżki, bloby i nazwy w indeksie dowodów). Są kandydatami do odczytu asercji i wykonania, nie wynikami. Nie oznaczać całego T00-A jako PASS: pozostałe atomowe wymagania, actual entrypoints, write/lock graph i raw artifacts nadal otwarte.

### 10.3. Źródła i następny krok

NIST IR 8397 https://csrc.nist.gov/pubs/ir/8397/final — połączenie statycznej, strukturalnej i dynamicznej weryfikacji; GitHub Git Trees https://docs.github.com/en/rest/git/trees — pełna odpowiedź wymaga kontroli truncated; SQLite https://www.sqlite.org/atomiccommit.html i https://www.sqlite.org/isolation.html — odróżnienie pojedynczej transakcji od całej rozproszonej operacji i potwierdzanie rollback. Źródła sprawdzono 2026-12-12, nie stanowią dowodu zaliczenia Jaźni.

CI poprzedniego WIP: 0 przebiegów przy odczycie. Konektor udostępnia odczyt i ponowienia istniejących jobów, nie nowy dispatch. Terminal niedostępny, testy SYSTEMU NOT_RUN, pełny gate BLOCKED, metadata sync i formalne checkpoint tooling NOT_RUN. W tej turze: kontynuacja T00-A/B na zdalnym kodzie; następnie domknięcie mapowania F01-D.4 i 70 dotkniętych rodziców/18 checkpointów, rzeczywiste current caller/sink/lock oraz audyt J/F/OR/DOC; dalsze bramki według DAG. Brak lokalnej .90 nie zatrzymuje analizy WIP. Nie promować do release, nie zmieniać runtime, MEMORY, wersji lub bramek. Lokalna integracja i fizyczne dowody później zgodnie z decyzją operatora.

## 11. Rewalidacja konkretnych ścieżek i testów oraz izolowany dowód CP10-stop

Data 2026-12-12, source 09426375c3a8005193bfa910990134fa7c7f65e9, WIP b7016d155dbf3a68d9351efc535abfc73c53f5bd. Operator remote-first WIP bez zmian. MASTER i DEV zweryfikowane przed pracą, brak zmian źródłowych. Terminal ClientError przed procesem; niezależny Python dostępny. Nie uruchomiono Jaźni.

Korekta zakresu §10.2: pełna wcześniejsza klasyfikacja 18 lokalizacji i rozbicie H59-01–20 istnieje już w T00_AB_ENTRYPOINT_REVIEW_AND_CD_PROPOSALS.md (blob 9b4c2e0e2b6a2e2e24ac9752c36bcb158488084f). Osiem grup z §10 jest nawigacyjną rewalidacją, nie nowym pokryciem obowiązków. Używać oryginalnych H59/AUTH, bez dublowania ID i liczników.

### 11.1. R04 / AUD-006: rzeczywiste bloki CLI

Porównano całe bloki top-level if ns.command z wcześniejszym dfb43e3e8bc54c9137f090860c87a8add083a3f1. Wszystkie siedem wybranych bloków identycznych tekstowo, mimo zmiany blobu cli.py na b7c324728210e7e1a5afd037fa70398f415831c5. Nie dowodzi to identyczności wszystkich wywołanych modułów, parsera lub wrapperów.

| Powiązanie | Komenda | Stara → aktualna linia | Bezpośrednie wywołanie |
|---|---|---|---|
| R04-05 | memory-attach | 679 → 679 | attach_memory_package |
| R04-06 | memory-converge | 662 → 662 | converge_memory_before_daemon |
| R04-07 | memory-recover | 1012 → 1007 | MemoryRecoveryPipeline.run |
| R04-08 | memory-import-html | 1031 → 1026 | HtmlMemoryIngestor.run |
| R04-11 | memory-cloud-restore | 1081 → 1076 | MemoryCloudSnapshotRuntime.restore_latest |
| R04-13 | memory-sync-once | 1051 → 1046 | MemorySyncRuntime.sync_once |
| AUD-006/AUTH-11 | export | 949 → 944 | export_commands.export_payload |

### 11.2. H59-02/03/04: rewalidacja 11 funkcji daemona

Porównano pełne tekstowe zakresy funkcji względem 3c62a5205fb3192224882261e35c77dc6e770b39; blob aktualny af7016ee8cf78d2385f3aea9b34c57bc47bc9972. 8 zakresów identycznych, 3 zmienione, 0 brakujących. Metoda tekstowa, nie pełne AST/semantyczny graf.

| H59 | Funkcja | Stara → aktualna linia | Zgodność zakresu |
|---|---|---|---|
| H59-02 | _persist_chat_jobs_locked_unsafe | 1668 → 1792 | identyczny |
| H59-02 | _persist_chat_jobs_locked | 1967 → 2091 | identyczny |
| H59-03 | _terminalize_watchdog_timeout_locked | 2519 → 2643 | zmieniony |
| H59-03 | _scan_overdue_chat_jobs | 2588 → 2718 | identyczny |
| H59-04 | _reconcile_committed_notification_locked | 3501 → 3631 | identyczny |
| H59-04 | finalize_public_host_candidate | 3828 → 3958 | identyczny |
| H59-04 | note_public_host_finalization | 3985 → 4115 | identyczny |
| H59-04 | _repair_uncertain_accepted_ack_locked | 4054 → 4184 | identyczny |
| H59-03 | _process_chat_job | 4257 → 4387 | zmieniony |
| H59-03 | _reject_unverified_execution_settlement_locked | 4748 → 4971 | identyczny |
| H59-03 | close_sessions | 5192 → 5418 | zmieniony |

Zmieniony watchdog (2660–2692) rozróżnia claiming i jego budget oraz dodaje telemetry. _process_chat_job (4387–4969): fazy claiming / session_startup / executing / settlement; durable claim i identity binding mierzone, kontrola remaining przed odnowieniem kolejnej fazy, settlement nie odnawia budżetu; ograniczony reuse workera po confirmed dispatch refusal wymaga dalszej weryfikacji actual authority i cleanup. close_sessions (5418–5520): recovery latch powoduje shutdown_degraded, powiadamia admission waiters, przekazuje hard worker do cleanup, wprowadza osobny 2 s recovery deadline. Do weryfikacji R04-04/LK04-01/06/07: kompletność sinków, lock order, nadzór recovery, jeden wspólny stop deadline, kontrakt odrębnych budżetów faz. Nie zmieniono starych obserwacji o niezależnej phase-2 i ACK w dowód wykonania.

### 11.3. Cztery zmienione pliki testowe

Pełne teksty obu rewizji pobrano i porównano zakresy top-level definicji. Nie usunięto nazw dotychczasowych testów. 7 nowych definicji testowych (8 przypadków po uwzględnieniu before_commit/after_commit), dodatkowo istniejący stop test z rozszerzonym fixture. test_stage04_transport_model_continuity przenosi konfigurację izolacji do fixture; zachowuje asercje existing same-run recall, dodaje subprocess/reopen. Nie jest to dowód dwóch realnych backendów ani autobiografii.

| Test (pełna ścieżka w EVIDENCE_MANIFEST) | Obowiązek | Oracle źródłowy / granica |
|---|---|---|
| test_stop_uses_subject_b_capability_token_after_identity_confirmation | SYS-01/J-007/OR-04/CP10 | Subject B token only; same instance terminal evidence now present; fixed POST timeout=2.0 with timeout=0.0; mocks, no actual process. |
| test_reopened_process_recalls_accepted_turn_after_model_channel_change | IC-07/IC-08/M28/J-003/004/007 | Child exit 0, persisted count 1 then 2, prior text decision, session reused, invalid records 0; null model and MEMORY off. |
| test_uncommitted_reservation_leaves_previous_epoch_after_process_exit | M15/F01-D.4 CP9/B0-P1 | Exit 76 before commit, integrity_check ok, only prior reservation, epoch 1, dead maintenance lock refuses new reservation. |
| test_process_exit_after_approval_claim_leaves_enrollment_blocked | M14/F01-D.4 CP9/B0-P1 | Exit 75, external approval claimed, local registry absent, stale maintenance lock and protected bytes retained, read/reserve/re-enroll denied. |
| test_v4_restore_checks_legacy_approval_before_schema_or_witness_change | M14/M17/M18/F01-D.4 CP9 | Missing/foreign approval rejected, DB unchanged, no witness, approval claimed; restore write denied. |
| test_v4_restore_upgrades_to_v6_once_and_retains_legacy_binding | M14/M16/M17/M18/F01-D.4 CP9 | QUIESCED/FENCED stages exact retry, no re-mutation, proof fields and lineage preserved; single reservation and schema v6; protected bytes unchanged. |
| test_v4_recovery_required_remains_blocked_on_reopen | M17/M18/F01-D.4 CP9 | RECOVERY_REQUIRED stays latched after reopen; no transition/witness mutation, original DB bytes retained. |
| test_v4_upgrade_process_exit_preserves_approval_and_single_reservation [before_commit/after_commit] | M14/M15/M17/M18/F01-D.4 CP9/B0-P5 | Exit 73/74; v4 PREPARED or v6 QUIESCED, integrity OK, same single reservation, claimed approval bytes unchanged, witness exists and deny fence retained. |

Potwierdzono wszystkie 8 definicji (7 nowych + stop) w Test Studio test_contracts.json, wersja .87, 4290 definicji, blob 4fc22f2fb4e8143d205e597485375b656cf53174. Katalog ma jedną definicję dla parametrize, nie gwarantuje zebrania każdego wariantu. Część scenariuszy z rzeczywistym subprocess ma category=unit; do oceny spójność taksonomii, nie zgłoszono nowej usterki. release-hardening.yml:332–335 ma Ubuntu full deterministic selection, 531/533 jawne Windows registry/legacy; persistent-runtime-e2e.yml:390,466/468 jawne lifecycle i registry/legacy. Stage04 nie występuje jako jawna selekcja w tych dwóch odczytanych workflow; szeroki Ubuntu selection jest kandydatem, pełna kolekcja i pokrycie Windows wymagają dowodu. Nie utożsamiać trigger paths z uruchamianymi testami.

Historyczne rekordy t00_a_m14_m15_dev i t00_a_m28_process_dev w istniejącym EVIDENCE_MANIFEST mają dokładnie zgodne bloby 40451bab…, efd29004…, 27150ed5…. Zachowują historyczne wyniki: m14 1 PASS, m15 10 PASS, final-host 186 PASS; M28 host 3 PASS, sandbox 2 PASS/1 FAIL (SSLKEYLOGFILE). Nie odnaleziono wymienionych oryginałów XML jako tracked plików aktualnego drzewa, nie wykonano niezależnego odczytu bajtów. Nie przenosić PASS na .87 ani nie utożsamiać testu z pełnym gate. W testach v4 status symulowany, proces exit w fixture rzeczywisty według kodu i wcześniejszych raportów. Wymaga re-run przy właściwych gate.

### 11.4. CP10 — wspólny monotoniczny deadline stop, rzeczywisty izolowany kod

Pobrano dokładną funkcję stop_daemon z runtime_daemon.py:7991–8094, znormalizowano końcowy LF; SHA-256 b12221ac6719eec7e95ca9e858f7d90655e32fba0f8ef3ca5ad80374430d74d1 zgodne w obliczeniu JS z tekstu API i Python hashlib z tekstu wykonanego. 104 linie, FNV-1a UTF16 04b43121 jako dodatkowy fingerprint. W Linux CPython 3.13.5 (SQLite 3.46.1) wykonano compile/exec wyłącznie funkcji w odizolowanej przestrzeni nazw; wszystkie symbole I/O/status/identity/HTTP/token/PID, zegar monotoniczny i sleep zastąpione atrapami. Żadna operacja rzeczywista, brak importu Jaźni i brak zatrzymania procesu. To nie test pełnego modułu.

Wirtualny zegar: status początkowy +0.6 s, POST +0.4 s, GET +min(0.4, timeout) z TimeoutError, status końcowy +0.8 s. Statusy syntetyczne, PID 77, instance A, końcowy B tylko w foreign; terminal confirmed poza unconfirmed; initial subject absent w identity negative. Otrzymane wyniki:

| Scenariusz | Budżet [s] | Czas wirtualny [s] | Wynik |
|---|---:|---:|---|
| short_budget | 0.1 | 1.9 | ok |
| zero_budget | 0 | 1.8 | ok |
| unverified_identity | 0.1 | 0.6 | daemon_identity_not_confirmed |
| foreign_terminal | 0.1 | 1.9 | daemon_stop_unverified |
| unconfirmed_terminal | 0.1 | 1.9 | daemon_stop_unverified |
| lost_ack_confirmed_terminal | 0.1 | 1.9 | ok |

Obserwacja: pre-status i stały POST timeout=2.0 są przed ustawieniem deadline; końcowy status po pętli. 0.1 s → 1.9 s wirtualne, 0 s → 1.8 s, POST nadal wywołany. Jest to potwierdzenie, że obecne timeout jest budżetem pollingu, nie całości operacji, w tym modelu wykonania. Nie jest to pomiar latency SYSTEMU. Negatywne ścieżki w tej próbie: nieznany subject nie wywołał POST, foreign lub brak potwierdzenia nie dały sukcesu, utrata ACK z dokładnym potwierdzeniem terminalnym dała ok. Nie dowodzi pełnej autoryzacji lub rzeczywistej tożsamości.

CP10/ACCEPTANCE_MATRIX (linia 3) wymaga wspólnego deadline; istniejący test stop_uses_subject_b… oczekuje timeout=0.0 i POST 2.0. Przed poprawką rozliczyć tę historyczną semantykę zero (zachować asercje i uzgodnić kontrakt; nie silently relax). Minimalna propozycja: jeden absolute monotonic deadline przekazywany przez preflight, POST, polling, final observation i owned recovery; jawna klasyfikacja po wyczerpaniu, bez zmiany dowodu stopped; nie tworzyć drugiego daemon ani kill foreign. Test plan: odrębnie short/zero budget, status stall, POST stall/lost ACK, slow status, incomplete shutdown, same/foreign identity, real Windows/Linux owned subprocess; rozdzielić per-request blocking timeout od whole-operation deadline. Zmiana kodu NOT_RUN, aktualne fizyczne testy NOT_RUN, CP10 PENDING.

Źródła zweryfikowane 2026-12-12: Python monotonic https://docs.python.org/3.12/library/time.html ; urllib timeout https://docs.python.org/3.12/library/urllib.request.html (timeout blokujących operacji, nie gwarancja budżetu złożonej operacji); NIST IR 8397 https://csrc.nist.gov/pubs/ir/8397/final ; SQLite atomic commit https://www.sqlite.org/atomiccommit.html ; OWASP https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Regression_Testing_Cheat_Sheet.html . Źródła uzasadniają metodykę i rozdzielenie dowodów, nie certyfikację Jaźni.

Następny krok: aktualne changed sink/lock i actual effect graph, dalsze atomic obligations J/F/OR/DOC, baseline i review T00 według DAG; bez uzależniania od .90 na etapie audytu. Brak pełnego checkoutu, kanoniczna synchronizacja metadanych i formalny checkpoint NOT_RUN, CI nie uruchomiono; RELEASE_BLOCKED.
