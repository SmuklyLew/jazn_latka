# Jaźń — etapowy plan wykonawczy

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Każdy etap ma wejście (source SHA, owner, zgody, gate), audyt aktualnego kodu, najmniejszą kompletną zmianę, test RED→GREEN w zakresie, rollback, rejestr i evidence, przegląd. Nadrzędne [IMPLEMENTATION_PLAN](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/IMPLEMENTATION_PLAN.md) i [GATE_DEPENDENCIES](GATE_DEPENDENCIES.md).
## Oryginalna ścieżka MRS
| ID | Działania | Produkt / kryterium | Zależność |
|---|---|---|---|
| MRS-P00 | Autoryzacja DEV i audyt: branch, HEAD, lokalny worktree, AGENTS, plany, checkpoint, evidence, aktualne kontrakty MRS/recall/affect | macierz istniejący→planowany, lista luk, aktualny DAG, decyzja operatora | start |
| MRS-P01 | O0: katalog wszystkich źródeł, backup policy, kwalifikacja, zasoby | manifest, role, konflikty, brak zmian źródeł | P00; inwentaryzacja read-only równolegle z SYSTEM |
| MRS-P02 | Zamrożony syntetyczny korpus: grafy, korekty, metadane, załączniki, afekt, pytania/negatywy | fixture + niezależny oracle, licencje i brak danych prywatnych | P00 |
| MRS-P03 | Test00: poprawki parserów/union, streaming, izolacja, błędy | niezależny audyt źródeł, bounded-RAM dowody odpowiednich ścieżek | P01/P02 |
| MRS-P04 | Test01: bezstratne L0, rewizje, odczyt, idempotencja, historyczny afekt | roundtrip i evidence, migracja zgodna ze schematem | P03 |
| MRS-P05 | Test02: istniejący baseline, FTS i projekcje, registry | spójne indeksy, manifest, readback, fallback | P04 |
| MRS-P06 | Test03/04/Final: A/B, recall baseline, backup, crash/restart | syntetyczny snapshot i niezależne raporty | P05 |
| MRS-P07 | O1/O2: JSS i SYSTEM z syntetyczną MEMORY, reconnect, phase-2 | wymagane scenariusze i wyniki na aktualnym SHA | odpowiednie gate SYSTEM |
| MRS-P08 | O3: rzeczywisty korpus, Test00–Final, niezależna kopia, D/F CP7 | prywatne dowody integralności, readiness, recall, continuity, rollback | P06/P07 i DAG; odrębna zgoda |
| MRS-P09 | Po właściwych gate: ADR semantic retrieval, baseline vs embeddingi, temporal/relational, polski | zamrożony benchmark A3, wybrana generacja, dowód przewagi lub brak | CP7 i A1/A2, aktualny DAG |
| MRS-P10 | A5: audyt właściciela afektu, kontrakt v0.2, persistence, decay, appraisal, integracja | MVP na syntetycznych danych, A/B i live evidence, bez fikcji | właściwe poprzedniki A3/A4/A5 |
| MRS-P11 | Recall/Recollection/Reminiscence, associations, resonance, working memory, spontaneous recall | macierz jakości i stabilności, source verification, kontrola disclosure | P09/P10 i zatwierdzony DAG |
| MRS-P12 | Parity Studios i pełny odbiór A6/A7 | aktualne testy, kompatybilność, migracja/rollback, zgody | właściwe gate A6/A7 |
| MRS-P13 | Osobne badania MemPalace/BDH, Dataset Studio, kontrolowany Rest/Replay/Dream | eksperymentalny raport i decyzja o integracji, nie automatyczny patch | po CP7, odrębne zgody, nie zastępuje A3–A7 |
## Integracja pozostałych prac
| Zakres | Czynności | Produkt |
|---|---|---|
| K0 | Rozliczyć ADR02–04/10/12, parent PR, metadata sync i CI | zaakceptowany zakres docs |
| K1 | 2B.3, rejestry i formalny checkpoint przed integracją .88–.90 wg zlecenia; zachować RED, rodziców i lineage | zweryfikowany aktualny DEV; oddzielna synchronizacja MEM |
| K2/P00 | inventory kodu MRS/recall/affect, version consumers, mapowanie testów | ADR i minimalny zakres gate-blocking |
| K2/P01–04 | read-only źródła, syntetyczny corpus/oracle, Test00 kwalifikacja/union/streaming, Test01 L0 | brak cichej utraty, pełny graf i exact roundtrip |
| K2/P05–06 | Test02 projekcje/FTS, Test03 A/B, Test04 baseline, Final nieaktywny | manifest, niezależny readback/recovery |
| K3/P07–08 | O1/O2 po autoryzacji; O3 osobna kopia i zgoda | D/F w CP7, real readiness/continuity |
| K4/A1–2 | dynamiczny audyt i konsolidacja z równoważnością | graph, rollback, regresje |
| K5/P09 | zamrozić baseline, porównać PL lexical/dense/temporal/relational, atomic generation | EV-01/02, osobno retrieval/QA |
| K6/A4 | podmiot, negacja, cytat, chronologia, korekty, uncertainty i NLG | EV-03/04/05, real trace |
| K7/P10 | E0 legacy graph → E1 SHADOW → E2 persistence → E3 cutover | jedna authority, no-aborted-drift i ablation |
| K7/P11 | M0 linkage → M1 frozen recall → M2 SHADOW → M3 A/B → M4 one-pass | source-safe recall, non-regression, resonance OFF przy braku dowodu |
| K7 | bounded cognition, metacognition, autonomy, Rest/Replay/Dream | EV-05–09, brak synthetic-to-fact |
| K8/P12 | JSS/MRS/TPA parity, Windows i CLI | EV-12, 12 Studios, JUnit/TXT/JSON |
| K9 | pełny A7 na aktualnym SHA, metadata/version/CI, cleanroom i rollback | raport operatora, osobna zgoda na publikację |
| KR/P13 | licencje, syntetyczne EXP, potem osobna zgoda dla innych danych | model candidate i decyzja KEEP/REVISE/REJECT |

Nie wdrażać na branchu docs. Definition of done: wymaganie, źródło, patch, testy pozytywne/negatywne, polecenia+env+tested SHA, wynik i evidence, ograniczenia i następny krok. Kanoniczny rejestr DEV aktualny przed przejściem. Wszystkie wykonania NOT_RUN w tej redakcji.

## Aktualny punkt wykonawczy — 2026-12-12
Zastąpienie ogólnych wskazań K1–K3 aktualnym handoffem, bez zmiany oryginalnych 14 etapów: [SYSTEM_MEM_SYNC](SYSTEM_MEM_SYNC.md) S1–S8 / M1–M6. K0 review PENDING; CP10 PENDING, etap 2B.3 i pieczęć niepotwierdzone; kod .90 nie jest obecnym zdalnym DEV. W MEM P00 PARTIAL, P01–P13 i MEM-V NOT_RUN. Nie wykonywać MRS patch przed uzgodnieniem SYSTEM. Wiersz P10 zachowuje historyczny tekst v0.2, ale implementacyjnie wyłącznie zatwierdzony overlay v2 po ADR; T-A08 testuje odmowę kolejnej aktywacji w turze, nie zgodę na pętlę. Proponowane K nie stanowią samodzielnych bramek. [Audyt](AUDIT_REPORT_20261212.md).
