# Jaźń — konsolidacja i replay

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Rest = ograniczone przetwarzanie w ramach istniejącego lifecycle; Replay = ponowne użycie zweryfikowanych źródeł, nie replay niepewnej tury; Dream = jawnie synthetic, nie fakt autobiograficzny; Reflection = derived hypothesis. Trening osobno offline, nie bezwarunkowy skutek idle.
1. Sprawdź authority/owner/permission, budżet, brak kolidującej mutacji.
2. Wybierz dopuszczone source IDs z zaakceptowanym lineage, korekty, retencję i zgody.
3. Konsoliduj odtwarzalne projekcje lub propozycje reflection, nie nadpisuj L0.
4. Jawny output domain, status i source refs. Canonical mutation tylko jeśli dopuszczona, idempotentne event ID; cancel/restart/stale owner fail closed.
5. Opcjonalny zbiór treningowy po odrębnej zgodzie, osobny split i odbiór artifact.

Porównać uniform/reservoir, balanced, error-based i bounded affect-salience replay przy tym samym budżecie; neutralne i starsze korekty reprezentowane. Intensywność nie jest prawdą. Nie udawać przeżyć offline. Testować cancel przed/po commit, duplicate, stale authority, rehydration, brak source, sen podobny do faktu, retention. EV-07/09, T-A17/18, EXP-08.
