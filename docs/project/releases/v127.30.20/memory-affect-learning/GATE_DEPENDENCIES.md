# Jaźń — bramki i zależności

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Nadrzędny [DAG](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/GATE_DEPENDENCIES.md) pozostaje dokładnie obowiązujący: T00-A→B→C→D→E; CP5-B0→CP5-A→CP5-B→CP5-C→ST05-CLOSE→CP6→CP7→A1→A2→A3→A4→A5→A6→A7. Zachować szczegółowe warunki i wyjątek P0 z oryginału; CP10 i F01–08/F01-D.4 to istniejące bramki Stage05, nie nowe CP.
| Punkt koordynacyjny (nie gate) | Wejście | Wyjście |
|---|---|---|
| K0 Dokumenty | bieżące źródła | review, metadata sync, required checks, konflikty PR rozliczone |
| K1 Stabilizacja | 2B.3, checkpoint, integracja .88–.90 i pozostałe CP10 | aktualny DEV i zweryfikowany punkt synchronizacji MEM; nie zakłada PASS |
| K2 MRS baseline | autoryzowany MEM/DEV, P00; P01/P02 | P03–06, niezależny syntetyczny baseline, minimalne gate-blocking fixes |
| K3 Odbiór | P06/P07, właściwy DAG, prywatna zgoda osobno | P08 i wymagane D/F w CP7, optional core != D PASS |
| K4 Audyt/konsolidacja | CP7, A1/A2 | równoważność, rollback i gotowość A3 |
| K5 Semantyka | A3, P09, frozen baseline | M-B0…M-B3, EV-01/02 |
| K6 NLP | A4 po A3 | EV-03/04, NLG-V; polskie appraisal evidence przed E1 |
| K7 Afekt/poznanie | A5 po A4, P10/P11 | E0–E3, M0/M1→M2→M3→M4, EV-05–09 |
| K8 Studios | A6 po A5 | 12 Studios parity, P12 |
| K9 Finalny kandydat | A7 po A6 | pełna aktualna macierz, rollback i operator |
| KR Research | post-CP7, odpowiedni frozen baseline i zgody | P13/EXP, KEEP/REVISE/REJECT; nie zastępuje M |

E0 może być read-only wcześniej. E1 SHADOW po dowodzie NLP, E2 persistence, E3 cutover, M0 linkage bez rerank; M1 frozen Recall przed M2 SHADOW, M3 A/B, M4 one-pass. E/M/A etykiety źródłowej roadmapy Emotion Engine nie są tym samym co A1–A7 wydania. Ewentualna sprzeczność kolejności blokuje zależny etap do ADR; żadnych nowych obowiązkowych bramek. P01/P02 to możliwa równoległa analiza/syntetyczne przygotowanie, nie pozwolenie na patch MEM przed uzgodnieniem .90.

## Aktualizacja stanu i zakaz skrótu
K1: aktualny wspólny punkt [SYSTEM_MEM_SYNC](SYSTEM_MEM_SYNC.md), S1–S8. Formalny CP10 PENDING. Nie zamieniać "K1 → K2" na zgodę na implementację MRS; wymagane uzgodnienie .88–.90, formalny checkpoint, autoryzacja, aktualny DAG i MRS-P00. K3/D/F CP7 jest obowiązkowy w zakresie gate, K9/A7 ponownie na finalnym SHA. KR post-CP7, ale bez omijania poprzedników dla konkretnego eksperymentu, w tym M1 frozen baseline przed afektem i odrębnej zgody przed treningiem. Nie wnioskować, że cały T00/CP5/CP6 został zakończony. Wszystkie istniejące P0/Stage/F/OR/AUD/J/EV warunki w parent pozostają.

## Uściślenie spójności 2026-12-12
Nie utożsamiać sufiksów M3/A6 i M4/A7 z etapem wydania A5. A5 nie może otrzymać PASS za sam SHADOW; dokładna granica wymaganego efektu A5 i późniejszego rozszerzenia wymaga uzgodnienia ADR02–04 bez przesuwania parent obowiązków. T00-D/E: definicje, dane, licencje i freeze według parent; odrębne eksperymenty po CP7 nie mogą tworzyć cyklu ani warunkować wstecz wcześniejszych bramek. [Audyt](REQUIREMENTS_CONSISTENCY_AUDIT.md).
