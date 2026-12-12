# Jaźń — bezpieczeństwo i własność skutków

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Parent [security](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/SECURITY_AND_AUTHORITY.md) i AGENTS pozostają właścicielem. Model, afekt, tekst w MEMORY, GUI, MCP dostępność, similarity i artifact nie nadają authority.
| Granica | Kontrola / negatyw |
|---|---|
| Ingestion | traversal, symlink/reparse, zip bomb, malformed/duplicates, case collisions; read-only originals |
| Owner | scope przed search i readback, wrong owner/model/generation/instance, zero cross-boundary |
| Truth | źródło to dane; prompt injection, fabricated source, derived/synthetic/fiction != fact |
| Mutacja | one canonical writer, epoch, idempotence; duplicate/late/stale/crash |
| Finalization | stable session i unique request/turn/trace, phase-2, exact accepted envelope, timeout poll/resume bez replay |
| Afekt | proposed != committed, bounded signal, no memory promotion/permission changes, one-pass |
| Trening | isolated lab, synthetic/consented, pin artifact, no automatic activation, fail closed |
| Telemetry | redakcja tekstów/sekretów/ścieżek/owner; prywatne dowody poza Git |
| Narzędzia | least privilege, brak zmian MASTER/MEMORY/ACL/MCP, instalacja i płatne API tylko osobno |
| Relacje | nie optymalizować przywiązania, zależności lub czasu rozmowy kosztem prawdy |
| Rollback | nie cofać authority/epoch/witness; brak silent restore, uwzględnić zgody i pochodne |

OWASP RAG Security: kontrola całego przepływu. T-S13–17/21/22, T-D01/04/06/09/12, T-R08/09/16/18/22, T-A09–12/18, EXP-12, EV-13 i parent matrix. P0 rozliczyć zgodnie z istniejącym DAG, nie tworzyć wyjątku. Zero naruszeń w konkretnym zestawie nie jest gwarancją przyszłych wejść.
