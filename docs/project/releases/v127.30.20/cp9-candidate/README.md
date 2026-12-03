# CP9 submit ACK recovery — isolated precommit candidate

Base: 74a2668e0bf3d768f44f5914721887813e87ce89. Historical failure: run 47121585272, job 144306760642,
sample 1 of 5; POST budget 0.5s, observed 609ms; local queue contained
a job but the client classified the submit as failed. Remaining samples passed.
The queue diagnostic alone did not establish the durable admission state or
the root cause of the delay.

The source patch is intentionally staged as data, not applied to the tracked
runtime in this commit. No local executor could start a process. The repository
requires canonical version contract synchronization before committing a SYSTEM
patch. The read-only CI precommit workflow applies the patch to an isolated
checkout, synchronizes version .75 source contracts using the canonical tool,
synchronizes the Test Studio catalog, compiles, and executes the original CP9
five-sample block verbatim for Windows/Linux plus deterministic fault cases.
Original active tests remain unchanged in the staging tree; the original
test blob is preserved under tests/archive. This is not a release or a
candidate runtime activation. CI artifacts need review before a separate
source commit and the full existing persistent-runtime-e2e/release gates.
No release metadata is handwritten.

The proposed correction retains the 500ms submit floor; the original
sample assertions and thresholds are not modified. A legacy loopback caller
may observe an instance pin before POST; this is correlation, not readiness.
The authenticated existing result endpoint must echo the same request ID,
instance and canonical request fingerprint before the lost ACK can be
reconciled. Missing or inconsistent receipts remain UNKNOWN without a POST
replay or new route. A normal explicit instance pin retains precedence.
The direct submit API retains its legacy false accepted flag on transport
exceptions but explicitly reports nonauthoritative unknown acceptance.
No production runtime/MEMORY, local PC, or main DEV branch changes.

Test boundaries: before submit, failed admission persistence, lost ACK after
real isolated HTTP admission, unavailable receipt, replacement instance,
fingerprint mismatch, missing echoed ID, nonaccepted response, absent
pre-submit pin. Accepted-path tests use the synthetic session and count
executions plus matching persisted admission rows; they do not prove
real production MEMORY write uniqueness. Existing finalization/atomicity
gates remain mandatory. No source or gate is declared PASS until execution.

References:
- https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2
- https://docs.python.org/3/library/urllib.request.html


## Precommit evidence and source promotion (2026-12-03)

Historical precommit run 47128184603 succeeded on both platforms: 68 tests
in the daemon matrix, five independent CP9 samples of three tests each,
and 14 transport tests (97 executions per platform, 194 total). All original
CP9 criteria remained unchanged. This is targeted precommit evidence.

The read-only export job 144343735034 in run 47131946960 independently
downloaded and verified both prior artifact archives by SHA-256, CRC,
member names and JUnit outcomes, and reproduced the exact canonical source
diff with both original version contract and Test Studio generators.

- Windows artifact 15734437346:
  013cdc92c3edc597950ce2436afce6dd3ecf4129702209643bd0e33951093462
- Ubuntu artifact 15733697155:
  52427149721f2b22df8ff74091626e244721d2d10f2f4dad1159ad935c726549
- Canonical diff SHA-256: c88e5a013f0d6596e09328fcfaabc45565254c03da6ed324a1f0dc9e95500912
- Exported Git blob identities:
  - deploy/chatgpt_mcp/deployment.contract.json: a1d332020d421a584b1391faf56fbed714cce256
  - latka_jazn/core/runtime_daemon.py: 83f5e1461944290de469c7a77641fb165a1b6cb3
  - latka_jazn/resources/startup_contract.json: 01ec84f3253e6284c196f741669633c9d2b01996
  - latka_jazn/version.py: 3b63a339a1a940cbbd02c1f00d8845137ed2c9f9
  - tests/test_runtime_stability_daemon_status.py: 541a90e54e40641ebe35b2287644186d4c6da116
  - tools/jazn_tests_studio/test_contracts.json: 361ca2d3c883ab0f6e45c0fbd276d5694a425a40

This source-promotion commit uses the exact six verified blobs, including
version .75 and the generated source contracts/catalog. The historical
patch and archived original test remain as evidence. Release metadata must
be synchronized by the canonical workflow, not edited manually.
Full regression, static checks and Persistent Runtime E2E for the new
source commit are required; release and integration remain blocked pending
their actual results. No production runtime or MEMORY has been modified.
