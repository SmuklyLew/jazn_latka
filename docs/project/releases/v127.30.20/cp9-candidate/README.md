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
