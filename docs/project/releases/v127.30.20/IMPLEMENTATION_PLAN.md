# JAŹŃ v127.30.20 — plan implementacji i odbioru

## 0. Cel i granice
Kontynuacja v127.30.10 (bazowy 1bde4846a25535b35806568a9fc6ff5d71eec867) bez porzucania historii. Jeden trwały daemon, niezależny od LLM, interfejsu i transportu; jeden kanoniczny właściciel lifecycle, kontekstu, uprawnień, MEMORY, finalizacji i persistence. run.py cienki starter, main.py centralny control plane, latka_jazn/cli.py parser/usługi, Studio klient. Nie przepisywać systemu od zera ani nie dodawać konkurencyjnych właścicieli. Obowiązują oryginalny [plan 00–14](inherited/v127.30.10/IMPLEMENTATION_PLAN.md), [F01-D.4](inherited/v127.30.10/F01_D4_MUTATOR_AUDIT.md) i [granica public/private](inherited/v127.30.10/PUBLIC_PRIVATE_CONTEXT_BOUNDARY.md). 
Ordinary-chat remote-only według zatwierdzonej korekty projektu 2026-11-24: verified remote albo host_diagnostic; nie bootstrap lokalny, nie ZIP/Library ani handoff. Obserwowaną rozbieżność loadera hosta z tym kontraktem rejestrować, nie zmieniać ustawień hosta po cichu. Lokalny CLI/Ollama i jawny operator_recovery zachowują kanoniczne instalację i lifecycle. Brak płatnego API dla zwykłego chat-gpt i lokalnego trybu; brak automatycznej instalacji lub sieci prywatnej MEMORY.

## 1. Kolejność bramek i zależności
| Gate | Cel, zależności i warunek wyjścia |
|---|---|
| T00 | T00-A–E: rozliczenie, triage P0, zakres, protokół ewaluacji i akceptacja. Szczegóły wiążące: [GATE_DEPENDENCIES.md](GATE_DEPENDENCIES.md). |
| CP5-B0 | Najpierw odziedziczona kolejność P0 §9: independent registry, snapshot recovery, restore paths, mutators/locks, process interruption/recovery. Wyjątek tylko udokumentowane containment potwierdzonego AUD-006 za zgodą operatora. |
| CP5-A | Po CP5-B0 (chyba że autoryzowane containment) AUD-006: triage w T00-B, audyt rzeczywistych wywołujących, typed/registered operations, kontrola argumentów i wykonawcy. Następnie AUD-004/005: jawna autoryzacja/readiness, rozróżnienie alive/dead/unknown; audyt wszystkich mutatorów, cleanup/supervisor i blokad. Testy realnego procesu oraz niezgodnych dowodów. |
| CP5-B | Zachować kolejność P0 z §9 starego planu: independent MEMORY generation registry, durable snapshot recovery, wszystkie restore paths, mutatory i kolejność locków, awarie procesów i recovery. Włączyć AUD-001–003/014: pełna walidacja przed zapisem, spójna generacja tekst/wektor, FTS5 rebuild, jawny fallback. Dowód braku utraty poprzedniej generacji i braku nieuprawnionej aktywacji. |
| CP5-C | AUD-007–012: immutable terminal MCP, odróżnienie przejściowej awarii transportu, pełna integralność projekcji, brak obcinania lineage, ścisły typ lekcji, zgodność wszystkich ID głosu. Zachować kanoniczną autoryzację, idempotencję i recovery. |
| ST05-CLOSE | Rozliczyć F01–F08, F01-D.4 (wszystkie CP1–CP9), pozostałe Stage05 i realny izolowany Windows/Ollama wg odziedziczonej procedury. Przed Stage06 konieczne dowody odbiorowe i brak otwartego P0. Sam CP5-A/B/C PASS nie zamyka historycznego Stage 05. |
| CP6 | AUD-013/015/016; pełny graf wywołań, rozdzielenie aktywne/historyczne, realne benchmarki oraz wielokomponentowe testy. Nie deklarować Stage06 zaliczonego przed ST05-CLOSE. Wykonać oryginalne etapy 06–13 w kolejności ich kontraktów; Stage14 wyłącznie CP7. |
| CP7 | Zamknięcie zakresu stabilizacyjnego: pełne CI właściwego SHA, audyt zmian, integralność pakietu, powtórzenie odbioru operatorskiego OR-01–07, odbiory A–F starego planu. Jeżeli którekolwiek wymaganie BLOCKED, nie ogłaszać nawet zakończenia stabilizacji. CP7 nie oznacza finalnego v127.30.20. |
| A1 | Pogłębiony audyt osiągalności, zasobów, odpowiedzialności i realnego działania komponentów; korzystać z grafu CP6. |
| A2 | Konsolidacja zdublowanych implementacji po wykazaniu osiągalności i porównaniu kontraktów. Nie usuwać działającej ścieżki bez równoważności i rollback. |
| A3 | Semantyczna MEMORY, recall, relacje, korekty, chronologia, abstention i konsolidacja; benchmark przed/po i kontrola privacy. |
| A4 | NLP i reasoning: polskie dane kontrolne, porównanie zasobów, dowody przyczynowego wpływu, kalibracja niepewności. |
| A5 | Funkcje poznawcze: affect, refleksja, operational learning, rest/replay/dream, tożsamość/continuity i autonomię wg [AUTONOMY_CONTRACT.md](AUTONOMY_CONTRACT.md); oddzielić stan programu od twierdzeń o świadomości. |
| A6 | Pełna zgodność funkcjonalna 12 Studios; zachować legacy aż do rzeczywistej równoważności. |
| A7 | Systemowe E2E, długotrwałość, regresja, bezpieczna dystrybucja, odbiór operatorski i końcowy raport. |

P0 najpierw; prace nad nieinwazyjną analizą pozostałych gate mogą odbywać się bez nadawania im statusu PASS. Jeżeli blokada wymaga zmiany kolejności, udokumentować zależność i zgodę operatora. Nie rozszerzać P0 o niezweryfikowane hipotezy. A1–A7 stanowią dalszy obowiązkowy zakres pełnego wydania zgodnie z klasami w [RELEASE_SCOPE.md](RELEASE_SCOPE.md); realizacja wymaga pomiaru, nie deklaracji. U rozstrzygnąć przed T00-E. CP7 to stabilizacja, A7 finalny kandydat. Nie integrować BDH/MemPalace przed ustabilizowaniem fundamentów; ocenić licencje, jakość, koszt, możliwość lokalnego wykonania i zgodność z granicami projektu. Żadnego automatycznego treningu wag ani nowych usług bez jawnej decyzji.

## 2. Cykl implementacji
Przypisz ID i sprawdź źródłowy blob, właściciela, wywołujących i kontrakty. Wczytaj pełne pliki. Odtwórz usterkę na syntetycznych danych (negatywna regresja przed zmianą); odnotuj jeżeli nieosiągalna. Minimalna poprawka i testy pozytywne/negatywne/awarii, test rzeczywistego procesu tam gdzie istotne; sprawdź diff i nie osłabiaj wcześniejszych asercji. Przed zmianą istniejącego testu zachowaj dokładny blob w tests/archive. Każdy patch SYSTEM podnosi numer zgodnie z AGENTS, bez zmiany identyfikatorów schematów na zapas. Sprawdź aktualny ref przed commitem; nie force-push. Synchronizuj kontrakty, katalog testów, manifest/provenance jedynie kanonicznymi generatorami. Porównuj zakres auto-commitów z bazą. Dokumentacja sama nie jest implementacją.
Celowane testy przed pełną macierzą, następnie wymagane CI właściwego SHA. Odnotuj PASS/FAIL/SKIP/BLOCKED/NOT_RUN, przyczyny i artefakty. Zachowuj execution_status i full_gate_status oddzielnie. Pominięte operacyjne acceptance nie są PASS. Przy blokadzie zapis checkpointu i następny krok, bez ponawiania niepewnej tury.
 
## 3. Wersjonowanie i wycofanie
Docelowa linia 127.30.20; nie podnoś PACKAGE_VERSION w samym projekcie dokumentacyjnym. Na pierwszym patchu SYSTEM ustal pełny numer źródłowy według latka_jazn/version.py i kontraktów deployment/startup. Przed wydaniem wykonaj (z czystego checkoutu):
- python -X utf8 -m latka_jazn.tools.version_consistency_audit --root . --sync-contracts
- python -X utf8 -m latka_jazn.tools.version_consistency_audit --root . --check-contracts
- python -X utf8 tools/jazn_tests_studio/sync_contract_catalog.py --write
- python -X utf8 -m latka_jazn.tools.release_metadata_sync --root . --base-branch master --write --json
Sprawdź idempotencję oraz finalny SHA; nie edytuj manifestów ręcznie. Docs mogą należeć do static_package; nawet dokumentacyjny commit wymaga rozliczenia integralności przed dystrybucją. Nie zmieniaj ręcznie aktywnego markera. Rollback kodu przez audytowany revert i nowe CI, rollback stanu tylko z kanonicznego backupu i potwierdzoną authority; nigdy nie przywracaj starego witness/epoch razem z MEMORY jako dowodu bezpieczeństwa. Brak force, merge, publikacji, automatycznej instalacji i zmian produkcji.

## 4. Definicja ukończenia
Wszystkie odziedziczone wymagania rozliczone według [INHERITED_REQUIREMENTS.md](INHERITED_REQUIREMENTS.md), AUD-001–016 z testami odtwarzającymi i dowodami, P0 zamknięte, żaden obowiązkowy gate nie jest pominięty. Dla każdej zdolności poziom dowodu zgodny z kontraktem. Zielone pełne CI plus realne OR i niezależne odbiory A–F; nie na podstawie README. Potwierdzona ciągłość po restarcie i zmianie modelu, brak replayu, izolacja, source-grounded recall, auth, trwałość i zgodność GUI. Wymagania nieobjęte wydaniem pozostają jawne i zatwierdzone jako poza zakresem; nie można odroczyć krytycznej bramki wydania bez zaniechania deklaracji pełnego odbioru. Plan nie zmienia praw dostępu.

## 5. Rewizja 2 — obowiązujące uzupełnienia
[GATE_DEPENDENCIES.md](GATE_DEPENDENCIES.md) rozstrzyga kolejność P0 i etapów; [RELEASE_SCOPE.md](RELEASE_SCOPE.md) definiuje M/O/E/D/U; [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) wiąże wymagania z kodem i testami; [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) rejestruje decyzje i kryteria wyboru; [CAPABILITY_EVALUATION.md](CAPABILITY_EVALUATION.md) oraz [AUTONOMY_CONTRACT.md](AUTONOMY_CONTRACT.md) uszczegóławiają odbiór; [COMPATIBILITY_AND_MIGRATION.md](COMPATIBILITY_AND_MIGRATION.md) określa rollback. Nie modyfikować kodu zależnego od nierozstrzygniętej decyzji. T00 pozostaje PARTIAL.

## 6. Decyzja operatora 2026-12-08 — cykl dokumentacyjny i aktualny punkt pracy

[CONSOLIDATION_STATUS.md](CONSOLIDATION_STATUS.md) definiuje zatwierdzony model docs/* z aktualnego MASTER, docs-only PR i niezależne scalenie dokumentacji po weryfikacji. Nie zmienia kolejności bramek, wersji SYSTEMU ani warunków release. Numeracja stabilizacji .88–.90 nie oznacza wydania 127.30.20. Zachować rozbieżność J-012/SYS-02 między historycznym wymaganiem remote-only a aktualnym runbookiem hybrid/adaptive; rozstrzygnąć jawnie przed odbiorem polityki, nie zmieniać runtime lub hosta tym PR. SYS-14 O i SYS-13 M wg [decyzji 2026-12-02](T00_OPERATOR_DECISIONS_20261202.md); metodyka i cele EV zaakceptowane przed freeze, freeze nadal BLOCKED. T00-E wymaga wszystkich pozostałych dowodów. CP10 PENDING pomimo lokalnych GREEN A→B i A→B→C.

## Uzupełnienie procesu — ciągłość dokumentacji na DEV (2026-12-08)

Decyzja operatora: dokumentacja musi być aktualizowana na gałęzi, na której powstaje kod, przy każdym istotnym etapie i przed wznowieniem kolejnego. Zatwierdzone dokumenty przenosić przez osobną gałąź docs/* z MASTER. Szczegóły: [DEVELOPMENT_CONTINUITY](../../DEVELOPMENT_CONTINUITY.md). Brak aktualnego zapisu blokuje formalny odbiór etapu; nie zmienia DAG ani nie zastępuje testów. Automatyczna kontrola ciągłości/docs-only CI pozostaje PENDING do osobnego projektu.
