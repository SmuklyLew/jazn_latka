# CP5-B0 — restore authority, independent receipt and lock audit (2026-12-14)

Status: PARTIAL_CANDIDATE; source parent 1f6a89dab03035264822be9b4f6ca1c52a2c52de. No production operation or formal gate closure.

## Observed canonical boundaries

- memory_generation_registry.py: restore transaction acquires lifecycle OS lock, maintenance, phase2-owner and admission ledger, then BEGIN IMMEDIATE. prepare_restore establishes witness before registry commit. States PREPARED, QUIESCED, FENCED, RECOVERY_REQUIRED; no authorized settlement/clear API in this revision.
- memory_restore_authority.py observes and stages, memory_restore_history.py compares independent operator-provisioned history anchor, memory_restore_snapshot_evidence.py establishes source evidence and reports publication false. memory_snapshot_runtime.py refuses promotion even for verified evidence when destination is missing. Do not treat absence as authority.
- verified_memory_restore.py _exclusive_memory_maintenance previously only acquired maintenance and translated busy error. Callers prepare(publish=True), apply_l2_review and activate are mutation paths; separate quiescence checks are not restore witness authorization. Isolated canary proved entry through the context, not a complete E2E exploit. Negative candidate helper checks canonical fence then refuses any enrolled registry. Pre-registry compatibility retained; no positive authorization or new stop path. Workspace resolved and compared to lock path. Other restore paths still need real sink audit.

## Lock evidence

Order in pinned registry methods: lifecycle -> maintenance -> phase2-owner -> admission ledger -> SQLite BEGIN IMMEDIATE. Actual OS lock and SQLite bodies with synthetic identity/paths and fixture registry schema; competing processes on lifecycle, phase2 and ledger, partial acquisition cleanup, rollback. Separate maintenance contention and interrupted-owner case preserves lock. No reverse-order acquisition added. No claim all publishers use this order, or complete deadlock proof. Legacy stop-under-maintenance behavior unchanged; analyze actual callers separately before integration.

## Independent receipt

Explicit external reviewed receipt file, already provisioned by operator, outside SYSTEM, workspace, every MEMORY root and retention scope. Path alias/hardlink checks, size bound, expected digest, exact bytes compared before SQLite scan, reread external and local bytes afterwards. Optional for backward compatibility. Result is evidence with publication_allowed false. This derived-index receipt is not the full MEMORY RestoreHistoryAnchor. No signing, durable anchor provisioning, identity attestation, physical separation or privileged ABA protection. Stable private paths assumed.

## Evidence and next decision

Guard 5/16 baseline -> 16/16; lock order 4/4; receipt 1/14 baseline -> 14/14; combined 34/34, fresh applied 34/34. Prior 117 NOT_RUN. See [patch](patch_candidates/CP5-B0-restore-fence-and-reviewed-receipt.patch), [evidence](patch_candidates/evidence/CP5-B0-restore-fence-and-reviewed-receipt/), [manifest](EVIDENCE_MANIFEST.json). Full checkout/actual complete restore/Windows/physical power loss/CI/Pyright NOT_RUN. Canonical history settlement, independent durable anchor and publication rights remain mandatory; complete actual lock/sink graph and Windows durability, reconcile .90 before dependent integration. Raw text_hash compatibility then enforced automatic retention with base CAS. No gate advancement.

References: https://www.sqlite.org/atomiccommit.html ; https://www.sqlite.org/lang_transaction.html ; https://www.sqlite.org/pragma.html#pragma_synchronous .
