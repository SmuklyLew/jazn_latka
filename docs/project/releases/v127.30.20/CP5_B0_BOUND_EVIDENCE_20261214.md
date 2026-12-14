# CP5-B0 — bound primary and semantic evidence (2026-12-14)

Status: PARTIAL_CANDIDATE. Parent 4192996bbf26ab553e6ef4c09d8fa2cb1b0f03a4. No production operation, release, or positive publication authorization.

## Scope

Reuse memory_restore_primary_evidence.py and memory_restore_semantic_evidence.py. Bind current observations to reviewed source manifest, exact staged tier and archive, sealed history checkpoint and reviewed remote prefix up to the snapshot base, with lineage, epoch and pending operation. Preserve hashed record/evidence identities and distinct unresolved outcomes rather than interpreting matching bytes as materialization. Existing Phase2/Admission/Rest/Sync/Background inventory is an observation of local authority; missing evidence and unresolved states remain unresolved. Candidate external schema v5 is a further evidence seal in the same independent anchor, requiring reviewed digest; it does not settle domain history, remove the pending witness or authorize publication.

## Validation

Initial 26/26, combined 59/59, final expanded 66/66 (33 new + previous33), fresh applied 66/66. Exact hunk fixture git apply/check/reverse check passed. Full pinned source files and previous patch inputs were reconstructed and exact contexts independently verified, with an out-of-order remote hunk adjusted to original source position; final full-file patch not executed on a full checkout. SQLite and the orchestration ran; graph/record/crypto and authority producers were synthetic controlled adapters. Full real acceptance test authored but NOT_RUN. Earlier 117 and 34 NOT_RUN in this increment, no cumulative test claim. Reports retain original and redacted hashes. See [patch](patch_candidates/CP5-B0-bound-source-semantic-evidence.patch), [evidence](patch_candidates/evidence/CP5-B0-bound-source-semantic-evidence/), [manifest](EVIDENCE_MANIFEST.json).

## Remaining gate

Run real acceptance with actual parser, import, AEAD and authority producers, bind real per-operation settlement evidence for Phase2, Admission, Rest, Sync and Background, reconcile missing ACKs and ambiguous states without replay, require fresh remote writer fence and reviewed decisions. Independently provision and protect reviewed pin. Actual publication transaction, all sink/lock edges, migration/rollback, Windows/physical durability, .90 reconciliation, full test stack and CI remain required. Hash compatibility and automatic retention remain deferred. No gate advancement. RELEASE_BLOCKED.
