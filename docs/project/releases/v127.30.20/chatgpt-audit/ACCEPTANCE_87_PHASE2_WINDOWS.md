# CP10 .87 - Physical phase-2 Windows acceptance

Status: LOCAL GREEN.
SYSTEM: 16.3.25.5.116.0.34.94.6.127.30.10.87
Tested source: 433e3837cd02faab890da3b76ab935d165a86d73

## Result

Windows, Python 3.14.4, pytest 9.1.1.
One physical test passed in 260.73 seconds.
Process exit code: 0.

The real daemon completed admission, durable phase-1,
same-request resume, authorized phase-2, durable acceptance,
physical loss of HTTP response and two exact recoveries.

Exactly one assistant projection and one runtime event were
verified with exact text, SHA-256, trace and source.
Canonical daemon shutdown was confirmed.

## Historical diagnostic corrections

The original malformed candidate concatenated a timestamp
with the body instead of constructing a complete MessageEnvelope.

The V2 test subsequently reached durable acceptance and
recovery but searched the wrong projection directory.

Read-only inspection confirmed both projections existed in
the isolated canonical memory/raw directory.

V3 uses the canonical MessageEnvelope and correct ledger paths.
No runtime implementation or authorization guard was modified.

## Preserved evidence

V2 source SHA-256:
dd8698803f958d3b59f8c3bed85a950a57baa4680f37717b1f9cbf1f563a7035

V2 physical witness SHA-256:
4ce553647f06d9a6e70bcec5bcd6f8fdcb1a690e8c9d5bec16932bd3758c7d54

V3 source SHA-256:
bbec99a063c86ce035012f24e60699557a7cfe95a5eef9f0ad0d70792b88d899

V3 JUnit SHA-256:
65312dca4ec423196765cf447064db6f08f0c4c4199fec4e01ddd3377595b6d3

V3 physical witness SHA-256:
6a0a22f593caee03023e6dcb0fd06c2a97d935713ec2a99ab1ec2e1107e686b6

Original local evidence remains preserved outside the repository.
Raw local JSON and JUnit are not published by this commit.

## Remaining scope

Independent Windows and Ubuntu CI verification.
Physical daemon interruption before and after acceptance.
Restart recovery and cross-instance authority checks.
Shared monotonic shutdown deadline.
Release manifest and provenance synchronization.
Final canonical CP10 regression and acceptance.

CP10.2-A.6.3.5d: PENDING.
