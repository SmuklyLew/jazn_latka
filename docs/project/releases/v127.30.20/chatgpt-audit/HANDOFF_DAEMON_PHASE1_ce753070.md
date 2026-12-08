# CP10 - Physical daemon phase-1 diagnostic handoff

Status: PENDING.
SYSTEM: 16.3.25.5.116.0.34.94.6.127.30.10.86
Tested source: ce753070c367e27d4eea693d7fd491bcd72059f8

## Previous acceptance

Handoff .86 remains accepted at 1827cea8.
Lower-level persistence passed on Windows and Ubuntu.
Both persistence archives and 12 physical witnesses
were independently verified by Codex LOCAL.

Persistence CI: 47915573173

Verification report SHA-256:
35fcf4a455bc1a322c12459ddf44aceaf456b4bc79ec08e679961528ac3ee580

## Physical daemon observation

Reported by Codex LOCAL:

- Real Windows daemon reached active_trusted.
- Admission and durable phase-1 succeeded.
- Job reached awaiting_host_finalization.
- HTTP response was interrupted after status 200.
- The same request was resumed without replay.
- Public resume refused with:
  phase1_resume_authority_not_verified
- Phase-2 was not reached.
- Canonical daemon shutdown was confirmed.

The cause of the refusal remains unresolved.
This is not yet a confirmed SYSTEM defect.

## Preserved diagnostic

Original test SHA-256:
c4d7419cc84fe2567f03d4becf2561e45376bf307f6c5fa5f13ff871d80ad9c7

Original local checkpoint manifest SHA-256:
7d594f8861591f3609bc134a573e12df1153e3c27b2d7047af0a4e54939948bf

The operator verified all five manifest entries and
confirmed the test matches the checkpoint copy.

Original JSON and JUnit evidence remain preserved
in the local checkpoint. They are not included
in this commit and require separate content review.

## Next implementation step

1. Preserve and inspect the original diagnostic test.
2. Reproduce the observed boundary in isolated CI.
3. Record the internal result of
   authorize_public_host_finalization.
4. Compare the identity fields of both daemon job reads.
5. Distinguish fixture failure, transport mismatch,
   legitimate refusal and SYSTEM defect.
6. Establish a reproducible RED before runtime changes.
7. Preserve existing authorization and replay guards.
8. Continue physical phase-2, lost ACK and recovery.
9. Complete remaining canonical CP10 obligations.

No runtime source modification.
No version bump.
No production deployment.
CP10.2-A.6.3.5d: PENDING.