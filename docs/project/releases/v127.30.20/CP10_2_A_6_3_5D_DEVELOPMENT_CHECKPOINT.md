# CP10.2-A.6.3.5d - Development checkpoint

Date: 2026-12-04

Status: DEVELOPMENT / NOT RELEASE READY

## Current development result, v127.30.10.80

The stop-client candidate was tested in the DEV working tree based on
`1ba8436671ba18c1941376654c88d6b739077e95`. The published .79
baseline passed all 500 migration regression cases. Earlier entries
below describe the prepublication development history.

The stop client now consumes the terminal confirmation from status_daemon
and binds it to the original root, PID and daemon instance. Legacy identity
requires matching process fingerprints. A degraded terminal record produces
`daemon_shutdown_degraded`. Losing the terminal record after process exit
leaves completion unverified. Only the polling phase uses the supplied stop
timeout. Both status snapshots and the shutdown POST retain their own costs.

| Evidence | Observed result |
| --- | --- |
| Permanent RED on .79 client | Three false successes for degraded, missing and foreign terminal records. Five controls passed. |
| Focused Windows suite | 36 passed. The new cases use a real test-owned process, on-disk markers and simulated HTTP. Existing controls exercise the shutdown handler over loopback. |
| Windows CP10 regression | 505 unique expected cases passed in 59 modules, including all 500 baseline identities. No failed, skipped or missing cases. |
| Full Pyright 1.1.411 | 1813 files, zero diagnostics. |
| Ubuntu WSL, Python 3.14.4 | Actual POSIX PTY geometry passed before and after resize. |

Regression JUnit SHA-256 is `72FA406658C42408302E71F15B02248E4C9C32AB7F2B7F2FC28A1F43933F5EB8`.
The checkpoint holds the pre-run test manifest, input hashes, RED and GREEN
reports, Pyright JSON and POSIX JUnit.

The public restart command currently discards the stop exit code. The reload
path rejects a failed stop of an active daemon, but a separate invocation can
observe an already inactive host. Verify both transitions, retention of the
old marker and recovery ownership across physical host exit. Formal lifecycle
acceptance, metadata publication and CI for the candidate remain pending.

## Git lineage

- Development branch: update/v12730-10-to-v12730-20
- Source branch: wip/v12730-10-79-pyright-cp10-20261204
- Base commit: 01048cc827f7cd9218b52632225919bf8a7842cd
- Earlier development ancestor: 74a2668e0bf3d768f44f5914721887813e87ce89

## Completed scope

- Monotonic process termination evidence.
- Bounded process resource disposal.
- Idempotent and concurrent worker close.
- Retained recovery ownership.
- Automatic bounded recovery.
- Physical IPC disposal fences.
- Synthetic recovery capacity and shutdown acceptance.
- Rejected real process startup resource disposal.

## Historical test evidence

- Baseline regression: 473/473 PASS.
- Latest full regression: 488/488 PASS.
- Latest startup targeted suite: 16/16 PASS.
- Latest late startup RED: 17 PASS, 1 expected FAIL.
- Errors: 0.
- Skips: 0.
- Source integrity: 57/57 verified.
- Future regression: 489 identified tests in 54 modules.
- Latest RED pytest exit code: 1.

Evidence originated from local Windows testing
using Python 3.14.4.

Historical reports were generated before publication
of this development commit. They are not CI evidence
for the new commit.

### Evidence SHA-256

- Historical regression XML: 5AFA0A14379D7FB0F29411675D7AF9E3EA28D7059674CF24127B58E78899E5E5
- Historical targeted XML: B6016DD7081D6FE3B82E72A8C5AB44E568B0F28C6DE49B98FDD76603B837BB19
- Late startup RED XML: CB27A3D382F6D2C68778A7A4EBC612D27DC370AD4CB21D9EC0148C0B0BE26D08

## Confirmed open defect

Test: test_late_real_process_start_releases_owned_resources

Failure marker: CP10_RED_LATE_START_PROCESS_RESOURCES_NOT_RELEASED

The process exit was confirmed, but complete resource
disposal was not achieved after a delayed process start.

The failing test is intentionally retained.
It must not be skipped, weakened or marked as passed.

## Next approved step

LATE STARTUP RESOURCE OWNERSHIP GREEN.

## Outstanding acceptance gates

- Late startup resource disposal.
- Failed startup recovery ownership.
- Final shutdown marker truthfulness.
- Real process recovery under capacity pressure.
- Expanded full regression.
- Pyright.
- Version and release contract synchronization.
- Required CI and final CP10 acceptance.

No production deployment is authorized by this checkpoint.
No release readiness or full SYSTEM acceptance is claimed.
No MEMORY, private logs, credentials or runtime state
are included in this development snapshot.
