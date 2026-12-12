# Jaźń — ponowny audyt pakietu Memory, Affect & Learning

**2026-12-12.** Audyt odczytowy i korekta dokumentacyjna, nie certyfikacja zewnętrzna ani pełny audyt kodu. [Punkt wejścia](README.md) · [Stan SYSTEM/MEM](SYSTEM_MEM_SYNC.md).

## 1. Zakres i źródłowe refy
Audytowany kandydat `967227e130e2df9ca636434ab3b06e66aa070889`, baza `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; SYSTEM `09426375c3a8005193bfa910990134fa7c7f65e9`; MEM `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24`. Źródła MRS `03849efab1d8d0aac45d588bb11860ff4acd1983`; research `a94b24d6b3ef5b6f38f07377349d9480067d3b48`. Ponowny odczyt 30/30 plików pakietu i czterech źródłowych blobów. 20/20 przypiętych parent references odczytano na DEV. Porównanie 34 ścieżek względem MASTER: wyłącznie docs, 2918 dodanych, 0 usuniętych linii. JSON parsowalny; tabela Markdown w 28 plikach MD sprawdzona pod względem szerokości wierszy w rozpoznanych tabelach, wewnętrzne linki plikowe odczytane; nie jest to lokalny git diff --check ani pełny parser Markdown.

| Kontrola | Wynik |
|---|---|
| 4 źródłowe pliki | 4/4 zgodne blob SHA z SOURCE_INVENTORY |
| MRS-P00–13 | 14/14 identyczne pola wierszy z MRS |
| T-S/T-D/T-R/T-A, MEM-V, EXP | 105/105 zgodne ID i treści pól scenariuszy/kryteriów z 3 oryginałami (MEM-V powtórzony tekst, EXP połączenie baseline/metryk) |
| Traceability i evidence | 105/105 unikalnych ID w każdym rejestrze, nie dowód executable case |
| Parent dokumenty | 20/20 dostępne na przypiętym DEV; nie znaczy dostępne na MASTER |
| Przegląd bibliografii | 14/14 głównych źródeł MAL-S01–14: strona publikacji, abstrakt lub oficjalny standard; także 11 dodatkowych źródeł wskazanych w RESEARCH_SOURCES i PL-MTEB |
| Niezależna replikacja, licencje, full-text wszystkich oryginalnych publikacji | NOT_RUN; nie poświadczać wyników autorów jako własnych |
| Lokalny checkpoint, SYSTEM, MEMORY i trening | UNKNOWN/NOT_RUN |

## 2. Audyt semantyczny i poprawki
| ID | Ustalenie | Działanie |
|---|---|---|
| MAL-AUD01 | brak jawnego SYS-02 w lokalnej mapie zakresu | uzupełnić mapę R01/R21/R26 i reverse map, zachować remote-only zwykłej rozmowy według scope oraz otwarty J-012; nie zmieniać AGENTS/routingu |
| MAL-AUD02 | 105 ID zachowane, lecz mapowanie grupowe i brak executable binding | doprecyzować per-ID plan i testy w REQUIREMENTS_TRACEABILITY; freeze case IDs, fixture/oracle i progi nadal PENDING |
| MAL-AUD03 | MRS-P10 v0.2 i T-A08 limit pętli mogą być błędnie użyte jako uprawnienie do wielu rezonansów | oryginały bez zmian; jawny overlay: v2, one-pass/OFF, source eligibility i MemoryUseGate, test drugiej próby bez ponownego retrieval |
| MAL-AUD04 | stara etykieta aktualizacji nie oddziela fizycznego .90 od zdalnego .87 | SYSTEM_MEM_SYNC z dwoma rejestrami, not-run 2B.3, precondition synchronizacji MEM i status MRS-P00 PARTIAL |
| MAL-AUD05 | K punkty mogą wyglądać jak kolejny DAG; krótka lista nie rozlicza T00/P0/F | dodać nadrzędność pełnych poprzedników, niezależność CP7/A7, warunkowość KR i jawny zakaz implementacji na docs |
| MAL-AUD06 | research odróżnia wyniki autorów, ale odnośniki do polskiego benchmarku i techniczne warunki embed wymagają doprecyzowania | dodać PL-MTEB i jawne truncate=false/obsługę długości, bez wymogu konkretnego providera; testy dopiero na zamrożonym korpusie |
| MAL-AUD07 | manifest pakietu MASTER obejmuje zmieniony RESEARCH_EVIDENCE_BASE | metadata sync BLOCKED bez autoryzowanego generatora; nie edytować ręcznie; nie scalać |
| MAL-AUD08 | nie można potwierdzić listy required checks przez endpoint ochrony (HTTP 403) | w PR odczytać checks i uzyskać autorytatywną listę; nie utożsamiać wszystkich przebiegów z required; brak wymaganej kontroli blokuje odbiór |
| MAL-AUD09 | #488 wszystkie 6 plików ma inny blob niż DEV | osobne uzgodnienie operacyjne, nie przenosić AGENTS do MAL; nie nadpisywać nowszych wpisów |
| MAL-AUD10 | #489 dokładny podzbiór 3 plików już w MAL i na MEM; źródłowy research 1 plik już w MAL | jeden draft PR dla MAL, zachować gałęzie i historyczne CI; #489 nie scalać niezależnie bez rozliczenia supersession, operator decyduje o zamknięciu |
| MAL-AUD11 | nadrzędny #487 obejmuje 64 inne ścieżki; nowsze DEV ma m.in. NLG/continuity | #487 pozostaje odrębnym parent review, nie importować całej gałęzi ani jej starszych rejestrów; rozliczyć aktualny DEV przed publikacją |
| MAL-AUD12 | brak pełnej atomowej macierzy inherited parent i rzeczywistego code graph | nie oznaczać T00-A/E ani K0 PASS; podtrzymać pełny zakres nadrzędny, uzupełnić freeze przed implementacją |

## 3. Rozliczenie wcześniejszych PR i CI
| PR | HEAD | Zakres | Przebiegi pull_request dla tego SHA |
|---|---|---|---|
| #487 | e05f9ba443e7178e739986a96a04e25afeab2a11 | 64 pliki parent release; 0 wspólnych ścieżek z MAL | 5 success / 2 failure |
| #488 | a57044742e0fb349121b6da5bc94dd0bea89a325 | 6 plików AGENTS/continuity; 0 wspólnych ścieżek, 6/6 inne niż DEV | 5 success / 4 failure |
| #489 | 03849efab1d8d0aac45d588bb11860ff4acd1983 | 3/3 wspólne i identyczne bloby MRS | 6 success / 1 failure |
| MAL przed audytem | 967227e130e2df9ca636434ab3b06e66aa070889 | 34 docs-only | 0 push / 0 pull_request w poprzednim odczycie |

Dokładne historyczne ID failure: #487 48166421965 i 48166422039; #488 48215353271, 48215353122, 48215353117, 48215353139; #489 48903581153 (Ubuntu Set up Python, szczegółowa przyczyna UNKNOWN). Nie obchodzić CI, nie dziedziczyć PASS. Nie zamykać ani nie scalać PR #487–489 automatycznie. Jeden nowy draft PR MAL do MASTER reprezentuje kompletny zakres dwóch źródłowych gałęzi MAL/MRS; #487 i #488 pozostają warunkami koordynacji nadrzędnej, nie częścią zakresu nowego PR. W razie decyzji o scaleniu wcześniej #489, ponownie przeliczyć diff i odjąć identyczne ścieżki. Nadrzędne docs muszą zostać uzgodnione i opublikowane albo operator musi jawnie zaakceptować przypięte odwołania w okresie przejściowym.

## 4. Bramka publikacji
Oficjalne GitHub Docs: https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks oraz https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches . Kontrole na najnowszym SHA; jeżeli GitHub sprawdza test merge commit, wymagany ten SHA. Nie utożsamiać skipped/neutral z wykonaniem rzeczywistego testu projektu. Wymagania projektu i wymagane GitHub checks oba obowiązują.
Przed ready-for-review: rozliczyć parent PR, pełny zakres i spójność linków, canonical release_metadata_sync --write --json i idempotencję, git diff --check, aktualną bazę, aktualne CI i operatora. Brak uprawnień do branch protection lub brak generatora = jawna blokada. Draft PR może służyć odbiorowi i uruchomieniu istniejących checks, bez zgody na merge. Nie włączać auto-merge ani nie zmieniać workflow. Żadnych nowych funkcji lub wersji SYSTEMU.

## 5. Granica tego wyniku
Nie przeprowadzono pełnego atomowego audytu wszystkich odziedziczonych wymagań T00, pełnotekstowego audytu całej literatury, niezależnej reprodukcji ani testów wykonawczych. 105 ID to komplet trzech źródłowych tabel, nie komplet całego SYSTEMU. K0 pozostaje PENDING; publikacja i synchronizacja DEV/MEM wymagają odrębnych rzeczywistych kontroli i zapisów. 
