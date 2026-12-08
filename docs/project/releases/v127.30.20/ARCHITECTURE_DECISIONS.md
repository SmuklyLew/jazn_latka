# Rejestr decyzji architektonicznych (DOC-007)

Decyzje poniżej określają ograniczenia i procedurę wyboru. Status CONTRACT = zachowane wymaganie; PROPOSED = kandydat, nie pozwolenie na zmianę produkcji; OPEN = wymaga dowodu/akceptacji przed implementacją zależną. Każdy ADR po rozstrzygnięciu ma SHA źródłowe, alternatywy, konsekwencje, model awarii, migrację/rollback, testy, status i review. Nie nadpisywać odrzuconych ADR.

## ADR-001 — jeden właściciel lifecycle (CONTRACT)
main.py control plane, run.py starter, CLI usługi; Studio/host/MCP klient. Alternatywny in-process daemon odrzucony. Test SYS-01/02/03; brak modelu nie zastępuje runtime i nie uruchamia drugiego.

## ADR-002 — integralność generacji indeksów (PROPOSED)
Preferowane kryterium: pojedyncza transakcja dla współlokowanych tabel w jednej bazie, jeżeli istniejące schema/ownership pozwalają na bezpieczną migrację. Jeżeli obecna architektura wymaga osobnych plików, kandydat: immutable kompletna generacja staging + atomowo publikowany wskaźnik po wszystkich durable zapisach; reader przypięty do generacji; wskaźnik nie zastępuje niezależnego rejestru authority/epoch. Nie wymuszać połączenia baz kosztem provenance. SQLite WAL nie gwarantuje atomowości zestawu ATTACH; dwa niezależne COMMIT odrzucone. Wybór końcowy po CP5-B0: zidentyfikować obecny registry, lock order, czytających/mutatory, docelowy filesystem i koszty; wykonać syntetyczne awarie przed/po commit/publish, concurrent reader, corrupt manifest i stale index. Rollback do poprzedniej kompletnej dozwolonej generacji bez cofnięcia independent witness; jeśli nieudowodnione, BLOCKED. Źródła R05/R06.

## ADR-003 — autoryzacja efektów (CONTRACT)
Rejestr dozwolonych operacji i executor binding, scope/principal/args/request, niezależnie od LLM; fail-closed unknown. Nie opierać decyzji na nazwie narzędzia lub deklaracji read-only. AUD-006 wymaga rzeczywistej osiągalności; nie wprowadzać drugiego gate. R03/R04.

## ADR-004 — accepted settlement i projekcje (CONTRACT)
Autorytatywny zapis tury immutable; projekcja pochodna. Niepewność po COMMIT/rename → reconciliation tego samego requestu, nie replay. Historyczne formaty weryfikować według oryginalnego schematu; brak hash/lineage nie jest zgodnością. Testy tamper, lost ACK, retry, crash, concurrency, foreign principal. R10/R11.

## ADR-005 — semantyczny provider (OPEN)
Hash i FTS pozostają baseline; wyuczony lokalny embedding nie oznacza treningu wag Jaźni. Kandydat wybierany po licencji, model revision, polskim recall, privacy, RAM/VRAM, latencji i powtarzalności na zamrożonym zbiorze. Brak sieci domyślnie. Rollback provider/model/generation jako komplet, nigdy mieszanie wymiarów i hashy. R14/R15/R22/R23. Nie pobierać modelu przed zgodą.

## ADR-006 — autonomia i głos (OPEN)
Autonomia należy do canonical daemon (SYS-09); scheduler nie przyznaje uprawnień; reużywać istniejące mechanizmy po mapie wywołań. Native audio SYS-14 O zgodnie z decyzją operatora 2026-12-02; SYS-13 M. Host voice nie jest native; brak native capability raportować jawnie, włączona wymaga testów. Żadne nowo zdefiniowane progi nie dowodzą świadomości.

## ADR-007 — konfiguracja i migracja (CONTRACT)
A user-managed bez instalacji, B kontrolowane dodatki, C jawna polityka full-auto; wybrany interpreter i provenance. Ordinary remote-only w repo, operator świadomie rozlicza ustawienia hosta. Nie zmieniać konta ani konfiguracji bez osobnej autoryzacji. Zob. COMPATIBILITY_AND_MIGRATION.md.

## ADR-008 — dowody i audyt (CONTRACT)
Jedna ścieżka RunStore/TPA i kanoniczne evidence. Artefakt z SHA/test/environment, redakcja, immutable snapshot; odróżnienie dowodu integralności od autentyczności. Nie wynajdywać nowych mechanizmów persistence tylko na potrzeby raportu. Przy braku executora lub niepełnym grafie UNKNOWN/NOT_RUN.

Decyzja SYS-14 zapisana w [T00_OPERATOR_DECISIONS_20261202.md](T00_OPERATOR_DECISIONS_20261202.md). Pozostałe zagadnienia ADR-006 nie są automatycznie rozstrzygnięte ani wdrożone.

## ADR-009 — oddzielna historia dokumentacji (CONTRACT, decyzja operatora 2026-12-08)

Dokumentacja powstaje na docs/* z aktualnego MASTER i jest scalana niezależnie przez zweryfikowany docs-only PR; niedokończony SYSTEM pozostaje na fix/wip/update. Odrzucono mechaniczne scalanie całych gałęzi rozwojowych w celu aktualizacji dokumentów. Zachować źródłowe SHA, historię, test evidence i niezależny odbiór kodu. Zob. [CONSOLIDATION_STATUS](CONSOLIDATION_STATUS.md). Rollback dokumentacji przez zweryfikowany revert docs-only; żadnego rollback MEMORY, force-push ani zmiany wersji.

## ADR-010 — historyczna finalizacja i aktualny właściciel recovery (CANDIDATE_EVIDENCE, .90)

Autor accepted binding pozostaje pierwotnym wykonawcą tury; aktualny właściciel runtime jest odrębną rolą uprawnioną jedynie do zgodnego odczytu po autoryzacji recovery. Nie usuwać kontroli bindingu i nie przepisywać tożsamości autora, nie przekazywać phase-2. .89 RED przy drugim restarcie i .90 lokalne GREEN 26 + 2 opisano w [rejestrze postępu](IMPLEMENTATION_PROGRESS.md). Zakres CP10 i pełna macierz bezpieczeństwa pozostają PENDING. ADR-007/SYS-02/J-012: rozbieżność remote-only/hybrid pozostaje OPEN do odrębnej decyzji i live testów.
