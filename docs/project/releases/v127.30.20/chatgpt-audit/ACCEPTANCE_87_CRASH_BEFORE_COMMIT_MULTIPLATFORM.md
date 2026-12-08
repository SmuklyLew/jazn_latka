# CP10 .87 physical crash before phase-2

Windows and Ubuntu passed the physical crash test at source `ec914077d049a245d7d0db1afbba2310784415b8`. The .87 daemon had persisted phase-1 when the test terminated its verified process. Public finalization authority was refused after exit. Two resume attempts retained the pending request without a continuation or a POST. Neither an assistant projection nor a finalization event was present. A canonical start returned `daemon_stop_unverified` before spawning. [Physical CI run 48115988482](https://github.com/SmuklyLew/jazn_latka/actions/runs/48115988482)

| Runner | Original artifact ID | Bytes | ZIP SHA-256 | JUnit |
| --- | ---: | ---: | --- | --- |
| Windows | 16192734893 | 1864 | `b16380b66b37acfef1eab03024bfb5f159a3c6b1de520e1166af9b896622d07e` | 1 passed |
| Ubuntu 24.04 | 16193212760 | 1824 | `0ac02beeddaad0ff026e2de3a7d1dbedaf72823257efd0b885542ef81c69610e` | 1 passed |

An independent verifier linked the downloaded bytes to the repository, branch, run and source, checked both ZIP members and their CRCs, and compared the exact JUnit testcase with each physical witness. The harness SHA-256 was `012761e8d85791c4c7770112a93de0d4bf9e59e91292a80fb2f7d4b47a732665`. The local verification receipt SHA-256 was `d1f749229ca8423ac30b3e622d50746d67c0a00852ccb9affc58d13e52532c5c`.

At the same SHA all two daemon finalization jobs and all six candidate handoff, prior regression and Pyright jobs succeeded. These figures describe GitHub job conclusions. [Daemon finalization](https://github.com/SmuklyLew/jazn_latka/actions/runs/48115988387) · [Candidate handoff and Pyright](https://github.com/SmuklyLew/jazn_latka/actions/runs/48115988388)

Verified restart, interruption during phase-2 and formal CP10 acceptance remain pending at this source.
