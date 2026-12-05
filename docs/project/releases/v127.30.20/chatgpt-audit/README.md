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
