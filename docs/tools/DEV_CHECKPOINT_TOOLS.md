# DEV checkpoint tools — developer procedure

Independent developer tooling. Not a runtime entrypoint, T00 gate, release
acceptance, or substitute for AGENTS.md / AGENTS.codex.md. No dependency
installation, runtime imports, production MEMORY, MCP, Git fetch/pull/push,
or AI API. Python 3.12+ and Git are required. Run on a trusted local DEV clone,
not on arbitrary untrusted repositories or directories controlled by another
process. Do not select private data directories.

## Create / seal

First finish a bounded change, commit/push it via the established operator
procedure, and prepare a human-readable CHECKPOINT.md in a dedicated directory
outside DEV and MASTER. Include the actual changed files, unfinished tasks,
source SHA, environment, test results and limitations. Place only explicitly
approved, redacted UTF-8 JUnit reports alongside it (copy the original reports
byte-for-byte). No scanning or copying is performed by these tools.

Example PowerShell (replace checkpoint path and SHA with observed values):

~~~powershell
$dev = 'D:\.AI\branches\v12730-10-to-v12730-20-01'
$master = 'D:\.AI\jazn_latka_master'
$py = 'D:\.AI\.venv\Scripts\python.exe'
$cp = 'D:\.AI\jazn_checkpoints\NEXT-CHECKPOINT'
$branch = 'fix/v12730-10-to-v12730-20-01'
$head = (git -C $dev rev-parse HEAD).Trim()
& $py -B -X utf8 "$dev\tools\create_checkpoint.py" --root $dev --branch $branch --forbid-root $master --checkpoint $cp --expected-python $py --checkpoint-head $head --next-step 'Exact next approved task' --junit review.xml --evidence-source 'Operator-recorded source and environment; see CHECKPOINT.md' --optional-dist PyNaCl --online --json
~~~

Repeat --junit for each report (maximum 16). Omit --junit if no report is
available; that is no evidence, not PASS. Record the actual saved checkpoint SHA;
do not assign current HEAD to an older checkpoint. The tool writes only
checkpoint.json using exclusive creation, never edits or overwrites it.
A crash may leave an incomplete file; verification fails closed. Preserve a
damaged seal for review and create a fresh checkpoint directory; never silently
repair it. Record the returned manifest_sha256 separately in a trusted operator
record. A hash stored alongside the file is not independent authentication.

## Verify / new Codex chat

~~~powershell
& $py -B -X utf8 "$dev\tools\verify_checkpoint.py" --root $dev --branch $branch --forbid-root $master --checkpoint $cp --expected-python $py --expected-manifest-sha256 '<trusted 64 lowercase hex characters>' --optional-dist PyNaCl --online --json
~~~

The verifier never writes checkpoint files or Git refs. Git status uses
porcelain v1 and optional locks disabled; trusted Git config and a quiescent
worktree remain prerequisites. Assume-unchanged and skip-worktree index flags
block verification even if Git status appears clean. --online explicitly queries the public GitHub
ref API, without a token; default offline mode verifies only the cached upstream.
Remote errors block online verification. No automatic synchronization.
If remote differs, review and perform the existing authorized fast-forward
procedure separately, then reverify. Only the exact saved commit or one direct
child changing exclusively the two canonical metadata files is accepted by the
structural check. Metadata-only does not attest package integrity or current
test results. Further descendants require a reviewed new checkpoint.

Exit 0 = CHECKS_OK (only configured checks); exit 2 = BLOCKED (including invalid
data or command errors). Offline CHECKS_OK is not proof of remote freshness.
Omitting --forbid-root or --expected-python leaves those checks explicitly
unperformed. --require-dist and --optional-dist inspect installed distribution
metadata without importing target packages; even installed PyNaCl metadata
does not prove nacl.bindings imports or works. No automatic installation.
Missing required distributions block; optional absence is reported.
Each JUnit report is independently counted, including failures, errors and skips.
Unexpected structural elements (including nested or namespaced outcomes) block
verification rather than being silently counted as PASS.
Reports are not summed or used to certify a gate. Source attribution remains an
operator assertion even when the file hash matches. The old checkpoint format
is not automatically migrated or stamped as current; explicitly review its
source and original hashes first. The tool does not read EVIDENCE_MANIFEST.json,
run tests, verify remote CI, or infer gate progress from Markdown. The Codex
agent must read CHECKPOINT.md and the required canonical project records after
verification. CHECKS_OK is not an authorization to implement, merge or release.

## Validation

~~~powershell
& $py -m py_compile tools/verify_checkpoint.py tools/create_checkpoint.py
& $py -m pytest -q tests/test_dev_checkpoint.py
~~~

The dedicated DEV checkpoint contracts workflow compiles both entrypoints and
executes the targeted suite on Windows/Linux with Python 3.12 and 3.14. Existing
Pyright, Test Studio and release gates still apply. The previous candidate
(1c9dd446c1ad28d1ad349529201ed8ff83a0e2f8; synchronized HEAD
fd777c53afa4562b511e8c3f5d58c636d37d329b) completed all five triggered
workflows successfully; Ubuntu full regression reported 5780 passed, 45 skipped
and 6 subtests passed (release-hardening run 46985399518). This is historical
evidence only. The new hardening revision requires its own CI evidence before
integration and does not change the current T00 order.

## Windows file-read correction

Dedicated CI run 46988968111 reported Linux 31/31 on each Python version,
Windows 3.12: 29 passed / 2 failed, Windows 3.14: 28 passed / 3 failed.
The shared observed diagnostic was a file-change refusal on stable fixture
reads (one additional assertion failed before receiving the expected blockers).
The exact differing stat field was not logged. The correction compares timestamps
from the same open descriptor, checks identity, size and link count, and rereads
bytes. It does not claim an adversarial filesystem lock or proof of root cause.
Windows and Linux targeted CI must pass again before integration.
References: https://docs.python.org/3.14/library/os.html#os.stat_result and
https://learn.microsoft.com/en-us/windows/win32/sysinfo/file-times.

## Integration and session handoff

The four dedicated jobs of run 47108588898 for
5db1a734ca627cb1e7f26c8133f95ba3f963c146 each compiled both entrypoints and
reported 33 passed (Windows/Linux, Python 3.12 and 3.14). All six triggered
workflows succeeded, including release-hardening 47108588831; the operational
acceptance jobs were skipped. These are historical CI facts, not acceptance
of subsequent changes or of v127.30.20.

Follow the new-session and budget rules in [AGENTS.codex.md](../../AGENTS.codex.md).
Use the same authorized DEV checkout and branch across new Codex chats. The
budget and the context window are distinct. A checkpoint is local operator
data; do not commit local notes, raw logs or secrets. Verify Git state and
host permissions independently. Online ref verification is not remote CI
verification. Keep the separately recorded manifest digest and never silently
replace it with a digest computed from a suspect manifest.

### Legacy checkpoint or tool-integration migration

Do not seal an older checkpoint with a rewritten source SHA. Preserve the
original directory and original JUnit files. Review the saved source SHA,
actual changes to current DEV, canonical release progress/evidence, and
original report hashes; if any are unavailable, record that limitation.
If the reviewed changes permit the approved next step, create a new dedicated
continuation directory and CHECKPOINT.md recording the current continuation
HEAD, prior checkpoint path and SHA, each historical test's actual source
and environment, limitations, and the unchanged next task. Historical
reports may be referenced, or explicitly selected copies included with their
original hashes; never relabel them as tests of the new HEAD. Seal the new
continuation only after verifying the actual current clean DEV state and
remote alignment. This does not close gates, replace a fresh CI review,
or authorize a change to the approved plan. If synchronization produced more
than one child commit, review the complete diff; do not use the single
metadata-child rule as an automatic bypass.

## Documentation continuity prerequisite

Before closing a development stage or sealing a new checkpoint, update the canonical release records on the current authorized DEV branch under [DEVELOPMENT_CONTINUITY.md](../project/DEVELOPMENT_CONTINUITY.md). Record the real tested SHA or working tree, all outcomes including RED/NOT_RUN, evidence references, limitations and the next step. A local CHECKPOINT.md or chat report complements but does not replace these records. On resume compare the latest DEV and approved MASTER documentation with the sealed checkpoint. If missing or stale, record BLOCKED for formal stage closure and reconcile without relabelling historical tests. Existing checkpoint tools do not enforce this policy automatically; CHECKS_OK remains only a structural verification result.
