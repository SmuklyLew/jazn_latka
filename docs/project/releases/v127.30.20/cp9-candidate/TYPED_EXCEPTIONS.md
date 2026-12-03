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
