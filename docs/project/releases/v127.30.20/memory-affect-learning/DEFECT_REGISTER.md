# Jaźń — blokady, ryzyka i rozbieżności

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

| ID | Status | Dowód / konsekwencja | Następny krok |
|---|---|---|---|
| MAL-B01 | BLOCKED | CP10 PENDING, .88–.90 nieuzgodnione | 2B.3, checkpoint, integracja |
| MAL-B02 | BLOCKED | MASTER bez parent releases/ i DEVELOPMENT_CONTINUITY; #487/#488 otwarte | odbiór i wymagane checks |
| MAL-B03 | OPEN | MRS vs Affect v2 resonance/iteracje/v0.2 | ADR02–04 przed kodem |
| MAL-B04 | RED historyczny | #489 run 48903581153, Ubuntu 2× failure Set up Python, Windows 2× success; szczegół UNKNOWN | logi na właściwym SHA, nie osłabiać CI |
| MAL-B05 | BLOCKED przed merge | kanoniczna metadata sync i required CI jeszcze NOT_RUN | autoryzowany executor, generator i idempotencja |
| MAL-B06 | UNKNOWN | local worktree, checkpoint, GPU, MEMORY, runtime, usage | zweryfikować przed wykonaniem |
| MAL-B07 | NOT_RUN | 105 source IDs, brak kompletnego executable mapping | rozliczyć z parent i zamrozić |
| MAL-B08 | NOT_RUN | full current affect writer graph i ablation | E0/E1+ właściwy gate |
| MAL-B09 | NOT_RUN | licencje, progi, performance, trening | preflight i zgoda |
| MAL-B10 | OPEN | #489 nakłada 3 pliki na konsolidację | uzgodnić kolejność PR |
| MAL-B11 | OPEN poza zakresem | J-012/SYS-02 remote-only/hybrid | osobna decyzja i live proof |

Nie klasyfikować blokady dokumentacyjnej jako awarii runtime. Parent defektów nie zamykać na podstawie tego rejestru.

## 2026-12-12 — wynik ponownego audytu
| ID | Status | Działanie |
|---|---|---|
| MAL-B12 | PARTIAL | SYS-02 jawnie uzupełniony w mapie; J-012 nierozwiązany, bez zmiany polityki |
| MAL-B13 | OPEN | 6/6 blobów #488 różni się od DEV; odrębne uzgodnienie |
| MAL-B14 | OPEN | #487 2 failures, #488 4 failures, #489 1 failure; wymagane bieżące checks, szczegółowe przyczyny do odczytu |
| MAL-B15 | PENDING | dwustronny handoff zapisany jako kandydat; synchronizacja aktywnych DEV/MEM nie wykonana |
| MAL-B16 | BLOCKED | required checks protection HTTP 403; brak pełnego lokalnego canonical metadata sync |
| MAL-B17 | OPEN | atomowe mapping executable, fixture/oracle, progi i inherited T00 niezamrożone |
Właściwe dowody i ograniczenia: [AUDIT_REPORT](AUDIT_REPORT_20261212.md).

## 2026-12-12 — audyt relacji
| ID | Status | Działanie |
|---|---|---|
| MAL-B18 | DOCS_STATIC_CANDIDATE | 17 niesymetrycznych relacji rozliczono do wspólnego grafu 65; sprawdzić readback/odbiór |
| MAL-B19 | PARTIAL | 105 indywidualnych mapowań planowanych; executable binding, progi i inherited T00 OPEN |
| MAL-B22 | OPEN | A5 vs M3/A6 i M4/A7, nie zaliczać SHADOW jako efektu |

## 2026-12-12 — literatura i prawa
| ID | Status | Działanie |
|---|---|---|
| MAL-B20 | PARTIAL | 128 URL zinwentaryzowano; pełne teksty i pozostałe inherited źródła nieukończone |
| MAL-B21 | BLOCKED | 22 pozycji licencji, brak artifact clearance i zgody; konflikt GoEmotions, ograniczenia NC/SA i custom terms |
MAL-B09 nie zamknięty. [Audyt](LITERATURE_AUDIT.md), [rejestr](LICENSE_REGISTER.md).

### Uzupełnienie readback
Pierwszy odczyt 65/65 relacji i 105/105 przypadków w grafie, lecz parser widoku odczytał dodatkowy EXP-02 z tabeli kontroli; rozróżniono oznaczenie pomocnicze. MAL-B18 wymaga końcowego readback i odbioru. MAL-B20: 43 inherited URL wciąż nieponowione, 0 bez przypisania w bezpośredniej bibliografii. MAL-B21 nadal BLOCKED; prawa konkretnego artefaktu niezweryfikowane. CI starego SHA pozostaje historyczny.
