# CP10 .87 - Physical daemon crash before commit

Status: WINDOWS LOCAL DIAGNOSTIC GREEN.
Full CP10: PENDING.

Tested source: b65552259a3f49b5f178fecfc101fc2ac86b1f79

## After-commit baseline

CI run 48107158786 succeeded on Windows and Ubuntu.
Both original artifacts were independently verified:
size, SHA-256, CRC, JUnit, source and physical witness.

Windows artifact: 16188084031.
Ubuntu artifact: 16188396966.

Offline recovery succeeded twice per platform.
One assistant projection and one event were preserved.
Canonical restart remained blocked without spawning.

Independent verification receipt SHA-256:
350b2ba482d4089dc18f8d9a2100e4682236744044c2cec05d00885d9cff5fbc

## Before-commit baseline

Windows LOCAL: 1/1 PASS, 330.16 seconds.

The verified test daemon was terminated after durable phase-1
and before phase-2 submission.

Live authority succeeded before the crash.
Authority was denied after the crash.
The pending contract and original binding were preserved.
No unauthorized finalization or continuation was issued.
No POST was attempted after the physical crash.
Zero assistant projections and zero finalization events existed.
Canonical start returned daemon_stop_unverified without spawning.

## Local evidence

Harness SHA-256:
012761e8d85791c4c7770112a93de0d4bf9e59e91292a80fb2f7d4b47a732665

JUnit SHA-256:
19eeb60918c8785372febc8e127d9be64c584562f3499479ed4e0aa003422f46

Physical witness SHA-256:
0ab5f818983d9bd2cb91425ccb09ed09d2cde0388e0b5ce886fd985e7d3f0d5b

Original local evidence remains outside the repository.

## Limitations

This is a diagnostic baseline, not successful restart recovery.
The before-commit test does not interrupt an in-flight phase-2
persistence transaction.

Before-commit multiplatform CI remains pending.
Verified abnormal-exit recovery and cross-instance authority
remain pending.

No runtime source, production MEMORY or deployment changes.
SYSTEM remains .87.
