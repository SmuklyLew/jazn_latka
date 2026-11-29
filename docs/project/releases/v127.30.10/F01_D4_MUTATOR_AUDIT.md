# F01-D.4 mutator audit — .59 (partial, not acceptance)

Baseline: `4374be2089631a6f44995ed41cc1c55618b0e307` (verified .58, 11/11 workflow PASS). Scope: source inspection of selected runtime and storage modules, not private MEMORY. Recursive tree returned 766 Python files under latka_jazn/ (not truncated). The table records concrete inspected paths and functions; no claim that a textual candidate search exhausts indirect dispatch, aliases, SQL callbacks, shell tools, native extensions or other modules. All new tests NOT_RUN locally; .59 CI pending.

## Required invariants

- Execution grants are specific to instance, process, generation and request/turn/trace/session. A normal storage commit requires running authority at its actual publication boundary.
- A failed durable write is ambiguous; no success or rollback inference from exception or readback alone. A later bounded repair may write only proven durable metadata, preserving unrelated rows. No replay or new execution.
- Distinguish turn-owned mutation, phase-2 settlement, daemon lifecycle metadata, independently authorized maintenance/background operation, and read-only projection. A DB writer lock alone is not execution authority.
- On latch: no full cache publish, no admission of fresh execution, no release of successor. Old grants remain unverified until a verified durable write or proven separate owner/process revocation. No latch clear from an ACK or revocation repair.
- Closure requires explicit per-sink authority, lock order, fault evidence, Windows/Linux process tests and end-to-end operational evidence. CI green on existing coverage is not exhaustive proof.

## Inspected boundaries

| Path / symbol at baseline .58 | Mutation / owner | Observed guard and remaining gap |
|---|---|---|
| core/daemon_execution_authority.py: _validate_locked, guard | cooperating turn sink | durable running row, identity witness, process, generation, lineage; .59 introduces separate metadata-only repair guard; regular guard remains strict |
| core/runtime_daemon.py: _persist_chat_jobs_locked, _persist_chat_jobs_locked_unsafe | daemon ledger and witness | shared interprocess fence and latch; .54 recovery, .57 read-only, .58 targeted revocation; .59 bounded repair for terminal cancelled jobs. Prior generation or foreign instance is not automatically certified by repair. |
| core/runtime_daemon.py: _terminalize_watchdog_timeout_locked, _scan_overdue_chat_jobs, _reject_unverified_execution_settlement_locked, close_sessions, _process_chat_job | execution cancellation and terminal settlement | .58 targeted revocation and IPC exception handling; .59 later watchdog repair. If shutdown prevents next pass or disk continues failing, proof remains unresolved. |
| core/runtime_daemon.py: finalize_public_host_candidate, _reconcile_committed_notification_locked, _repair_uncertain_accepted_ack_locked | phase-2 and historical ACK | existing local job lock, binding, consumed capture, .56 single-row recovery. Full candidate commit is not yet demonstrated fenced against a noncanonical replacement owner; do not extend ledger lock across SQLite blindly (lock order). |
| core/chatgpt_host_pending_store.py: _write_private_bytes, _atomic_write, _replace_path, publication_guard, mark_daemon_finalization_notification | pending/claimed/consumed JSON and capture metadata | publication guard for phase-1, per-path lock for notification (L831). Need trace all expiry/repair and independent finalization/notification call paths; OPEN. |
| core/host_finalization_transaction.py: finalize_host_candidate (L286 capture persistence) | phase-2 capture | requires separate durable owner proof and compensation review; OPEN. |
| db/runtime_sqlite.py: runtime_sqlite_write_guard, connect_runtime_writable | database open/journal config and writer serialization | .54 startup guard at writable connect (L309); raw caller commits not automatically protected; OPEN for other sinks. |
| db/semantic_sqlite.py: semantic_sqlite_transaction | schema and commit | turn_semantic_commit_guard at L48/L66; existing scoped coverage; independent non-turn callers still need authority classification. |
| memory/turn_memory_transaction.py: commit | staged semantic mutations | cooperating transaction path; real process tests in test_stage05_f01_daemon_execution_generation_fence.py, .59 proposed IPC/disk matrix in execution_settlement_fence. Other stores not implied covered. |
| memory/memory_tier_store.py | public store facade | delegates implementation; inspect underlying modules and inherited methods; OPEN. |
| core/runtime_session_state.py: _atomic_write_json, save (L75–79, L557) | session file state | candidate JSON sink; trace startup/normal/close/recovery invocation and publication scope; OPEN. |
| core/engine_construction.py: start; core/session_cleanup.py; memory/runtime_memory_install.py | construction, cleanup and runtime attachment | indirect sinks and cleanup scope; no exhaustive authority evidence; OPEN. |
| memory/wake_state_runtime.py: hydrate_l1 (L311 save_record) | wake hydration and L1 | startup-scoped protection may cover cooperating store; independent wake/repair and other callers OPEN. |
| core/rest_cycle_controller.py: __init__, _finish_active_episode_for_user_activity, stop, tick, _ensure_episode, _run_cycle | independent rest episode/cycle writes | runtime_busy check before tick at L193; .59 daemon callback includes recovery. Constructor recovery, shutdown, already-entered cycle and all indirect semantic effects OPEN. |
| memory/rest_cycle_store.py: __init__, transaction, start_episode, finish_episode, begin_cycle, update_cycle_phase, finish_cycle, add_replay_item, add_scene, add_evaluation, add_consolidation_decision, save_wake_report | rest SQLite | writer lock in constructor/transaction (L149/L163); not by itself daemon recovery authority. OPEN. |
| memory/memory_sync_controller.py: background loop, tick | independent sync schedule | runtime_busy at L127 and L157 (tick(force=True) bypasses ordinary check); .59 gate affects ordinary scheduling only. In-flight and forced/manual calls OPEN. |
| memory/memory_sync_worker.py: _push, _pull | remote/local sync delivery | indirect store operations and remote side effects; OPEN. |
| memory/memory_sync_store.py: configure_sync_identity, reserve_sync_sequence, save_sync_envelope, complete_outbox_with_receipt, store_inbox_event, mark_inbox_applied, mark_inbox_conflict, requeue_stale_outbox, fail_outbox_with_backoff, record_sync_error, _record_conflict_in_transaction | sync state, outbox, inbox and conflicts | transaction calls and raw SQL observed; independent authority and compensation review OPEN. |
| memory/memory_sync_materializer.py: _apply_runtime_turn, _apply_promotion | replicated materialization | apply/transaction calls; OPEN. |
| memory/memory_cloud_gateway.py, memory/memory_cloud_server.py, memory/memory_cloud_snapshot_runtime.py: restore_latest | remote cloud and snapshot/restore | indirect dispatch, snapshot manager restore; no proof of fencing for independent operations; OPEN. |

## Sources and decision

- SQLite Atomic Commit: https://www.sqlite.org/atomiccommit.html — durability assumptions and crash testing, do not infer rollback from error.
- Python multiprocessing: https://docs.python.org/3/library/multiprocessing.html — process boundaries, IPC and termination; independent durable check required.
- Martin Kleppmann, How to do distributed locking: https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html — stale grant fencing at resource boundary.
- AWS Builders' Library, Making retries safe with idempotent APIs: https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ — identity-bound metadata retry, not replay.
- NIST IR 8397: https://csrc.nist.gov/pubs/ir/8397/final — combine code scanning, structural tests and historical fault cases.
- Microsoft Job Objects: https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects — process containment is distinct from durable revocation; no new OS mechanism introduced in .59.

**Decision:** F01-D.4 / F01 OPEN, WIP_NOT_ACCEPTED. This document is a partial inventory and a list of concrete gaps, not a passed gate. Do not start F02/F06. Full active-tree callgraph and sink coverage, cross-process phase-2 owner proof, independent mutator fencing and acceptance evidence remain required.

## .60 delta — owner and generation fencing (CI pending)

- Baseline .59 logs show identical terminal after_replace failures on Linux and Windows; both spawned IPC/disk tests passed. Static root cause: terminal write drops fallback generation when running rows disappear. Same-owner durable generation floor added to _persist_chat_jobs_locked_unsafe. Historical repair permits a newer header only for a recognized non-running exact row in the same instance and daemon process. Running grant still requires exact current generation.
- Public phase-2 / first claim / startup recovery: cooperating owner-transfer fence at daemon_chat_jobs.phase2-owner (distinct from ledger/SQLite lock), held across candidate commit and ACK, exact pending row verified under ledger lock before host store. Lock order owner-transfer → ledger for takeover, phase2 releases ledger before semantic DB. Existing-owner writers do not acquire owner-transfer. Need cross-process contention and independent paths review; not a claim that arbitrary raw writers cannot change ownership.
- Rest tick: recheck runtime_busy after execution lock. Memory Sync tick: recovery_blocked callback (daemon latch/shutdown) is non-bypassable even force=True; recheck after execution lock. In-flight operations, remote effects, direct sync/restore, constructor/stop and other independent sinks still OPEN; no cancellation or rollback guarantee.
- Added deterministic tests in test_stage05_f01_generation_repair_boundary.py, included in Windows gate. Original .59 test module unchanged. Local test/Node24 audit NOT_RUN. F01-D.4 / F01 OPEN, WIP_NOT_ACCEPTED; no F02/F06.
