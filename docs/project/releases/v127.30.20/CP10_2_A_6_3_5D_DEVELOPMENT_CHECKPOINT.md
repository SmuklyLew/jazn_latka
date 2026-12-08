# CP10.2-A.6.3.5d - Development checkpoint

> **Continuation 2026-12-08:** this file retains historical .78–.81 checkpoint entries. See [chatgpt-audit/README](chatgpt-audit/README.md) for .82–.87 and [IMPLEMENTATION_PROGRESS](IMPLEMENTATION_PROGRESS.md) for local .88–.90. Local .90 source `16d0ba44dd3cfb5049913e4024c3eb1b6929d937`: physical A→B→C and A→B PASS; full CP10 still PENDING. Historical next steps below are not current gate promotions. See [CONSOLIDATION_STATUS](CONSOLIDATION_STATUS.md) and [EVIDENCE_MANIFEST](EVIDENCE_MANIFEST.json).

Date: 2026-12-04

Status: DEVELOPMENT / NOT RELEASE READY

## CP10.2-A.6.3.5d — lokalny kandydat .81, 2026-12-05

Baza `80bf342eb1c222eb1329f15506fb69fbc30d0231`, źródła testowane w roboczym DEV na Windows, Python 3.14.4. Restart z cli.main przechodzi przez runtime_lifecycle.restart_daemon. Niezależny start, ensure, restart, reload i wejście procesu sprawdzono przy zdegradowanym markerze, aktywnym markerze po utracie hosta i brakującym markerze z pozostałym plikiem PID. RED restartu 1/2, GREEN 28/28, RED prób obejścia 15 niepowodzeń, kontrola celowana po synchronizacji 51/51. Zimny start sprawdzono na poziomie transakcji z podstawionym uruchomieniem procesu.

Regresja roboczej wersji sprzed korekty dekoratora startu: 577/578. Test końcowego markera umieszcza marker running i tworzy serwer przed wywołaniem run_daemon; nowa kontrola odmawia wejścia, więc test nie dochodzi do finalizacji. Zachować obie asercje i warunek wejścia. Po korekcie dekoratora celowane 22/23 z tym samym błędem, Pyright 1.1.411: 1816 plików, zero diagnostyk. Dwa testy fizycznej utraty hosta RED: dziecko nadal żyło trzy sekundy po śmierci rodzica przy konstrukcji i wykonywaniu tury. Persistence, recovery, zakaz replayu po tej awarii i wspólny deadline stop wymagają dowodów. Sprawdzić również rollback i handoff między różnymi rootami przy niepewnym stanie celu. CP10 PENDING.

## Historical development result, v127.30.10.80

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
