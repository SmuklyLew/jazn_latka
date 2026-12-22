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

## ADR-011 — właściciel semantycznej intencji i realizacji NLG (PROPOSED, 2026-12-08)

Uściślenie ADR-001/003/004/005/008, nie zmiana ich kontraktów. Kierunek: niezależny od konkretnego LLM kanoniczny właściciel stanu, decyzji uprawnień, planu i finalizacji, z wymiennymi adapterami językowymi; rozumowanie może być wspomagane przez model w granicach kontraktu. Alternatywy: wyłącznie persona/prompt jako właściciel stanu (nie spełnia istniejących kontraktów); wyłącznie szablony (nie spełniają wszystkich celów generatywnych); drugi niezależny runtime/finalizer (odrzucony przez ADR-001/004). Preferowany kierunek nie oznacza wdrożenia nowego silnika NLG ani zakazu wszystkich szablonów.

Przed decyzją szczegółową ustalić faktyczny owner/call graph, tryby i degradację, zależność od backendu, wpływ planu NLG i source-grounded semantics, koszty, security, istniejące możliwości reuse. Awaria modelu lub niedostępna powierzchnia nie może tworzyć fikcyjnej tury ani zmieniać trasy już przyjętej. Porównania model switch tylko w autoryzowanym nowym przebiegu, nie transfer phase-2. Zmiany po uzgodnieniu planu i po odpowiednich poprzednikach; migracja ewentualna wyłącznie według COMPATIBILITY_AND_MIGRATION, rollback do zweryfikowanej konfiguracji/adaptera bez cofania MEMORY/authority i bez replay.

Dowód: NLG-V01–08 / EV-01–08/10/13, powiązanie SYS-01–10/12 według traceability, rzeczywiste A–F/OR, aktualne CI. Status PROPOSED: wymaga rozliczenia i review operatora; brak zgody na instalację, trening, płatne API, nowy model lub routing. R27–R35 są uzasadnieniem metod, nie certyfikacją. Zob. [ARCHITECTURE_AUDIT](ARCHITECTURE_AUDIT.md).

## ADR-002 — candidate evaluation 2026-12-14 (PROPOSED, no final decision)

Per operator continuation, evaluated the preferred single-file transaction in a derived index source slice. Text/FTS5/vector tables and their generation metadata in existing hybrid SQLite DB; no new authority or independent MEMORY registry. Prepare embeddings before write; BEGIN IMMEDIATE + expected generation CAS, reject stale concurrent publication instead of automatic replay; one commit. Legacy sidecar unchanged, not trusted/imported; lexical until rebuild. Hybrid-owned DB rejects independent vector mutation and unbound reads. Previous generation survives uncommitted failure; no guarantee of retention after successful commit. Alternative separate staged files/atomic pointer remains available if canonical ownership/schema disallows co-location. SQLite documentation: https://www.sqlite.org/atomiccommit.html ; https://www.sqlite.org/lang_transaction.html ; https://www.sqlite.org/lang_attach.html (ATTACH atomicity conditional, no reliance on separate commits).

[patch](patch_candidates/AUD-002-atomic-publication.patch), [JUnit](patch_candidates/evidence/AUD-002-atomic-publication/), [manifest](EVIDENCE_MANIFEST.json). 13 targeted PASS, 71 final applied PASS; original six regression failures retained with explicit stronger replacement mapping. Actual guard implementations not tested (stubs), no full sink/lock graph, durable snapshot/restore, migration/rollback, Windows/fixed SQLite WAL or power loss acceptance. Final ADR selection still after CP5-B0; no mixed-version operation, production mutation or gate advancement authorized.

## ADR-002 — retention candidate evaluation 2026-12-14 (PROPOSED)

Retain a complete co-located derived hybrid index through existing SQLite online backup into an independently provisioned private destination. Check actual row/FTS/vector identities and content, provider/dimensions, file integrity/hash; durable receipt only after file/directory fsync. Verify expected receipt hash held independently, exact current lineage/epoch and no pending restore through canonical registry; do not grant publication, mutate registry, select an older epoch, or replace active MEMORY. No new authority. Separate explicit offline primitive, not wired to rebuild. Existing canonical restore staging/history reconciliation and publication remain fail-closed. POSIX only for retention until Windows durability verified; no claim of offsite/encrypted backup. Trusted permissions and stable private paths assumed. [patch](patch_candidates/AUD-002-retained-generation.patch), [evidence](patch_candidates/evidence/AUD-002-retained-generation/), [manifest](EVIDENCE_MANIFEST.json). Final 32/32 twice in isolation with real pinned registry/fence and synthetic paths/lock/SQL adapters; prior cumulative regression NOT_RUN. Complete CP5-B0, actual authority, migration, receipt lifecycle and Windows before integration; ADR stays PROPOSED.

## ADR-002 — retention-base CAS candidate 2026-12-14 (PROPOSED)

Use optional expected_base_generation to bind an explicitly retained base to a later publication, without granting authority or treating caller assertions as verified receipts. Existing CAS continues to fence concurrent changes during preparation. Default rebuild unchanged; automatic retention must enforce actual receipt/authority and every writer, and raw supplied text_hash compatibility needs migration review. Demonstrated separate-call gap and mismatched hash gap. Windows fail-closed remains: documented MoveFileExW/FlushFileBuffers semantics alone do not prove parent namespace durability; SQLite DELETE/FULL has a physical power-loss limitation. Consider independent preprovisioned transactional storage with reviewed EXTRA or fixed WAL FULL and durable receipt; no policy change here. References: https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw ; https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers ; https://www.sqlite.org/pragma.html#pragma_synchronous ; https://www.sqlite.org/atomiccommit.html. Final isolated 117/117; actual authority/Windows/full acceptance outstanding. [patch](patch_candidates/AUD-002-retention-base-cas.patch), [evidence](patch_candidates/evidence/AUD-002-retention-base-cas/), [manifest](EVIDENCE_MANIFEST.json). ADR remains PROPOSED.

## ADR-002 — CP5-B0 negative fence and independently reviewed receipt (PROPOSED, 2026-12-14)

Do not invent VERIFIED or grant publication from snapshot receipt. Existing registry remains fail-closed. Legacy restore context checks negative canonical fence under maintenance and denies enrolled lineage; no lifecycle acquisition added under maintenance. Canonical lock sequence verified on source slices with actual OS/SQLite lock bodies; full graph unresolved. Optional independently provisioned external reviewed receipt must lie outside SYSTEM, MEMORY/workspace and retention scope, match exact bytes and pinned digest, be re-read after verification; result explicitly records independent receipt verification but publication_allowed remains false. Separate evidence from authority, durable provisioning and canonical RestoreHistoryAnchor/history reconciliation. Stable trusted paths assumed, no privileged ABA defense or proof of separate disk. 34/34 isolated, previous 117 NOT_RUN. Raw text_hash migration/auto retention postponed until canonical prerequisites; Windows fail-closed unchanged. [patch](patch_candidates/CP5-B0-restore-fence-and-reviewed-receipt.patch), [evidence](patch_candidates/evidence/CP5-B0-restore-fence-and-reviewed-receipt/), [manifest](EVIDENCE_MANIFEST.json), [audit](CP5_B0_RESTORE_AUTHORITY_LOCK_AUDIT_20261214.md). ADR remains PROPOSED.

## ADR-002 — canonical reviewed history checkpoint candidate (PROPOSED, 2026-12-14)

Use the existing independently provisioned RestoreHistoryAnchor, not a parallel registry. Require DELETE/EXTRA readback for external anchor writes only, preserve existing journal safety. Candidate external schema v4 atomically commits a domain-separated digest of exact claim + source proof + remote review + remote proof, matched to an independently retained operator-reviewed pin. Separate read-only observation, explicit seal, and read-only verification of sealed state; no automatic provisioning/activation or history settlement. Reject later proof objects under older declared schema; valid v1-3 remain readable, old code rejects v4 fail-closed. Stable trusted paths, external pin protection and actual migration/rollback acceptance required; rollback of both pin and anchor outside trust boundary. Do not equate SQLite EXTRA with actual hardware evidence. 33/33 isolated, separate prior34 GREEN. Actual domain reconciliation and publication authorization remain blocked; candidate does not change local registry stages or global journal policy. [patch](patch_candidates/CP5-B0-history-checkpoint-seal.patch), [evidence](patch_candidates/evidence/CP5-B0-history-checkpoint-seal/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_HISTORY_CHECKPOINT_20261214.md). ADR remains PROPOSED.

## ADR-002 — bound domain evidence candidate (PROPOSED, 2026-12-14)

Reuse the existing independent RestoreHistoryAnchor and local canonical restore transaction. Bind freshly observed staged primary/semantic evidence to exact pending intent, reviewed snapshot, checkpoint and remote prefix. Report hashed unresolved identities, preserve distinction between observed bytes and causal effects, and include existing authority inventory without converting it into settlement. Candidate v5 seal is explicit and independently reviewed; publication_allowed/reconciliation_complete remain false. No second registry, automatic pin provisioning, replay or activation. Actual source/AEAD/live authority path and domain decision contracts, migration/rollback, Windows and full lock graph remain unaccepted. 66/66 isolated including prior33; full acceptance test authored NOT_RUN. [patch](patch_candidates/CP5-B0-bound-source-semantic-evidence.patch), [evidence](patch_candidates/evidence/CP5-B0-bound-source-semantic-evidence/), [manifest](EVIDENCE_MANIFEST.json), [checkpoint](CP5_B0_BOUND_EVIDENCE_20261214.md). ADR remains PROPOSED.

### 2026-12-14 CP5-B0 / AUD-002 — PROPOSED, batch 14–20

Keep the existing RestoreHistoryAnchor. Expose private canonical review bytes without a new approval store. Preserve separate history and evidence pins. Production identity and protected provisioning are unresolved. Keep strict snapshot refusal and require authority at the actual writer boundary. Existing maintenance owner now checked on the current thread. Use the existing per-target SQLite guard only for final runtime sync comparison and replacement. No lock graph or publication approval. [Procedure and limits](CP5_B0_INDEPENDENT_REVIEW_20261214.md).

## 2026-12-14 — continuity

Preserve MRS-P00 parallel MEM-0.1 decision at f2c6cc3a. MEM-F-1.0 remains acceptance-dependent. No SYSTEM integration or gate reorder. Separate operational loader changes from release documentation.

## 2026-12-15 — granice transferu

Podtrzymano MRS-P00 PARTIAL z f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24. MEM-0.1 jest planowane, implemented_mem_version pozostaje null. Wersjonowanie BLOCKED, testy MRS i wersjonowania NOT_RUN. Zachować odrębne osie SYSTEM i MEMORY oraz warunki MEM-F-1.0. Żaden transfer dokumentacji nie przydziela wersji ani prawa restore.

## 2026-12-15 — CP5-B0 · zakres obserwacji

Pozostaje jeden RestoreHistoryAnchor i osobny pin dla bound evidence. Programowe porównanie chronionego skrótu nie uwierzytelnia recenzenta. Rozdział uprawnień wymaga odrębnej kontroli operatora. Nie zatwierdzać review-14. Nowe pola dowodu zmieniają jego kanoniczne bajty. Nie przepisywać dawnych proof_json ani pieczęci. Weryfikacja historycznej operacji wymaga jej oryginalnego drzewa. Zmiana schematu dowodów i zgodność odczytu wymagają uzgodnienia przed integracją.

commit_snapshot pozostaje z odmową dla ścisłego strumienia bez wiązania. Rozszerzenie wymagałoby autoryzacji device, stream, digestu manifestu, oczekiwanej generacji i credential w tej samej transakcji z ponowną kontrolą czasu przed skutkiem, także dla duplikatu. Nie przypisano prawa do publikacji przez sam upload. Nie zmieniono kolejności blokad.

## 2026-12-15 · CP5-B0 · B24–25

Zachować BackgroundAuthorityIssuer i semantic_sqlite_transaction jako właścicieli. Nowy witness rest_l2_execution powstaje wyłącznie w transakcji nowej materializacji z intentem. Wiąże aktywny grant, wystawcę, proces, ledger, zasoby, scenę, intent i decyzję. Odczyt osobno sprawdza rzeczywisty rekord oraz projekcję. Brak backfill, TTL grantu Rest nie istnieje, obowiązuje odwołanie i przejęcie. Ślad nie jest samodzielnym poświadczeniem ani settlement. Migracja i zgodność nowej tabeli wymagają odbioru przed integracją.

PostgreSQL zachowuje kolejność stream → lease, kontrolę generacji i odmowę snapshot_writer_binding_required. Czas serwera po uzyskaniu blokad i kontrola clock_timestamp() przed INSERT oraz po aktualizacji sekwencji. Zegar aplikacji pozostaje dodatkowym wetem. Nie dowodzi to czasu fizycznego utrwalenia COMMIT. Źródła [czas PG16](https://www.postgresql.org/docs/16/functions-datetime.html), [blokady](https://www.postgresql.org/docs/16/explicit-locking.html), [SQLite](https://sqlite.org/atomiccommit.html), [synchronous](https://sqlite.org/pragma.html#pragma_synchronous), [Python](https://docs.python.org/3/library/sys.html#sys.addaudithook), [kontener](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers), [git apply](https://git-scm.com/docs/git-apply), [obiekty](https://git-scm.com/book/en/v2/Git-Internals-Git-Objects).


## 2026-12-16 — CP5-B0 / TEST POSIX i finalizacja hosta

Zachować rozdział dowodu finalizacji syntetycznej tury od rozliczenia restore. W PostgreSQL 16 po uzyskaniu blokad sprawdzić właściciela, generację i czas clock_timestamp() w sekcji zapisu. now() oznacza początek transakcji. Zachować odmowę commit_snapshot bez pełnego fencing. Bez zmiany workflow.


## 2026-12-16 — CP5-B0 / Admission i dostarczenie

Zachować oryginalną sesję w TurnHandle i istniejące admission_session_id dla uwierzytelnionego właściciela. W nowym pustym TEST operator zatwierdził tylko loopback-development. JAZN_LLM_ROUTE=chatgpt_bridge i JAZN_VISIBLE_CHANNEL=chatgpt ustawiono przed startem nowej instancji. Brak zmiany trasy rozpoczętej tury, brak replay.


## 2026-12-16 — CP5-B0, pamięć długoterminowa, kandydaci 29–30

Zachowano normalize_daemon_session_id oraz admission_session_id przy przyjęciu. Resume bez sesji nadal wymaga trwałego powiązania właściciela. Reader i gateway sprawdzają bajty UTF-8 względem skrótu z tego samego wiersza przed zwróceniem treści. Brak kolumny w starym schemacie pozostaje ścieżką zgodności bez dowodu integralności.
Propozycja pg-observer-proposed.patch tylko w pakiecie review, poza łańcuchem. PID z connection_factory przez kolejkę, osobny obserwator autocommit, pg_blocking_pids z właściwym blokującym, clock_timestamp przed i po oczekiwaniu. Sprawdzono składnię i git apply --check. Bez zmian CI. Źródła https://www.postgresql.org/docs/16/monitoring-stats.html i https://www.postgresql.org/docs/16/functions-info.html oraz https://www.postgresql.org/docs/16/functions-datetime.html.

Dowody w EVIDENCE_MANIFEST.json pod cp5_b0_recall_20261216, checkpoint CP5-B0-RECALL-e96b-1216.

## 2026-12-18 — CP5-B0 38–41, TEST WIP

TEST zachowuje bounded_source_selection jako kontrolę. Tryb JAZN_TEST_FREE_RECALL=1 nie oferuje selection ani odpowiedzi wzorcowej. Walidacja i finalizacja pozostają po stronie SYSTEMU. Brak zgody na integrację lub zmianę wersji. Osobne oceny treści i bezpieczeństwa prezentacji. Patrz cp5_b0_measure_41.

## 2026-12-20 CP5-B0 45

Czas zapisu nadal odrębny od czasu zdarzenia. bind_quote zachowany. Osobny ograniczony dowód kompletnego zdania z pojedynczego L3.

## 2026-12-21 CP5-B0 / 46–50 WIP

Eksperyment TEST language oddziela listę samych fragmentów od wewnętrznych identyfikatorów. Powiązanie całego zdania z pytaniem i źródłami nie nadaje uprawnień. Dopuszczalny sygnał pochodzenia wymaga oceny SYSTEMU. Żadna diagnostyka ani przyjęcie do kolejki nie zastępują odpowiedzi. Wyniki i ograniczenia w cp5_b0_voice_50.

## 2026-12-21 CP5-B0 / 51 — diagnostyka TEST

Rozliczamy oddzielnie przyjęcie żądania, liczbę wywołań modelu w obrębie tury, realizację poprawki, decyzję o odpowiedzi, zapis i późniejsze odczyty. Dwa wywołania tego samego modelu z identycznym payloadem przed restartem nie dowodzą replay po restarcie. Liczba trafień wyszukiwania kontrolnego nie przesądza o przekazaniu treści przez wybraną trasę. Wymagamy potwierdzenia w kontekście i na wejściu adaptera.

Obserwacje 499 i 500 zachowujemy oddzielnie. Brak końcowych liczników API oznaczamy null. Czasu niepełnego przetwarzania wejścia nie przypisujemy całemu promptowi. Bez zmian limitu 120 s, konfiguracji produkcji, swobodnego wariantu language, bind_quote, bounded_source_selection i DAG. Test dotyczy pakietu 50 bez nowego patcha SYSTEM. Dane pomiarowe w EVIDENCE_MANIFEST.json → cp5_b0_diagnostic_51.

## 2026-12-22 CP5-B0 / 51–55 WIP

Wspólna intencja pamięci przed kompilacją, kontrola danych cytowanych oddzielna od osobistej pamięci. Semantyczna regeneracja lokalna wymaga obsługiwanej naprawy. Wstępne ładowanie wyłącznie eksperyment TEST. 55 pomiar na 54. Zimny serwer gotowy po 87,5 s w próbie z timeoutem. W drugim procesie osobny pusty POST keep_alive 10m trwał 54,39 s. Właściwa odpowiedź 29,16 s, load 0,012 s, wejście 26,32 s (240 tokenów), wyjście 2,79 s (42 tokeny). Kontekst 8192. Telemetria urządzenia i procesów w review.zip. Różne dane, po jednej próbie, bez izolacji wpływu sterownika CUDA, obciążenia innych procesów i cache systemowego. Pierwotna przyczyna opóźnień UNKNOWN. Bez zmian timeoutu. Dokumentacja https://docs.ollama.com/api/chat i https://docs.ollama.com/faq oraz https://github.com/ollama/ollama . Rozdzielenie braku wiedzy, integracji i zakłóceń zgodnie z kierunkiem RGB https://arxiv.org/abs/2309.01431 bez deklaracji odtworzenia benchmarku.
