# CP10 .86 acceptance — pinned source 1827cea8

Status: candidate CI PASS; independent evidence receipt PENDING.
CP10.2-A.6.3.5d remains PENDING. No release, deploy, or production state change.

## Source and observations

- WIP: `wip/v12730-10-81-cp10-lifecycle-audit`.
- Source commit: `1827cea8a430d5908ab6cb7fc2f865fa7359913d`; tree `1305be15627e12a0a07247ea994e300fc69527a3`.
- SYSTEM 16.3.25.5.116.0.34.94.6.127.30.10.86.
- Run [47860176949](https://github.com/SmuklyLew/jazn_latka/actions/runs/47860176949) completed success, all six jobs. 172 frozen prior and 26 candidate cases per OS, Pyright 1.1.411 on Windows and Ubuntu, each 1821 files and no diagnostics according to the run and operator report.
- RED run [47692414169](https://github.com/SmuklyLew/jazn_latka/actions/runs/47692414169) on f4530daa: candidate jobs passed; prior jobs stopped on confirmed restart fixture without terminal marker. The correction at 1827cea8 changes the fixture, exact archived original, and catalog only.
- Codex LOCAL reported clean HEAD and online checkpoint verification. Operator separately supplied git branch, HEAD, HEAD tree, upstream, remote ref and empty porcelain result, matching the remote. Local checkpoint contents were not independently inspected by this host.
- The previous .85 workflow failed at current validation-only scope on run [47860176215](https://github.com/SmuklyLew/jazn_latka/actions/runs/47860176215). This is an exact historical scope check, not a failed .86 runtime test. No result is relabeled. Historical workflow source is preserved byte for byte in [history/wip-cp10-audit-validation-526563df.yml](history/wip-cp10-audit-validation-526563df.yml), blob 32252319d9ce07db361882065ebf0f2185c2d9e3. The original scripts and RED fixture stay unchanged.

## Independent receipt and archival gate

The successor workflow operates only on changes to the historical verifier/definition/archive. It checks the original .85 integrated tree against its original receipt and reconstructs the candidate patch in a temporary Git index, rather than broadening the old allowlist. It validates the exact .86 source, six successful job identities, the full original archives' size, SHA-256, CRC, safe ZIP metadata, source and test identity, earlier restart RED reports, and cross-platform witnesses. Original archives from six runs (24 ZIPs) are preserved in a new CI artifact with requested 90-day retention. The active .86 workflow is unchanged and remains the active-tree regression gate. WIP branch metadata showed no protection and no required status checks; rulesets returned an empty list. Full branch-protection endpoint was denied 403; no settings changed.

No runtime tests were run by this host in this turn. Local executor unavailable, so the byte-level receipt is delegated to the new independent GitHub Actions job. A successful receipt and examination of actual results are required before marking formal .86 acceptance. Preserve the generated artifact independently of expiry. Historic CI source remains available from its exact commits.

## Next step

After the pinned receipt, verify physical crash persistence and recovery using the canonical contracts in docs/runtime/TURN_FINALIZATION_CONTRACTS.md, not a second finalizer. Add new isolated real-process tests at the pre-commit, accepted-before-projection and partial-projection boundaries, with exact lineage and no replay. Distinguish lower-level persistence from real daemon authority; do not treat synthetic unit success as full physical daemon acceptance. Retain all prior tests and complete stop deadline, full frozen CP10 regression and formal CP10 acceptance.

## Receipt attempt 1 — 47913911101

All 24 original ZIPs passed pinned metadata, byte size, SHA-256, CRC and ZIP bounds checks. They were preserved in artifact 16102482379, SHA-256 c074a1d35c73a86d77078fde3ebe27120e45ba46208270a2b963ba91e313a104, 472896 bytes, expiration 2027-03-07T20:39:26Z. The receipt job then failed on the historical restart RED assertion, because the diagnostic marker was required inside the JUnit XML rather than in the authenticated job log. The source verifier is preserved under history/verify_86_acceptance_receipt-first-attempt.py; the successor requires the exact failed JUnit identity and separately checks the original job IDs 146217673185 and 146217673483 for the diagnostic, failing case and count. Raw diagnostic logs are preserved separately. No historical or runtime assertion is changed; formal acceptance remains pending until this new receipt succeeds.
