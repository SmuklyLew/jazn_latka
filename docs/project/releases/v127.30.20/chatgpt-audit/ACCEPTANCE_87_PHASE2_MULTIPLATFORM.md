# CP10 .87 - Multiplatform phase-2 acceptance

Status: PHYSICAL V3 ACCEPTED.
Full CP10: PENDING.

Accepted source: `8cc4e565ca568abe4786ace1591da5f5a4dcacb1`
V3 SHA-256: `bbec99a063c86ce035012f24e60699557a7cfe95a5eef9f0ad0d70792b88d899`
Local verification receipt SHA-256: `58c71f796c91fbe2f2fe845616538e0eaf70e449d9c548c0a2448cb390ce98a8`

## Accepted evidence

Windows LOCAL: 1/1, 260.73 seconds.
Windows CI: 1/1, 231.77 seconds.
Ubuntu CI: 1/1, 33.71 seconds.
Regression: 198/198 on each OS.
Both Pyright jobs succeeded.

Run 48092679889: physical V3 GREEN.
Run 48092679447: regression and Pyright GREEN.

The operator independently verified eight original ZIP
archives, including size, SHA-256, CRC, JUnit and
structured physical witnesses.

| Run | Artifact | OS | Kind | SHA-256 |
|---|---|---|---|---|
| 48092679889 | 16180464936 | windows | green | 4f8843e5190622df8292f98f4c6e76ca36dbded95bf0866db7d5ec86ea7455b8 |
| 48092679889 | 16181068686 | ubuntu | green | 91e6fba3c148a59d38e2d74cda7d124c84e757c599eb1f8b80546c66a977931b |
| 48092679498 | 16183421720 | windows | red | 542848212ac4ed9e6fd0e3e9a4b5dcca4eab164bdedf42eae3bd3a0b5ffed5d4 |
| 48092679498 | 16182752211 | ubuntu | red | 86c105676c5adb30dbdcd17bcc54dcca7fecfb3a12c7e14ecdde468a501a17d6 |
| 48054875652 | 16165483861 | windows | red | b238644b4f074c9905374a86e6b3b57d69ddba7260fc5662de8bbbbb95ae6b68 |
| 48054875652 | 16165630639 | ubuntu | red | 0b2440a289f7fec7b2665b7f49275078803963bb5f1b1a6af29a6a28678a9d37 |
| 48057453895 | 16166411873 | windows | wire | c5ba7811d1cfdb9a9b8829a972bb7b8fbe990eaa983d0654473893d902dbbbf9 |
| 48057453895 | 16165893663 | ubuntu | wire | f5060bb78b89b860f611776589e7915400899d474c441f9c85ff548f0b34d556 |

## Historical failure disposition

Runs 48054875652 and 48092679498 remain RED.
Their historical physical test failed with
committed_host_request_missing.

Wire diagnostic run 48057453895 confirmed a malformed
MessageEnvelope, regeneration request, one POST and
a pending durable request on both platforms.

V3 constructs the canonical envelope and reads the
canonical isolated MEMORY ledger paths. It confirms
durable acceptance, two exact recoveries, one assistant
projection, one event and verified daemon shutdown.

The original workflow is preserved byte for byte at:
`docs/project/releases/v127.30.20/chatgpt-audit/history/wip-cp10-daemon-finalization-8cc4e565.yml`
Original Git blob: `2f1427fcf4721420f935aa86e38880e3851606c8`

Historical tests and diagnostics are unchanged.
The active gate retains the four release-binding tests
and runs V3 as its physical successor.
Historical failures are not reclassified as passing tests.

## Limitations and remaining scope

This acceptance does not prove daemon crash recovery
across process restart or power-loss durability.
The active replacement gate requires a fresh CI run.
Cross-instance authorization, physical crash boundaries,
shared shutdown deadline, metadata synchronization and
full canonical CP10 acceptance remain pending.

No SYSTEM runtime source, production MEMORY, or
deployment configuration changed.
