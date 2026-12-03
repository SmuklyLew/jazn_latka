# CP9 typed exceptions — v127.30.10.76 precommit

Base: 9fec031fdbbb91b0648ff43f4cf76dc60a5f0af7. The .75 source passed persistent-runtime-e2e on both
platforms including all five samples, but release-hardening run 47132527207
failed test_broad_exception_handlers_do_not_increase (24 vs 23). Host-spawn
run 47132526970 cancelled its macOS job; its cause is not established.

Narrow the receipt reconciliation exception boundary to expected I/O,
HTTP protocol, decode and fingerprint-validation failures. Include incomplete
HTTP responses in the existing pre-submit observation boundary. Preserve
the optional diagnostic failure boundary because it must not erase the
request ID. Unanticipated assertion failures are not normalized to success
or replay. The broad-handler budget and all existing tests remain unchanged.

Add 11 deterministic cases: nine typed receipt faults with failing optional
diagnostics, incomplete pre-submit observation, and unexpected programmer
defect. All assert one POST at most. Existing nine CP9 cases stay active;
their .75 original is preserved byte for byte in tests/archive.

The patch is staged as data until the canonical generators and both
precommit jobs succeed. No release metadata is handwritten. The dedicated
workflow includes unchanged code-health checks, the prior CP9 samples,
daemon/transport regression and canonical diff/blob exports from both OSes.
A separate source commit .76 and its full release, persistent runtime,
and macOS host-spawn gates are required before integration. No production
state, DEV branch or local PC changes.

References:
- https://docs.python.org/3/library/http.client.html#http.client.HTTPException
- https://docs.python.org/3/library/urllib.error.html


## Source promotion evidence

Precommit run 47139939324 succeeded on both Windows and Ubuntu.
Each job passed 2 unchanged code health tests, 79 daemon/security/timeout
tests, all five independent CP9 samples (15 executions), and 14 transport
tests: 110 executions per platform, 220 total; no failures or skips in
these targeted matrices. Both platforms exported identical canonical
source diffs and all six Git blob IDs. The source promotion uses those
exact blobs, checked against the GitHub object store. The three authored
source changes also match the staged patch. Canonical diff SHA-256 as
reported independently by both CI jobs: 40f718fef96df73991d7ed47dd403219113b5bbc904d5c96dfd04b8a7a40b1d7.

- Job 144372345176: CP9 precommit / ubuntu-latest / Python 3.12
- Job 144372345761: CP9 precommit / windows-latest / Python 3.12
- Artifact 15744816145: cp9-precommit-windows-latest, sha256:527f38122bf7aa6403c42ce07ade472e8edf1b796c69842871a40237cf70271e
- Artifact 15744136571: cp9-precommit-ubuntu-latest, sha256:731a25a98dde5e7bc91af5c3301f7dea6fc15d0c6a92fab72483c2b7696cc4ec

Artifact presence and reported digests were checked; archive bytes were not
independently opened in the unavailable local executor. Source export
identity was checked against both job logs and all six generated Git blobs.

Full regression on this promoted .76 source remains required, including
the existing macOS host-spawn job. Do not integrate or relabel historical
evidence until all required gates pass. No production state modified.
