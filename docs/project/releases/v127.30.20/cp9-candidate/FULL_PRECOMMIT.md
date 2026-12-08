# CP9 expanded precommit — candidate .77

Base: 6c614fe3b6bd22df3824a1da7b33cae8cac2709b. The .76 persistent runtime E2E and targeted precommit passed,
but full release-hardening failed one new test after collection of modules
that install the turn authority overlay globally. Pyright identified an
HTTPError header type mismatch. macOS was cancelled without execution proof.

The candidate preserves canonical propagation of an unexpected receipt
defect. The existing public overlay is still a recovery boundary and now
explicitly reports unknown acceptance, nonauthoritative outcome, no replay,
and the diagnostic exception type when catching an unexpected error.
The test uses fresh interpreters for both boundary modes, preserving the
original canonical assertion and verifying the real installed overlay's
recovery contract. HTTPError receives a real email.message.Message.
No changes to timeout thresholds, code-health budgets or release gates.

This workflow adds full pinned Pyright, the unchanged deterministic Ubuntu
suite and native macOS host-spawn contract before source promotion. The
canonical full-suite and host-spawn commands, dependency profiles and Qt
configuration are copied from their existing workflows. Each additional job
applies the same patch, runs the canonical source/catalog generators and
creates local-only commits for consistent provenance/metadata; it never
pushes. Targeted Windows/Linux jobs still run all five CP9 samples and
explicitly repeat the daemon module after installing the overlay. Their
source export must match across platforms before a proper source commit.

Original test file is preserved byte for byte. No active runtime source,
main DEV branch, production state or local PC changed by this staging
commit. Full gate remains BLOCKED until all required checks run and pass.
Cancelled macOS is not PASS. Precommit is not a substitute for post-promotion
release gates.

References: Python standard library urllib.error and email.message;
repository canonical release-hardening, pyright-active-tree-audit and
host-spawn-memory-convergence workflows.

## Claim lifecycle correction (candidate .77, unverified)

The Windows failure shows 297 ms worker pickup and 484 ms queue telemetry against a 250 ms turn timeout before the second session instance exists. The existing grant uses a 5000 ms durable fence. Separate the bounded claiming window from the unchanged per-turn startup and execution windows, reject an expired startup before rearming, and retain the execution deadline during settlement. The public status/error code remains execution_timeout; phase and measured lock/persistence/identity/binding/verification durations are diagnostics. Do not retry an uncertain grant. A watchdog-owned terminalization must not also settle/decrement from the retired queue consumer. No persistence or fencing checks removed.

New event-controlled delayed-claim regression and two explicit expired-phase fault cases are included in each independent CP9 sample; every original test and its 250 ms threshold remain. The original .76 test blob 9d1867f3285d8f81099798709b748cb4f4df3034 is already archived byte-for-byte. Export allowlists include runtime_daemon.py. The active source, production state, M05 and release version remain untouched; only staged candidate/workflow documentation changes.

This is not a full lifecycle redesign or proof of a root cause at the filesystem/OS level. Queue admission and final settlement hard-deadline behavior, indefinitely blocked OS writes and all other fault-injection scenarios need separate validation. Local executor was unavailable; hunk/context/line-count validation is not Python compilation, Pyright, workflow execution or release acceptance. All five precommit jobs and subsequent post-promotion gates must pass for the new exact SHA.
