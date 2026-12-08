# Dziedziczone wymagania i dowody

**Uzupełnienie 2026-12-08:** oryginalne wymagania i wszystkie dziesięć kopii inherited/v127.30.10 zachowano bez zmian. Rozbieżność J-012 między odziedziczonym remote-only a aktualnym hybrid/adaptive nie jest skreśleniem wymagania; konieczne jawne rozstrzygnięcie i live proof. T00 nadal PARTIAL/BLOCKED, CP10 PENDING, żadnego domniemanego zamknięcia odziedziczonych wpisów. Zob. [CONSOLIDATION_STATUS](CONSOLIDATION_STATUS.md).

Zachowano wszystkie dziesięć oryginalnych plików jako niezmienione Git blob z 1bde4846a25535b35806568a9fc6ff5d71eec867. Oryginalny katalog v127.30.10 nie jest zmieniany. Kopie mają status historycznego źródła, nie nowej certyfikacji. Linki relatywne do zewnętrznych części repo w historycznych kopiach należy rozwiązywać względem ich oryginalnej ścieżki; nie poprawiać kopii. Pełny manifest w EVIDENCE_MANIFEST.json.

| Dokument | Wymaganie przeniesione | Gate |
|---|---|---|
| [DEDICATED_PRIVATE_CONTEXT_SCOPE.md](inherited/v127.30.10/DEDICATED_PRIVATE_CONTEXT_SCOPE.md) | dedicated root, ACL/principal, audyt wszystkich read/write i prompt consumers, test dwóch daemonów | CP5-A / Stage09 |
| [F01_D4_MUTATOR_AUDIT.md](inherited/v127.30.10/F01_D4_MUTATOR_AUDIT.md) | pełny audyt mutatorów, independent epoch, lock order, durable settlement i restore evidence | CP5-B / ST05-CLOSE |
| [IMPLEMENTATION_PLAN.md](inherited/v127.30.10/IMPLEMENTATION_PLAN.md) | wszystkie 15 etapów 00–14, J-001–012, korekty operatora i §9 | T00 / 00–14 |
| [IMPLEMENTATION_PROGRESS.md](inherited/v127.30.10/IMPLEMENTATION_PROGRESS.md) | pełna chronologia checkpointów, nierozliczone PARTIAL, evidence scope | T00 / 00–14 |
| [PUBLIC_PRIVATE_CONTEXT_BOUNDARY.md](inherited/v127.30.10/PUBLIC_PRIVATE_CONTEXT_BOUNDARY.md) | single-owner gate, brak auto-enrollment, brak publicznej wielodzierżawności | CP5-A / Stage09 |
| [STAGE05_INGRESS_RESILIENCE_AUDIT.md](inherited/v127.30.10/STAGE05_INGRESS_RESILIENCE_AUDIT.md) | ingress, instancja, ACK, transport, phase-2 i owner/recovery | ST05-CLOSE |
| [STAGE05_PC_ACCEPTANCE.md](inherited/v127.30.10/STAGE05_PC_ACCEPTANCE.md) | pełny izolowany odbiór PC i modelowa awaria | ST05-CLOSE |
| [STAGE05_PC_EVIDENCE_MANIFEST.json](inherited/v127.30.10/STAGE05_PC_EVIDENCE_MANIFEST.json) | oryginalne deklarowane hashe i inwentarz bez prywatnych bajtów | ST05-CLOSE |
| [STAGE05_PC_EVIDENCE_RESULTS.json](inherited/v127.30.10/STAGE05_PC_EVIDENCE_RESULTS.json) | historyczne wyniki OR01–06, FAIL OR05 i RELEASE_BLOCKED | ST05-CLOSE |
| [STAGE05_PC_FINDINGS_AND_REMEDIATION.md](inherited/v127.30.10/STAGE05_PC_FINDINGS_AND_REMEDIATION.md) | F01–F08 i dalsze kroki naprawcze | ST05-CLOSE |

## Oryginalne etapy — bez zmiany numeracji
| Etap | Zachowany gate (szczegóły w starym planie) |
|---|---|
| 00 | branch/HEAD, instrukcje, dowody, rollback |
| 01 | audyt architektury, pełna mapa właścicieli i ingress |
| 02 | RecoveryPolicy.resolve <=150, zachowanie semantyki |
| 03 | finalizacja lokalna/deterministyczna/hostowa, persistence i negatywne binding |
| 04 | sesja, restart, korekta, izolacja, checkpoint i model switch |
| 05 | niezależność LLM/daemon, Stage05 findings i F01-D.4, realny PC |
| 06 | grounding autora/podmiotu/typu informacji i niepewność |
| 07 | lifecycle, interpreter, A/B/C dependency policy |
| 08 | MEMORY, źródła, WAL-reset i foreign keys, transakcje |
| 09 | realny ChatGPT/MCP/Cloudflare, aktualny kontrakt protokołu, auth per operation |
| 10 | remote-only ordinary chat, jawny recovery i bezpieczna dystrybucja |
| 11 | publiczny ingress E2E, JSS, TPA i trwałe evidence |
| 12 | wersja, kontrakty, metadata i integrity |
| 13 | pełna regresja aktualnego SHA, workflow gates |
| 14 | oddzielne odbiory A–F, rollback i publikacja wyłącznie po zgodzie |

## F01-D.4 / CP9 — obowiązkowa kontynuacja, nie nowa implementacja od zera
Zachować kolejność P0 §9 poprzedniego planu: niezależny registry generacji MEMORY poza każdym odtwarzanym rootem; durable snapshot recovery; pozostałe restore paths; wszystkie mutatory i porządek locków; dowody przerwania procesu i odtwarzania. Brak/corrupt witness nie jest enrollment authority. Reserve != activation. Oddzielić epoch, owner/worker, remote lease, history position i domain settlement. Żadnego automatycznego powtórzenia niepewnego COMMIT.
W ostatnich checkpointach .63 obserwacja niezależnych źródeł i AEAD remote prefix to częściowe dowody. Nadal wymagane: trwałe powiązanie primary original content/L0/tier z niezależnym anchor; kompletna inwentaryzacja źródeł (historyczne rewizje, ZIP, dokumenty, assets, segment locators); uwierzytelnione zdarzenie do faktycznego domain effect, pełne rozliczenie promotion/merge/eviction i pozostałych domen; sprawdzony live remote writer fence; faktyczne procesy i stage transitions. Nie oznaczać VERIFIED/RECONCILED bez dowodów. Pełny rollback maszyny z lokalnym witness nie jest wykrywalny samym lokalnym witness. Zewnętrzny anchor to osobna opcjonalna capability, nie obowiązkowa nowa usługa.

## Rozliczenie przy przejęciu
Dla każdego odziedziczonego ID i wpisu PARTIAL odczytać pełną sekcję, związać z aktualnym symbolem/wywołującym, źródłowym SHA i obowiązującym testem. Wpisać osobne ID podrzędne dla dodatkowych obowiązków, których nie da się zamknąć jednym testem. Ustalenie statusu na nowym HEAD jest zadaniem T00; brak dowodu pozostaje OPEN/UNRECONCILED. Nie zastępować całego starego rejestru tym indeksem. Priorytety i uzgodnienia operatora mają pierwszeństwo przed roboczymi rekomendacjami.

## Rewizja 2 — rozliczenie
Weryfikacja exact Git blob wszystkich dziesięciu kopii nie jest dowodem spełnienia ich wymagań. Rejestr [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) jest początkowym indeksem, nie pełnym rozliczeniem wielusetstronicowej historii. T00-A wymaga rozwinięcia F01-D.4 i każdego nierozliczonego wpisu do atomowego ID, właściciela i dowodu. T00-B triage AUD-006 nie uchyla kolejności §9; implementacyjnie CP5-B0 przed CP5-A z wąskim wyjątkiem containment z [GATE_DEPENDENCIES.md](GATE_DEPENDENCIES.md). Stage14 przypisany CP7, nie CP6. Nie edytować inherited i audits.
