# Jaźń — decyzje i rozbieżności

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Propozycje i istniejące granice; nie autoryzacja zmiany kontraktu. Zachowujemy oryginały nawet przy konflikcie, zależny kod BLOCKED do uzgodnienia.
| ID | Problem | Rozwiązanie / status |
|---|---|---|
| MAL-ADR01 | wspólne plany | kierunek operatora: pod v127.30.20, brak nowego numeru SYSTEMU |
| MAL-ADR02 | MRS §9.3 memory_resonance w appraisal vs v2 §5 | pre-memory appraisal nie zawiera retrieval-derived resonance; po MemoryUseGate, overlay do potwierdzenia |
| MAL-ADR03 | MRS §9.5 wieloiteracyjna pętla vs v2 §15/25 | one-pass lub OFF; brak rekurencji w turze; konflikt zapisany |
| MAL-ADR04 | MRS v0.1/v0.2 vs kanoniczne v2 | v2 plan implementacji; zachować legacy jako źródło i uzgodnić mapowanie skal/schema |
| MAL-ADR05 | wiele writerów, EventBus | jedna EmotionEngine/AffectiveStateIntegrator/AffectiveStateV2; role legacy jawne, actual graph NOT_RUN |
| MAL-ADR06 | MRS przed/po CP7 | minimalne naprawy gate-blocking i obowiązkowe D/F przed lub w CP7; rozszerzenia A1–A7, SYS-16 E osobno |
| MAL-ADR07 | LocalHash, MemPalace, BDH | porównać, nie kopiować kodu i nie tworzyć drugiego silnika |
| MAL-ADR08 | SYSTEM/MEM/PEP440 | oddzielne osie, dokładny build identity; format dystrybucji do decyzji |
| MAL-ADR09 | research training vs SYS-08 M | model advisory, osobne zgody, frozen baseline, brak automatycznej promocji |
| MAL-ADR10 | historyczna nazwa Affect A0–A7 vs źródło | używać E0–E3, M0/A4, M1, M2/A5, M3/A6, M4/A7 i acceptance; inne namespace niż A1–A7 wydania |
| MAL-ADR11 | remote-only/hybrid J-012/SYS-02 | OPEN poza tym zakresem; nie zmieniać polityki |
| MAL-ADR12 | #487/#488/#489 i rejestry | oryginały + pakiet koordynacyjny, parent DEV register nadal authority; review przed merge |
| MAL-ADR13 | progi i parametry | zachować obowiązujące, nowe pre-register po baseline i przed tuningiem; liczby badawcze nie są konfiguracją |
| MAL-ADR14 | historyczny afekt vs bieżący stan | source_only przy braku linkage; import nie ustawia current affect |

Każde rozstrzygnięcie: operator, data, source SHA, wpływ na wymagania/testy, migrację/rollback i uzasadnienie. Korekty append-only. Bez decyzji pozostawić OPEN, nie nadpisywać parent DAG.

## Uzupełnienie audytu — 2026-12-12
MAL-ADR15 (PROPOSED): doprecyzowanie T-A08 oznacza kontrolę odrzucenia drugiej aktywacji/rezonansu i braku drugiego retrieval w tej samej turze; źródłowy scenariusz i cooldown zachować. MAL-ADR16 (PROPOSED): wspólny handoff SYSTEM/MEM, status PENDING dopóki rzeczywiste wpisy obu kanonicznych rejestrów nie zostaną zsynchronizowane; nie zmieniać przypiętego DEV w trakcie CP10. MAL-ADR17 (PROPOSED): jeden draft PR MAL obejmuje identyczne pliki #489 i research; #487/#488 osobne nadrzędne rozliczenie, zachować ich historię i RED, bez automatycznego zamykania. [Audyt](AUDIT_REPORT_20261212.md).

## Dalsze doprecyzowanie 2026-12-12
MAL-ADR18 (PROPOSED): jeden graf 65 relacji SYS/MAL, dwa widoki, klasy i gate parent bez zmian; różnice z poprzednich map rozliczone, nie są nowymi normami. MAL-ADR19 (OPEN): rozstrzygnąć granicę A5 vs M3/A6 i M4/A7, bez zaliczenia A5 na podstawie SHADOW ani odroczenia obowiązkowego efektu. MAL-ADR20 (PROPOSED): prawa kod/dane/wagi osobno, żadna pozycja z rejestru nie oznacza zgody na użycie. M-B5 aktywne A/B tylko po zatwierdzeniu, nie utożsamiać SHADOW z dowodem funkcjonalnym.
