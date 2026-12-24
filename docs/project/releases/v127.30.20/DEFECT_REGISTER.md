# Rejestr usterek — v127.30.20

Źródło AUD: pełny audyt red.1, SHA .72; porównanie statyczne .74. Priorytety są oceną ryzyka, nie dowodem incydentu. Status OPEN/PARTIAL dotyczy audytu. Reprodukcja/implementacja/test aktualnego SHA: NOT_RUN dla każdego wiersza, dopóki checkpoint nie wykaże inaczej.

| ID | Priorytet | Stan | Moduł / symbol | Gate | Problem | Kryterium zamknięcia i regresja |
|---|---|---|---|---|---|---|
| AUD-001 | P1 | OPEN | vector_index.py::rebuild | CP5-B | Provider zwraca za mało/za dużo wektorów, zły wymiar, NaN/Inf, niepoprawne ID | Walidacja przed mutacją, poprzedni indeks zachowany, liczba rzeczywiście zapisanych pozycji zgodna; test każdej klasy błędu i wyjątku w połowie zapisu |
| AUD-002 | P1 | OPEN | hybrid_retriever.py::rebuild/search | CP5-B | Tekst i wektor różnych generacji; join jedynie po document_id | Wspólny manifest generacji, atomic activation i zgodność generation/model/text_hash, odrzucić stare wektory; kill przed/po aktywacji, równoległy reader i rebuild |
| AUD-003 | P1 | OPEN | hybrid_retriever.py::rebuild | CP5-B | External-content FTS5: zła kolejność usuwania | Reprodukcja realnego SQL, kanoniczny rebuild z rowid i integrity-check, min. trzy kolejne odbudowy z usunięciem/zmianą dokumentów, FTS5 niedostępne i corrupt |
| AUD-004 | P1 | OPEN | runtime/capability_matrix.py | CP5-A | Stan running może promować core i finalization, reachable promuje transport | Ścisła macierz jawnych pozytywnych/negatywnych/unknown dowodów, sprzeczne flagi i brak auth nie mogą dać ready; oddzielić capability od admission |
| AUD-005 | P1 | PARTIAL | core/process_identity.py | CP5-A | Brak obserwacji może być False/dead; częściowe zabezpieczenia cleanup .67/.72 | Tri-state i fingerprint/creation time; PID reuse, access denied, błędny PID, prawdziwy child exit, stale marker; żadnego stop/cleanup obcego lub unknown |
| AUD-006 | P0 do weryfikacji | OPEN | core/tool_access_gate.py; tool_execution_controller.py | CP5-A | write_action=False może obniżyć inferred, callback niezwiązany z planem; zewnętrzna osiągalność nieudowodniona | Rejestr dozwolonych operacji i parametry/owner/request; denial unknown, fake read, podmiana callback/args, expired/reused consent; test CLI/MCP/Studio przez rzeczywisty gate |
| AUD-007 | P1 | OPEN | mcp/task_resume.py | CP5-C | Terminalny status ten sam, ale zmieniony payload | Atomowo niezmienne terminalne pole wyniku, idempotentne tylko dokładne powtórzenie, cross-process race i cross-principal denial |
| AUD-008 | P1 | OPEN | mcp/task_resume.py | CP5-C | Ogólny poll exception zamyka task | Typed retryable/unknown/terminal, bounded retry tego samego requestu, monotonic expiry i odczyt canonical settlement; fault transportu przed/po accept |
| AUD-009 | P1 | PARTIAL | core/finalization_projection_recovery.py | CP5-C | Odczyt receipt i hash tekstu nie przelicza całego payload; .72–.74 poprawiły receipt/binding | Kanon materialu wg schema, recompute digest i lineage, zgodność autorytatywnego capture, corrupt i duplicate odrzucane, recovery nie zmienia rekordu accepted |
| AUD-010 | P1 | PARTIAL | core/epistemic_decision_ledger.py | CP5-C | Append obcina ID do 160; recovery .72 waliduje, direct append nie | Jedna ścisła walidacja we wszystkich wejściach; 160/161, identyczny prefix, Unicode i same-turn conflicting trace, żadnego utrwalonego błędnego wiersza |
| AUD-011 | P1 | OPEN | core/operational_learning_memory.py | CP5-C | bool('false') i coercion confidence | Ścisłe typy, finite confidence i dowód weryfikacji; false/true/string/int/null, zła lekcja nie wpływa na verified_only |
| AUD-012 | P1 | OPEN | core/voice_e2e_verification.py | CP5-C | Pierwsze dostępne ID maskuje sprzeczne | Porównanie wszystkich źródeł request/session/turn/trace/instance, negatywne mismatches, brak ID nie jest PASS, voice host != native |
| AUD-013 | P2 | OPEN | memory/vector_index.py::search | CP6 | Pełny fetchall i sort | Benchmark 1k/10k/100k syntetycznych rekordów, RSS i p50/p95/p99, ograniczony top-k/streaming lub ANN tylko po pomiarze jakości; jawne koszty |
| AUD-014 | P2 | OPEN | memory/hybrid_retriever.py::_fts_hits | CP5-B | LIKE raportowany jako FTS | Rzeczywista mode i fallback_reason, escaped LIKE i jawna semantyka, malformed FTS query != brak FTS; żadnego pozornego confidence |
| AUD-015 | P2 | OPEN | core/module_responsibility_map.py | CP6 | Path heuristics i skan archiwów/venv | Git tracked active inventory, entrypoints/import graph/call graph; nieznane dynamiczne krawędzie jawne, trace realnych tur, identyfikacja duplikatów |
| AUD-016 | P2 | OPEN | core/finalization_projection_recovery.py | CP6 | Rosnący koszt skanu JSONL | Benchmark i rebuildable lineage index z provenance, weryfikacja rzeczywistych bajtów, crash i stale index; source remains authoritative |

## Dziedziczone J-001–012 (UNRECONCILED na nowej linii)
| ID | Problem i gate |
|---|---|
| J-001 | limit RecoveryPolicy.resolve; Stage02 |
| J-002 | finalizacja lokalna vs hostowa; Stage03 |
| J-003 | session_loaded_from i rzeczywista continuity; Stage04 |
| J-004 | session_reused i stan sesji; Stage04 |
| J-005 | błędny podmiot nazwy; Stage06 |
| J-006 | interpreter/venv, niezależny lifecycle; Stage07 |
| J-007 | restart i continuity; Stage04 |
| J-008 | realny ChatGPT/MCP; Stage09 |
| J-009 | autobiograficzna MEMORY; Stage08 |
| J-010 | pełny publiczny ingress; Stage11 |
| J-011 | WAL-reset; Stage08 |
| J-012 | remote-only vs hybrid loader; Stage09/10 |

F01–F08 zachowują definicje, priorytety, fakty i częściowe poprawki z [STAGE05_PC_FINDINGS_AND_REMEDIATION.md](inherited/v127.30.10/STAGE05_PC_FINDINGS_AND_REMEDIATION.md). F01: trwałe admission i idempotencja, F02: klasyfikacja awarii modelu, F03: projekcja CLI finalizacji, F04: grounding/truncation, F05: response_write_error, F06: WAL-reset, F07: preflight/środowisko, F08: fałszywa naprawa endpointu po stop. F01-D.4 i wszystkie jego podustalenia CP1–CP9 są oddzielnym rejestrem PARTIAL, nie zamkniętym przez CI .74. Wymagana rewalidacja każdego z pełnego źródła (T00/ST05-CLOSE).

## Późniejsze OR-F01–11 (.65, historyczny raport z rozmowy)
| ID | Problem / stan odziedziczony |
|---|---|
| OR-F01 | WAL-reset — mitigacja CI, pełny audyt wszystkich połączeń wymagany |
| OR-F02 | Git/pip — poprawione raportowanie .68, OR retest NOT_RUN |
| OR-F03 | wymagania manifestu — poprawiony kontrakt .68, OR retest NOT_RUN |
| OR-F04 | testy env-isolation — poprawki .66, OR retest NOT_RUN |
| OR-F05 | czytelność tabel GUI — część wrap/diagnostics .69, real DPI otwarte |
| OR-F06 | long paths TPA — per-command Git fix .66, real TPA otwarte |
| OR-F07 | diagnostyka Git source — safe error code .66, real OR otwarte |
| OR-F08 | Qt fonts — obserwacja .69, fizyczny rendering niepotwierdzony |
| OR-F09 | operator path conflict — izolowany resolver .66, real OR otwarte |
| OR-F10 | safe helper error — .67/.69, real OR otwarte |
| OR-F11 | cleanup ownership — .67/.72, real OR otwarte |
| OR-B01 | optional MCP/HTTP dependencies — capability BLOCKED jeśli brak; nie instalować bez zgody |

Nie mylić F01 z OR-F01 ani F01-D.4 z nowym CP5. Te wpisy pochodzą z wcześniejszej diagnostyki rozmowy; oryginalne raporty operatora nie zostały niezależnie zweryfikowane w tej zmianie. Dołączyć redacted evidence do kanonicznego repo tylko po potwierdzeniu zakresu i pochodzenia.

Format zamknięcia: ID, wersja/SHA, reprodukcja przed, kod po, test case/komenda, artifact hash, platforma, result, reviewer, ograniczenia i następny gate. Nie zamykać na podstawie samego statycznego patcha.

## DOC-001–007 — rewizja dokumentacyjna, bez zamykania AUD
| ID | Odpowiedź dokumentacyjna | Stan odbioru |
|---|---|---|
| DOC-001 | GATE_DEPENDENCIES: read-only triage AUD-006 + CP5-B0 P0 order | SPECIFIED / review pending |
| DOC-002 | CP6 Stage06–13, CP7 Stage14, A7 finalny odbiór | SPECIFIED / review pending |
| DOC-003 | REQUIREMENTS_TRACEABILITY: SYS/AUD/J/F/OR mapping, pełna atomowa reconciliacja w T00-A | PARTIAL |
| DOC-004 | CAPABILITY_EVALUATION: EV-01–13, invariants, baseline/thresholds | SPECIFIED / threshold approval pending |
| DOC-005 | AUTONOMY_CONTRACT: AUT-01–09 | SPECIFIED / implementation NOT_RUN |
| DOC-006 | RELEASE_SCOPE: M/O/E/D/U, SYS-14 wymaga decyzji | PARTIAL |
| DOC-007 | ARCHITECTURE_DECISIONS: conditional generation choice, migration/recovery | SPECIFIED / ADR decisions pending |
Nie przenosić stanu SPECIFIED na PASS testów, AUD lub pełnego T00. Zmiana dokumentacji nie zamyka usterki wykonawczej.

## CP10 — nowe ustalenia lokalne .88–.90, 2026-12-08

| ID roboczy | Usterka | Zakres aktualnego wyniku |
|---|---|---|
| CP10-RST-01 | .88: odmowa potwierdzonego crash restart; problem krótkiego TCP probe odtworzony, inicjalizacja write przed autoryzacją; wspólny kod odmowy | .89/.90 celowane GREEN, .89 single i .90 single/double GREEN. Dokładna historyczna pierwsza przyczyna odmowy .88 nie została zarejestrowana. Nie zamyka AUD-005 ani CP10 |
| CP10-RST-02 | .89: błędne utożsamienie pierwotnego wykonawcy z bezpośrednim poprzednikiem po odzyskaniu tury | .89 RED, .90 celowane i fizyczne GREEN; zaakceptowany binding pozostaje historyczny. Pełny gate cross-instance i phase-2 PENDING |

Źródła: [rejestr postępu](IMPLEMENTATION_PROGRESS.md), [manifest dowodów](EVIDENCE_MANIFEST.json). Nie zmieniać stanu wszystkich AUD z powodu tych wyników. J-012 OPEN. DOC-006 decyzja SYS-14 O z 2026-12-02 jest zapisana; DOC-004 kandydackie progi zaakceptowane przed freeze, baseline/freeze niezaliczone. T00 pozostaje PARTIAL/BLOCKED wg DAG.

## 2026-12-12 — rewalidacja Hardfixes na zdalnym .87

Dodatkowy zakres [HARDFIXES_AUDIT_20261212](HARDFIXES_AUDIT_20261212.md): AUD-001–006/010–014 statycznie w części sprawdzone; AUD-001/003/006/011/012 izolowane reprodukcje mechanizmów, nie testy kodu SYSTEMU. AUD-011 dodatkowo zachowanie confidence=0.0 i odrzucanie NaN; AUD-003 dwie kolejne nieudane odbudowy SQL po pierwszej poprawnej. AUD-006 publiczna osiągalność UNKNOWN; bez zmiany priorytetu lub containment przed T00-B i decyzją operatora. Kandydaci do triage (bez przydzielenia nowego gate): pytest 8.x vs strict_config 9.0, limit plików tymczasowych operator_executor i rzeczywista własność child process. Nie zmieniać wcześniejszych OPEN/PARTIAL, J/F/OR/DOC ani zamykać któregokolwiek AUD na podstawie tych prób. CP10 PENDING, T00 BLOCKED, RELEASE_BLOCKED.

## 2026-12-12 — uzupełnienie statyczne wszystkich AUD

AUD-007/008/009/015/016 rozliczone w ograniczonej analizie statycznej na .87 (szczegóły HARDFIXES_AUDIT_20261212.md §8). Syntetyczne obserwacje AUD-007/009/015 nie są testami modułów. Dodatkowy kandydat do triage: brak jawnego close w ścieżkach McpTaskStore używających connection context manager, nieudowodniony wyciek; ocenić żywotność zasobu i rzeczywiste skutki przed klasyfikacją. Nie zamykać AUD ani zmieniać DAG.

## 2026-12-12 — uzupełnienie zakresu AUD-006

Przegląd źródła export_payload / PrivateDataExportGate: istnieje dodatkowe potwierdzenie profilu private i jawna klasyfikacja write. Do dalszej weryfikacji integralność planu i skutku, atomiczność potwierdzeń oraz privacy classification; bez testu rzeczywistej osiągalności, bez zmiany priorytetu lub deklaracji podatności publicznej. Zob. HARDFIXES_AUDIT_20261212.md §9.

## 2026-12-12 — rzeczywiste kandydaty patchy AUD-001 i AUD-003

- AUD-001 OPEN / CANDIDATE_RED_GREEN: [unified diff z kodem i testami](patch_candidates/AUD-001.patch), przed 14 FAIL/2 PASS, po 16 PASS w izolowanym source slice. Walidacja przed otwarciem RW i zachowanie wcześniejszego indeksu; rollback wymuszonego błędu zapisu. Brak pełnego odbioru provider/query, owner, Windows i CI.
- AUD-003 OPEN / CANDIDATE_RED_GREEN: [unified diff z kodem i testami](patch_candidates/AUD-003.patch), przed 1 FAIL/2 PASS, po 3 PASS; native FTS5 rebuild + integrity-check rank=1, fallback i rollback. AUD-002/014, pełna autoryzacja, wydajność i odbiór pozostają otwarte.

Oba patche zastosowano i ponownie przetestowano na izolowanej kopii dokładnych źródeł; 19/19 PASS, brak zmian aktywnych ścieżek SYSTEMU. Dane w EVIDENCE_MANIFEST (hardfixes_candidate_batch_01_20261212); nie zamykać AUD ani nie promować gate.

## 2026-12-12 — batch 02 candidate results (new continuation WIP)

- AUD-014 OPEN / CANDIDATE_RED_GREEN: [patch](patch_candidates/AUD-014.patch), requires AUD-003. 7 RED → 7 PASS. Actual mode and reason, literal substring, explicit no BM25 confidence, malformed query and missing index fail closed. SQLite lower is ASCII-only; score 0 suppresses unscored fallback at KnowledgeFabric threshold; review consumer and PL behavior before promotion. No claims of native FTS unavailable execution beyond ordinary table fixture.
- AUD-002 OPEN / PARTIAL_CANDIDATE_RED_GREEN: [patch](patch_candidates/AUD-002.patch), requires AUD-001/003/014. 11 RED → 11 PASS including physical isolated child exit 73 after text commit before vector commit, deterministic interleaving and generation/model-class/name/dimension/hash/locator checks. Two independent transactions, logical matching not atomic multi-DB commit; late writer availability, opaque model identity, full concurrency/recovery and authorization remain open. No promotion to complete AUD-002 or CP5-B PASS.

Combined four-candidate regression 37 PASS / 0 FAIL in source slice with version and runtime_sqlite stubs, evidence hardfixes_candidate_batch_02_20261212; no production or private MEMORY. Formal statuses unchanged.

## 2026-12-12 — batch 03 AUD-002/014 interoperability candidate

- AUD-002 OPEN / PARTIAL_CANDIDATE_RED_GREEN: [supplemental patch](patch_candidates/AUD-002-014-interop.patch). Declared embedding-space revision bound to generation, missing/mismatched/legacy revision rejected; local revision identifies algorithm and Unicode DB, opaque adapter still not attested. Child exit after vector commit 74 preserves matched generation in isolated readback. Two-process late writer **confirmed availability defect remains**: B hybrid before A's late vector write, B fts afterward; no stale-vector promotion. Safety test GREEN does not close availability. Atomic publication, previous complete generation, recovery, authority/lock order, model attestation and broader matrix open.
- AUD-014 OPEN / CANDIDATE_RED_GREEN: NFC/casefold literal fallback and KnowledgeFabric query preparation; source untouched, explicit lexical/hybrid score semantics. Withheld unscored fallback confirmed; current matching vector supports evidence without altering threshold, stale generation/revision does not. No calibrated fallback, morphology/quality benchmark or full turn-path claim.

21 targeted PASS; full candidate regression 58 PASS; baseline 15 FAIL/6 PASS, real SQLite and isolated processes, authority/version stubs, [evidence](EVIDENCE_MANIFEST.json) and JUnit under patch_candidates/evidence/AUD-002-014-interop/. No new AUD closed or gate advanced.

### 2026-12-14 batch 04 — AUD-002 / AUD-014

- AUD-002 OPEN / PARTIAL_CANDIDATE_RED_GREEN: atomic same-file publication and pre-commit rollback demonstrated in isolated source. Delayed writer conflict preserves B hybrid. 13 new PASS; 71 final applied regression PASS; original 65 PASS/6 FAIL retained. Six superseded two-commit assertions replaced with stronger atomic guarantees. Retention of prior generation after successful commit, corrupt/lost DB recovery, actual authority/lock order, migration, platform and power-loss matrix remain open. No formal closure.
- AUD-014 OPEN / CANDIDATE_RED_GREEN: direct KnowledgeFabric and retrieval regression preserved; no full ordinary turn claim.

[patch](patch_candidates/AUD-002-atomic-publication.patch), [JUnit](patch_candidates/evidence/AUD-002-atomic-publication/), [manifest](EVIDENCE_MANIFEST.json). Source parent `7cfcfcbaee59b8117e5ddfe49c74748903551fe4`; test evidence key hardfixes_candidate_batch_04_20261214. No gate advanced.

### 2026-12-14 batch 05 — AUD-002 retention (PARTIAL)

- AUD-002 OPEN / PARTIAL_CANDIDATE_GREEN: explicit retention and independently verified historical copy survives source loss and injected process/fsync failures in isolated Linux. Exact real registry/fence code with explicit infrastructure adapters, 32/32 and fresh applied 32/32. Corrupt/wrong-generation copy denied. No activation or auto-retention on rebuild; actual authority, Windows, durable receipt management, complete snapshot restore and migration open.
- AUD-001/003/014 prior results historical; current combined 71-case regression NOT_RUN. No closure or gate advancement. [patch](patch_candidates/AUD-002-retained-generation.patch), [evidence](patch_candidates/evidence/AUD-002-retained-generation/), [manifest](EVIDENCE_MANIFEST.json). Evidence key hardfixes_candidate_batch_05_20261214.

### 2026-12-14 batch 06 — AUD-002 / cumulative regression

AUD-002 OPEN / PARTIAL: 103/103 fresh cumulative; 117/117 after optional expected_base_generation CAS patch, 14 new cases including two characterization cases of open problems. Separate retain/rebuild without enforcement can skip an intervening generation; publication/retention raw hash compatibility unresolved. CAS rejects stale base before preparation and concurrent changes during preparation. Does not authorize recovery or prove retained receipt. Windows fail-closed, auto retention, independent receipt anchor and actual authority/lock graph OPEN. AUD-001/003/014 cumulative isolated GREEN, no formal closure. [patch](patch_candidates/AUD-002-retention-base-cas.patch), [evidence](patch_candidates/evidence/AUD-002-retention-base-cas/), [manifest](EVIDENCE_MANIFEST.json).

### 2026-12-14 batch 07 — CP5-B0 / AUD-002

AUD-002 OPEN / PARTIAL: legacy restore context lacks canonical witness/enrolled-registry check; isolated mutation-canary RED 11/16, negative guard GREEN 16/16. Canonical lock order isolated 4/4; reviewed external receipt RED 13/14 -> GREEN 14/14. Combined and applied 34/34. Receipt is evidence only, not operator authority or canonical history anchor. Full restore settlement, actual sink graph, durable anchor provisioning, hash compatibility, auto retention and Windows remain OPEN. Prior 117 historical NOT_RUN. No gate/defect closure. [patch](patch_candidates/CP5-B0-restore-fence-and-reviewed-receipt.patch), [evidence](patch_candidates/evidence/CP5-B0-restore-fence-and-reviewed-receipt/), [manifest](EVIDENCE_MANIFEST.json), [audit](CP5_B0_RESTORE_AUTHORITY_LOCK_AUDIT_20261214.md).

### 2026-12-14 batch 08 — CP5-B0 / AUD-002

AUD-002 OPEN / PARTIAL: canonical external anchor older-stage proof inconsistencies reproduced (expanded 8 FAIL/3 PASS including durability setting/readback); denial and explicit reviewed v4 seal candidate 33/33, applied 33/33. Previous batch07 34/34 separate. Proof checkpoint and DELETE/EXTRA do not settle domain history, reauthorize publication or prove physical power-loss durability. Real domain authority, full regression, actual public callers, independent pin provisioning, Windows, hash compatibility and auto retention remain OPEN. No formal closure. [patch](patch_candidates/CP5-B0-history-checkpoint-seal.patch), [evidence](patch_candidates/evidence/CP5-B0-history-checkpoint-seal/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_HISTORY_CHECKPOINT_20261214.md).

### 2026-12-14 batch 09 — CP5-B0 / AUD-002

AUD-002 OPEN / PARTIAL: source and semantic evidence previously lacked exact reviewed checkpoint/operation binding and unresolved per-record identities. Bound candidate + explicit reviewed evidence seal, 33 new cases; combined and freshly applied 66/66 with prior33. Real parser/AEAD/live authority adapters not exercised end-to-end, domain settlement not completed. No publication authorization, no actual integration, no closure. Full acceptance test NOT_RUN; previous 117 and 34 historical. [patch](patch_candidates/CP5-B0-bound-source-semantic-evidence.patch), [evidence](patch_candidates/evidence/CP5-B0-bound-source-semantic-evidence/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_BOUND_EVIDENCE_20261214.md).

### 2026-12-14 CP5-B0 / AUD-002 — OPEN, candidate 14–20

Reproduced mutable stream redirection and expiry during ingest, lower legacy rebuild, cross-thread lock borrowing, install and marker canaries, HTML writes before pipeline checks, raw L0 import and actual loss of an intervening SQLite commit. Candidate refusals and scope in [the effect map](CP5_B0_INDEPENDENT_REVIEW_20261214.md). Unresolved outbox identity, causal grant evidence, external target authority, daemon freshness, uncoordinated writers and cross-store rollback preclude closure. No live unauthorized effect inferred.

## 2026-12-14 — documentation blockers

RELEASE_BLOCKED. Keep AUD-002 open. Track Ubuntu interpreter resolution, Windows cleanroom timeout and #488 loader incompatibility separately per [consolidation](CONSOLIDATION_STATUS.md). No runtime defect closure from documentation review.

## 2026-12-15 — ograniczenia dowodu

Rozbieżność CP10 L1017–1028 wyjaśniona jako przyrost źródła .10. Otwarte pozostają fizyczne pokrycie restartu, deadline i pochodzenie lokalnego .90. AUD-002 nadal FENCED, reconciliation_complete = false, publication_allowed = false. Nierozliczone Sync outbox_without_envelope, Background effect_verified=false, przyczynowość Rest, semantyka Phase2 i globalne powiązanie Admission wymagają wspólnej operacji.

## 2026-12-15 — CI do odrębnej decyzji

Źródła i node IDs w docs_reconciliation_3c6c98fc. Potwierdzono .github/workflows/memory-cloud-capabilities.yml f224b8e100e76f58976970777b778299b686828f na MASTER i czterech PR oraz b92ee9e5e7d5712f82b6696ee9e281ebf384e41e na DEV, MEM i WIP. [ad5f98b0](https://github.com/SmuklyLew/jazn_latka/commit/ad5f98b0c1f3a80c714a162e942d737407fdcb85) wprowadził wyłącznie warunek setup-python z dwoma komentarzami, pośredni blob 869ac56c. [Run 43721904166](https://github.com/SmuklyLew/jazn_latka/actions/runs/43721904166) 4/4 success, osobny release-hardening 43721904103 failure. Ta macierz nie obejmowała późniejszego postgres-lease.

- Wariant zgodny z DEV. Na starszej bazie przenieść wyłącznie hunk setup-python opcjonalnej macierzy z ad5f98b0. Zachować Windows 3.12.9 i Ubuntu 3.12 z ruchomym micro. Nie powtarzać na WIP. Eliminuje zależność od konkretnego starego buildu na nowym Ubuntu, nie gwarantuje identycznego micro.
- Wariant ścisły do zatwierdzenia na f224b8e1. W jedynym matrix.os zastąpić ubuntu-latest przez ubuntu-24.04, zachować windows-latest i python-version "3.12.9". [Manifest](https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json) zawiera [python-3.12.9-linux-24.04-x64.tar.gz](https://github.com/actions/python-versions/releases/tag/3.12.9-13149478207), brak buildu 26.04 x64. To jedna linia dla obu extras. Na b92ee9e5 wymagałoby również cofnięcia selektora tej macierzy, bez zmiany oddzielnego postgres-lease. Wybrać jeden wariant. Nie przenosić całego workflow.
- Odbiór po osobnej zgodzie na bazie właściwych PR. Powtórzyć osiem nieudanych zadań i odpowiadające im Windows, potwierdzić image, architekturę, wersję, instalację obu extras, selekcję testów i wyniki. Zachować pozostałe kontrole. W tej sesji workflow i testy kontraktowe bez zmian.

### #488 — 24 wspólne węzły

Numeracja 1–24 według failures dla job 148002284809 (3714 PASS, 19 SKIP) i 148001650968 (3447 PASS, 95 SKIP, 1 deselected). Kolejność obu logów zgodna. Trzy osobne zadania hosta powtarzają podzbiór. Klasyfikacja dotyczy kontraktu loadera a5704474 względem jego AGENTS.chatgpt.md. Pierwsza nieudana asercja może maskować kolejne. Bez dowodu regresji wykonywalnego runtime.

| Nr | Pierwsza rozbieżność i dyspozycja |
|---|---|
| 1 | Nagłówek jest redakcyjny, ale wprowadzenie komend run.py i main.py narusza wymóg cienkiego routera. |
| 2 | Brak materialized_operator_ready i ekspozycja procedury startu. Regresja granicy loadera. Zachować rozdział materializacji od readiness. |
| 3 | Dosłowna etykieta cienkiego loadera nie dowodzi zachowania. Uzgodnić minimalny gate bieżącej wiadomości. |
| 4 | Hybrid/adaptive i lokalny fallback w zwykłej rozmowie sprzeczne z remote-only PR. Zachować zakaz handoff. |
| 5 | Dawna fraza o wyłączności MCP nie odpowiada podziałowi trybów. Cold wyłącznie w dozwolonym trybie. |
| 6 | Brak zakresu generacji executora przed dostępem do runbooka. Regresja instrukcji pre-spawn. |
| 7 | Limit jednej próby i jednej alternatywy opisano inaczej. Sprawdzić osobno warunek zewnętrznego wsparcia. |
| 8 | Nie utrwalono obu stanów unknown dla paczki i filesystemu w loaderze. Runbook je zachowuje. Luka pre-spawn. |
| 9 | Nazwa hybrid_adaptive przestarzała względem remote_only. Zakaz handoff nadal wiążący. |
| 10 | Dawny hybrid remote-first niezgodny z remote-only. Zachować accepted finalization. |
| 11 | Biblioteka jest w cold path. Odmienna fraza i kontekst. Uzgodnić wymagany dowód wyszukania przed orzeczeniem braku ZIP. |
| 12 | Jak 6. Przywrócić unieważnianie starych obserwacji po rzeczywistym spawn bez replay. |
| 13 | find zwraca -1 dla brakującej frazy. Porządek dwóch napisów nie rozstrzyga związania tury przed narzędziem. Wymaga decyzji dla trybów. |
| 14 | Materializacja i ekstrakcja opisane osobno. Sprawdzić warunek bootstrapu bez cyklicznej zależności od wypakowanego runbooka. |
| 15 | Brak dosłownej frazy neuro. Właścicielem poznania ma zostać runtime. Uzgodnić minimalną deklarację. |
| 16 | run.py, main.py i szczegóły finalizacji w loaderze. Rzeczywiste naruszenie zakazu szczegółów operacyjnych. |
| 17 | Wskazano SHA-256 bez jawnego niezależnie zaufanego odniesienia dla cold. Przywrócić warunek zaufania. |
| 18 | Brak warunku niepustych artifacts i dokładnego odkrytego ID w loaderze. Zachować kontrolę manifestu, nie uznawać samej dostępności narzędzia. |
| 19 | Limit prób i poll/resume bez replay są obecne. Uzgodnić jawny zakaz pętli oraz zakres timeoutu transportu. |
| 20 | Wymóg świeżej tury semantycznie dotyczy ROZMOWY. Nie przenosić na programowanie. Zachować kolejność przed tekstem. |
| 21 | Nagłówek i zakazane słowa użyte także w zaprzeczeniu. Rozstrzygnąć neutralność na poziomie instrukcji, zachować limit. |
| 22 | Oddzielny attach nie dowodzi discovery profilu MEMORY. Uzgodnić dozwolony tryb i źródła, bez automatycznego attach w rozmowie. |
| 23 | AGENTS.md widoczny bez backticków. Wymóg routera pozostaje, szczegóły operacyjne jak 16. |
| 24 | Jak 20. Osobno potwierdzić tożsamość tury po wyniku narzędzia. |

### #487 — granica diagnozy

[Job 147835000287](https://github.com/SmuklyLew/jazn_latka/actions/runs/48166421965/job/147835000287) doszedł do run.py start, PID 7288 na 127.0.0.1:8787. W e05f9ba4 latka_jazn/core/runtime_daemon.py L4061–4076 wykonuje trzy próby po 0,75 s z przerwami 0,05 i 0,10 s wewnątrz zewnętrznego budżetu domyślnie 12 s od L4488. Log zawiera ostatnią serię, nie pełną historię. Timeout otwarcia /live i timeouty /status-lite oraz /live poprzedziły sprawdzenie tożsamości. returncode 1 po terminate nie dowodzi samoczynnego crash. Parametr chat 180 s nie kontroluje tej ścieżki.

Od http_bind do serve_forever L3911 wykonywane są m.in. konstruktor, zapis markera i start usług. Sam bind nie dowodzi obsługi HTTP. [Artefakt 16219098792](https://github.com/SmuklyLew/jazn_latka/actions/runs/48166421965/artifacts/16219098792) 3045 B według uploadu, GitHub connector i REST metadata 404, CLI ZIP 401. Nie ustalono, która faza przekroczyła budżet. Potrzebne oryginalne process_events.jsonl, stderr, stdout oraz znaczniki pierwszego obsłużonego requestu dla tego PID i instance_id. Rozdzielić release_verified, runtime_write_ready, http_bind, endpoint_bound i wejście handlera na identycznej paczce. Bez zwiększania timeoutów na podstawie hipotezy.

### CP5-B0 — rozliczenie defektów

W porównaniu remote pomijano identyfikatory bez koperty i klasyfikowano zgodność sekwencji mimo uszkodzenia lokalnego ACK, dispatch lub łańcucha. Poprawka 21 zachowuje lokalną przeszkodę. Ścieżka bez tożsamości strumienia nie otrzymuje dopasowania remote. W 22 kształt poprawnego grantu nie wystarcza do potwierdzenia zbioru zasobów, tożsamości wystawcy ani unikalności. Zgodność pól nie dowodzi skutku. Nie stwierdzono możliwości bezpiecznego zwolnienia witness. AUD-002 nadal otwarty.

### 2026-12-15 — Admission i Phase2

Przy dwóch request_id o tym samym host_turn_id odczyt dopuszczał accepted_capture_acknowledged dla jednego wpisu. Przy błędnej nazwie pliku tracił identyfikatory roszczenia. Kandydat 23 klasyfikuje konflikt i zachowuje skróty bez udzielania prawa odtworzenia. Nadal wymagane są pełny dowód skutków MEMORY i globalne rozliczenie Admission.

## 2026-12-15 · CP5-B0 · B24–25

Decyzja operatora wg raportu ChatGPT z 15 grudnia. Lokalny oryginał historyczny cp5-auth-88b1b6f1-1214/regression/tmp/test_common_review_True_0 zgodny bajtowo ze wszystkimi case/ w r2. Dowody lokalne w CP5-B0-B24-17325-1215.

| ID | Stan | Dowód i granica |
|---|---|---|
| IR-01 | potwierdzony historycznie | fence.txt, witness 30ed61e9…53ef, ledger d637361c…6086, pending i SHA fence, ścieżki i binding review-14 epoch 2. admission_identity_witness odpowiada jobs. Bez rekonstrukcji witness. |
| IR-02 | częściowy | consumed 4a10a182…d7c8 zgodny z source, request, turn, trace, tekst, envelope i kontrakt sprawdzone. Izolowany audyt bez overlay daje conflicting_host_binding. Z install_turn_authority_runtime_overlay jak main.py wynik accepted_capture_acknowledged, ir2/observation.json. Zależność od inicjalizacji identity_canon_sha256 wymaga rozliczenia. Brak dowodu wszystkich projekcji MEMORY i rzeczywistej generacji. |
| IR-03 | zablokowany | brak trwałego autoryzowanego backendu. Jednorazowy postgres:16 nie zachowuje historii. Nie używać zwolnionej generacji 2. |
| IR-04 | wyjaśniony | pack2fixed.py czytał plik roboczy. Blob 2d5ecafe na 01af44ec i 0e088011 po LF→CRLF odtwarza wszystkie 315731 bajtów ZIP SHA-256 d721e80c11eb0a3485be8599022f7b924231aca213e2700284079bd18db9b50c. Wpis 14–20 identyczny. ir.txt. |
| IR-05 | częściowy | candidate-final.json 8181f8cc…443f zgodny z całym cp5_b0_review_20261215. Stary checkpoint nietknięty. Nowy CHECKPOINT.md wiąże wykaz skrótów z manifestem, patchami i surowymi wynikami. Osobna weryfikacja wykazu obowiązkowa. |
| IR-06 | potwierdzony lokalnie | oryginały regression/run.json 33fd58a5…86e7 i owners/run.json 1070f8b3…d18b istnieją przy zgodnych cases i JUnit. Brak w r2 pozostaje faktem. |
| IR-07 | częściowy | bwrap --unshare-all, czyste środowisko, RO kod i biblioteki, odcięte dyski hosta, prywatny out, osłona Python dodatkowa. Natywny Windows bez potwierdzonego odcięcia od produkcji NOT_RUN. |

Nie przenosić atrybucji nowego L2 na historyczne bazy. Przerwanie po L2 pozostawia intent, brak projekcji i aktywny grant. Utrata odpowiedzi symulowana wyjątkiem. Bez replay i bez dowodu odporności na zanik zasilania.

### 2026-12-15 · B25 PostgreSQL 16.16 · FAIL

test_expiry_while_blocked[stream/insert] odpytuje pg_stat_activity w transakcji blokującej. Hipoteza do potwierdzenia to utrwalony obraz aktywnych procesów sprzed dołączenia workera. Sprawdzić PID workera na rzeczywistym połączeniu, porównać pg_blocking_pids(worker_pid) z PID blokującego przez oddzielny odczyt autocommit. Wymagać udowodnionej blokady przed upływem dzierżawy, czasu bazy po upływie, odmowy i braku obu skutków po reopen. Nie wydłużać tylko timeout. [PostgreSQL 16 monitoring](https://www.postgresql.org/docs/16/monitoring-stats.html). Jednorazowa zgoda zużyta, kolejna próba wymaga decyzji.


## 2026-12-16 — CP5-B0 / TEST POSIX i finalizacja hosta

OPEN — po display_exact i commit_accepted odczyt --daemon-result zwrócił host_diagnostic (exit 1). Do rozróżnienia semantyka poll i odzyskanie dostawy. Import MCP w izolowanym Linux z Windows .pyd zablokowany przez brak pydantic_core._pydantic_core. PG run 49569144561 pozostaje 6 PASS / 2 FAIL. Przed wnioskowaniem o wygaśnięciu potwierdzić rzeczywiste oczekiwanie stream/insert przez pg_blocking_pids z osobnej sesji.


## 2026-12-16 — CP5-B0 / Admission i dostarczenie

TurnStateMachine porównywał sesję klienta z identyfikatorem wyprowadzonym przez Admission. RED obejmuje odrzucenie prawidłowej sesji i przyjęcie surowej nazwy. Patch 28 wiąże oczekiwaną sesję z właścicielem bez zmiany uchwytu. MCP bez ownera odmówił, z ownerem na d3cf854b session mismatch i resume external_model_not_configured. Na kandydacie z domyślnym --chat poll i ten sam brak modelu. Jawny kanał hosta przed nową turą umożliwił finalizację. PostgreSQL CI 49569144561 obie odmowy testu przy linii 88, timeout obserwacji przed asercją expiry. Sprawdzić PID wykonawcy przez connection_factory i pg_blocking_pids z osobnego autocommit. Hipoteza nieodświeżanej listy pg_stat_activity wymaga odrębnej próby.


## 2026-12-16 — CP5-B0, pamięć długoterminowa, kandydaci 29–30

CP5-B0-29. Pusta lub pominięta sesja pozwalała na obserwację z błędną sesją, spacje blokowały prawidłową. Naprawa kandydacka w TurnStateMachine normalizuje sesję zgodnie z Admission i wiąże domyślną z właścicielem i żądaniem. Brak dowodu wycieku pomiędzy właścicielami.
CP5-B0-30. TEST 28 po podmianie treści L3 przy zachowanym skrócie i poprawnym integrity_check ujawniał zmieniony tekst w odczycie, gateway, kontekście i po ponownym otwarciu, również FTS5. W TEST 30 wszystkie cztery obserwacje negatywne w obu wariantach, poprawne L2 dostępne. Otwarte ograniczenie dla starych schematów bez content_sha256 i jednoczesnej podmiany treści oraz skrótu.
PostgreSQL 16 pozostaje otwarty. Historycznie 6 PASS / 2 FAIL. Możliwa nieaktualna obserwacja pg_stat_activity wymaga sprawdzenia na żywym backendzie.

Dowody w EVIDENCE_MANIFEST.json pod cp5_b0_recall_20261216, checkpoint CP5-B0-RECALL-e96b-1216.

## 2026-12-16 — CP5-B0 / Historyczny odczyt i deklaracja wspomnienia

31–33 ograniczają niespójne projekcje i deklaracje bez pochodzenia. Pełne przepisanie rekordu i atrybucja autorstwa nadal otwarte. L3 A–H, retrieval 1/0/1/3/2/0/0/1. Treść tylko w osobnym JSON retrieval. Surowy model poprawny kod A/C/D/H, D błędna atrybucja do sesji. B/F/G zmyślone kody i źródła. E jeden z dwóch sprzecznych kodów, błędnie zaakceptowany i zapisany, para user/assistant. Po restarcie GET po request_id completed_request_result_unavailable bez kolejnej generacji. Pozostałe tury i dodatkowa singleA odrzucone. F osobne rooty i kontrola odmowy, bez pełnego publicznego E2E. Priorytet naprawy E i odczytu po restarcie bez replay. RED.

## 2026-12-17 — CP5-B0 34–37

TEST 37 PARTIAL. A RED, 10/11 z odczytem. Patrz IMPLEMENTATION_PROGRESS i cp5_b0_truth_37. FENCED.

## 2026-12-18 — CP5-B0 38–41, TEST WIP

Korekta cp5_b0_truth_37. Zliczano klucze gateway i zaliczano odpowiedzi na podstawie słów. A timeout, B historyczna odmowa po potwierdzonym stop. 39 uszczelnia odczyt przy obcych polach hosta, niepełnej kopercie i persistence. Pozostają fałszywa atrybucja, zmyślenia przy braku danych, nadmierne odrzucenia, techniczne ścieżki w odpowiedzi, domieszka manifestu, brak trafień chronologii oraz timeouty. Dowody i ograniczenia cp5_b0_measure_41.

## 2026-12-20 CP5-B0 45

Otwarte techniczne dopiski i fałszywe przypisanie do kanonu przy 0 trafień. 45 naprawia regresję hosta 42.

## 2026-12-21 CP5-B0 / 46–50 WIP

Kandydackie poprawki ujawniania ID w dwóch wiadomościach, utraty związku z zapisem po walidacji oraz nadmiernego uznawania źródła za wyjaśnienie historii sesji. Nadal RED dla generacji i transportu. 51 od analizy offline opóźnień i warstwy generacji. Porównać transport, zasoby i anulowania bez replay. Zweryfikować pozytywną kontrolę i niewiedzę dla nowego materiału, dopiero po odblokowaniu sprawdzić finalizację i dwa odczyty. Zachować bind_quote i bounded_source_selection.

## 2026-12-21 CP5-B0 / 51 — diagnostyka TEST

Otwarte RED. W przypadku pośredniego pytania o zapis L3 wyszukiwanie kontrolne zwróciło 1 trafienie. Właściwa tura trafiła do ordinary_dialogue. W dwóch kontekstach 0 dopuszczonych zapisów. Dwa POST z identycznym payloadem w jednej turze, dwa odmienne niepoprawne teksty. W obu przypadkach ocena kandydata accepted=true z candidate_makes_no_memory_claim, choć wypowiedź przypisywała informację źródłu. Walidator pokrycia odrzucił obie. Końcowo failed, answer_ok=false, canonical_persistence_ok=false. Brak dowodu fałszywej akceptacji końcowej. Ryzyko pominięcia kontroli źródła należy zbadać również przy pełnym pokryciu pytania.

Odtworzenie na 94217c08: analyze_memory_intent i DialogueIntentClassifier pomijają 3/3 badane pytania pośrednie. has_positive_memory_claim pomija 3/3 badane twierdzenia o treści zapisów. Przypadki diagnostyczne i kryteria w cp5_b0_diagnostic_51. Ścieżka language jest warunkowana requires_quote(plan). Samo ustawienie zmiennej środowiskowej nie zapewnia jej użycia. Osobno pozostają niewyjaśnione opóźnienia rozgrzewki i aktywnego zadania. Brak podstaw do klasyfikacji historycznego RED A.

## 2026-12-22 CP5-B0 / 51–55 WIP

51 i 55 razem trzy nowe syntetyczne tury w niezależnych instancjach lokalnej Gemmy 3. Za każdym razem właściwe źródło L3 i jedna pozycja na wejściu. Dwie odpowiedzi zgodne z faktem i cytatem odrzucone jako unverified_recall_claim, równocześnie dwa zdania zamiast jednego. Dwa fałszywe odrzucenia na poziomie przypisania, brak w pełni prawidłowych odpowiedzi do pomiaru czułości końcowej. Jedna próba pośrednia HTTP 500, anulowanie po gotowości serwera, timeout. Trzy przyjęte żądania, zero zaakceptowanych wypowiedzi, brak zapisu. Trzy restarty i po dwa odczyty bez dodatkowych inferencji. Pozytywne recovery NOT_RUN. Nie utożsamiać pierwszej oceny z pełnym gate.

Ograniczenia nadal dotyczą składni polskiej, mowy zależnej, zakazu wieloczęściowego i sprawdzenia rzeczywistej zmiany kontekstu dla wszystkich pozostałych retry.


### 2026-12-25 — [Audyt JSS](JSS_AUDIT_20261225.md)

JSS-AUD-20261225 — potwierdzone błędy wejścia do Wersji, stanu procesu, zmiany adresu i modelu, ręcznych operacji, selekcji i historii. Poprawki kandydackie w .87.1. Otwarte potwierdzenie na Windows z PySide6 oraz natywny import i restore.
