# CP10 — ChatGPT continuation after Codex DEV intake

Status: DEVELOPMENT / NOT RELEASE READY / .85 SYSTEM unchanged / .86 PENDING.

## Verified lineage and evidence

- Historical integrated SYSTEM: `64878691d51bba49072748bade191454bc4032a8`; CI 47593108800, 172/172 each OS, full Pyright Linux 1.1.411 (1820 files, zero diagnostics). Candidate receipt: run 47592169825, artifact 15963117883.
- Physical diagnostic checkout: `dbb9fdeba0a086105441dea25a96918ca7ad7b0b`; run 47594089734, 1 PASS and 3 FAIL each OS. It used historical integrated runtime, not a .86 candidate.
- Codex DEV tooling commit: `64e29d4ff0a5a337bcf117c91891d7c8344bd245`, direct child of diagnostic checkout. Exact five changed paths; no change in latka_jazn or deploy. 42/42 local Windows; CI 47598652027 succeeded on Windows/Ubuntu and Python 3.12/3.14. Codex reports a local sealed continuation and additional physical RED; these local files are not accessible to ChatGPT.
- Run 47598652019: full Linux Pyright succeeded; both historical integration jobs rejected the changed scope before regression. Their failure is retained, not relabeled PASS. The historical verifier remains byte-identical.
- Codex reports 15 full Windows-platform Pyright diagnostics in worker_owner_guard.py; not resolved by the Linux result.

This validation-only successor explicitly binds the old receipt to its accepted integration SHA, checks all eight path/blob changes between that integration and Codex DEV HEAD, and permits only this enumerated validation infrastructure delta. It independently reruns 172 prior cases per OS, the 42 DEV cases, seven synthetic predecessor-gate cases and full Linux Pyright. The actual current CI result is pending. A later source change needs a separate reviewed candidate gate; do not extend the allowlist silently.

## .86 engineering boundary

The local untracked candidate at `docs/project/releases/v127.30.20/chatgpt-audit/test_physical_multiroot_candidate.py` and the Codex checkpoint at `D:\.AI\jazn_checkpoints\CP10-86-PHYSICAL-RED-64e29d4f` are NOT in GitHub. Preserve them; do not overwrite or assume their hashes. The local operator PID/launcher mismatch is not a successful reproduction of the crash assertion. The historical CI crash RED remains valid.

Source diagnosis: `runtime_lifecycle.reload_daemon` removes the terminal marker before target publication. `runtime_daemon.previous_daemon_start_error` rejects a non-terminal/prestart marker or missing marker if shared `daemon_chat_jobs.json` or `daemon_chat_jobs.admission-established` exists beside the marker, independently of target-root PID/token residue. The new synthetic test isolates this branch and the exact terminal observation control; it does not assert which specific sidecar was present in the Codex local witness. Do not remove admission files, fabricate stopped status or weaken predecessor verification.

Next: recover the local candidate and RESUME/witness evidence, or establish an independently named candidate with explicitly different provenance. The canonical handoff needs marker-scoped transition ownership across independent root workspaces; durable binding of previous terminal identity and new target; atomic publication with no missing-marker window; independent revalidation by both start and daemon entry; recovery without replay or removal of admission evidence; and verified rollback only on explicit no-spawn plus fresh inactive target proof. Atomic replacement alone does not solve admission or crash-after-publication. Test operator process identity and actual exit before accepting a crash result. Preserve previous tests, use isolated roots, and synchronize .86 version/contracts/catalog only in a verified candidate. CP10 remains PENDING.

No release metadata changes, no production data, no deploy, no live MCP or private MEMORY. No runtime source change.
