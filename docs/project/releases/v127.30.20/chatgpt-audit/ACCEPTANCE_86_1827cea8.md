# CP10 .86 acceptance — pinned source 1827cea8

Status: ACCEPTED in the bounded .86 handoff scope on exact source 1827cea8. Candidate CI and independent evidence receipt PASS.
CP10.2-A.6.3.5d remains PENDING. No release, deploy, or production state change.

## Source and observations

- WIP: `wip/v12730-10-81-cp10-lifecycle-audit`.
- Source commit: `1827cea8a430d5908ab6cb7fc2f865fa7359913d`; tree `1305be15627e12a0a07247ea994e300fc69527a3`.
- SYSTEM 16.3.25.5.116.0.34.94.6.127.30.10.86.
- Run [47860176949](https://github.com/SmuklyLew/jazn_latka/actions/runs/47860176949) completed success, all six jobs. 172 frozen prior and 26 candidate cases per OS, Pyright 1.1.411 on Windows and Ubuntu, each 1821 files and no diagnostics according to the run and operator report.
- RED run [47692414169](https://github.com/SmuklyLew/jazn_latka/actions/runs/47692414169) on f4530daa: candidate jobs passed; prior jobs stopped on confirmed restart fixture without terminal marker. The correction at 1827cea8 changes the fixture, exact archived original, and catalog only.
- Codex LOCAL reported clean HEAD and online checkpoint verification. Operator separately supplied git branch, HEAD, HEAD tree, upstream, remote ref and empty porcelain result, matching the remote. Local checkpoint contents were not independently inspected by this host.
- The previous .85 workflow failed at current validation-only scope on run [47860176215](https://github.com/SmuklyLew/jazn_latka/actions/runs/47860176215). This is an exact historical scope check, not a failed .86 runtime test. No result is relabeled. Historical workflow source is preserved byte for byte in [history/wip-cp10-audit-validation-526563df.yml](https://github.com/SmuklyLew/jazn_latka/blob/d5ce0e6c30994edb010bccd985f77858b011d318/docs/project/releases/v127.30.20/chatgpt-audit/history/wip-cp10-audit-validation-526563df.yml), blob 32252319d9ce07db361882065ebf0f2185c2d9e3. The original scripts and RED fixture stay unchanged.

## Independent receipt and archival gate

The successor workflow operates only on changes to the historical verifier/definition/archive. It checks the original .85 integrated tree against its original receipt and reconstructs the candidate patch in a temporary Git index, rather than broadening the old allowlist. It validates the exact .86 source, six successful job identities, the full original archives' size, SHA-256, CRC, safe ZIP metadata, source and test identity, earlier restart RED reports, and cross-platform witnesses. Original archives from six runs (24 ZIPs) are preserved in a new CI artifact with requested 90-day retention. The active .86 workflow is unchanged and remains the active-tree regression gate. WIP branch metadata showed no protection and no required status checks; rulesets returned an empty list. Full branch-protection endpoint was denied 403; no settings changed.

No runtime tests were run by this host in this turn. Local executor unavailable, so the byte-level receipt is delegated to the new independent GitHub Actions job. A successful receipt and examination of actual results are required before marking formal .86 acceptance. Preserve the generated artifact independently of expiry. Historic CI source remains available from its exact commits.

## Next step

After the pinned receipt, verify physical crash persistence and recovery using the canonical contracts in docs/runtime/TURN_FINALIZATION_CONTRACTS.md, not a second finalizer. Add new isolated real-process tests at the pre-commit, accepted-before-projection and partial-projection boundaries, with exact lineage and no replay. Distinguish lower-level persistence from real daemon authority; do not treat synthetic unit success as full physical daemon acceptance. Retain all prior tests and complete stop deadline, full frozen CP10 regression and formal CP10 acceptance.

## Receipt attempt 1 — 47913911101

All 24 original ZIPs passed pinned metadata, byte size, SHA-256, CRC and ZIP bounds checks. They were preserved in artifact 16102482379, SHA-256 c074a1d35c73a86d77078fde3ebe27120e45ba46208270a2b963ba91e313a104, 472896 bytes, expiration 2027-03-07T20:39:26Z. The receipt job then failed on the historical restart RED assertion, because the diagnostic marker was required inside the JUnit XML rather than in the authenticated job log. The source verifier is preserved under history/verify_86_acceptance_receipt-first-attempt.py; the successor requires the exact failed JUnit identity and separately checks the original job IDs 146217673185 and 146217673483 for the diagnostic, failing case and count. Raw diagnostic logs are preserved separately. No historical or runtime assertion is changed; formal acceptance remains pending until this new receipt succeeds.

## Receipt attempt 2 — acceptance

Run [47914382775](https://github.com/SmuklyLew/jazn_latka/actions/runs/47914382775), job 146960156555, verification checkout `51487657995b848eee83a45367dc67ad6d4c6dbe`: SUCCESS, including the Node24 audit, pinned historical/source/ZIP verifier and artifact publication. The actual log reports `CP10_86_EVIDENCE_VERIFIED 1827cea8a430d5908ab6cb7fc2f865fa7359913d 24 198 GREEN per OS; CP10 remains PENDING 430df66036ca3eff93184d6647921f4ba596a2ba729e7acce6628e2a300531ee`.

- Tested source: 1827cea8a430d5908ab6cb7fc2f865fa7359913d, tree 1305be15627e12a0a07247ea994e300fc69527a3.
- Original GREEN run 47860176949: 198 PASS per OS (172 frozen prior + 26 candidate); both full Pyright 1.1.411, 1821 files, zero diagnostics.
- Independent receipt: 24 pinned original ZIPs, including earlier RED runs, checked against original metadata, size, SHA-256, CRC and ZIP bounds; original .85 candidate patch reconstructed in temporary Git index; both OS collections/JUnit identities, six physical witnesses each, original restart archive and authenticated RED job logs verified.
- Receipt JSON SHA-256: 430df66036ca3eff93184d6647921f4ba596a2ba729e7acce6628e2a300531ee.
- Archived evidence bundle: [16100979215](https://github.com/SmuklyLew/jazn_latka/actions/runs/47914382775/artifacts/16100979215), 544294 bytes, SHA-256 3f2050c4cc41d236d717d0d56aea1dc98faab2d34813aac671ba6418222d08ad, expires 2027-03-07T20:41:54Z. CI verified original bytes; outer bundle digest observed from upload log and API metadata, not independently rehashed by ChatGPT.
- Historical .85 trigger issue: resolved in the active workflow by pinning historical evidence instead of widening its original current-source whitelist. Original workflow and first failed receipt remain preserved; no repository settings were changed.
- No new claim of release readiness, production daemon, full CP10, power-loss durability, or untested worker containment. The new head is evidence/test infrastructure only; it is not the source SHA of the preceding tests.

## Phase 10 — physical finalization persistence baseline

The next diagnostic uses existing canonical fixture helpers and real process termination on the accepted .86 runtime subtree. It is intentionally a lower-level test of the durable host request store and the canonical finalizer/projection repair, not a proof of live daemon transport or real model execution. Six new cases pause a child after actual phase-1 pending publication, before the accepted-record rename, after rename before directory sync, before projection, between the assistant and event projections, and after projection before returning. The controller checks the precise Popen handle PID and fingerprint and observes nonzero exit; the synthetic root is isolated. It requires the same pending binding or committed bytes, no premature acceptance, no re-claim or replay, exact text/turn/trace binding and repeated repair from two separate processes without duplicate projections. The post-rename test concerns process death only, not machine power loss.

The new workflow freezes and runs 10 existing control tests and six physical cases per OS, preserves JUnit, source identity and boundary witnesses. A failed setup/collection or boundary-not-reached case is not runtime RED. No SYSTEM source, active test, version, contract or catalog is modified by this diagnostic-only commit. Next: read actual CI, investigate any verified counterexamples; then test real daemon admission/phase-1/phase-2, lost ACK and recovery authority, including safe refusal across instances; complete the shared monotonic stop deadline and all remaining CP10 gates. No finalization code change until a source-grounded need is established.
