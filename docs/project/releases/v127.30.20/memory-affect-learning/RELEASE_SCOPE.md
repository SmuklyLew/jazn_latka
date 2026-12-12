# Jaźń — zakres i wymagania

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Klasy M/O/E/D/U nadal należą do [parent scope](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/RELEASE_SCOPE.md). Lokalne MAL-Rxx to identyfikatory koordynacyjne, nie nowe SYS. Nie zmieniamy klasy żadnego wymagania ani nie odraczamy obowiązków CP7/A7. 
| ID | Wymaganie | Parent |
|---|---|---|
| MAL-R01 | Jedna authority lifecycle, accepted finalization i stan; Studio klientem | SYS-01/02/03/04/10 |
| MAL-R02 | Katalog źródeł, bezpieczne archiwa, wierne bajty, graf i wersje | SYS-04/05, Stage08 |
| MAL-R03 | L0 z author/subject/time/lineage/domain, konflikty i korekty | SYS-04/06/07, D/Test04 |
| MAL-R04 | Idempotentny import, A/B, RAM/dysk i recovery | SYS-04/12 |
| MAL-R05 | Odtwarzalne projekcje i FTS/BM25 baseline | SYS-04/06 |
| MAL-R06 | Nieaktywny snapshot, backup/restore, atomowa publikacja | SYS-04/05/12 |
| MAL-R07 | JSS bez pamięci, SYSTEM syntetyczny, prywatny D/F | SYS-10/11/12, CP7 |
| MAL-R08 | SYSTEM/MEM/schema/build identity i kompatybilność | SYS-12 |
| MAL-R09 | Semantyka PL, lexical/dense/temporal/relational, pełna generacja | SYS-06 M, A3 |
| MAL-R10 | Recall, recollection, reminiscence, recognition, association | SYS-06/07/10 |
| MAL-R11 | Source eligibility, verification, score, truth, disclosure i abstention osobno | SYS-05/06/07 |
| MAL-R12 | NLP, reasoning, metacognition, NLG i model independence | SYS-07/10, A4 |
| MAL-R13 | Appraisal typed/evidence-aware, jedna authority afektu | SYS-08 M, A5 |
| MAL-R14 | Dynamika, proposed/committed, trace, recovery, idempotencja | SYS-03/04/08/10 |
| MAL-R15 | Afekt historyczny/pochodny/runtime, episode linkage | SYS-04/08 |
| MAL-R16 | Frozen Recall, SHADOW/A/B, one-pass resonance | SYS-06/08 |
| MAL-R17 | Bounded regulation, feeling, salience i ablation | SYS-08 |
| MAL-R18 | Rest/Replay/Dream z lineage, kontrola autonomii | SYS-08/09 |
| MAL-R19 | Dataset/zgody/licencje, oddzielny holdout, trening małych modeli | SYS-16 E |
| MAL-R20 | BDH, MemPalace, plasticity i continual learning jako eksperymenty | SYS-16 E |
| MAL-R21 | Owner, source, prompt injection, narzędzia, privacy | SYS-02/05 M |
| MAL-R22 | 12 Studios parity, JSS, TPA i trwałe dowody | SYS-11 M |
| MAL-R23 | Zasoby, mierzalna jakość, degradacja, rollback i regresja | SYS-12 |
| MAL-R24 | Ciągłość repo, inherited, dowody i operator | T00, CP7, A7 |
| MAL-R25 | Faktyczna modality, voice evidence i consent | SYS-13 M; SYS-14 O |
| MAL-R26 | Opcjonalne cloud/providery, brak wymuszonej usługi | SYS-15 O |

Wyłączone: patch .91, nowy numer SYSTEMU, wdrożenie, aktywacja MEMORY, zmiana polityki ingress, trening, instalacja, płatne API, zmiany ACL, merge. SYS-08 M nie oznacza obowiązkowego treningu wag; SYS-16 E nie zastępuje M. Naprawy MRS wymagane do obowiązkowego D/F nie mogą zostać przesunięte za CP7.

## Uzupełnienie audytu
SYS-02 M zachowany wprost: autoryzowany ingress, remote-only ordinary ChatGPT według nadrzędnego RELEASE_SCOPE, jawny operator_recovery, bez obowiązkowego płatnego API. J-012/SYS-02 pozostaje otwartą rozbieżnością z historycznym hybrid/adaptive ingress. Nie zmieniamy polityki runtime ani instrukcji hosta. R01/R21/R26 koordynują zakres; właściwe CP5-A, Stage09/10, CP7, A7 i negatywy pozostają obowiązujące. [Audyt](AUDIT_REPORT_20261212.md).
