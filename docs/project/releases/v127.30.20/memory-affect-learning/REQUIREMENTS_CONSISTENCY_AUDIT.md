# Audyt spójności wymagań — 2026-12-12

**DOCS_CANDIDATE.** Audytowany HEAD `21809849276132d367116c702241b9573785fcc3`, parent DEV `09426375c3a8005193bfa910990134fa7c7f65e9`, RELEASE_SCOPE blob `389e712f57831c1a227a03bda3f7d426f118858c`. Nie zmieniono klas, treści źródłowych SYS/MAL, bramek ani zgód. Metoda: porównanie dwóch zbiorów par, zachowanie sumy, jawna interpretacja różnic, wygenerowanie obydwu widoków z jednego modelu. Inspiracja: [NASA SWE-052](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695427/SWE-052%2B-%2BBidirectional%2BTraceability), nie certyfikacja NASA.

| Kontrola | Przed | Po (statyczny kandydat) |
|---|---|---|
| Forward | 51 par | 65 par |
| Reverse | 62 par | 65 par |
| Niesymetryczne | 17 (3 tylko forward, 14 tylko reverse) | 0 oczekiwanych |
| SYS / MAL | 16 / 26 | 16 / 26 |
| Źródłowe przypadki | 105, mapowanie grupowe | 105 indywidualnych planowanych powiązań |
| Etapy MRS | 14 | 14, bez zmiany |
| MAL bez dedykowanego case w 105 | nie rozróżniono | R26: parent-only SYS-15 |

## Wszystkie 17 rozbieżności
| SYS | MAL | Poprzednio tylko | Uzasadnienie zachowania |
|---|---|---|---|
| SYS-01 | MAL-R07 | reverse | Realny JSS/SYSTEM musi wykazać niezależny daemon. |
| SYS-01 | MAL-R14 | reverse | Writer stanu nie zastępuje lifecycle. |
| SYS-01 | MAL-R22 | reverse | Studios są klientami canonical services. |
| SYS-01 | MAL-R24 | reverse | Ciągłość planu weryfikuje zachowanie jednej authority. |
| SYS-02 | MAL-R26 | reverse | Opcjonalny provider nie obchodzi autoryzacji ingress. |
| SYS-03 | MAL-R17 | reverse | Regulacja podlega granicy accepted turn. |
| SYS-03 | MAL-R21 | reverse | Autoryzacja skutku chroni jednorazową finalizację. |
| SYS-03 | MAL-R24 | reverse | Continuity obejmuje request/turn/trace i brak replay. |
| SYS-04 | MAL-R01 | forward | Trwały lifecycle i zaakceptowany stan wymagają granicy trwałości, nie drugiej authority MEMORY. |
| SYS-05 | MAL-R03 | reverse | Provenance i owner są potrzebne do izolacji. |
| SYS-06 | MAL-R03 | forward | Autorstwo, korekty i lineage są warunkiem recall. |
| SYS-07 | MAL-R13 | reverse | Appraisal zależy od interpretacji języka; nie dowodzi reasoning. |
| SYS-09 | MAL-R17 | reverse | Regulacja ogranicza działania autonomiczne, nie nadaje uprawnień. |
| SYS-09 | MAL-R21 | reverse | Autonomiczny skutek wymaga kontroli uprawnień. |
| SYS-12 | MAL-R07 | forward | Odbiory D/F wspierają pełny test integracji i migracji. |
| SYS-12 | MAL-R24 | reverse | Zintegrowane dowody i rejestr są częścią odbioru. |
| SYS-15 | MAL-R21 | reverse | Włączona opcjonalna capability podlega pełnemu security. |

## Pozostałe granice
- MRS-P10/P11 i Affect v2: parent A5 wymaga funkcjonalności; M3/A6 oraz M4/A7 z planu Affect to późniejsze etykiety, nie zgoda na przeniesienie obowiązkowego A5. Granica pomiaru A5 vs późniejsze rozszerzenie wymaga ADR02–04 i uzgodnienia źródeł. Nie oznaczać A5 PASS na podstawie SHADOW. Nie dodawać nowego gate ani cyklu.
- MRS-P08 D/F CP7 i T00-D/E: syntetyczny baseline, definicje i kryteria zamrozić według nadrzędnych poprzedników; eksperymenty post-CP7 nie mogą warunkować wstecz wcześniejszego freeze. Nie zamrażać progów z literatury ani stroić na holdout.
- J-012/SYS-02 OPEN; CP10 PENDING; MEM-P00 PARTIAL; synchronizacja .88–.90 PENDING. Nie zmieniono routingu.
- Przypisanie executable case, EV, oracle, platformy, danych, progu i SHA pozostaje OPEN. Nie przypisywać PASS na podstawie grafu. T00 atomowy, graf writerów, required CI, metadata i operator pozostają niewykonane. Status implementacji NOT_RUN.
