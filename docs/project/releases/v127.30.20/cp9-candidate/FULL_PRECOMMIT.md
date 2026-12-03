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
