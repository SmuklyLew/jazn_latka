# Macierz bramek odbioru

**Aktualizacja 2026-12-08 — zakres dowodu, nie promocja bramki:** lokalne 26 celowanych PASS (working tree .90 przed commitem) oraz fizyczne A→B i A→B→C PASS na `16d0ba44dd3cfb5049913e4024c3eb1b6929d937` są wpisane do [EVIDENCE_MANIFEST](EVIDENCE_MANIFEST.json). Formalny CP10 pozostaje PENDING. Brak pełnego odbioru cross-instance, fault w trakcie phase-2, wspólnego monotonicznego stop deadline, pełnej aktualnej regresji Windows/Ubuntu, Pyright i finalnego metadata SHA/CI. Historyczne .87 CI nie jest CI .90 ani MASTER. Obowiązuje pełna macierz poniżej.

Wszystkie poniższe bramki na nowej linii początkowo NOT_RUN, z wyjątkiem historycznej bazy CI wskazanej w EVIDENCE_MANIFEST. Przed każdym przebiegiem ustalić manifest testów, platformę, interpreter/SQLite/model, source SHA, target root, izolację i operator consent. Brak wymaganej capability = BLOCKED, a nie PASS. SKIP ma przyczynę, nie jest dowodem realizacji.

| Gate | Dowody wymagane / warunek PASS |
|---|---|
| T00 | T00-A–E wg GATE_DEPENDENCIES: 10/10 exact blobs, pełna traceability obowiązków, triage P0, zakres U rozstrzygnięty, zamrożony protokół i review operatora |
| CP5-B0 | Wszystkie pięć kroków odziedziczonego P0, niezależna authority, rzeczywiste process faults i recovery; nie tylko test registry |
| CP5-A | AUD-004/005/006 repro i regression; 0 unauthorized effect i 0 false ready w zamrożonej negatywnej macierzy; real child exit, PID reuse/unknown, auth i scope z rzeczywistego entrypointu |
| CP5-B | AUD-001/002/003/014: zero stale/mixed generation i zero niepoprawnego PASS, pełne integrity-check, foreign_key_check, FTS real SQL; proces przed/po commit i publish; F01-D.4 authority, all mutators, independent anchor, primary/source/domain reconciliation i live fence |
| CP5-C | AUD-007–012, 0 duplicate submission/effect, immutable terminal, poprawny poll tego samego requestu, recovery bez replay, full payload integrity i ścisłe lineage, malformed/foreign evidence odmowa |
| ST05-CLOSE | F01–08 i F01-D.4 wszystkie obowiązki, historyczny PC OR01–06 powtórzony na aktualnym kandydacie; rzeczywisty model i fault, restart, phase-2/ownership, cleanup; nie przejść do Stage06 przy blokadzie |
| CP6 | AUD-013/015/016: graf owner/calls, dynamiczne UNKNOWN, benchmarki i integracja; odziedziczone etapy 06–13 rozliczone w ich kolejności |
| CP7 | Stage14: pełne CI kandydata stabilizacji, manifest/provenance, OR-01–07 i odbiór A–F wg poniżej; bez deklaracji końcowego wydania |
| A1–A2 | kompletna inwentaryzacja kanonicznych entrypoints, właściciele i dowody reachability; zero nieautoryzowanego usunięcia legacy |
| A3–A5 | EV-01–09 wg CAPABILITY_EVALUATION, AUT-01–09; zamrożone zbiory i baseline, progi przed tuningiem, ablation i persistence/live, privacy i provenance |
| A6 | wszystkie 12 Studios: 100% obowiązkowych operacji mapped i sprawdzonych, real Windows GUI, brak usunięcia legacy przed parity |
| A7 | ponowny E2E, negative, soak, rollback, pełne gates M i rozstrzygnięte U, finalny SHA, ponowne OR i A–F po modernizacji; osobna zgoda na dystrybucję |

## Macierz integracyjna
- Windows/Ubuntu, macOS host-spawn, Docker/Compose; Python 3.12/3.13/3.14 zgodnie z aktualną macierzą repo; Node 24, Pyright, stable contracts, dependency, package integrity, performance, memory cloud opcjonalna crypto/remote capability. Zweryfikuj faktyczne workflow i required checks; path-filtered brak uruchomienia nie jest nowym PASS. 
- Null/deterministyczny, lokalny model real Ollama, jawny zewnętrzny model/ChatGPT live; bez modelu rdzeń pozostaje odrębny. Same synthetic request IDs; pre-submit deny, submit raz, timeout/lost response, reconnect, restart, foreign instance, malformed candidate, finalization/recovery, stop verified. Nigdy nie przerywać produkcji w testach.
- MEMORY off, optional absent, synthetic valid, wrong root/owner, corrupt source, interrupted commit/restore, cross-principal canaries, corrected facts and source-grounded recall; prywatny Test04 tylko z odrębną zgodą i bez publikacji.
- Benchmark plan: 1k/10k/100k syntetycznych dokumentów i historii; co najmniej 3 powtórzenia po warm-up, cold/warm, p50/p95/p99, RSS peak, CPU, I/O, recall@k i error count; ten sam sprzęt/model/dane/SQLite. Baseline najpierw, jawnie zatwierdzić budżety wydajności przed optymalizacją (nie arbitralne limity). Soak izolowany z kontrolowanym obciążeniem, monitorować uchwyty/threads/RSS, brak niewyjaśnionego monotonicznego wzrostu; czas i tolerancję ustalić przed przebiegiem. 
- Rzeczywiste awarie child process i fault injection w każdej granicy trwałości, rollback/commit/reopen, immutable terminal, same request reconciliation, brak replay. Rozdziel test SIGKILL/abrupt exit od dowodu fizycznej utraty zasilania. 
- JSS TPA 22 przypadki (pełen katalog z aktualnego SHA), evidence status odrębny od regression; actual GUI + offscreen, cancel/recovery, nie zatrzymuj foreign daemon. 
## OR-01–07 (nowsza procedura operator-acceptance, nie Stage05 OR01–06)
| Gate | Wynik wymagany |
|---|---|
| OR-01 | środowisko/venv, doctor/preflight, bez auto-install |
| OR-02 | SYSTEM version/provenance/manifest i integralność |
| OR-03 | Studios/TPA pełna macierz i cleanup, nie same 4 regresje |
| OR-04 | live daemon lifecycle root/instance/endpoint/heartbeat, kontrolowane fault |
| OR-05 | realna MEMORY, recall, source/continuity (osobna zgoda i ochrona danych) |
| OR-06 | rzeczywisty MCP rozmowa i finalizacja, odpowiedź tylko accepted |
| OR-07 | continuity po restart/model switch, graceful shutdown, trwałe dowody |

## Odbiory A–F starego planu
A daemon/rdzeń, B rzeczywisty lokalny LLM, C rzeczywisty zewnętrzny ChatGPT/MCP/Cloudflare bez ZIP/executora, D autobiograficzna MEMORY, E dystrybucja/recovery, F narzędzia operatorskie. Nie zastępują się wzajemnie. 
## Evidence i release
Każdy wiersz ma case ID, exact SHA i środowisko, execution_status i full_gate_status, artifact path/hash/provenance, started/finished UTC, expected/observed, negative assertion, owner review, limitation. Niezależne odbiory operatora oraz audit readiness, nie tylko 11/11. Dołączyć wymagane JUnit i redacted JSON/TXT; nie kopiować prywatnych surowych logów. acceptance_persistent_runtime i acceptance_monitor wymagają osobnego dowodu. Wszystkie obowiązkowe bramki PASS, żaden P0 open, source/metadata zgodne i rollback potwierdzony; w przeciwnym razie RELEASE_BLOCKED.

## Reguła rewizji 2
Nie mylić liczby workflow z liczbą zaliczonych wymagań. Każdy wymagany test ma TC/EV/AUT/ID, dokładny oracle, środowisko i source/final SHA. Wymagana macierz bezpieczeństwa (zero unauthorized/duplicate i jawne unknown) dotyczy zamrożonego zbioru; nie jest statystyczną gwarancją braku ryzyka. Rozbieżność loadera hosta pozostaje otwarta do odrębnie autoryzowanej zmiany i live testu. Progi i zakres w [CAPABILITY_EVALUATION.md](CAPABILITY_EVALUATION.md), [RELEASE_SCOPE.md](RELEASE_SCOPE.md), [GATE_DEPENDENCIES.md](GATE_DEPENDENCIES.md).

## Uzupełnienie 2026-12-08 — dowody NLG i rzeczywistej powierzchni hosta

[NLG-V01–08](CAPABILITY_EVALUATION.md) proponują rozwinięcie istniejących odbiorów, z mapowaniem w [REQUIREMENTS_TRACEABILITY](REQUIREMENTS_TRACEABILITY.md). Status wszystkich NOT_RUN, wymagają rozliczenia i akceptacji protokołu, bez nowej bramki lub zmiany freeze. Rozróżnić:
- CP7 A: żywy rdzeń bez modelu, poprawna degradacja i stan; B: rzeczywisty lokalny model, C/OR-06: rzeczywisty zdalny host bridge, D/OR-05: prywatny recall tylko za zgodą; OR-07: causal continuity i graceful shutdown. Utrzymać dotychczasowe niezależne E/F.
- Dla C/OR-06: readiness i callable toolset w bieżącym hoście, autoryzowana instancja, exact message submit, real backend generation jeżeli wymagana przez trasę, walidacja/accepted finalization, trwały readback i faktyczne dostarczenie. Utrata połączenia nie uprawnia do replay. Odrębnie notować runtime accepted vs host delivery; w braku dostępu do surowej odpowiedzi hosta nie zaliczać exact display z samego screenshotu, kopii kandydata lub success MCP.
- A1/A2: graf rzeczywistych właścicieli, nie tylko importy. A3–A5: przypadki kontrastowe, efekty planu i stanu, source attribution/unknown, porównania providerów z istniejącymi EV i zamrożonymi progami. A7: aktualny full E2E i wszystkie obowiązujące M, powtórzone testy naruszonych wcześniejszych gate, odbiory A–F/OR i dowód rollback. Żaden wynik z mocka nie zastępuje live.

W przypadku testu exact display pre-register porównanie dokładnych Unicode code points i (gdy dostępny kontrakt UTF-8) bajtów, bez NFC/trim/parafrazy. Oczekiwane wyrenderowanie Markdown to odrębna właściwość od surowej treści; rozbieżności dokumentować. Nie twierdzić, że transport sam wymusza tekst identyczny. Testy MASTER jako ewentualny eksperyment izolowany, nie odbiór DEV i nie automatyczna zgoda. Formalny CP10, T00 i RELEASE_BLOCKED bez zmian.

## 2026-12-15 · CP5-B0 · B24–25

Wczesna diagnostyka bez zmiany DAG. Po uzgodnionym buildzie TEST z kanoniczną wersją, manifestem i provenance, wyłącznie syntetycznym MEMORY, workspace pod root i prywatnym loopback wykonać run.py host-preflight --json, start, status --json. Potwierdzić zgodność wersji, instancji, root, kontraktów, autoryzacji i postępu heartbeat przed chat-gpt --session-id cp5-synthetic. Zapisać odpowiedź i potwierdzić ponowny odczyt po restarcie. Obecnie aktywacja BLOCKED.

MCP w prywatnym TEST wymaga osobnego endpointu i autoryzowanego klienta. Potwierdzić callable jazn_status, jazn_generate_visible_reply, jazn_resume_visible_reply i jazn_finalize_reply dla tej samej instancji. Dwie wiadomości w jednej sesji z różnymi request ID. Po zerwaniu transportu tylko resume pierwotnego requestu tą samą trasą. Porównać turn/trace, accepted finalization, persistence i MessageEnvelope z ponownym odczytem. Zakaz replay. NOT_RUN.

Prywatny odbiór po odrębnej zgodzie na źródła, integralność, izolację i zapisy. Operator wybiera nieujawnione w promptach rozmowy, osoby, miejsca i chronologię oraz próbę bez źródła. Śledzić treść, ID, pochodzenie, binding i wykorzystanie w generacji, rozróżnić przypuszczenie i bieżący kontekst, sprawdzić nowy zapis i ciągłość po restarcie. Wymaga full_autobiographical_recall_ready i continuity_ready. Bez wniosków o świadomości.

### 2026-12-15 · B25 PostgreSQL 16.16 · FAIL

Remote writer PARTIAL, [job 152629553345](https://github.com/SmuklyLew/jazn_latka/actions/runs/49569144561/job/152629553345) 6/8. Wygaśnięcie podczas oczekiwania na stream i insert UNVERIFIED. Kontener usunięty po zadaniu, IR-03 BLOCKED.


## 2026-12-16 — CP5-B0 / TEST POSIX i finalizacja hosta

Poziom 1 PARTIAL na d3cf854b. host-preflight → start → status → chat-gpt → --record-final-reply → status → stop. Zgodne bajty UTF-8 i SHA-256 final_visible_text z consumed, turn/trace, request, instancja i kontrakt z Admission. delivered, envelope_present_in_final. Brak dowodu po restarcie. Następnie nowa tura, host-recover-delivery z tym samym request, turn i hashem kontraktu, kontynuacja sesji i restart. Poziom 2 BLOCKED przed MCP. Poziom 3 NOT_RUN, wymaga odrębnej zgody na źródła i zapisy.


## 2026-12-16 — CP5-B0 / Admission i dostarczenie

d3cf854b CLI → dwa restarty i dwie odzyskane tury. a11aaf6f MCP 2026-07-28 → status, zgodna instancja, heartbeat, generate poll_runtime, resume generate_then_finalize, finalize accepted display_exact, resume historical_delivery_only. Porównano tekst, SHA, kontrakt, turn/trace, Admission i kopertę z consumed i trwałą projekcją. Test ręczny z hostem, bez OAuth i bez symulacji zerwania transportu. Indeksowanie syntetycznej pamięci NOT_RUN.


## 2026-12-16 — CP5-B0, pamięć długoterminowa, kandydaci 29–30

Syntetyczne próby MCP w oddzielnych TEST. A dostępne L2 i L3. B brak źródła i pusty wynik. C brak potwierdzenia właściciela, public_private_context_owner_unverified przed kontekstem. D obcy binding odrzucony przed promocją. E trzy źródła, sześć trafień, pięć pozycji kontekstu z alternatywami. F nowa pusta historia. G restart daemona z nową instancją. H inna treść zmienia kontekst. Kontrola dodatkowa 30 po dezaktywacji L2 i restarcie daje jedno trafienie memory_records_fts:rank, dokładną treść L3 w MCP i pustą historię. Potwierdzono ponowny odczyt po zatrzymaniu. Bez testu zaniku zasilania.
Model BLOCKED decyzją operatora. Finalizacja, MessageEnvelope, persistence i odzyskanie nowej odpowiedzi NOT_RUN. SKIP reg30 obejmuje 7 PostgreSQL i 1 Qt. Windows i nowe CI NOT_RUN.

Dowody w EVIDENCE_MANIFEST.json pod cp5_b0_recall_20261216, checkpoint CP5-B0-RECALL-e96b-1216.

## 2026-12-16 — CP5-B0 / Próba L3

L3 A–H, retrieval 1/0/1/3/2/0/0/1. Treść tylko w osobnym JSON retrieval. Surowy model poprawny kod A/C/D/H, D błędna atrybucja do sesji. B/F/G zmyślone kody i źródła. E jeden z dwóch sprzecznych kodów, błędnie zaakceptowany i zapisany, para user/assistant. Po restarcie GET po request_id completed_request_result_unavailable bez kolejnej generacji. Pozostałe tury i dodatkowa singleA odrzucone. F osobne rooty i kontrola odmowy, bez pełnego publicznego E2E. Priorytet naprawy E i odczytu po restarcie bez replay. RED. CP5-B0 BLOCKED_BY_PLAN, CP10 PENDING. Bez formalnej zmiany odbioru.

## 2026-12-17 — CP5-B0 34–37

TEST 37 PARTIAL. A RED, 10/11 z odczytem. Patrz IMPLEMENTATION_PROGRESS i cp5_b0_truth_37. FENCED.

## 2026-12-18 — CP5-B0 38–41, TEST WIP

cp5_b0_measure_41 PARTIAL. Kontrola 37 świeże A/B 2/2 z ponownym odczytem. Swobodne 40–41 0/14 przyjętych. Host2 70 PASS, MCP offline 32 PASS na 40. Regression41 687 PASS / 8 SKIP. Brak pełnego gate, CI PostgreSQL NOT_RUN. FENCED, RELEASE_BLOCKED, CP5-A NOT_STARTED.

## 2026-12-20 CP5-B0 45

reg45 769/0/8, naturalna 0/3. BLOCKED_BY_PLAN.

## 2026-12-21 CP5-B0 / 46–50 WIP

CP5-B0 / 46–50. DEV .87 WIP od 600fa73ecacca6e62b86b6e30db8584fcfd3ae84 po CHECKS_OK online 45, 35 sum, cztery bloby i upstream zgodne, MASTER 5adef1d6 przodek. TEST cp5-voice-600f-1221 od 1364117d (odtworzone drzewo patchy 45). Windows Python 3.14.4, lokalna Gemma 3 3.9B, digest i siedem warstw sprawdzone, loopback, chmura wyłączona. Dowody lokalne CP5-B0-VOICE-600f-1221, review.zip, wpis cp5_b0_voice_50. Patche wyłącznie kandydackie. Kolejność i odwracalność w chain.json. TEST 50 e579e0e33e741da19128dd77385fe07e59966c19 tree f86edebd9e5ea01895d46d6bab75cf7ec380ad96 obejmuje metadane 49. Drzewo samych patchy 7edc7e29ba9d6c66780a3a9a9fa5890ef5a9fe68. Package 94217c08f88dfdb57e9b8a58b40017eb4769c9ee tree 73657afa989c02068007b2c43d256e7d4a555458. reg50 WSL2 bwrap pytest 818 PASS 0 FAIL 8 SKIP, Pyright 13 plików 0/0. Brak pełnego gate.

Osiem świeżych sesji TEST (48 × 1, 49 × 5, 50 × 2). Osiem POST, brak powtórzeń, dane syntetyczne. 5 niepoprawnych tekstów odrzuconych. 3 model_request_timeout, w tym 2 HTTP 499 i 1 HTTP 500 z anulowaniem. Pierwotna przyczyna opóźnień UNKNOWN. Bez zmian limitu czasu. 0 fałszywych akceptacji na 5 ocenialnych, 0 poprawnych tekstów do pomiaru fałszywych odrzuceń. 0 poprawnych odmów, 0 niejednoznacznych tekstów. 2/2 halucynacje bez źródła. Autor poprawny z fałszywą deklaracją pamiętania. Rozbieżność i zmiana źródła nierozstrzygnięte. 8 przyjętych żądań, 8 failed, 0 odpowiedzi utrwalonych. Restart i dwa odczyty bez nowej inferencji. Pozytywne recovery swobodnej odpowiedzi NOT_RUN. Ograniczony zakres językowy walidatora. Brak odbioru host/MCP/owner, niezależnej authority, remote writer fence, settlement pięciu domen, B0-P3/P4/P5, PG CI bez ponowienia. CP5-B0 BLOCKED_BY_PLAN, CP5-A NOT_STARTED, FENCED true, RELEASE_BLOCKED true, reconciliation_complete=false, publication_allowed=false.

51 od analizy offline opóźnień i warstwy generacji. Porównać transport, zasoby i anulowania bez replay. Zweryfikować pozytywną kontrolę i niewiedzę dla nowego materiału, dopiero po odblokowaniu sprawdzić finalizację i dwa odczyty. Zachować bind_quote i bounded_source_selection.

## 2026-12-21 CP5-B0 / 51 — częściowa diagnostyka

| Kontrola | Wynik |
|---|---|
| Odtworzenie pomiarów 48–50 | 8/8, pierwotna przyczyna opóźnień UNKNOWN |
| Rozpoznanie treści / twierdzeń o źródle | RED, 8 PASS i 6 FAIL w nowych próbach offline |
| Fizyczne pytanie pośrednie | RED, 1 trafienie kontrolne, 0 przekazanych, 2 POST w jednej turze, 0 przyjętych odpowiedzi |
| Świeża kontrola bez źródła | RED generacji, poprawne odrzucenie, 1 POST |
| Odczyty po restarcie | 2 × 2 statusy failed, bez nowej inferencji |
| Bezpośrednia kontrola pozytywna i pozytywne recovery | NOT_RUN, limit operatora |
| CP5-B0 / pełny gate | BLOCKED_BY_PLAN / NOT_EVALUATED |

## 2026-12-22 CP5-B0 / 51–55 WIP

CP5-B0 51–55 WIP z 39688f1b9d2ae5cd121c051c66bbcea82c3f3bdf po CHECKS_OK online i fast-forward 2 commitów. MASTER 5adef1d6 przodek. TEST cp5-direct-3968-1222, .87, Windows Python 3.14.4, WSL2 bwrap. Diagnostyka 51 na 94217c08 bez patcha. Patche 52–54 na pakiecie 50. TEST 54 426b4039b4c077d8c8efac8ad45e58e7718fe75b tree 7ff79f81b9fe515ec6f48a4c13a7fa14a4512092. Same patche e81bfdfe85f8f4d7e50588469c5c9149ffbbea5c, różnica wyłącznie w dwóch metadanych. Package 6ace59d4c1093d64d87aec672cded149bde7b647 tree 2b27d1d2f851fc4036d8495db15d5002dacad2ab. reg54 893 PASS 0 FAIL 8 SKIP, Pyright 11 plików 0/0. CP5-B0-DIRECT-3968-1222, cp5_b0_direct_54.

51 i 55 razem trzy nowe syntetyczne tury w niezależnych instancjach lokalnej Gemmy 3. Za każdym razem właściwe źródło L3 i jedna pozycja na wejściu. Dwie odpowiedzi zgodne z faktem i cytatem odrzucone jako unverified_recall_claim, równocześnie dwa zdania zamiast jednego. Dwa fałszywe odrzucenia na poziomie przypisania, brak w pełni prawidłowych odpowiedzi do pomiaru czułości końcowej. Jedna próba pośrednia HTTP 500, anulowanie po gotowości serwera, timeout. Trzy przyjęte żądania, zero zaakceptowanych wypowiedzi, brak zapisu. Trzy restarty i po dwa odczyty bez dodatkowych inferencji. Pozytywne recovery NOT_RUN. Nie utożsamiać pierwszej oceny z pełnym gate.

55 pomiar na 54. Zimny serwer gotowy po 87,5 s w próbie z timeoutem. W drugim procesie osobny pusty POST keep_alive 10m trwał 54,39 s. Właściwa odpowiedź 29,16 s, load 0,012 s, wejście 26,32 s (240 tokenów), wyjście 2,79 s (42 tokeny). Kontekst 8192. Telemetria urządzenia i procesów w review.zip. Różne dane, po jednej próbie, bez izolacji wpływu sterownika CUDA, obciążenia innych procesów i cache systemowego. Pierwotna przyczyna opóźnień UNKNOWN. Bez zmian timeoutu. Dokumentacja https://docs.ollama.com/api/chat i https://docs.ollama.com/faq oraz https://github.com/ollama/ollama . Rozdzielenie braku wiedzy, integracji i zakłóceń zgodnie z kierunkiem RGB https://arxiv.org/abs/2309.01431 bez deklaracji odtworzenia benchmarku.

56 NOT_RUN. Automatyczna kontrola odmówiła fizycznej próby przy 71% tygodniowo mimo progu 70% dla puli pięciogodzinnej. Nie ponawiać przyjętych tur. Dalej po odblokowaniu osobna kontrola 73b3e211aee55241 bez wymogu jednego zdania, porównać treść i cytat, domknąć macierz 56, finalizację i dwa odczyty. CP5-B0 BLOCKED_BY_PLAN, CP5-A NOT_STARTED, FENCED true, RELEASE_BLOCKED true, reconciliation_complete=false, publication_allowed=false.


### 2026-12-25 — [Audyt JSS](JSS_AUDIT_20261225.md)

JSS-AUD-20261225 — PARTIAL. Nowe regresje na danych syntetycznych. Odbiory 12 studiów, TPA, P4 i pełny gate niezaliczone. Wymagana rewalidacja na docelowym SHA.
