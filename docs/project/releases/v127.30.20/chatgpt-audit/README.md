# CP10.2-A.6.3.5d — isolated ChatGPT audit candidate, phase 1

Status: HISTORICAL PATCH PREVALIDATION / ACTIVE WIP .83 INTEGRATION / NOT RELEASE READY.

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

## Phase 3 — integrate the validated .82/.83 source unit

Run 47568484561: Windows and Ubuntu 24.04, Python 3.14.4; both successful.
The phase-1 ZIP verification produced identical candidate tree
75458fac54241471048187cd5d1d3177b97d0b5d, eight matching source blobs.
Phase 2 had four intended RED failures and one positive control on each OS;
GREEN: 37/37 on each OS, preserving all 32 earlier focused identities.
Both phase-2 log patches were identical. The integrated WIP contains the nine
source files reconstructed from those patches, including the canonical generated
catalog and byte-exact archive of the original active test.
The new read-only workflow independently checks both phase-2 ZIP digests, nested
phase-1 ZIPs, JUnit lineage and full Git blob identity against committed source.
It reruns the focused and additional existing lifecycle cases and the full Pyright
configuration. Those new results are pending until their own actual run completes.

Release metadata intentionally remains from .80; do not treat this WIP as a
verified SYSTEM distribution. No production deploy, merge or runtime activation.
CP10 stays PENDING: rollback/handoff, physical owner-death, persistence/phase2/recovery,
shared deadline, frozen full regression and formal acceptance remain open.
