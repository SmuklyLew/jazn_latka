# v127.30.20 — rejestr implementacji (append-only)

Data otwarcia: 2026-12-01. Baza 1bde4846a25535b35806568a9fc6ff5d71eec867. Branch fix/v12730-10-to-v12730-20. Stan lokalnego worktree: UNKNOWN; usage_unknown. Wersja kodu bazowego .74; dokumentacja nie jest aktualizacją runtime.

## Historyczne checkpointy (nie przenosić PASS na nowy SHA)
| Rodzina | Stan wejściowy |
|---|---|
| Stage 00–14 v127.30.10 | Oryginalny pełny postęp zachowany w inherited/v127.30.10/IMPLEMENTATION_PROGRESS.md. Stage05/F01-D.4 nadal PARTIAL/RELEASE BLOCKED wg ostatnich zapisów .63; dowód zamknięcia nieustalony. |
| Stage05 PC 2026-11-26 | OR01/02 PASS, OR03/04 PARTIAL, OR05 FAIL, OR06 NOT_RUN, shutdown PASS (raport operatora, oryginały niezależnie nieodczytane). |
| OR-01–07 .65 | OR-01/02 PASS raportowane, OR-03 przerwany TPA; OR-04–07 NOT_RUN. Nie jest to ten sam odbiór. |
| CP0–CP4 | Historyczne zaliczenia programistyczne na .69; nie zamykają historycznych F/J. |
| CP5 | .70–.74: izolacja środowiska TPA, provenance, fsync, recovery, settlement binding, replay, historyczne fixture. .74 11/11 CI; zakres rozszerzony przez audyt. |
| CP6/CP7 | NOT_STARTED / NOT_RUN. |
| AUD | 13 OPEN, 3 PARTIAL (005/009/010); pełne odtworzenie i testy NOT_RUN. |

## Nowy plan
| Gate | Stan | Następna czynność |
|---|---|---|
| T00 | PARTIAL | Sprawdzić zapis dokumentacji, aktualny SHA i metadane. Rozliczyć wszystkie stare wpisy z bieżącym kodem. |
| CP5-A | NOT_STARTED | AUD-006 — odtworzenie i graf wywołujących. |
| CP5-B | NOT_STARTED | F01-D.4 i atomowa generacja indeksu; P0 najpierw. |
| CP5-C | NOT_STARTED | MCP, finalizacja, lineage. |
| ST05-CLOSE | BLOCKED | F01-D.4 i żywy izolowany odbiór. |
| CP6, CP7 | NOT_STARTED | Zależne od wcześniejszych gate. |
| A1–A7 | NOT_STARTED | Po stabilizacji i dowodach. |

## Historia CI bazowego .74
Źródłowy SHA 12b58118c3c3fd82e78f4f34f6f5286b0c1fbc9d; 11/11 workflow SUCCESS. Finalny 1bde4846a25535b35806568a9fc6ff5d71eec867 po synchronizacji metadanych. Ubuntu 5753 PASS/45 SKIP; Windows główne 1009 PASS, celowane 97, GUI 51, atomowość 40, lifecycle E2E 31 na każdym Windows/Ubuntu; Pyright 0/0. acceptance_persistent_runtime i acceptance_monitor SKIPPED. Dowody: https://github.com/SmuklyLew/jazn_latka/actions/runs/46698736530 ; https://github.com/SmuklyLew/jazn_latka/actions/runs/46698737101 ; https://github.com/SmuklyLew/jazn_latka/actions/runs/46698736590 ; https://github.com/SmuklyLew/jazn_latka/actions/runs/46698736514 . Nie sumować różnych przebiegów jako liczby unikalnych testów.
Audyt .72 zachowuje stan przed ponowieniem macOS; druga próba 46689505307 zakończyła się SUCCESS. 
Nowych testów w dokumentacyjnej zmianie nie wykonano. Nie ma jeszcze nowego wyniku CI ani live acceptance.

## Format kolejnego checkpointu
Data UTC, release/branch, base/source/final SHA, clean worktree (lub UNKNOWN), usage (lub usage_unknown), gate/ID, hipoteza/reprodukcja, zmienione pliki i archiwalne blob SHA, wykonane komendy/testy oraz artefakty z hashami, execution_status/full_gate_status, niewykonane/pominięte, blockers, decyzje operatora, rollback, next_safe_action. Nie nadpisywać historii; korekty jako nowy wpis.

## Rewizja 2 — dopracowanie planu, 2026-12-01
Punkt odniesienia: 353e45d3811f6aa0f8302f314505afb5a65c2f47; kod runtime nadal .74. Wczytano główne dokumenty i oryginalny plan, pobrano pełne treści dziesięciu kopii i porównano exact Git blob/rozmiar (10/10); pełne atomowe rozliczenie F01-D.4/progress nadal NOT_RUN. Dodano zakres, DAG, traceability, ADR, ewaluację, autonomię i migrację; DOC-001–007 rozliczone jako specyfikacja/partial, nie PASS. T00-A/B/C/D/E PARTIAL/NOT_RUN: brak kompletnej atomowej macierzy, zatwierdzenia progów i rozstrzygnięcia native audio. Następny krok T00-A, następnie T00-B triage i CP5-B0 po T00-E. Brak lokalnego checkoutu i nowych wykonanych testów w sesji redakcyjnej; usage_unknown.
Historyczny commit dokumentacyjny 2ba87bccbacb9189425e5b4a195f7ed287715b1f: 4/4 uruchomionych workflow SUCCESS (Release Hardening 46714275072, Pyright 46714275008, Memory Cloud 46714275096, MCP 46714275122); acceptance_persistent_runtime i acceptance_monitor SKIPPED. Nie jest to 11/11 ani wynik tej rewizji. Źródła w EVIDENCE_MANIFEST. Nie podnoszono wersji, nie zmieniano runtime ani prywatnych danych; metadata przez canonical CI. Własne kontrole redakcyjne opisane w indeksie rewizji, odrębnie od pytest.

## T00-A checkpoint 01 — identity and continuity, 2026-12-01

Branch fix/v12730-10-to-v12730-20-01, base 19f2cf32b8af0aa3623916748aebcf015b1c0939. [Checkpoint IC-01–12](T00_A_IDENTITY_CONTINUITY_CHECKPOINT_01.md): 12 child obligations linked to pinned existing code/test candidates, 10/10 inherited blobs checked, static caller edges, IC-Q01–04 open. Revision 2 historical CI 4/4 SUCCESS for 32b19e19... (runs 46739139001, 46739138963, 46739139007, 46739138965); no current -01 runtime test execution. T00-A PARTIAL; remaining inherited obligations and F01-D.4 reconciliation outstanding. T00-B–E NOT_RUN. Local worktree UNKNOWN, usage_unknown. Code unchanged and version .74. Next safe action: T00-A atomization/coverage. No release/production/merge.

## T00-A checkpoint 02 — MEMORY lineage, 2026-12-01

Branch fix/v12730-10-to-v12730-20-01; source 74997228763892d94092a8c9590e62bd6c2f3d75. [Checkpoint M01–M28](T00_A_MEMORY_LINEAGE_CHECKPOINT_02.md) maps all historical F01-D.4 CP1–CP9 groups to existing code/test candidates and records B0-01–05 remaining obligations. Exact inherited audit blob verified. Current source inspection confirms restore authority stops at FENCED and primary/event observations explicitly deny publication. Historical checkpoint 01 CI 4/4 SUCCESS, metadata-only sync; operational acceptances skipped. No new runtime tests, no code/version change, T00-A PARTIAL; F01-D.4 OPEN / RELEASE BLOCKED. Next T00-A/03 remaining caller, sink, lock, requirements and evidence mapping. local worktree UNKNOWN; usage_unknown. No release/production/merge.

## T00-A checkpoint 03 — mutation boundaries, 2026-12-02

Branch fix/v12730-10-to-v12730-20-01; source f24661eafc956de0c5adc8b5bfbaaafd779c2c72. [MU-01–22 and remaining requirement register](T00_A_MUTATION_BOUNDARIES_CHECKPOINT_03.md) plus [pinned source inventory](T00_A_SOURCE_INVENTORY_03.json): 781 tracked Python modules under latka_jazn/, 23 selected boundary reviews, 758 path-only in this increment; 10/10 inherited blobs retained. Observed alternate restore/attach/unified rebuild/runtime sync publication and managed vs raw SQLite boundaries. Static reconfirmation AUD-001/002/003/013/014, no reproduction or new security claim. Prior checkpoint 02 CI 4/4 SUCCESS, metadata-only base, actual operational acceptances skipped. T00-A PARTIAL; F01-D.4 OPEN / RELEASE BLOCKED. New tests NOT_RUN; local worktree UNKNOWN, usage_unknown. No code/version change. Next T00-A/04 remaining full sink/caller/lock inventory and exact remaining historical evidence; do not advance gate on document counts.

## T00-A checkpoint 04 — callers, lock order and operator evidence, 2026-12-02

Branch fix/v12730-10-to-v12730-20-01; source d41d9d43ab85a62cf9e05d58921049af3a42d23f. [Checkpoint R04-01–13 / LK04-01–09](T00_A_CALLER_LOCK_EVIDENCE_CHECKPOINT_04.md), [machine-readable reconciliation](T00_A_RECONCILIATION_04.json): 13 static route rows, 9 scoped lock edges, 19 regression candidates, 781/781 prior package inventory blobs and 10/10 inherited documents unchanged. Distinguish lifetime daemon lock from startup/maintenance lock; observed direct attach/converge/import/recover/rebuild paths need common authority proof. Reopened historical PC result and three operator .65 indexed sources: configuration TPA BLOCKED/full gate NOT_RUN/cleanup false, dependency 96 PASS/2 FAIL/1 SKIP; prior CI03 4/4 SUCCESS, live acceptance jobs skipped, no per-case artifact obtained. T00-A PARTIAL; full inherited atomization and complete sink/lock graph UNRECONCILED; F01-D.4 OPEN / RELEASE BLOCKED. No new runtime tests or code/version change. Handoff not accepted; local checkout UNKNOWN, usage_unknown. Next: finish outstanding exact mappings and full scoped static analysis before gate approval. No release/production/merge.

## T00-A checkpoint 05 — canonical MEMORY and actual content flow, 2026-12-02

Branch fix/v12730-10-to-v12730-20-01; base 733065ec8b7bdc96b41ca1626b278fc64a1082af. [MF05-01–16 / MF-T01–07](T00_A_MEMORY_FLOW_CHECKPOINT_05.md): path, source selection, recall contract/model context, candidate persistence, synthetic rest/affect and exact selected test boundaries; KnowledgeFabric context projection statically reachable despite absent direct retriever; projection field/truth gaps require regression; native and hybrid FTS distinct. Existing two-turn loopback uses preseeded synthetic memory and scripted host output, not actual model switch/restart. Prior CI04 4/4 SUCCESS, live acceptance skipped. 10/10 inherited blobs retained. New runtime tests NOT_RUN, T00-A PARTIAL; F01-D.4 OPEN / RELEASE BLOCKED. Local worktree UNKNOWN; usage_unknown. Handoff declined. Next finish finite inherited obligations and remaining scoped source graph, no gate advancement or runtime patch before T00-E. No private data or merge.

## T00-A checkpoint 06 — consolidated register and exit review, 2026-12-02

Branch fix/v12730-10-to-v12730-20-01; source b206950b8591ea7f5af8c2bbca947dd7e88eeb83. [Consolidated register](T00_A_CONSOLIDATED_REGISTER_06.json) and [exit review](T00_A_EXIT_REVIEW_06.md): 100 preserved prior checkpoint rows, 165 parent-level entries, 874 indexed inherited source blocks/pointers, 80 reverse test-file references; 10/10 exact inherited Git blobs, all prior linked paths exist, no source changes relative to .74 baseline outside release documentation and generated metadata. Location inventory is not semantic atomization or complete call graph. Prior CI05 4/4 SUCCESS, live acceptance skipped; no new tests. T00-A PARTIAL; T00-B–E NOT_RUN, F01-D.4 OPEN / RELEASE BLOCKED. Local worktree UNKNOWN, usage_unknown. Next use finite unresolved register, complete exact owners/cases/evidence and executor-based graph; read-only T00-B preparation may overlap per gate contract but no gate advancement before prerequisites. No new mandatory checkpoint number; no runtime patch, version change, private data or merge.

## T00-A remaining linkage / T00-B preparation — 2026-12-02

Source dfb43e3e8bc54c9137f090860c87a8add083a3f1; [resolution overlay](T00_A_RESOLUTION_OVERLAY.json), [reconciliation review](T00_A_B_RECONCILIATION_REVIEW.md), [AUD-006 triage](T00_B_AUD006_TRIAGE.md). 165 parent destinations; 150 code-owner candidates, 150 test-file candidate rows, 100 distinct test files, 130/148 F01-D.4 source blocks linked by interval; no claim of semantic coverage. Explicit named DAG 19 nodes acyclic. Static AUD-006 authorization contract defects confirmed, external effect/P0 reachability UNKNOWN, dynamic NOT_RUN. T00-A PARTIAL; T00-B PARTIAL read-only preparation, C–E NOT_RUN; no P0 exception, F01-D.4 OPEN and CP5-B0 priority. Prior CI 24/24, live acceptance skipped. No runtime patch/tests, no private MEMORY, local worktree UNKNOWN, usage_unknown. Remaining exact atomic obligations/caller/lock graph and per-case evidence; no new mandatory checkpoint. Preserve gates and operator approvals.

## T00-A/B targeted remaining review and C/D proposals — 2026-12-02

[Entry point review and decisions](T00_AB_ENTRYPOINT_REVIEW_AND_CD_PROPOSALS.md), source 3c62a5205fb3192224882261e35c77dc6e770b39. All 18 previously unlinked F01-D.4 blocks classified (11 context/evidence, 7 obligation/decision/mixed), 20 original table rows H59-01–20 mapped to current symbols and regression candidates. Prior 130 range links unchanged; semantic/whole-call graph and case evidence UNRECONCILED. Selected MCP public/legacy, daemon HTTP, Studio worker, background and tool audit paths inspected. AUD-006 actual external effect UNKNOWN, 12 defensive AUTH scenarios proposed, no P0 precedence exception. SYS-14 O recommendation only, SYS-13 M retained, all other classes unchanged; EV-01–13 numeric proposals pending approval/baseline. Prior CI 28/28, live acceptance skipped. No new tests or runtime changes. T00-A/B PARTIAL, T00-C/D NOT_APPROVED proposals, T00-E NOT_RUN; CP5-B0 and release remain blocked. Local worktree UNKNOWN; usage_unknown. No private MEMORY, deployment, merge or dependency install.

## T00-E execution plan draft — 2026-12-02

[Execution plan for approval](T00_E_EXECUTION_PLAN_FOR_APPROVAL.md), pinned 336e8b4bbde5b5406c8041cd0fe6cc7830f52b5d. Current 32 workflow runs ({"success":32}). Rechecked 200 distinct overlay candidate paths/blobs (0 missing/drift), no new runtime tests. Bounded A-R1–3/B-R1–2 exit work; SYS-14 O recommendation and EV-01–13 candidate thresholds pending operator decision/DEV freeze. Five sequential CP5-B0 work packages B0-P1–P5, existing exact test anchors and new planned case families, canonical versioning/rollback, T00-E checklist. No gate promoted; T00-A/B PARTIAL, T00-C/D pending, E NOT_RUN, implementation/release BLOCKED. No SYSTEM, private MEMORY, dependency, production or merge changes; local worktree UNKNOWN, usage_unknown.

## Operator decision checkpoint — 2026-12-02

[Verbatim approvals and targeted exit evidence](T00_OPERATOR_DECISIONS_20261202.md), source c4b6d80a873f631860370daf23da844ca2fe7e1f. SYS-14 O / SYS-13 M recorded in canonical scope, EV-01–13 approved proposed targets pending DEV baseline/freeze, B0-P1–P5 approved. 19-node DAG checked; AUD-015 and selected AUTH existing node anchors added; latest CI 36/36, artifact metadata inspected (not artifact content). A-R1–3/B-R1–2 remain partially unresolved; T00-A/B PARTIAL, C scope approved but gate BLOCKED, D baseline NOT_RUN, E plan approved but gate BLOCKED. No SYSTEM/private MEMORY/production/install/merge change. Local worktree UNKNOWN, usage_unknown. Next controlled checkout for remaining exact owner/effect graph and baseline, no new general audit.

## T00-A — zgodność rejestru restore v4 w DEV

W niezależnym repozytorium DEV na gałęzi `fix/v12730-10-to-v12730-20-01` źródło SYSTEM .74, HEAD, upstream i zdalna gałąź przed zmianą wskazywały `ade87fee26aeefe27db1ad3b9bd7e1534d9b3a4f`. Drzewo było czyste. Windows, Python użytkownika 3.14.4, SQLite 3.50.4, pytest 9.1.1. Bazowa regresja trzech modułów generation_registry, legacy_enrollment i restore_intent zaliczyła 49/49. Po dodaniu pierwszych trzech przypadków wynik wyniósł 52/52. Oryginał aktywnego testu sprzed zmiany zachowano w tests/archive z blobem `7e06a176c10ead7c78aa5c9388ab842c3819e434`. Przy zatrzymaniu operator podał 22% pozostałej puli pięciogodzinnej i 89% tygodniowej.

Rozliczono część zobowiązania z wiersza 256 odziedziczonego F01_D4_MUTATOR_AUDIT. Dane testowe odtwarzają schemat v4 z ba70b765 z osobną bazą wykorzystanej zgody. Odczyt i odmowa przy braku lub niezgodności zgody zachowują bajty rejestru. Wywołanie advance_restore_authority przechodzi przez _restore_transaction, _state i _record_authority_stage_locked. Przy QUIESCED powstaje witness, a transakcja SQLite zmienia schemat na v6 i zapisuje dowód. FENCED oraz dokładne ponowienie zachowują jedną rezerwację, treść MEMORY i zewnętrzną zgodę. Stan historyczny RECOVERY_REQUIRED po ponownym otwarciu nadal blokuje zapis. Status zatrzymania daemona i supervisora pochodzi z fixture. Granica transakcji pojedynczej bazy jest opisana w [dokumentacji SQLite](https://www.sqlite.org/lang_transaction.html).

Dwa dalsze przypadki kończą rzeczywisty proces potomny. Po zmianie schematu wewnątrz transakcji i przed COMMIT ponowne otwarcie syntetycznej bazy daje v4/PREPARED. Po powrocie z zatwierdzonej operacji daje v6/QUIESCED. W obu przypadkach pozostają świadek, blokada zapisu, dokładnie jedna rezerwacja i identyczne bajty zgody. Są to dowody dla awarii procesu na Windows. Status usług był symulowany, scenariusz utraty zasilania i wznowienie prawdziwego daemona pozostają niewykonane.

Końcowy zestaw 13 modułów na drzewie roboczym: 168 PASS (wszystkie pięć nowych przypadków), 1 FAIL podczas przygotowania dowiązania przez os.link w sandboxie (WinError 5), 15 SKIP przy braku nacl.bindings. Izolowane powtórzenie tego jednego testu poza sandboxem: 1 PASS. Wyniki i hashe odrębnych raportów JUnit zapisano w [indeksie dowodów](EVIDENCE_MANIFEST.json). Zsynchronizowano kanoniczny katalog Test Studio. Zmiana dotyczy testów i ewidencji; kod SYSTEM pozostaje .74.

T00-A i T00-B PARTIAL. T00-C BLOCKED_BY_PREDECESSOR przy zatwierdzonym SYS-13 M i SYS-14 O. T00-D BLOCKED, baseline EV-01–13 NOT_RUN, freeze BLOCKED. T00-E BLOCKED przy zatwierdzonej kolejności B0-P1–P5. CP0–CP4 mają historyczny odbiór .69; CP5 otwarty. CP5-B0 BLOCKED_BY_PLAN, CP5-A/B/C NOT_STARTED, ST05-CLOSE BLOCKED, F01-D.4 OPEN, CP6 NOT_STARTED, CP7 NOT_RUN, A1–A7 NOT_STARTED, release BLOCKED. Pełny gate tego checkpointu NOT_RUN.

Wznowienie: porównać HEAD z origin i sprawdzić wynik CI dla commita testów oraz SHA metadanych. Następny konkretny wpis T00-A A-R1/R2/R3 to M14 (F01_D4_MUTATOR_AUDIT, wiersze 221–232). Sprawdzić dowód pomiędzy commitem zewnętrznej zgody w _claim_approval_locked a utworzeniem rejestru przez _initialize_locked. Istniejący test test_failure_between_independent_claim_and_local_creation_is_not_replayed symuluje wyjątek. Rozliczyć rzeczywisty skutek po przerwaniu procesu i ponownym otwarciu obu zasobów. Zachować osobne statusy dla pozostałych mutatorów, brakujących dowodów historycznych, żywego odbioru i progów EV.

Przed zapisem commita operator zaktualizował pozostałą pulę pięciogodzinną do 10%. Wykonywany jest wyłącznie zapis checkpointu.

## 2026-12-03 — T00-A, M14 i M15

Zweryfikowany punkt wejścia DEV i GitHub to `e93f620b98ee4604f4f4385806868e7af5f70d8e`. Weryfikator online potwierdził zewnętrzny SHA-256 manifestu i dokładny HEAD. Pięć plików historycznego checkpointu ma oczekiwane hashe. Cztery workflow dla rodzica `63724a58` zakończyły się sukcesem. Dla samego HEAD metadanych GitHub nie wykazał przebiegów.

M14. Nowy test wywołał publiczny `enroll_reviewed_legacy_baseline` w procesie potomnym. Po powrocie z rzeczywistej transakcji `_claim_approval_locked` proces zakończył się kodem 75 na wejściu do `_initialize_locked`. Ponowny odczyt bazy zgody w trybie tylko do odczytu wykazał poprawną integralność i dokładnie jeden zgodny wiersz `claimed`. Katalog rejestru nie powstał. Publiczne read i reserve zgłosiły brak rejestru, ponowienie enrollment zatrzymała blokada maintenance z PID-em zakończonego procesu. Próby zachowały bajty zgody, blokady, historii, ledger i witness przyjęcia. Status wyciszenia był symulowany. Niezależne zarządzanie zgodą i bezpieczna procedura odzyskania po tej awarii pozostają otwarte. Brak dowodu dla utraty zasilania.

M15. Drugi proces zakończył się kodem 76 po wykonaniu INSERT rezerwacji i UPDATE epoki, przed COMMIT. Po ponownym otwarciu syntetycznej bazy SQLite zachowała pierwszą rezerwację i epokę 1. Blokada maintenance zatrzymała nowe reserve. Dotychczasowy test zakończenia procesu po zatwierdzeniu rezerwacji również przeszedł. Oryginały obu aktywnych modułów zachowano w tests/archive, bloby odpowiednio `524ed8e3484c7b2c281206f970acced435ed6d31` i `9224b3865a7c1405835f9cc03bc2e87131d291a2`.

Regresja M14 w sandboxie dała 184 PASS, 1 FAIL podczas przygotowania dowiązania, 0 SKIP. Ten sam przypadek na hoście dał 1 PASS. Końcowy przebieg na Windows po obu zmianach dał **186 PASS, 0 FAIL, 0 SKIP** w 13 modułach. Wszystkie 15 identyfikatorów wcześniej pominiętych przy braku PyNaCl przeszło. Powiązania wykonanych przypadków M15–M27 z dotychczasową tabelą i hashe JUnit zawiera [indeks dowodów](EVIDENCE_MANIFEST.json). Osobna próba M28 potwierdziła dwa zaakceptowane zapisy jednej sesji przy zmianie syntetycznej nazwy kanału i wyłączonej MEMORY w jednym procesie. Pozostaje sprawdzenie przekroczenia granicy procesu oraz osobny odbiór z rzeczywistymi modelami i aktywną izolowaną MEMORY.

T00-A/B PARTIAL, C/D/E BLOCKED, CP5-B0 BLOCKED_BY_PLAN, F01-D.4 OPEN, release BLOCKED. SYSTEM .74. Wyniki dotyczą wskazanych przypadków na Windows. Pełny gate, operacyjny restart, odzyskanie po przerwanej zgodzie oraz pomiary EV-01–13 pozostają niewykonane.

## 2026-12-03 — T00-A, M28 po zakończeniu procesu

Commit testów M14/M15 `6c9ddea0b4a30db60187d72409a112213dd37d96` otrzymał bezpośredni commit CI `9349c48acfab7153ac1afc44f28b20d8edfeb0c2` zmieniający tylko manifest i provenance. Po fast-forward w DEV rozszerzono aktywny moduł Stage04. Oryginał w tests/archive ma blob `63c15cad5811c7095cb2623eb6c7429490d39721`.

Proces potomny zapisał pierwszą turę przez ConversationRunner i zakończył się po zwykłym close. Przed drugą turą proces macierzysty stwierdził obecność jednego zapisu. Nowy ConversationRunner w tej samej sesji, z inną nazwą kanału, odtworzył dokładny tekst pytania poprzednika. Sprawdzono potwierdzenie persistence, ponowne użycie sesji, dwa zapisy i zero niepoprawnych rekordów. Adapter null, MEMORY off, dane syntetyczne. Rzeczywista inferencja dwóch modeli, restart trwałego daemona, aktywna izolowana MEMORY i recall po korekcie źródła nadal wymagają osobnego odbioru.

W sandboxie przeszły oba testy ConversationRunner. Istniejący test HTTP loopback zatrzymał PermissionError podczas inicjalizacji SSLKEYLOGFILE w urllib. Cały moduł na hoście Windows dał **3 PASS, 0 SKIP**. Raporty identyfikuje sekcja t00_a_m28_process_dev w indeksie dowodów. Statusy bramek jak wyżej. Kolejnym ograniczonym zadaniem A-R1/R2 jest M05 z tabeli MEMORY_LINEAGE_CHECKPOINT_02: ustalić faktycznego właściciela zapisu rekordu L2 i łączenia źródeł, uruchomić przypisany test oraz porównać rekord i źródła po ponownym otwarciu izolowanego magazynu.

## CP10.2-A.6.3.5d — klient stop, kandydat .80

Bazą jest `1ba8436671ba18c1941376654c88d6b739077e95` na `update/v12730-10-to-v12730-20`. Testy wykonano na niezacommitowanych źródłach DEV. Wspólny raport i identyfikatory są w lokalnym checkpoincie `CP10_A635D_STOP_CLIENT_20261204_234205`. Kolejne kroki obejmują zabezpieczenie restartu po niepełnym shutdown i sprawdzenie recovery po fizycznym wyjściu hosta. Bramka CP10 pozostaje otwarta.

Regresja CP10 objęła 505/505 unikalnych przypadków, Pyright 1813 plików bez diagnostyk, a test geometrii PTY przeszedł na Ubuntu WSL. Szczegóły zapisano w `docs/project/releases/v127.30.20/CP10_2_A_6_3_5D_DEVELOPMENT_CHECKPOINT.md`.

## CP10.2-A.6.3.5d — lokalny kandydat .81, 2026-12-05

Baza `80bf342eb1c222eb1329f15506fb69fbc30d0231`, źródła testowane w roboczym DEV na Windows, Python 3.14.4. Restart z cli.main przechodzi przez runtime_lifecycle.restart_daemon. Niezależny start, ensure, restart, reload i wejście procesu sprawdzono przy zdegradowanym markerze, aktywnym markerze po utracie hosta i brakującym markerze z pozostałym plikiem PID. RED restartu 1/2, GREEN 28/28, RED prób obejścia 15 niepowodzeń, kontrola celowana po synchronizacji 51/51. Zimny start sprawdzono na poziomie transakcji z podstawionym uruchomieniem procesu.

Regresja roboczej wersji sprzed korekty dekoratora startu: 577/578. Test końcowego markera umieszcza marker running i tworzy serwer przed wywołaniem run_daemon; nowa kontrola odmawia wejścia, więc test nie dochodzi do finalizacji. Zachować obie asercje i warunek wejścia. Po korekcie dekoratora celowane 22/23 z tym samym błędem, Pyright 1.1.411: 1816 plików, zero diagnostyk. Dwa testy fizycznej utraty hosta RED: dziecko nadal żyło trzy sekundy po śmierci rodzica przy konstrukcji i wykonywaniu tury. Persistence, recovery, zakaz replayu po tej awarii i wspólny deadline stop wymagają dowodów. Sprawdzić również rollback i handoff między różnymi rootami przy niepewnym stanie celu. CP10 PENDING.

## 2026-12-08 — CP10.2-A.6.3.5d, lokalne .88–.90 (raporty operatora; nie CI)

Źródło zdalnej historii .87: `d5ce0e6c30994edb010bccd985f77858b011d318`. Zachowano odbiory .87 w [chatgpt-audit](chatgpt-audit/README.md), w szczególności phase-2 i crash przed COMMIT. Formalny CP10 wciąż PENDING.

- .88, izolowany commit `0066f6944482504a5ee3d303f249e01cd658ee00`: V2 physical verified restart RED, po trwałej akceptacji i fizycznym wyjściu A start następcy odmówił `daemon_stop_unverified`. Diagnostyka Windows: timeout TCP 0,75 s dał 10035 3/3, 5 s dało 10061 3/3; poprawny HMAC, fingerprint, PID i witness. Odtworzenie TCP nie dowodzi samo w sobie historycznej przyczyny odmowy. Kod inicjalizował write layer przed autoryzacją. Nie zmieniano dowodów RED.
- .89, parent .88, izolowany commit `3a88989424187fa9eed7b6036da6608f824d2c34`: oddzielny crash TCP timeout 5 s (zwykły status 0,75 s), fail-closed, autoryzacja/rezerwacja przed inicjalizacją MEMORY, allowlist przyczyn i blokady. Patch SHA-256 `9a03d4f0a70842c4607c450a86475a9215b22ad0b18bf5ecc5c8a9acb58f3359`. Celowane 12/12 (working tree), native exit 1/1, oryginalny V2 single crash 1/1, 323.10 s. Osobny A→B→C RED: `crash_committed_binding_unverified`, C nie powstał; autorytatywna finalizacja i row execution owner A, aktualny ledger i marker B. Binding, request, turn, trace i contract zgodne, durable consumed/commit_accepted. Nie zmieniać historycznego wykonawcy.
- .90, parent .89, izolowany commit `16d0ba44dd3cfb5049913e4024c3eb1b6929d937`: porównanie bindingu z historycznym wykonawcą w ledgerze przy niezależnej kontroli bezpośredniego poprzednika; dla historycznego odzyskania wymagany terminalny recovery disposition. Brak przeniesienia uprawnień phase-2, replayu i zmiany accepted binding. Patch SHA-256 `22ec3da1e7f35813670ba8ef7ce6a220f6468bdd21c7200d32672f87a48036c0`. Celowane Windows 26/26 (13 lineage + 12 admission + 1 native exit), 3.59 s, bez failures/errors/skips, przed commitem. Oba fizyczne testy na przypiętym commicie .90: double crash 1/1 495.03 s i single crash 1/1 421.61 s, oba JUnit PASS. Każdy przebieg jedna zweryfikowana odpowiedź, jedno zdarzenie, zweryfikowany canonical MEMORY root w syntetycznym środowisku, końcowy stopped_confirmed=true. W double crash oba recovery true, różne instancje A/B/C, brak second_restart_reason. Nie jest to dowód utraty zasilania, produkcyjnej autobiograficznej MEMORY ani rzeczywistego modelu/hosta.

Zachowane identyczne harnessy: V2 SHA-256 `d8d1f9961da62e3c17050641120b0b144b16e46e3359c081c481b0eeecbeedaa`, double SHA-256 `652d6f4573c8c14cfcbeedc79abe033b9c1746585e3ba58e0ea84f4a83c87330`. Oba lokalne, nie utożsamiać z historycznymi .87 skryptami. Zmiana .90: runtime_daemon.py, version.py, startup/deployment contracts, JSS catalog, nowy test lineage, zachowany double harness; source clean po testach wg operatora.

Dowody: lokalne checkpointy CP10-88-RESTART-V2-38b82f92688b; CP10-89-STAGE1-8827ec205274; CP10-89-RESTART-ae950b2642bc; CP10-89-DOUBLE-CRASH-c36686a0e45b; CP10-90-LINEAGE-87b7c424fc6c; CP10-90-PHYSICAL-117df417b394/{double-crash,single-crash}. Indeks: [EVIDENCE_MANIFEST.json](EVIDENCE_MANIFEST.json). Raporty operatora, nie niezależnie pobrane oryginały XML/JSON. Brakujące hashe artefaktów uzupełnić po autoryzowanym odczycie; nie przypisywać .90 historycznego CI .87. Przyszłe bramki: cross-instance authorization, crash during phase-2, monotonic stop deadline, rozszerzona zamrożona regresja Windows/Ubuntu, Pyright, metadane/CI, formalny CP10. Pełny gate oraz release pozostają BLOCKED/PENDING; T00 i DAG bez zmian.

## 2026-12-08 — konsolidacja dokumentacyjna, decyzja operatora

[CONSOLIDATION_STATUS.md](CONSOLIDATION_STATUS.md) rozdziela MASTER (stabilny kod i aktualna dokumentacja), docs/* (wyłącznie dokumentacja) oraz fix/wip/update/* (SYSTEM). Baza MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; źródłowe dokumenty z `d5ce0e6c30994edb010bccd985f77858b011d318` i wskazanych przodków; wszystkie oryginalne źródła zachowane w [inwentarzu](SOURCE_INVENTORY_20261208.json). Nie ma tu merge kodu .90, zmiany wersji, wdrożenia ani aktualnego testu runtime. J-012/SYS-02 pozostaje otwartą rozbieżnością; SYS-14 O, SYS-13 M; freeze EV niewykonany. Bez promocji gate na podstawie publikacji dokumentacji.

## 2026-12-08 — wzmocnienie ciągłości rozwoju

Operator stwierdził lukę: rejestr postępu pozostawał w tyle za oddzielnymi audytami i lokalnymi checkpointami. Zatwierdził aktualizację dokumentacji i AGENTS na gałęzi update/127.30.10-to-127.30.20-wzmocnienie-ciągłości. Baza zdalna .87 `d5ce0e6c30994edb010bccd985f77858b011d318`, selektywne dokumenty z PR #487 `e05f9ba443e7178e739986a96a04e25afeab2a11`; MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481` w chwili odczytu. Kod .90 pozostaje lokalny; dotychczasowe dowody fizyczne są zachowane jako raport operatora. Nie przypisywać .90 temu HEAD ani ponownie implementować istniejących patchy bez uzgodnienia źródeł. Zmiany: AGENTS i referencje operacyjne, [kontrakt ciągłości rozwoju](../../DEVELOPMENT_CONTINUITY.md), dokumenty wydania. Formalny CP10 PENDING, T00 niezamknięty. Nowe testy runtime NOT_RUN; automatyczny CI continuity gate PENDING. Następny krok: rozliczenie aktualnych kontroli PR #487 oraz synchronizacja autoryzowanego kodu DEV z lokalnym .90 i dokumentacją przed dalszą implementacją.
