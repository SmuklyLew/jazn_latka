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
