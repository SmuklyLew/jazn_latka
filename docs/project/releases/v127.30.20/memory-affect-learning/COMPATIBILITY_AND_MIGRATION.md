# Jaźń — migracja, generacje, backup i rollback

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

1. Zweryfikować source/candidate SHA, schema, owner, zgody, raw backup i manifest poza aktywną MEMORY. SQLite Online Backup API umożliwia spójny snapshot pojedynczej bazy; kilka baz/generacji wymaga wspólnej kanonicznej granicy. Nie kopiować aktywnego .sqlite bez WAL.
2. Nowy target, nie nadpisanie jedynej kopii; schema→adapter→expected logical digest, counts, graph/author/time/exact spans. Nieznany format BLOCKED/REVIEW.
3. Test00–Final na izolowanej kopii, niezależny readback integrity/FK/FTS/provenance; nadal nieaktywny.
4. Atomowa publikacja kompletnej generacji existing registry, reader pin, no mixed generation. Awaria przed/po publish, ENOSPC, duplicate, stale owner i Windows locks; zachować poprzednią generację.
5. Attach/maintenance tylko osobna zgoda; pending finalizations i durable status. Nie stop/start, ręczny SQL/WAL lub marker edit jako obejście.
6. Rollback sprawdzony syntetycznie przed aktywacją: kompatybilna generacja zgodnie z authority; nie cofać witness/epoch i nie ponawiać niepewnego COMMIT. Model rollback osobno.
7. Mixed/legacy SYSTEM/MEM/schema/build, wheel/ZIP i version consumers wg MEM-V. Nowy model/dimension/revision → reindex z L0 jeśli pełne źródło. Nie edytować ręcznie release metadata.

Źródła: [parent compatibility](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/COMPATIBILITY_AND_MIGRATION.md), MRS §17, MEM versioning, SQLite Backup/WAL/FTS. Zmiana formatu wymaga ADR i negatywnych testów; wszystkie wykonania NOT_RUN.
