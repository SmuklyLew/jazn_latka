# Rejestr identyfikowalności wymagań (DOC-003)

Stan: initial trace map, UNRECONCILED dla pełnego zakresu. Nie jest pełną macierzą zweryfikowanych testów. Źródłowy commit rewizji 353e45d3811f6aa0f8302f314505afb5a65c2f47. Każdy wiersz wskazuje źródło wymagania, przypisany obszar właścicielski do potwierdzenia, gate i dowód docelowy; istniejący test to kandydat dowodu, nie automatyczny PASS. Zasada NASA SWE-052: śledzenie w obie strony. Nie tworzyć drugiego rejestru runtime.

## SYS — powiązanie zakresu z realizacją
| ID | Źródło nadrzędne | Właściciel / kod do potwierdzenia | Test/odbiór docelowy |
|---|---|---|---|
| SYS-01 | plan §1/05 | main.py, cli.py, runtime_daemon/supervisor | ST05-CLOSE/OR04, brak LLM/transportu, restart |
| SYS-02 | plan §1/09/10, J-008/012 | MCP gateway, host contract, readiness | AUD-004/006, live ChatGPT, no bootstrap |
| SYS-03 | plan §03/04/11 | pending store, finalization service, task_resume | AUD-007–010/012, OR06–07 |
| SYS-04 | plan §08/09, F01-D.4 | MEMORY registry, restore, tier, retriever | CP5-B0/B, fault matrix, Test04 |
| SYS-05 | private context contracts | tool gate/execution, path policy, TPA | AUD-006, cross-owner, OR03 |
| SYS-06 | audyt §4 | embedding_provider, vector_index, hybrid_retriever, canonical recall | A3, LongMemEval/PL-MTEB, private Test04 |
| SYS-07 | J-005, audyt §5/7 | NLP adapters, reasoning, truth gate | A4, controlled Polish corpus |
| SYS-08 | audyt §5 | cognitive coordinator, learning, affect/rest | A5, ablation/persistence/live |
| SYS-09 | plan §9, autonomiczne acceptance | canonical daemon scheduler/goal execution (symbol UNRESOLVED) | AUTONOMY_CONTRACT, A5/A7 |
| SYS-10 | J-003/004/007 | conversation state/checkpoint, runtime identity | Stage04, OR07, A5 |
| SYS-11 | plan §11, migration | Studio services, RunStore/TPA | A6, OR03, 12/12 parity |
| SYS-12 | plan §01/12–14, AUD-013/015/016 | architecture map, CI, packaging | CP6/7, A1/2/7 |
| SYS-13 | AUD-012, voice boundary | voice_e2e_verification | CP5-C, host/native separation |
| SYS-14 | audyt §6 | native voice adapters | operator decision O (2026-12-02); actual audio end-to-end if enabled; SYS-13 M |
| SYS-15 | plan §9, cloud contract | memory-cloud/transport capabilities | conditional positive/negative, unavailable truthful |
| SYS-16 | uzgodniony dalszy research | nieprzypisany do produkcji | separate experiment, no automatic integration |

## AUD — mapowanie usterek na testy
Pełne kryteria zamknięcia w DEFECT_REGISTER.md; kod poniżej względny do latka_jazn/. Wszystkie planowane testy mają NOT_RUN. Nie zakładać, że istniejący test pokrywa cały AUD.
| ID | Kod / właściciel | Gate | Case ID / wymagana nowa lub rozszerzona regresja |
|---|---|---|---|
| AUD-001 | memory/vector_index.py | CP5-B | TC-AUD-001: cardinality/dimension/finite/rollback |
| AUD-002 | memory/hybrid_retriever.py | CP5-B | TC-AUD-002: same generation/text hash, crash/read race |
| AUD-003 | memory/hybrid_retriever.py | CP5-B | TC-AUD-003: actual FTS SQL external-content rebuild |
| AUD-004 | runtime/capability_matrix.py | CP5-A | TC-AUD-004: explicit readiness/auth/unknown matrix |
| AUD-005 | core/process_identity.py | CP5-A | TC-AUD-005: access denied, PID reuse, unknown, child exit |
| AUD-006 | core/tool_access_gate.py; core/tool_execution_controller.py | CP5-A | TC-AUD-006: entrypoint reachability, registered effect, argument binding |
| AUD-007 | mcp/task_resume.py | CP5-C | TC-AUD-007: same terminal status different payload and race |
| AUD-008 | mcp/task_resume.py | CP5-C | TC-AUD-008: temporary poll failure/reconcile same request |
| AUD-009 | core/finalization_projection_recovery.py | CP5-C | TC-AUD-009: canonical payload recompute/tamper/legacy |
| AUD-010 | core/epistemic_decision_ledger.py | CP5-C | TC-AUD-010: direct append length/Unicode/collision |
| AUD-011 | core/operational_learning_memory.py | CP5-C | TC-AUD-011: strict verified bool/confidence/provenance |
| AUD-012 | core/voice_e2e_verification.py | CP5-C | TC-AUD-012: all repeated IDs consistent and missing/foreign fail |
| AUD-013 | memory/vector_index.py | CP6 | TC-AUD-013: scaling 1k/10k/100k, recall/RSS |
| AUD-014 | memory/hybrid_retriever.py | CP5-B | TC-AUD-014: LIKE/FTS explicit modes and failure |
| AUD-015 | core/module_responsibility_map.py | CP6 | TC-AUD-015: tracked graph + actual dynamic trace |
| AUD-016 | core/finalization_projection_recovery.py | CP6 | TC-AUD-016: long history, stale rebuildable index |

## Dziedziczone rodziny — nie zamykać przez agregację
| ID | Źródło i gate | Dowód wymagany |
|---|---|---|
| J-001 | Stage02 | hotspot <=150 i semantics |
| J-002 | Stage03 | local/deterministic/host finalize |
| J-003 | Stage04 | loaded_from semantics |
| J-004 | Stage04 | session_reused semantics |
| J-005 | Stage06 | Polish subject/author grounding |
| J-006 | Stage07 | selected venv process/imports A/B/C |
| J-007 | Stage04 | daemon restart continuity |
| J-008 | Stage09 | live remote, real auth |
| J-009 | Stage08 | private recall with consent, provenance |
| J-010 | Stage11 | public E2E actual evidence |
| J-011 | Stage08 | SQLite build/journal matrix |
| J-012 | Stage09/10 | actual remote-only loader parity |
| F01 | ST05-CLOSE | admission and idempotent settlement, F01-D.4 |
| F02 | ST05-CLOSE | actual model fault classification |
| F03 | ST05-CLOSE | CLI projection of accepted final |
| F04 | ST05-CLOSE | grounding/truncation |
| F05 | ST05-CLOSE | response_write_error evidence |
| F06 | ST05-CLOSE | WAL-reset and real integrity |
| F07 | ST05-CLOSE | preflight/interpreter |
| F08 | ST05-CLOSE | no false endpoint repair after stop |
| F01-D.4/CP1–CP9 | CP5-B0/B, ST05-CLOSE | every source subfinding, authority/mutator/sink/lock/domain and recovery evidence; expand individually, not a single PASS |
| OR-F01 | OR03/05 | journal mitigation on target |
| OR-F02 | OR03 | git/pip capability status |
| OR-F03 | OR02 | manifest contract |
| OR-F04 | OR03 | env isolation |
| OR-F05 | OR03 | real table/layout/DPI |
| OR-F06 | OR03 | Windows long path TPA |
| OR-F07 | OR03 | Git reason evidence |
| OR-F08 | OR03 | Qt actual font/render |
| OR-F09 | OR03 | operator path separation |
| OR-F10 | OR03 | redacted helper reasons |
| OR-F11 | OR03 | owner cleanup/no foreign stop |
| OR-B01 | OR06 | optional MCP/HTTP actual capability |
| Stage00–14 | original IMPLEMENTATION_PLAN §3, GATE_DEPENDENCIES | individual requirements and test evidence by stage |
| PC OR01–06 | STAGE05_PC_ACCEPTANCE | repeat on candidate, not newer OR |
| OR-01–07 | ACCEPTANCE_MATRIX | all seven live operator gates |
| A–F | original Stage14 | independent acceptance at CP7 and A7 |

## Existing regression evidence — exact paths confirmed at revision base
These are source fixtures, not a new execution. Historical CI is separately recorded in IMPLEMENTATION_PROGRESS; do not infer each case ran from workflow success. Use JUnit/log case IDs to promote only specific evidence.
| File under tests/ | Confirmed case symbol | Related obligation |
|---|---|---|
| test_stage05_f01_memory_generation_registry.py | test_missing_registry_is_not_created_by_read_or_reserve; test_committed_reservation_survives_abrupt_process_exit; test_memory_replacement_does_not_replace_registry | SYS-04, CP5-B0 |
| test_cp5_durable_recovery.py | test_artifact_fsync_failure_preserves_previous_bytes; test_dead_owner_cannot_overwrite_newer_committed_revision; test_explicit_recovery_refuses_unverified_revision_binding | SYS-04/05, OR03, AUD-005 partial |
| test_cp5_finalization_and_memory_recovery.py | test_missing_event_bytes_cannot_be_certified_by_receipt; test_epistemic_recovery_refuses_trace_conflict_for_existing_turn; test_memory_transaction_recovers_after_real_child_exit | SYS-03/04, AUD-009/010 partial |
| test_cp5_host_settlement_durability.py | test_claim_refuses_changed_binding_with_original_hash; test_failure_after_acceptance_rename_does_not_replay_turn | SYS-03 |
| test_cp5_historical_host_settlement.py | test_historical_binding_readable_without_rehashing_or_replay; test_missing_or_foreign_projection_hash_cannot_be_repaired_by_replay | SYS-03, AUD-009 partial |
| test_process_identity.py | test_process_fingerprint_rejects_forged_creation_identity | AUD-005 partial |
| test_operational_learning_memory.py | test_verified_operational_lesson_is_retrieved_without_self_modifying_code | SYS-08; strict bool still TC-AUD-011 |

## Wymagany zapis szczegółowy przed zamknięciem T00
Każdy atomowy wymóg otrzymuje unikalny ID (historyczne zachować), parent/source path+section+SHA, scope class, owner symbol/caller, test IDs i pole reverse link test→requirement, fixture/environment, exact expected, actual execution_status/full_gate_status, source/final SHA, artifact/hash, reviewer, limitation, next gate. Wymóg bez testu pozostaje UNRECONCILED; test bez wymogu klasyfikować jako pomocniczy lub powiązać. Rozwinąć wiersze grupowe do poszczególnych obowiązków w F01-D.4 i historycznym progress; nie wpisywać wymyślonych symboli. T00-E nie przechodzi, dopóki ten rejestr pozostaje niekompletny. Używać kanonicznego EVIDENCE_MANIFEST i RunStore, nie ręcznych PASS. 

## T00-A checkpoint 01

[IC-01–IC-12 and inverse test mapping](T00_A_IDENTITY_CONTINUITY_CHECKPOINT_01.md), source 19f2cf32b8af0aa3623916748aebcf015b1c0939: child requirements, current gate PARTIAL, all new execution NOT_RUN, coverage UNRECONCILED. IC-Q01–04 are questions, not confirmed defects. Complete remaining source inventory and reverse mapping before T00-E.

## T00-A checkpoint 02 — MEMORY lineage

[ M01–M28 / B0-01–05 ](T00_A_MEMORY_LINEAGE_CHECKPOINT_02.md) (pinned 74997228763892d94092a8c9590e62bd6c2f3d75) extend F01-D.4 CP1–CP9, SYS-02/03/04/10 and IC obligations. All rows current execution NOT_RUN / coverage UNRECONCILED; F01-D.4 OPEN. Historical CI is retained separately. No inferred permission from reserve, FENCED, hashes or record match. Remaining full sink/call graph and evidence mapping before T00-E.

## T00-A checkpoint 03 — mutation boundaries and unresolved obligations

[MU-01–22](T00_A_MUTATION_BOUNDARIES_CHECKPOINT_03.md) and [pinned inventory](T00_A_SOURCE_INVENTORY_03.json), source f24661eafc956de0c5adc8b5bfbaaafd779c2c72, extend F01-D.4/SYS-04/06/08/10/J/F/AUD coverage. All new execution NOT_RUN / coverage UNRECONCILED; 781 path inventory entries are not 781 audited modules. Remaining J/F/OR/AUD/SYS/Stage/EV/AUT/ADR/DOC and operator evidence groups explicitly tracked. T00-A remains PARTIAL. No inferred release authority or closure.

## T00-A checkpoint 04 — actual selected caller/lock and historical evidence mapping

[R04-01–13 / LK04-01–09 and test candidates](T00_A_CALLER_LOCK_EVIDENCE_CHECKPOINT_04.md), [structured source/evidence references](T00_A_RECONCILIATION_04.json), source d41d9d43ab85a62cf9e05d58921049af3a42d23f. These extend, not replace, IC/M/MU and inherited J/F/OR/AUD/SYS obligations; all new execution NOT_RUN, coverage UNRECONCILED except specifically stated source observations. Original PC evidence and three indexed .65 operator sources recorded with distinct historical scope; no private logs published. Full source/lock/call graph and individual historical requirements remain incomplete. T00-A PARTIAL; T00-B–E NOT_RUN; release blocked.

## T00-A checkpoint 05 — MEMORY content flow

[MF05-01–16 and MF-T01–07](T00_A_MEMORY_FLOW_CHECKPOINT_05.md), source 733065ec8b7bdc96b41ca1626b278fc64a1082af, extend SYS-03/04/06/08/10, J-005/009, IC/M/MU/R04, F01-D.4 and AUD-001–004/011/013/014. Selected code/test references, all new execution NOT_RUN / coverage UNRECONCILED. KnowledgeFabric direct retrieval and context projection differ; preserve actual content, typed provenance and independent readiness/continuity. Remaining inherited atomization and owner/caller coverage mandatory; T00-A PARTIAL.

## T00-A checkpoint 06 — consolidated index and exit review

[Consolidated register](T00_A_CONSOLIDATED_REGISTER_06.json) and [exit review](T00_A_EXIT_REVIEW_06.md), source b206950b8591ea7f5af8c2bbca947dd7e88eeb83. 100 prior rows, 165 parent entries, 874 indexed inherited blocks/pointers, 80 test-file reverse links. All new execution NOT_RUN. Location coverage is not semantic completeness; exact remaining owners/cases/evidence and full graph remain UNRECONCILED. T00-A PARTIAL; no change to gate dependencies or operator approval. Use the consolidated index rather than duplicate audits.

## T00-A remaining links / T00-B read-only triage

[Overlay](T00_A_RESOLUTION_OVERLAY.json) adds explicit parent-level destinations, source/test-file candidates and reverse links while preserving register 06. All 165 rows remain UNRECONCILED/NOT_RUN. 150 candidate code/test rows each, 100 distinct test files; 130/148 F01-D.4 blocks range-linked, not full atomization. [AUD-006 triage](T00_B_AUD006_TRIAGE.md) documents static defect and UNKNOWN external reachability, planned negative cases. [Exit review](T00_A_B_RECONCILIATION_REVIEW.md): T00-A/B PARTIAL, original gate dependencies unchanged. No inferred approval.

## Targeted A/B remaining entry review

[H59-01–20, AUTH-01–12 and C/D proposals](T00_AB_ENTRYPOINT_REVIEW_AND_CD_PROPOSALS.md) at 3c62a5205fb3192224882261e35c77dc6e770b39. All 18 unlinked historical locations individually classified; H59 rows preserve source and test candidate links, no new execution or complete owner graph. AUTH cases extend TC-AUD-006, actual unauthorized effect UNKNOWN. SYS-14 and EV thresholds pending approval. Previous registry/overlay and gate order retained. T00-A/B PARTIAL; no runtime changes.

## T00-E execution plan draft

[Bounded A/B exit work, scope/metrics decisions and B0-P1–P5](T00_E_EXECUTION_PLAN_FOR_APPROVAL.md), source 336e8b4bbde5b5406c8041cd0fe6cc7830f52b5d. Existing overlay candidate references verified for path/blob stability, not semantic or runtime proof. Existing gates and IDs unchanged. All new execution NOT_RUN, plan not approved; no gate promotion.

## Operator decisions and targeted exit links — 2026-12-02

[T00 operator decisions](T00_OPERATOR_DECISIONS_20261202.md): SYS-14 O, SYS-13 M, EV candidate protocol/targets approved pending baseline freeze, B0-P1–P5 approved. AUD-015 and selected AUTH-04/05/06/08/09/10/11/12 existing named test anchors and limitations added; reverse links in the same table, no current individual PASS. T00-A/B PARTIAL, C scope approved but gate blocked, D baseline NOT_RUN, E plan approved but gate blocked. Remaining exact atomic obligations/full effect graph/case evidence retained.

## CP10 — overlay dowodowy 2026-12-08 (nie zamyka wymagań nadrzędnych)

| Obowiązki nadrzędne | Dowód lokalny | Zakres i stan |
|---|---|---|
| SYS-01, AUD-005, J-007, OR-04 | tests/test_daemon_crash_exit_identity.py::test_native_exit_requires_the_observed_process_to_end; tests/test_daemon_crash_restart_admission_v89.py::test_crash_probe_has_separate_timeout_and_requires_refusal | PASS w celowanym Windows .90; pełne process/unknown/fault/OR nadal UNRECONCILED |
| SYS-03/10, F01, AUD-009, J-007, OR-07 | tests/test_daemon_crash_restart_lineage_v90.py::test_crash_entry_preserves_committed_execution_lineage[direct/recovered]; local physical test_verified_successor_recovers_committed_turn and test_two_verified_successors_recover_same_committed_turn | PASS w zakresie local .90; jedna odpowiedź/zdarzenie per przebieg, historyczny binding, brak finalizacji przez następcę. Nie dowodzi pełnej autoryzacji między instancjami, model switch ani prywatnego recall |
| SYS-02/03/05, AUD-004/005/006/009 | test_invalid_historical_lineage_cannot_reserve_successor (missing/foreign/malformed executor, nonterminal history, missing recovery disposition, wrong trace/contract); test_immediate_predecessor_still_required; test_unsettled_turn_cannot_reserve_successor; test_tampered_stored_binding_cannot_reserve_successor; test_child_rejects_changed_ledger_after_reservation | lokalna regresja .90 PASS; wymagane pełne effect/authority, cross-instance i phase-2 fault gate |
| SYS-02, J-012 | aktualny AGENTS.chatgpt.md hybrid/adaptive vs historyczny remote-only | OPEN — decyzja i live proof, nie zmieniać klasy M |

Reverse link: wskazane testy .89/.90 w tych wierszach odnoszą się tylko do wymienionych wymagań; dokładne środowisko, źródło, status i ograniczenia: [EVIDENCE_MANIFEST](EVIDENCE_MANIFEST.json), [IMPLEMENTATION_PROGRESS](IMPLEMENTATION_PROGRESS.md). Nazwy lokalnych testów nie oznaczają ich obecności na MASTER. T00-A/B PARTIAL, formalny CP10 PENDING; nie zastępować skonsolidowanego rejestru 06 ani wcześniejszych ID.

## Rozszerzenie dowodów NLG — mapowanie do już istniejących wymagań (2026-12-08)

NLG-V01–08 to proponowane identyfikatory przypadków w [CAPABILITY_EVALUATION](CAPABILITY_EVALUATION.md), nie nowe SYS/AUD/EV ani potwierdzone defekty. Wszystkie NOT_RUN / UNRECONCILED. Reverse mapping obejmuje obecnie parent IDs i kandydackie obszary, nie przypisuje nieistniejących nazw testów.

| Przypadek | Wymagania nadrzędne | Gate i obszar do potwierdzenia |
|---|---|---|
| NLG-V01 | SYS-04/06/07, J-005/009, EV-01/02/04 | Stage06/08 i CP7-D w obowiązującym zakresie; A3/A4/A7, canonical recall → plan NLG |
| NLG-V02 | SYS-07/08, EV-03/04/06 | A1 mapowanie, A4/A5/A7; model_guided_response_synthesizer, response_pipeline |
| NLG-V03 | SYS-01/02/03, F02, EV-04/08/13 | ST05-CLOSE, CP7-B/C, A7; model_executor_preflight i istniejące pipeline/finalization |
| NLG-V04 | SYS-02/07/10, J-007/008/012, EV-08/13 | CP7 OR-06/07 i B/C, A5/A7; backend adapters + runtime continuity |
| NLG-V05 | SYS-03/10, J-002/010/012, EV-08/13 | CP5-C/Stage11/CP7 OR-06/07, A7; settlement, envelope i rzeczywisty host |
| NLG-V06 | SYS-04/05/08/09, AUD-006/011, EV-02/04/09/13 | T00-B read-only triage, CP5-A/C, A3–A5/A7; canonical gates i promotion |
| NLG-V07 | SYS-08/10, EV-05/06/07/08 | A1/A5/A7; cognitive owner i trwałość |
| NLG-V08 | SYS-03/07/12, F02/F04, AUD-015/016, EV-04/10/13 | CP6/A1/A4/A7; trace etapów pipeline, canonical ledger |

Przed T00-E zweryfikować istniejące obowiązki i testy w skonsolidowanym rejestrze, ująć w T00-D szczegółowy protokół i zatwierdzenie kandydackich doprecyzowań. Rzeczywiste terminy wykonania zgodnie z DAG, bez przesuwania odbiorów Stage05/CP7, bez zmian klas M/O/E. Zapis wyniku w tym rejestrze i istniejącym evidence index, nie w drugim systemie raportowania. Źródło analityczne i pinned bloby: [ARCHITECTURE_AUDIT](ARCHITECTURE_AUDIT.md).

## T00-A / CP10 — aktualne exact links 2026-12-12 (WIP, nie PASS)

Source 09426375c3a8005193bfa910990134fa7c7f65e9. Korzystać z istniejących H59-01–20/AUTH-01–12 i 100/165 rejestrów; wcześniejsze 18 lokalizacji było już sklasyfikowane. [Raport §11](HARDFIXES_AUDIT_20261212.md) oraz EVIDENCE_MANIFEST klucz hardfixes_audit_20261212_exact_source_and_case_revalidation zawierają aktualne line/blob i reverse relation, bez zmiany wcześniejszych definicji. R04-05/06/07/08/11/13 i AUD-006 export — 7 identycznych bloków CLI na zmienionym blobie, pełne actual sink/caller pozostaje UNRECONCILED. H59-02/03/04 — 11 zakresów daemon (8 identical, 3 changed), ponowna analiza watchdog, _process_chat_job i close_sessions wymagana.

| Powiązanie | Dokładny istniejący test (ścieżka pod tests/) | Aktualny status |
|---|---|---|
| SYS-01/J-007/OR-04/CP10 | [test_persistent_runtime_lifecycle_transport.py::test_stop_uses_subject_b_capability_token_after_identity_confirmation](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_persistent_runtime_lifecycle_transport.py#L133) | NOT_RUN; Existing test, updated fixture; no exact case log at .87. |
| IC-07/IC-08/M28/J-003/004/007 | [test_stage04_transport_model_continuity.py::test_reopened_process_recalls_accepted_turn_after_model_channel_change](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage04_transport_model_continuity.py#L246) | NOT_RUN; t00_a_m28_process_dev: host 3 PASS, sandbox 2 PASS/1 FAIL; exact module blob matches; raw XML unavailable. |
| M15/F01-D.4 CP9/B0-P1 | [test_stage05_f01_memory_generation_registry.py::test_uncommitted_reservation_leaves_previous_epoch_after_process_exit](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_generation_registry.py#L136) | NOT_RUN; t00_a_m14_m15_dev: m15.xml 10 PASS; final-host 186 PASS, exact test blob matches; raw XML unavailable. |
| M14/F01-D.4 CP9/B0-P1 | [test_stage05_f01_memory_legacy_enrollment.py::test_process_exit_after_approval_claim_leaves_enrollment_blocked](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_legacy_enrollment.py#L144) | NOT_RUN; t00_a_m14_m15_dev: m14.xml 1 PASS, final-host 186 PASS; exact test blob matches; raw XML unavailable. |
| M14/M17/M18/F01-D.4 CP9 | [test_stage05_f01_memory_legacy_enrollment.py::test_v4_restore_checks_legacy_approval_before_schema_or_witness_change](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_legacy_enrollment.py#L274) | NOT_RUN; t00_a_legacy_v4_dev named PASS; current blob differs from historical early source; current blob matches later t00_a_m14_m15_dev. |
| M14/M16/M17/M18/F01-D.4 CP9 | [test_stage05_f01_memory_legacy_enrollment.py::test_v4_restore_upgrades_to_v6_once_and_retains_legacy_binding](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_legacy_enrollment.py#L292) | NOT_RUN; t00_a_legacy_v4_dev named PASS; current blob matches later t00_a_m14_m15_dev; raw XML unavailable. |
| M17/M18/F01-D.4 CP9 | [test_stage05_f01_memory_legacy_enrollment.py::test_v4_recovery_required_remains_blocked_on_reopen](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_legacy_enrollment.py#L328) | NOT_RUN; t00_a_legacy_v4_dev named PASS; later matching test blob; raw XML unavailable. |
| M14/M15/M17/M18/F01-D.4 CP9/B0-P5 | [test_stage05_f01_memory_legacy_enrollment.py::test_v4_upgrade_process_exit_preserves_approval_and_single_reservation[before_commit/after_commit]](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/tests/test_stage05_f01_memory_legacy_enrollment.py#L368) | NOT_RUN; t00_a_legacy_v4_dev lists both parameter nodes PASS; later exact test blob matches; raw XML unavailable. |

CP10 common deadline: exact isolated function reproduction, 6 synthetic cases, SHA-256 i parametry w evidence. Historyczny stop test 0.0 i POST 2.0 wymaga uzgodnienia z wymaganiem wspólnego deadline, nie usunięcia asercji. Brak rzeczywistego SYSTEMU i nowych testów CI. T00-A/B PARTIAL, C–E BLOCKED, CP10 PENDING, release BLOCKED.

## Candidate patches — 2026-12-12 (parallel WIP, CP5-B remains blocked)

| Requirement / case family | Source diff + actual regression | Isolated result | Remaining |
|---|---|---|---|
| AUD-001 / TC-AUD-001 / SYS-04/06 | [AUD-001.patch](patch_candidates/AUD-001.patch), adds tests/test_vector_index_rebuild_validation.py | 14 RED before, 16 PASS after | full checkout/provider and owner tests; generation consistency |
| AUD-003 / TC-AUD-003 / SYS-04/06 | [AUD-003.patch](patch_candidates/AUD-003.patch), adds tests/test_hybrid_fts_rebuild_integrity.py | 1 RED before, 3 PASS after | full checkout/target platform, actual mutation authority, AUD-002/014 |

Exact node reverse mapping and environment/hash proof: EVIDENCE_MANIFEST key hardfixes_candidate_batch_01_20261212. No release code applied on repository branch; candidate GREEN only. No gate closure, no version allocation.

## Candidate batch 02 — 2026-12-12 (parallel WIP, CP5-B not accepted)

| Requirement | Candidate diff and new test | Result | Remaining |
|---|---|---|---|
| AUD-014 / SYS-04/06 | [AUD-014.patch](patch_candidates/AUD-014.patch); tests/test_hybrid_retrieval_mode.py | 7 FAIL → 7 PASS | explicit consumer fallback policy, Unicode, full module/target-platform regressions |
| AUD-002 / SYS-04/06 | [AUD-002.patch](patch_candidates/AUD-002.patch); tests/test_hybrid_generation_fence.py | 11 FAIL → 11 PASS | partial only; model revision identity, actual parallel writer/reader/commit fault matrix, authority and durable recovery |

Source .87, patch order AUD-001/003/014/002, combined 37 PASS (isolated source slice, runtime_sqlite/version stubs). Exact identities and run evidence: EVIDENCE_MANIFEST hardfixes_candidate_batch_02_20261212. Formal gate statuses and version unchanged.

## Candidate batch 03 — 2026-12-12 (same WIP, CP5-B remains blocked)

| Requirement | Candidate artifact / tests | Result | Remaining |
|---|---|---|---|
| AUD-002 / SYS-04/06 | [AUD-002-014-interop.patch](patch_candidates/AUD-002-014-interop.patch), tests/test_hardfix_generation_retrieval_interop.py: model-revision preflight/mismatch/legacy/mid-operation; actual child exit 74 and controlled concurrent writer | isolated safety GREEN; latest B degraded to fts after late A vector commit | atomic publication and availability, full authority, recovery, migration, opaque revision attestation |
| AUD-014 / SYS-04/06 | same patch and test: literal Unicode, KnowledgeFabric normalization, generation/score semantics; test_knowledge_fabric.py unchanged | threshold and raw source preserved; unscored abstention confirmed; matching vector admitted, mismatch refused | full turn path, calibrated retrieval, morphology/performance and complete platform matrix |

Final baseline 6 PASS/15 FAIL, target 21 PASS, applied cumulative regression 58 PASS. Exact input/output/test blobs, JUnit per-node statuses, observed latest mode and limitations: EVIDENCE_MANIFEST hardfixes_candidate_batch_03_20261212. No additional gate, class, ID or formal closure.

## 2026-12-14 — batch 04 candidate evidence increment

| Requirement | Candidate / test | Evidence | Remaining |
|---|---|---|---|
| AUD-002 / SYS-04/06 | [patch](patch_candidates/AUD-002-atomic-publication.patch), [JUnit](patch_candidates/evidence/AUD-002-atomic-publication/), [manifest](EVIDENCE_MANIFEST.json); test_atomic_hybrid_publication.py; strengthened generation fence + interop tests | Single-DB atomic transaction; previous complete state on pre-commit failure; new state after commit; actual competing process conflict preserves hybrid B; 13 targeted and 71 final PASS | Durable snapshot recovery after successful commit/DB loss, independent registry/witness, actual authority and lock graph, migration, opaque provider attestation, Windows/WAL/power-loss and full CI |
| AUD-014 / SYS-04/06 | same patch; unchanged test_knowledge_fabric.py and retrieval tests | direct regression GREEN, raw source/threshold semantics preserved | full turn path and quality/performance matrix |

Original RED 12 FAIL/1 PASS; unchanged full regression 65 PASS/6 FAIL retained; final 52 unchanged + 6 strengthened + 13 new. Exact identities and blobs in manifest. No new gate or formal closure.

## 2026-12-14 — batch 05 candidate evidence increment

| Requirement | Candidate / test | Evidence | Remaining |
|---|---|---|---|
| AUD-002 / SYS-04/06 / CP5-B0 dependency | [patch](patch_candidates/AUD-002-retained-generation.patch), [evidence](patch_candidates/evidence/AUD-002-retained-generation/), [manifest](EVIDENCE_MANIFEST.json); test_hybrid_generation_snapshot.py | 32 isolated cases twice, exact real registry/fence; integrity and lineage denial, previous retained copy survives loss/crash | actual restore publication/authority, auto retention, independent receipt anchor, Windows/WAL/power-loss and full lock graph |
| AUD-001/003/014 | earlier stack preserved | batch04 71/71 historical | fresh cumulative regression NOT_RUN, actual integration/quality matrix |

No formal closure; independent registry reservation is not publication authorization.

## 2026-12-14 — batch 06 evidence increment

| Requirement | Evidence | Remaining |
|---|---|---|
| AUD-001/002/003/014 | Fresh 103/103 with real central SQLite + registry/fence; final applied 117/117 (103 unchanged + 14 new) | actual host authority, Windows/full checkout/CI/Pyright and gate prerequisites |
| AUD-002 / CP5-B0 | Optional expected_base_generation; RED 7/14, first 13/14, corrected 14/14; exact patch application; rejects stale/invalid base and intervening publication | auto retention enforcement, canonical restore authorization, durable independent receipt, raw text_hash compatibility, Windows/power-loss acceptance |

Two characterization cases deliberately document open defects, not completed features. [patch](patch_candidates/AUD-002-retention-base-cas.patch), [evidence](patch_candidates/evidence/AUD-002-retention-base-cas/), [manifest](EVIDENCE_MANIFEST.json). No formal closure.

## 2026-12-14 — batch 07 evidence increment

| Requirement | Evidence | Remaining |
|---|---|---|
| CP5-B0 / AUD-002 / SYS-04/06 | Legacy negative fence 16/16; exact canonical lock method slice 4/4; external receipt verification 14/14; combined/applied 34/34 | Actual full restore authority/history settlement, all mutation sinks and lock edges, durable independent canonical anchor, Windows/power-loss, full regression/CI |
| AUD-001/003/014 | Previous candidate evidence preserved | 117-case cumulative historical, NOT_RUN in this increment |

No new gate, requirement class or closure. [patch](patch_candidates/CP5-B0-restore-fence-and-reviewed-receipt.patch), [evidence](patch_candidates/evidence/CP5-B0-restore-fence-and-reviewed-receipt/), [manifest](EVIDENCE_MANIFEST.json), [audit](CP5_B0_RESTORE_AUTHORITY_LOCK_AUDIT_20261214.md).

## 2026-12-14 — batch 08 evidence increment

| Requirement | Evidence | Remaining |
|---|---|---|
| CP5-B0 / AUD-002 / SYS-04/06 | Canonical anchor proof-stage integrity, DELETE/EXTRA readback and independent v4 reviewed checkpoint seal; expanded baseline 3/11, candidate/applied 33/33, previous isolated 34/34 separately; exact bound claim, proof latches and pin, crash before/after commit | Actual primary/semantic/Phase2/admission/background/Rest/Sync history reconciliation and remote writer fence, actual publication authority, pin lifecycle, Windows and power loss, full stack and CI |
| AUD-001/003/014 | Previous candidate evidence preserved | 117-case stack historical NOT_RUN in this increment |

No new gate, class or closure. [patch](patch_candidates/CP5-B0-history-checkpoint-seal.patch), [evidence](patch_candidates/evidence/CP5-B0-history-checkpoint-seal/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_HISTORY_CHECKPOINT_20261214.md).

## 2026-12-14 — batch 09 evidence increment

| Requirement | Evidence | Remaining |
|---|---|---|
| CP5-B0 / AUD-002 / SYS-04/06 | Bound primary/semantic and five-domain observations, explicit reviewed v5 evidence seal, hashed unresolved identities; 66/66 isolated including prior33, fresh applied 66/66 | Full real parser/AEAD/authority acceptance, actual domain settlement and remote writer fence, independent pin lifecycle, publication rights, v5 migration/rollback, Windows and full regression/CI |
| AUD-001/003/014 | Previous candidate evidence preserved | Earlier 117 and 34 historical NOT_RUN in this increment |

No new gate, class or closure. [patch](patch_candidates/CP5-B0-bound-source-semantic-evidence.patch), [evidence](patch_candidates/evidence/CP5-B0-bound-source-semantic-evidence/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_BOUND_EVIDENCE_20261214.md).

### 2026-12-14 CP5-B0 B0-P3/P4 and recovery prerequisites

A-R1/R2 and B-R1/R2 additions scoped to R04-01–13, LK04, H59 and MU in [operator review](CP5_B0_INDEPENDENT_REVIEW_20261214.md). A-R3 links the candidate case lists and JUnit hashes in [evidence](EVIDENCE_MANIFEST.json), entries cp5_b0_batch_14_20261214 through cp5_b0_batch_20_20261214. No new inherited PASS. T00-A/B partial. Independent review, current writer evidence, effect reconciliation and later positive publication recovery remain gated.

## 2026-12-14 — disposition overlay

Retain every inherited requirement and prior classification. Batch execution complete within recorded scope only. CP5-B0 partial, T00-E blocked, CP10 pending. Skips cover 60 POSIX, 3 symlinks, 3 PostgreSQL and one host path. Independent review, current writer and settlement pending. Retention and hash modernization deferred behind predecessors. SYS-13 M and SYS-14 O preserved. J-012/SYS-02 open. Full atomic inherited mapping still partial. See [consolidation](CONSOLIDATION_STATUS.md).

## 2026-12-15 — odczyt indywidualnych pozycji

Dla każdego z dziesięciu dokumentów kluczem jest ścieżka inherited i blob z docs_review_20261215.inherited. Ten sam numer wiersza w odpowiedniku .10 zachowuje wymaganie, decyzję lub dowód bez zmiany statusu. Wyjątek L1017–1028 opisano w [postępie](IMPLEMENTATION_PROGRESS.md). Zachować oryginalne identyfikatory i przypisania właścicieli z tabel powyżej. Niewykazany wynik pozostaje oczekujący. Spójność dokumentów nie potwierdza dostępności wszystkich historycznych checkpointów.

Wykonano kontrolę integralności 01–20 według docs_review_20261215.batches → cp5_b0_review_14_20_20261214.chain. Częściowe wyniki AUD nie zamykają CP5-B0. Pominięto 60 POSIX, trzy symlinki, trzy PostgreSQL i jeden przypadek reprezentacji ścieżki. Blokady obejmują authority, bieżącą dzierżawę i skutki pięciu domen. Oczekują T00-A R1–R3, T00-B R1–R2 i warunki T00-D. Retencja automatyczna i odroczone zmiany hashy pozostają za poprzednikami.

## 2026-12-15 — T00 i AUTH-11, przyrost do istniejącej mapy

| Zakres | Wywołanie, zasób i obserwacja | Weryfikacja i luka |
|---|---|---|
| A-R1/R2 · R04-11, H59-20 | CloudMemorySyncWorker.sync_once → claim_outbox → dispatch → backend → complete_outbox_with_receipt. compare_closed_remote_effects czyta zamknięty tier i przekazany prefix, bez sieci pod blokadami restore. | test_cp5_sync_review.py::test_owner_delivery_no_replay obejmuje sukces, utratę ACK po skutku i cztery uszkodzenia. test_review_retains_sync_gap_with_owners wiąże oba warianty projekcji z nową obserwacją. Brak envelope nie rozstrzyga doręczenia. |
| A-R1/R2 · M12, LK04 | runtime_daemon przekazuje Rest zbiór rest_cycle i tier, maintenance tylko rest_cycle, Sync tylko tier. BackgroundAuthorityIssuer.scope zapisuje grant, audyt _authority_inventory porównuje rekordy w offline fence bez rozwiązywania ścieżek z grantu. | test_cp5_grant_binding.py::test_common_review_owner_bindings oraz test_settled_grant_never_substitutes_for_effect. Brak trwałego ID grantu w skutku Rest uniemożliwia przypisanie przez samą zgodność zasobów. |
| A-R3, B-R1/R2 | Dokładne przypadki cases.json i JUnit wg cp5_b0_review_20261215. Zachować AUTH-01–12 i obecny DAG. | AUTH-11 PARTIAL. Otwarta autoryzacja, niekooperujący writer, zewnętrzne SQLite, startup, repair, recovery markerów, rollback v5 i fizyczne przerwania. B-R2 zależy od pełnej ścieżki A-R1. |
| T00-D | Rewizja protokołu 532e59e17792521d01eca909573ea102de027ef7 i ostatnia .74 przed .75 aa3431ab2fd1952e4e08c882f28fb9c010fcd17a mają ten sam podkatalog latka_jazn 9911f9f79ad41fccb796858d414795b9f07e67aa i version.py 4de35588d48c9ec4e59585c43c4ff74d3d794693. Drzewa całe różne, MASTER ma inną wersję. | Przy pomiarze zapisać dokładny checkout, licencje i skróty korpusu syntetycznego, separację źródeł i sesji, limity, host, SQLite, model, rewizję dostawcy, mianowniki i niepewność per EV. Baseline NOT_RUN, freeze BLOCKED. Bez zmian progów przed odbiorem. |

### PostgreSQL 16 — zakres do osobnej autoryzacji CI

Job postgres-lease w b92ee9e5 używa usługi postgres:16, profilu memory-cloud-server i selektora -k real_postgres. Nie wybiera test_cp5_postgres_effect.py. Na jednorazowym runnerze bez dostępu do produkcji pobrać bazę cb2e1da7 i komplet patchy z przypiętego commita WIP. Przed instalacją istniejącego profilu w runnerze sprawdzić SHA-256, blob i git write-tree po każdym git apply --index, również końcowe drzewo. Po osobnej zgodzie użyć jednorazowego DSN wyłącznie usługi joba, praw tworzenia schematu testowego i lokalnych transakcji, bez sekretów repo i zapisu do GitHub. Wykonać w osobnych wywołaniach pytest z JUnit:

- tests/test_stage05_f01_remote_lease_generation.py::test_real_postgres_generation_and_contending_writers
- tests/test_cp5_postgres_effect.py bez globalnego filtra, expiry po INSERT, released, successor, odmowa snapshotu i reopen bez zdarzenia.

Wymagać czterech rzeczywistych przypadków bez SKIP, wersji serwera i klienta, logu selekcji i drzewa. Nie stosować do SQL osłony blokującej wszystkie połączenia. Dopuścić wyłącznie izolowany port usługi. Lokalnie nie wykryto psql, postgres ani Docker w PATH Windows i WSL, brak psycopg w WSL. Bez instalacji i uruchomienia workflow.

### 2026-12-15 — A-R1/R2/R3 · Phase2

test_cp5_admission_binding.py::test_capture_global_admission_binding → audit_phase2_bindings → ledger i consumed w canonical workspace. Zgodność pojedyncza, zmieniona nazwa pliku, powielona tura i powielony request. Wyłącznie odczyt przy istniejącej blokadzie offline. Zachować kontrolę witness w memory_generation_baseline i weryfikację finalizacji u właściciela. Wyniki reg23 w manifeście.

## 2026-12-15 · CP5-B0 · B24–25

B0-P3/P4 → Rest/Background → rest_consolidation, memory_tier_schema, rest_contracts, background_execution_authority, memory_restore_rest_evidence, memory_restore_snapshot_evidence → test_cp5_rest_execution. Writer → memory_cloud_gateway → test_cp5_pg_critical, test_cp5_postgres_effect i real_postgres. Źródła i bloby w cp5_b0_b24_25_20261215. IR-01–07 → [rejestr](DEFECT_REGISTER.md). Pozostałe efekty attach/converge, recovery/rebuild, HTML, legacy/verified restore, staging, runtime_sync, SQLite i zewnętrzne DB, startup/repair, podmiany katalogów i markerów nadal wymagają pełnej macierzy.


## 2026-12-16 — CP5-B0 / TEST POSIX i finalizacja hosta

REVIEW-14-r2 przyjęty przez operatora dla 22 patchy i historycznych danych. IR-01 odnaleziony witness, IR-02 częściowe (overlay), IR-03 brak trwałego źródła wspólnej operacji, IR-04 wyjaśnione CRLF, IR-05 nowe powiązanie indeksu z dowodami, historyczna luka pozostaje, IR-06 odnalezione oba run.json, IR-07 częściowe (izolacja bwrap dla bieżącego POSIX). Brak nowego niezależnego wykonania regresji i pinu.


## 2026-12-16 — CP5-B0 / Admission i dostarczenie

B0-P3/P4 → test_cp5_html_effect, lower_rebuild, grant_binding, rest_execution, admission_session_observation. B0-P5 → procesy generation_registry, restore_intent, legacy_enrollment i recovery pamięci. Zakres w reg28/cases.json. SKIP obejmuje 7 PostgreSQL i kolekcję Qt. Brak pełnego settlement, live writer fence i niezależnej authority.


## 2026-12-16 — CP5-B0, pamięć długoterminowa, kandydaci 29–30

Pamięć długoterminowa A–H. ShortTermMemoryPolicy i LongTermPromotionPolicy → TurnMemoryTransaction.stage_promotion i commit → ledger i indeks → MemoryTierStore → LivingMemoryGateway.search → host_generation_context.model_context.allowed_memory_items i allowed_memory_item_ids. Porównanie tekstu oraz lokalizatora memory_records z niezależnie zachowanym oczekiwaniem poza pytaniem i historią. W próbie tylko L3 źródło a411e64cc950a58e5344709ba59a8cd3ecf28c17568ec7947fb109e508e1c2f2 odpowiada memory_32cb933e343c7591cb1f4f19. Wykorzystanie w inferencji, wybór między źródłami oraz dalsze etapy odpowiedzi pozostają bez dowodu.
Regresja 28 → 29/30 obejmuje różnych właścicieli, jednakową nazwę sesji, brak właściciela, brak i pustą sesję, transport, restart i cudzą odpowiedź. Testy kontraktów z kontrolnym dispatch. Dwa niezależne konta OAuth poza zakresem wykonania.

Dowody w EVIDENCE_MANIFEST.json pod cp5_b0_recall_20261216, checkpoint CP5-B0-RECALL-e96b-1216.

## 2026-12-16 — CP5-B0 / B0-P3/P4/P5

31–33 → test_cp5_digest_history, test_cp5_claim_provenance, test_cp5_ollama_retrieval. Reg33 obejmuje odmowy i recovery procesów. Wpis cp5_b0_origin_experiment_20261216. Brak pełnego settlement Phase2, Admission, Rest, Sync, Background.

## 2026-12-17 — CP5-B0 34–37

TEST 37 PARTIAL. A RED, 10/11 z odczytem. Patrz IMPLEMENTATION_PROGRESS i cp5_b0_truth_37. FENCED.

## 2026-12-18 — CP5-B0 38–41, TEST WIP

CP5-B0 P3/P4/P5 → reg, domains, mcp, host2 na 40 i regression41. Projekcja i admission witness → test_cp5_local_readback, adnotacje → test_cp5_measure, generacja → test_cp5_natural_probe i test_cp5_context_attribution. Dokładne przypadki, SHA i JUnit w cp5_b0_measure_41 i review.zip. Brak niezależnego pin, live fence, settlement pięciu domen i fizycznego E2E dwóch właścicieli.

## 2026-12-20 CP5-B0 45

42 recall channels, 43 temporal window, 44 report binding, 45 working channel. Źródła i patche cp5_b0_binding_45.

## 2026-12-21 CP5-B0 / 46

WIP 600fa73e, .87, TEST cp5-voice-600f-1221 z drzewa 9debb0f2. Przyjęcie żądania w snapshot() pozostaje niezależne od wyniku zadania. W 45 oba przekazy z rekordem ujawniały ID dwukrotnie i flagę gotowości. 3/3 unverified_recall_claim, pusty fallback, brak q1. W trybie TEST free adapter przekazuje treść zapisu poza wiadomością systemową. Kontrola historii, pytania i fragmentów przed wysłaniem. Windows Python 3.14.4 RED 10 FAIL 2 PASS, 6 błędów kolekcji po błędzie zapisu, 51 PASS 6 FAIL z niekwalifikowaną historią. Po poprawie nowej fixtury verified46 57 PASS, ca44358319852ec4bba8c6a97821156f35e687e9 tree e54a534002a234d2858518807dfbde887be39d9b. Dalej walidacja i pokrycie. FENCED.

## 2026-12-21 CP5-B0 / 47

TEST .87 d72757dc1c67cfadbdd4815548213afb427bf8c4 tree bdeb094f4adb5414d921841ebef3235ef894f155. Windows RED 8 FAIL 15 PASS, green47 57 PASS. Porównanie całych zdań z zachowaniem nazw, negacji, modalności i autora. Obsługa przypisania po zdaniu, jawnego braku zapisu i dwóch wypowiedzi przy jednoznacznym związaniu z oboma rekordami. Bez swobodnego wnioskowania o równoważności, bez zmiany bind_quote. Dalej test kontrolny component_id dla powiązanej wypowiedzi.

## 2026-12-21 CP5-B0 / 48

TEST .87 7fa0f7290d51291b1ad544756c99c6bc31335bfa tree 7b124b530900139821dc2be0f107a03d6f0e8fc3. Pakiet 60c7bb1251e47d107c0527d0f6596b8dbe05d046 tree 4ec1b0121f3ba4a25d424d547d470002ae4680bc. Windows RED i red48b 2 FAIL 3 PASS, green48 i final48 62 PASS. Typy nowej fixtury 2 błędy poprawiono, Pyright 9 plików 0/0. Regresja WSL2 bwrap reg48 809 PASS 8 SKIP. Sprawdzenie związku pytania, tekstu i ID po walidacji przed uznaniem pojedynczego celu memory_recall i wskazania pochodzenia. Niezależne pytania pozostają obowiązkowe. Dalej ślepe próby TEST. RELEASE_BLOCKED.

## 2026-12-21 CP5-B0 / 49

Po 48 jedna fizyczna próba z L3 i transportem done została odrzucona za niepotwierdzoną pewność i komentarz o polu danych. TEST 49 3c8aed5bff765d13162732d7b5e686349b6b59d0 tree 8a0d1dc236691a615c61197d5d3e4a86a2c72c3e z metadanymi 48, same patche 68190e6f7d6ce91e45a370398dce1734046f43f7. Odwrócono 49–46 do 9debb0f2. Odrębny wariant językowy bez nazw pól i węższa kontrola celu atrybucji. RED 6 FAIL, 79 PASS 1 FAIL (duplikat treści), final49 80 PASS, typy 1 błąd fixtury, po poprawie 10 plików 0/0. Pakiet bff82474cce53af316e2daec5a77f51140b0f047 tree aad8dd3b1a349da29efc892c89692133b7174737. reg49 WSL2 815 PASS 8 SKIP. Dalej nowe sesje ślepe TEST bez replay.

## 2026-12-21 CP5-B0 / 50

Próby fizyczne 48 i 49 w izolowanym TEST dały 4 odrzucone błędne wypowiedzi, 2 model_request_timeout (zmiana i dwa wpisy). Brak akceptacji. Osobno offline po udanej walidacji RecoveryPolicy ponownie oceniała compound bez potwierdzenia źródła. ReasoningController wymagał słów technicznych. TEST 50 e579e0e33e741da19128dd77385fe07e59966c19 tree f86edebd9e5ea01895d46d6bab75cf7ec380ad96, patche 7edc7e29ba9d6c66780a3a9a9fa5890ef5a9fe68. RED 3 FAIL w tym dwa brakujące argumenty po potwierdzeniu blokady bez powiązania. GREEN 71 PASS, Pyright 13 plików 0/0. Dalej regresja i kontrola fizyczna, FENCED.

## 2026-12-21 CP5-B0 / 46–50 WIP

Powiązanie dowodów L3, pochodzenia i kompletności 46–50 PARTIAL. Osiem świeżych sesji TEST (48 × 1, 49 × 5, 50 × 2). Osiem POST, brak powtórzeń, dane syntetyczne. 5 niepoprawnych tekstów odrzuconych. 3 model_request_timeout, w tym 2 HTTP 499 i 1 HTTP 500 z anulowaniem. Pierwotna przyczyna opóźnień UNKNOWN. Bez zmian limitu czasu. 0 fałszywych akceptacji na 5 ocenialnych, 0 poprawnych tekstów do pomiaru fałszywych odrzuceń. 0 poprawnych odmów, 0 niejednoznacznych tekstów. 2/2 halucynacje bez źródła. Autor poprawny z fałszywą deklaracją pamiętania. Rozbieżność i zmiana źródła nierozstrzygnięte. 8 przyjętych żądań, 8 failed, 0 odpowiedzi utrwalonych. Restart i dwa odczyty bez nowej inferencji. Pozytywne recovery swobodnej odpowiedzi NOT_RUN. Ograniczony zakres językowy walidatora. Brak odbioru host/MCP/owner, niezależnej authority, remote writer fence, settlement pięciu domen, B0-P3/P4/P5, PG CI bez ponowienia. CP5-B0 BLOCKED_BY_PLAN, CP5-A NOT_STARTED, FENCED true, RELEASE_BLOCKED true, reconciliation_complete=false, publication_allowed=false.

## 2026-12-21 CP5-B0 / 51

Pytanie o pochodzenie informacji → rozpoznanie żądania → przekazanie L3 → sprawdzenie twierdzenia → akceptacja → zapis → dwa odczyty. Dla pytania pośredniego rozbieżność już na etapie rozpoznania, następnie dwa przeoczenia deklaracji źródła. Weryfikacja offline w EVIDENCE_MANIFEST.json → cp5_b0_diagnostic_51.diagnostic_pytest. Rozróżnienie opóźnień i anulowania w offline.observations. Brak zmiany warunków odbioru.

## 2026-12-22 CP5-B0 / 51

Wznowienie z 39688f1b po CHECKS_OK online i fast-forward DEV. Windows 3.14.4 TEST cp5-direct-3968-1222, pakiet 94217c08f88dfdb57e9b8a58b40017eb4769c9ee .87, bez patcha 51. Świeża kontrola 6e2155a682aad64c. compound_dialogue, jedno L3, jeden fragment, jeden POST. Fakt i cytat zgodne. Dwa zdania zamiast jednego. Pierwsze odrzucenie unverified_recall_claim, następnie brak pokrycia q1 i q2, repair i brak zapisu. Dwa odczyty po restarcie bez nowej inferencji. RED. Dalej pytania pośrednie. FENCED.

## 2026-12-22 CP5-B0 / 52

TEST .87 ac9f6c7cbf2238a387286a27c352842610f92ff3 tree 59445b9213269564b0359e14aabde6f4c7eafbe4 na pakiecie 50. Windows pytest RED 10 FAIL 16 PASS, GREEN 94 PASS. Osobno RED 1 FAIL dla utraty zakazu po podziale pytania. Po poprawce wspólnego kontraktu intencji i utterance_components final52 95 PASS 6 deselected (atrybucja do 53), Pyright 4 pliki 0/0. Dalej pochodzenie. Bez potwierdzenia wszystkich parafraz.

## 2026-12-22 CP5-B0 / 53

TEST .87 b2bde1af1f3549441ee20aa848e02477c7efea42 tree 648af820fd0ae46ffbecd8cd5bbb6ae26fc54967. Windows RED 11 FAIL 17 PASS, GREEN 119 PASS, Pyright 8 plików 0/0. Osobna deklaracja pochodzenia i pamięci osobistej, pełna zgodność faktu i cytatu z jednym źródłem. Bez przeniesienia oceny faktu na formę wypowiedzi. Ograniczony zakres polskich konstrukcji. Dalej kontrola retry.

## 2026-12-22 CP5-B0 / 54

TEST .87 426b4039b4c077d8c8efac8ad45e58e7718fe75b tree 7ff79f81b9fe515ec6f48a4c13a7fa14a4512092. Windows RED 5 FAIL 1 PASS, GREEN 46 PASS, Pyright 11 plików 0/0. Historyczne 2 POST completed strict_retry=false rozdzielone validate_model_candidate compound_component_coverage_incomplete. RecoveryPolicy bez zmiany kontekstu dla ordinary_conversation. Zablokowano lokalną regenerację bez obsługiwanej naprawy i po wykorzystaniu budżetu. Osobna korekta językowa dostaje instrukcję również w free. Dalej regresja i pomiary. Bez zmiany trasy przyjętej tury.

## 2026-12-22 CP5-B0 / 51–55 WIP

Patche i granice odbioru w cp5_b0_direct_54. 53 artefakty w kolejności chain.json od 069869afba9306aaa190c3d28226d7b750383458 zastosowano w niezależnym indeksie i odwrócono w odwrotnej kolejności z kontrolą wszystkich drzew, blobów i SHA-256. Brak konfliktów tekstowych w tej kolejności. Etap 51 i pomiary 55 bez własnego patcha. Indeks integration.json wiąże artefakty z modułami, testami, poprzednikami i wpisami źródłowymi wyników historycznych. Brak odrębnego tested SHA pozostaje UNKNOWN. Nie przypisano indywidualnych PASS na podstawie regresji zbiorczej.

T00-A/B PARTIAL, C zakres przyjęty z blokadą gate, D baseline i freeze otwarte, E plan warunkowy. Konieczne rozliczenie wymagań atomowych, odwrotnego mapowania i właścicieli skutków. B0 wymaga kolejno independent generation registry, durable snapshot recovery, B0-P3 restore paths, P4 mutation sinks i lock order, P5 fizycznych przerwań i recovery. Pozostają Independent Authority i reviewed pin, remote writer fence, settlement Phase2, Admission, Rest, Sync, Background. Bez powtórki PG16. CP5-A AUD-006 i 004/005 po B0. CP5-B AUD-001–003/014, generacje i FTS po A. CP5-C AUD-007–012, projection, lineage i retry po B. ST05-CLOSE wymaga również wcześniejszych Stage00–04, F01–08, F01-D.4 CP1–9 i OR01–06. CP10 zachowuje dotychczasowe zależności i osobną procedurę uzgodnienia źródeł. CP6 dopiero po zamknięciu ST05, Stage06–13 i AUD-013/015/016 w zakresie CP6. CP7 odbiór A–F, OR, CI i rollback. Potem kolejno A1 audyt, A2 konsolidacja, A3 MEMORY, A4 NLP, A5 ciągłość, A6 Studia, A7 pełny odbiór na finalnym SHA. Bez zmiany DAG i bez formalnej gotowości integracji.


### 2026-12-25 — [Audyt JSS](JSS_AUDIT_20261225.md)

JSS-AUD-20261225 — zgłoszenie operatora o błędach przekrojowych JSS. Powłoka, sterowanie, dowody, responsywność i zgodność z SYSTEMEM. Weryfikacja w tests/test_jss_audit_regressions.py. Akceptacja docelowa pozostaje otwarta.
