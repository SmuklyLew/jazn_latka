# CP10 .87 - Physical daemon crash baseline

Status: WINDOWS LOCAL DIAGNOSTIC GREEN.
Full CP10: PENDING.

Tested source: eb6688b50efac66aa030f604d83d0cbb0195d52e

## Physical result

Windows, Python 3.14.4, pytest 9.1.1.
One physical test passed in 370.69 seconds.

The test terminated its own verified daemon process
after durable acceptance and before first recovery.

The committed response survived process termination.
Two exact offline recoveries succeeded.
One assistant projection and one runtime event were verified.
No duplicate projection was observed.

The canonical start refused with daemon_stop_unverified.
No replacement daemon was spawned.
The predecessor marker and committed record remained unchanged.

This is evidence of current fail-closed behavior, not
successful restart recovery or release readiness.

## Preserved local evidence

Harness SHA-256:
fa27b31856af93ccf7cfae0a3d22a7588c4c37d23ba699483589d910fe91d452

JUnit SHA-256:
b1653caa3b37efa37afda173592b631bf8326ab8737bf77e78387f158893752b

Physical witness SHA-256:
d8cda959c6a919b61065fa7894f5f24eb83783e01e527f06c0bdb42d12d17b50

The original evidence remains in the operator checkpoint.
No raw local runtime state is published.

## Remaining scope

Independent Windows and Ubuntu crash baseline.
Physical interruption before durable acceptance.
Verified abnormal-exit recovery and ownership transfer.
Cross-instance authorization and replay prevention.
Shared monotonic shutdown deadline.
Release metadata synchronization and final CP10 gate.

No SYSTEM runtime source is changed by this commit.
