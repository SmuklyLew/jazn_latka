# CP10.2-A.6.3.5d — isolated ChatGPT audit candidate, phase 1

Status: PROPOSED PATCHES / NOT APPLIED TO ACTIVE SOURCE / NOT RELEASE READY.

Immutable base: 38426ff6a219c3c3b1c2362abdbbd2857c21e8ea
Branch: wip/v12730-10-81-cp10-lifecycle-audit

The three patches in this directory are an intentionally separate pre-validation unit.
They correct the marker test fixture without bypassing predecessor admission, introduce
a clean-shutdown positive control and terminal-marker write-failure RED test, propose
a minimal runtime correction to report nonzero exit on a failed terminal publication,
and propose version .82 only for the ephemeral runtime candidate.

The existing test identity is preserved. The validation workflow must archive the
original test blob (e3f3468be2133734f8f23dc912e9ea2cf55e7e19) exactly, run RED before the runtime patch,
then sync the version contracts and Test Studio catalog with the canonical tools and
run GREEN on Windows and Linux. A missing RED, setup error or missing GREEN is not PASS.
The original source tree and release metadata remain at .81 WIP until an independently
reviewed, tested source commit is made. Do not deploy or merge this branch.

Still open: durable revocation and shutdown completeness, rollback/handoff identity
and process ownership, owner-death containment, physical crash persistence/phase2/recovery,
shared stop deadline, full frozen regression, full Pyright and release gates.

No production data, credentials, MEMORY or runtime workspace is included.

## Phase 2 — durable execution revocation

Phase 1 runner evidence: run 47567823978, both jobs succeeded, 32/32 focused tests on each OS.
The two immutable ZIPs are verified against their GitHub SHA-256 digests and sizes; JUnit IDs,
archive provenance and the eight source blobs must agree and match independent regeneration.

Patches 04–06 propose an additional isolated unit (.83): a recovery latch during shutdown
must keep the terminal result degraded, even when individual row revocation was verified.
RED expects four failures and one positive control; GREEN must retain the 32 phase-1 cases
and all five new cases. These are fault-injection tests, not physical owner-death proofs.
No code has been promoted into the active Git branch by this workflow. Formal CP10 remains PENDING.
