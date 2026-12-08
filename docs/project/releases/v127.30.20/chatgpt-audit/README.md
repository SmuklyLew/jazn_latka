# CP10.2-A.6.3.5d — isolated ChatGPT audit candidate, phase 1

**Continuation 2026-12-08 (documentation only):** this directory retains the historical .82–.87 narrative. Original executable test harnesses, workflows and patches remain in the pinned source commit and are listed in [HISTORICAL_ARTIFACT_INDEX.md](../HISTORICAL_ARTIFACT_INDEX.md). They are not active code on the documentation branch or MASTER. Local .88 RED, .89 single GREEN/double RED and .90 single/double GREEN are recorded in [IMPLEMENTATION_PROGRESS.md](../IMPLEMENTATION_PROGRESS.md) and [EVIDENCE_MANIFEST.json](../EVIDENCE_MANIFEST.json). Full CP10 PENDING. Do not merge or deploy runtime candidates on the basis of these reports.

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

## Phase 4 — handoff and rollback (.84 candidate, not integrated)

Integrated .83 evidence: run 47577681804 completed successfully on both OSes,
with exact verification of both prior ZIPs and nine source blobs; each OS passed
37 focused and 34 additional lifecycle cases. Full Pyright 1.1.411: 1817 files,
zero errors, warnings or information diagnostics.

Patches 07–09 introduce a conservative rollback gate and bind successful
handoff/rollback to the newly started instance and live endpoint observation.
Automatic rollback is permitted only with explicit no-spawn evidence from the
canonical start invocation, a fresh inactive observation of the requested root,
unchanged marker and no predecessor admission error. Even confirmed exit of
a direct child alone is insufficient while descendant containment is unresolved.
No success from warm reuse, foreign root/instance/PID, or stale heartbeat.
The 20 new fault-injection cases expect 17 RED failures and 3 controls; the
existing positive transaction fixtures now report actual stop-marker and
start/observation evidence. Preserve the three old test blobs before applying
the proposed test changes, synchronize version contracts and catalog using
canonical tools, then run GREEN and previous focused/lifecycle cases.
This is not physical multi-root process testing; that gate and full CP10
regression remain pending. The .83 active source and .80 release metadata are
unchanged until candidate validation and a separate integration.

## Phase 5 — integrate .84 and measure the next physical blocker

Run 47580132768 passed on both platforms. Each platform produced exactly
17 intended RED failures, 3 positive controls, and 96 GREEN cases. The
full-index candidate patches in the Windows and Ubuntu logs were identical.
The 14 active and archive source blobs are integrated unchanged, including
the canonical Test Studio catalog (4286 definitions). The new read-only
integration workflow verifies both .84 ZIPs against their recorded SHA-256,
CRC, exact source scope, full Git blob identity, archived test provenance
and test lineage, and repeats all 96 cases against committed code.
Full Pyright of .84 is pending this new run (the prior run checked .83).

A separate read-only diagnostic workflow runs the existing physical worker
owner-death test on Windows and Ubuntu using Python 3.14.4. This is a
baseline measurement, not a fix. Failures are intentionally not suppressed.
It preserves the exact checkout, worker/test blobs and JUnit evidence.
Physical multi-root handoff, shutdown and process containment, persistence,
phase-2/recovery, shared stop deadline and full frozen regression remain open.
Release metadata still belongs to .80; do not activate or deploy this WIP.
CP10.2-A.6.3.5d remains PENDING.

## Phase 6 — physical owner loss (.85 candidate, not integrated)

Integrated .84: run 47584313261 verified 96/96 per OS and full Pyright without
diagnostics. Physical owner-death baseline 47584313434 measured two failures per
OS (startup and execution): the original worker survived its owner. The active
runtime and existing test blobs are unchanged.

Patches 10–12 propose a Windows native, unnamed kill-on-close Job Object,
assigned using the actual process handle before a child can begin its runtime
session, and a POSIX private process group with an independent observer.
The observer watches original process lifetime descriptors (Linux pidfd when
available, otherwise multiprocessing sentinel/control socket); it does not depend
on the worker Python GIL. The additional tests exercise native GIL-held startup
and execution with a synthetic descendant, plus a healthy-owner positive control.
RED requires exactly four assertion failures and one passing control, GREEN
requires all five, the previous 96, additional worker regression and full Pyright.
No existing test is removed or rewritten. Candidate-only source changes, version
synchronization, catalog and exact patch are generated within read-only CI.

Limits: POSIX descendants that deliberately leave the private session/group,
pre-guard bootstrap, independent observer failure, and descendants surviving a
graceful exit require further verification; the fallback is not Linux pidfd
evidence. Windows nested-job assignment restrictions must fail closed. No claim
of physical multi-root handoff, durable recovery, shared deadline, release
readiness or complete containment. Do not activate, merge or deploy this WIP.
CP10.2-A.6.3.5d remains PENDING until separate verified integration and gates.

## Phase 7 — .85 typing correction and independent evidence gate

Run 47588573531: both physical jobs passed (four intended RED failures,
one positive control; GREEN 5 + 96 + 71 = 172 per OS, no skips).
Pyright 1.1.411 reported five attribute-access diagnostics in the new
WindowsWorkerJob; no other diagnostics. Retain the original failed run.
The candidate correction declares concrete callable interfaces for native
assignment/close/error functions, the handle, and finalizer without disabling
any diagnostic. The version remains .85 because it has not been integrated.
Historical .84 revalidation 47588573509 failed before regression on both OSes:
the new .85 workflow was included in the old source-scope comparison.
Pin historical comparison to the exact .84 integration SHA and reject any
post-.84 changes outside a specifically enumerated infrastructure set.

The new workflow repeats all RED/GREEN tests and full Pyright, then
independently downloads its three artifact ZIPs by immutable ID, verifies
size, SHA-256, CRC, exact member scope, run/commit provenance, JUnit identities,
full-index patch, exact authored source blobs, generated source agreement
and candidate tree identity across all three jobs. Only complete success
permits a separate integration commit. No active SYSTEM files are modified
by this phase. CP10 remains PENDING; the existing POSIX/Windows limits remain.

Follow-up: parse the exact changed-path set from Git stdout only, so Windows
CRLF warnings on stderr cannot be confused with source paths. Keep the scope
assertion unchanged. Artifact download errors omit the Authorization command
from tracebacks. No runtime patch or test assertion changed in this follow-up.

## Phase 8 — integrate accepted .85 candidate

Run 47592169755: all three integrated .84 jobs passed, including original ZIP
verification and 96 GREEN per OS. Run 47592169825: all four .85 jobs passed.
Each physical job observed four intended RED failures and one passing control;
GREEN 5 + 96 + 71 = 172 per OS, no skips. Full Pyright 1.1.411: 1820 files,
0 errors, 0 warnings, 0 information diagnostics. Independent artifact gate
verified all three original ZIPs, 7 exact source blobs, JUnit and candidate tree
90d9ee64ac243561b81627f9ac86c8380e5dc766. The seven source objects were
reconstructed from the verified full-index patch, with exact Git hashes and
candidate tree; the original physical test is unchanged. The generated Test
Studio catalog contains 4288 definitions. The active WIP is now .85.

The old .84 integration workflow is succeeded by the .85 integration workflow
on this WIP branch (historical run and verifier retained). The new gate checks
the prior accepted verification receipt ZIP by fixed ID/size/SHA256/CRC, exact
candidate tree, seven active blobs, exact infrastructure delta and 172 JUnit
identities per platform, then reruns full active-tree Pyright. Its results are
pending until CI completes. This is not a release or CP10 closure. The remaining
physical multi-root handoff, wider containment limitations, persistence/phase2/
recovery, shared stop deadline and full frozen regression remain open.
Release metadata remains .80. Do not activate, merge or deploy this WIP.
CP10.2-A.6.3.5d remains PENDING.

## Phase 9 — physical multi-root handoff baseline on accepted .85

Integrated .85 run 47593108800 passed on Windows and Ubuntu, with 172 GREEN
cases per platform, exact seven source blobs and full Pyright 1.1.411 (1820
files, no diagnostics). The active .85 source is accepted in that scope.

The next diagnostic pins the actual integrated source commit
64878691d51bba49072748bade191454bc4032a8. Each case creates two disposable
local Git worktrees and generates release metadata using the canonical tool
in the runner only. It verifies both roots, uses their independent modern
ROOT-contained workspaces and an explicit shared handoff marker, a random
loopback port, synthetic state, null model and disabled network/MEMORY sync.
There is no production deployment or private MEMORY. No tracked release
metadata or SYSTEM source changes in this audit commit.

The four cases call actual lifecycle services: bidirectional handoff with
physical process exit before new start, invalid target preflight while the
old daemon remains alive, target integrity failure injected immediately before
real start (no-spawn rollback), and physical termination of a test-owned
operator after confirmed stop but before target marker publication. The last
case requires preservation of the prior terminal marker across the interruption.
The fault-injection wrappers delegate to actual lifecycle services; no mocked
daemon status or synthetic success is used. Setup, process cleanup and real
test failures are not suppressed. Collection, exact checkout/source identity,
JUnit and compact synthetic witnesses are retained by CI. Results pending;
a fixture failure is not a valid runtime RED. No .86 runtime patch yet.

Concurrent cross-root transition ownership, other crash boundaries, persistence
and finalization/recovery, shared stop deadline and full frozen regression remain
open. CP10.2-A.6.3.5d remains PENDING.
