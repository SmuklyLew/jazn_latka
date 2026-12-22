# Konsolidacja dokumentacji 127.30.20 — stan i zasady pracy

> **2026-12-15 · RELEASE_BLOCKED · po batch 23** — [postęp](IMPLEMENTATION_PROGRESS.md) i [manifest](EVIDENCE_MANIFEST.json) cp5_b0_review_20261215 uzupełniają poniższy stan 01–20. Łącznie 25 patchy. Windows TEST 3d5b9c16 528 PASS i 67 SKIP. WSL 64 PASS na wcześniejszym 1f29b13f. Pakiet review-14 dotyczy wyłącznie 7b4824c3. Bez niezależnej akceptacji i publikacji. Zakres 66 ścieżek do ponownej kontroli z najnowszymi wpisami, patche i pakiet poza MASTER.

## 2026-12-15 — RELEASE_BLOCKED · zakres do odbioru

W [manifeście](EVIDENCE_MANIFEST.json) obowiązuje lista docs_reconciliation_3c6c98fc.docs_only_review_allowlist z decyzjami per plik w docs_review_20261215. Na świeżej gałęzi docs/* z ponownie sprawdzonego MASTER pobrać dokładnie 66 dokumentów ze zweryfikowanego commita dokumentacji. Sprawdzić diff względem aktualnej bazy i odłożyć każdą kolizję do uzgodnienia. Nie kopiować manifestów pakietu z WIP.

- #487 obejmuje 35 identycznych i 16 rozszerzonych dokumentów względem wejściowego WIP. W 15 zachowano tekst, w JSON wszystkie oryginalne wartości. Pozostałe 13 ścieżek audytu i CP9 wyłączyć. Dodać 15 ścieżek listy spoza PR. Nie scalać obu zestawów.
- W pochodnej docs/* zachować linki wewnętrzne. Dla 20 plików i sześciu katalogów dowodów poza wyborem użyć https://github.com/SmuklyLew/jazn_latka/ z segmentem blob lub tree, SHA 3c6c98fc7e543feea6a057c846b343255ec544be i ścieżką z pola links. Katalog inherited/v127.30.10 pozostaje lokalny. Numery linii odnoszą się do wejścia, dopasować po celu. Nie zmieniać kopii inherited ani historycznych list. Ścieżki tekstowe artefaktów w inwentarzach rozwiązywać względem ich własnych źródeł.
- #488 pozostawić w osobnym przeglądzie sześciu plików operacyjnych. #489 i #491 poza 66. Trzy bloby #489 potwierdzone także w #491 i MEM, przyjąć raz po osobnym odbiorze. Dodatkowe 38 z #491 oceniać oddzielnie. Przy zwrocie zatwierdzonej dokumentacji do MEM zachować lokalną sekcję MRS-P00 i porównać jej wartości z mem_reference.

Dalsze sekcje dokumentują poprzednie punkty odniesienia.

**Data:** 2026-12-08. **Zakres:** wyłącznie dokumentacja; **RELEASE_BLOCKED**, CP10 PENDING. Nie jest to deklaracja zamknięcia T00, uruchomienia runtime ani publikacji SYSTEMU.

## 1. Kanoniczne źródło i rozdzielenie wersji

- Baza gałęzi docs: MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; PACKAGE_VERSION tego kodu: `16.3.25.5.116.0.34.94.6.74`.
- Najnowszy sprawdzony zdalny zbiór dokumentów z gałęzi audytu CP10: [`d5ce0e6c30994edb010bccd985f77858b011d318`](https://github.com/SmuklyLew/jazn_latka/tree/d5ce0e6c30994edb010bccd985f77858b011d318/docs/project/releases/v127.30.20); kod źródłowy tam ma wersję `16.3.25.5.116.0.34.94.6.127.30.10.87`.
- Lokalny kandydat `16.3.25.5.116.0.34.94.6.127.30.10.90`, commit `16d0ba44dd3cfb5049913e4024c3eb1b6929d937`, według raportu operatora. Nie jest opublikowanym kodem MASTER ani zdalnym odbiorem CI.
- Docelowa modernizacja `127.30.20` pozostaje zgodna z [IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md), [GATE_DEPENDENCIES](GATE_DEPENDENCIES.md) i [RELEASE_SCOPE](RELEASE_SCOPE.md). Dokumentacyjna konsolidacja nie zmienia PACKAGE_VERSION ani nie daje uprawnienia do dystrybucji. Kolejne poprawki SYSTEMU na linii stabilizacyjnej mają wersję zgodną z rzeczywistym źródłem i AGENTS; pełne wydanie wymaga wszystkich bramek do A7.

## 2. Pochodzenie, porównanie i zachowanie danych

Przegląd gałęzi odnalazł dziewięć starszych źródeł dokumentacji w historii gałęzi audytowej, z następującymi przypiętymi HEAD:

| Gałąź | Commit |
|---|---|
| fix/v12730-10-to-v12730-20 | `19f2cf32b8af0aa3623916748aebcf015b1c0939` |
| fix/dev-checkpoint-tools-20261202 | `e93f620b98ee4604f4f4385806868e7af5f70d8e` |
| fix/v12730-10-to-v12730-20-01 | `74a2668e0bf3d768f44f5914721887813e87ce89` |
| fix/cp9-submit-ack-recovery-20261203 | `63895e496be65cba5c4deeef86ed2c0ce7783b26` |
| fix/v12730-10-78-runtime-resilience-hardening-20261203 | `8a5f7172c557d3aca13a1602a763b1f7cccc3a82` |
| wip/v12730-10-78-cp10-codex-checkpoint-20261204 | `0003f80dfc88dc5147febc15305c1e664f670313` |
| wip/v12730-10-79-pyright-cp10-20261204 | `01048cc827f7cd9218b52632225919bf8a7842cd` |
| update/v12730-10-to-v12730-20 | `80bf342eb1c222eb1329f15506fb69fbc30d0231` |
| wip/v12730-10-81-cp10-lifecycle | `38426ff6a219c3c3b1c2362abdbbd2857c21e8ea` |

W sprawdzonych wykazach katalogu żadna z wcześniejszych pozycji głównych nie została usunięta. Plan, DAG i macierz odbioru zachowują poprzednie wymagania. Cztery wcześniejsze rewizje IMPLEMENTATION_PROGRESS są pełnymi prefiksami źródłowej wersji .87; zmiana nazwy historycznej sekcji .80 w checkpoint nie zmienia jej treści. Zmienione rewizje ADR, zakresu, ewaluacji i traceability zachowują decyzję 2026-12-02 o SYS-14 O, SYS-13 M oraz zatwierdzeniu kandydackich celów EV przed zamrożeniem baseline. Nie ma podstaw do przywracania wcześniejszego U ani ogłoszenia freeze.

[Inwentarz źródła](SOURCE_INVENTORY_20261208.json) obejmuje wszystkie 101 blobów katalogu (61 dokumentów MD/JSON i 40 historycznych artefaktów innych typów). Dokumenty MD/JSON są przeniesione jako oryginalne bloby albo uzupełnione z zachowaniem przypiętego oryginału. Dziesięć odziedziczonych dokumentów v127.30.10 zachować dokładnie. [Indeks artefaktów](HISTORICAL_ARTIFACT_INDEX.md) zachowuje ścieżkę, SHA i link do każdego z 40 oryginałów, bez dołączania wykonywalnych skryptów i patchy do MASTER. Odwołania w dawnych raportach do tych ścieżek odnoszą się do wskazanego źródłowego commita.

Zakres przeglądu: 647 zdalnych gałęzi po utworzeniu docs; sprawdzono wskazane gałęzie rozwojowe, wcześniejsze docs/* i MASTER. Nie sprawdzono osobno drzewa każdego z setek historycznych HEAD; nie ma dowodu pełnego audytu semantycznego każdej historycznej rewizji ani aktualnego kodu. Każdy nowo odkryty unikalny obowiązek należy dołączyć bez utraty oryginału. Kopiowanie oryginalnych blobów nie jest dowodem rozliczenia wymagań T00.

## 3. Zasada operatora — niezależny cykl dokumentacji (2026-12-08)

MASTER jest kanonicznym źródłem zatwierdzonej dokumentacji oraz oddzielnie odbieranego stabilnego kodu. Dla każdej kolejnej aktualizacji dokumentacji:
1. Utwórz nową gałąź `docs/<temat>` bezpośrednio z aktualnego MASTER. Nie twórz jej przez merge gałęzi wip/fix/update ani przez kopiowanie całego ich drzewa.
2. Przypnij SHA źródłowych dokumentów oraz zakres. Zmieniaj wyłącznie uzgodnioną dokumentację; historyczne dowody pozostają immutable, rejestr postępu append-only. Zmiany normatywne wymagają zapisanej decyzji operatora.
3. Porównaj drzewo/PR względem aktualnego MASTER; wyklucz kod SYSTEMU, testy wykonywalne, workflow, konfigurację, version.py, MEMORY, sekrety i nieautoryzowane metadane. Sprawdź spójność linków, schematy JSON, zachowanie inherited, źródła, statusy i CI. Jeżeli docs należą do static_package, rozlicz integralność przez kanoniczne narzędzia przed dystrybucją; nie edytuj manifestów ręcznie ani nie omijaj nieudanych kontroli.
4. Scal do MASTER przez PR dopiero po weryfikacji zgodności, aktualnego HEAD, wymaganych checks i zgody operatora. Zgoda z 2026-12-08 obejmuje tę konsolidację dokumentacji po pozytywnej weryfikacji, nie merge kodu .90, publikację SYSTEMU ani zmianę ochrony gałęzi. Nie wymuszać merge/force push i nie zatwierdzać własnego PR w imieniu operatora.
5. Uzgodnij aktualną dokumentację z gałęziami implementacji przez oddzielny docs-only merge/cherry-pick po weryfikacji zmian, bez przeniesienia starszego kodu MASTER do DEV na ślepo. Przy konflikcie dokumentacji użyj rejestru decyzji i dokładnych blobów, nie automatycznego wyboru wersji.
6. Gałęzie fix/*, wip/* i update/* rozwijają kod; scalenie kodu wymaga osobnego odbioru. Każdy checkpoint dowodowy rozróżnia MASTER, zdalny source SHA, lokalne testowane drzewo i final metadata SHA.

## 4. Aktualny stan CP10

Szczegóły dowodów i kolejnych wersji: [IMPLEMENTATION_PROGRESS](IMPLEMENTATION_PROGRESS.md) oraz [EVIDENCE_MANIFEST](EVIDENCE_MANIFEST.json). Ostatni GREEN dotyczy lokalnej regresji i fizycznego restartu, nie pełnego CP10.

| Obszar | Stan |
|---|---|
| .87 — historyczna phase-2 i awaria przed COMMIT | zachowane osobne odbiory CI, CP10 PENDING |
| .88 — fizyczny A → B | RED |
| .89 — celowane 12/12, native exit 1/1, A → B | GREEN w badanym zakresie |
| .89 — A → B → C | RED: crash_committed_binding_unverified |
| .90 — celowane 26/26, Windows | GREEN, working tree przed commitem |
| .90 — A → B → C i A → B, Windows | GREEN, commit `16d0ba44dd3cfb5049913e4024c3eb1b6929d937` |
| Cross-instance authorization / awaria podczas phase-2 | pełny zakres PENDING, historycznych PASS .87 nie przenosić automatycznie |
| Wspólny monotoniczny deadline stop | PENDING |
| Pełna zamrożona regresja Windows/Ubuntu, Pyright, metadata/CI dla aktualnego SHA | NOT_RUN lub brak aktualnego dowodu |
| CP10 formalny, CP5/Stage05, T00, CP7, A1–A7 | niezakończone; obowiązuje pełna macierz i DAG |

Nie rozpoczynać dalszej zmiany kodu na podstawie tego zestawienia zamiast rozliczenia obowiązków. Bez zmian numeracji 127.30.20 i bez przenoszenia .90 na MASTER. Następne kroki: zamknąć dokumentacyjny przegląd i sprawdzić wymagane kontrole, potem zgodnie z DAG rozliczyć T00 i pozostałe obowiązki CP10, zachowując wyniki RED/GREEN; nie promować CP10 do PASS bez pełnej macierzy.

## 5. Rozbieżności pozostawione jawnie

- J-012 / SYS-02: wymóg docelowego ordinary-chat remote-only z zatwierdzonej korekty 2026-11-24 jest nadal zapisany w planie i Security. Bieżące AGENTS.chatgpt.md na MASTER określa hybrid/adaptive ingress (remote-first, verified local, bounded bootstrap, fail-closed). To różne stany kontraktu; nie nadpisujemy po cichu historycznej decyzji. Obowiązujące instrukcje hosta stosować w ich zakresie. Przed zamknięciem SYS-02/J-012 operator musi jednoznacznie uzgodnić docelową politykę, a jej zgodność sprawdzić w rzeczywistych testach. Bez zmiany loadera, auth, produkcji ani scope przez ten PR.
- SYS-14 O / SYS-13 M: decyzja 2026-12-02 obowiązuje, mimo starych sformułowań U w historycznych raportach. Progi EV są kandydackie zaakceptowane, freeze nie nastąpił.
- T00-A/B nadal PARTIAL; T00-C decyzja zakresu przyjęta, gate BLOCKED; T00-D baseline i freeze NOT_RUN/BLOCKED; T00-E plan przyjęty z warunkami, gate BLOCKED. Wymagania atomowe, reverse mapping i actual owner/effect graph pozostają otwarte. Pełne A7 i dystrybucja nadal RELEASE_BLOCKED.

## 6. Granice weryfikacji

Praca przez GitHub API, bez dostępu do lokalnego Windows worktree i bez uruchamiania Jaźni. Raporty .88–.90 pochodzą z przekazanych przez operatora wyników PowerShell; nie wszystkie oryginalne JUnit/JSON i SHA-256 są dostępne zdalnie. Pinned local SHA nie jest dowodem zdalnego commita. Przed formalnym odbiorem zachować i niezależnie zweryfikować oryginalne artefakty (redacted), środowisko, manifest przypadków i source/final SHA. Nie umieszczać prywatnej MEMORY, workspace, tokenów ani surowych prywatnych logów w Git.

## 7. Uzupełnienie — aktualizacja dokumentacji na aktywnym DEV

Decyzja operatora 2026-12-08: wzmocnić ciągłość przez obowiązkowy zapis każdego etapu także na gałęzi, na której powstaje kod. [DEVELOPMENT_CONTINUITY.md](../../DEVELOPMENT_CONTINUITY.md) jest ogólnym kontraktem operacyjnym. Gałąź update/127.30.10-to-127.30.20-wzmocnienie-ciągłości oparta jest na .87, importuje dokumenty z PR #487 bez zastępowania historycznych artefaktów wykonywalnych już istniejących w DEV. Opis wykluczenia skryptów z MASTER w sekcji 2 pozostaje właściwy dla docs-only PR. Nowa gałąź nie zawiera lokalnego kodu .90; formalny CP10 PENDING. Nie zmienia polityki ingress, wersji ani kolejności gate.

## 2026-12-14 — RELEASE_BLOCKED · reconciliation at 3c6c98fc

Current evidence takes precedence over older snapshot counts. See [progress](IMPLEMENTATION_PROGRESS.md), [evidence](EVIDENCE_MANIFEST.json) entry docs_reconciliation_3c6c98fc and [consolidation](CONSOLIDATION_STATUS.md). CP5-B0 batches 01–20 cover 22 reversible patches. Isolated TEST 7b4824c3eb13d2d764641330b5d3cdd83e108833 recorded 509 passed, 67 skipped across disjoint reports. No WIP runtime activation. T00-A/B partial, T00-E blocked, CP10 pending. No acceptance or deployment.

MASTER 5adef1d6 has neither release tree. SYSTEM DEV 09426375, MEM f2c6cc3a and WIP share all ten v127.30.10 files, tree e50f10685bafe412971111fd94659a153929005f. Nine inherited copies match. The source progress log has twelve additional lines. Keep both versions and all historical checkpoints. Full historical external artifact custody remains unverified.

Selective docs PR from fresh master only. Use the exact 66-path review allowlist in the manifest, taking the reconciled versions of these eight registers and entry points. Review every JSON and link before transfer. Link excluded evidence to immutable WIP blobs. Exclude patch_candidates, cp9-candidate, chatgpt-audit, scripts, workflows, private records and metadata from the content selection. Preserve historical inventories. No wholesale branch import.

#487 has 64 paths, 16 differ against WIP. Reconcile individually before superseding. #488 has six operational files, all differ from WIP and need separate contract review. #489 has three docs/memory paths identical in MEM and #491. Take once. #491 adds 37 memory-affect-learning files and docs/plans/RESEARCH_EVIDENCE_BASE.md beyond those three. Keep separate subject review. MEM differs from SYSTEM in release progress and evidence for MRS-P00. Preserve that entry independently and sync approved documentation back without replacing MEM progress.

All four PRs failed both memory-cloud jobs because setup-python could not resolve x64 Python 3.12.9 on Ubuntu 26.04. #487 Windows cleanroom timed out on /live, /status-lite, /live. Underlying latency cause unknown. #488 host spawn failed three loader assertions per OS including missing materialization and cognitive wording and unexpected run.py. Windows and Ubuntu regression reported 24 failures each. See exact job and node lists in manifest. No CI fixes or approval inferred.

## 2026-12-15 · CP5-B0 · B24–25

MASTER 5adef1d6, SYSTEM DEV 09426375, MEM DEV f2c6cc3a, WIP 17325def. Otwarte PR na master, kontrole success/failure/skipped dla #487 e05f9ba4 34/3/2, #488 draft a5704474 36/7/2, #489 draft 03849efa 35/2/2 i #491 draft 8b240e35 35/2/2. Oba Ubuntu memory-cloud czerwone wszędzie, dodatkowo Windows cleanroom #487 i verify, host spawn, PowerShell #488. REST check-runs po 401 GraphQL. Sam status nie ustala przyczyny. Bez merge. Rozróżniać infrastrukturę, loader i kod SYSTEMU wg poprzedniej diagnozy.

git diff -U0 6d5f40cf e2856823 wykazuje wyłącznie dopisek 1017–1028 historycznego postępu v127.30.10. Zachowano snapshot. Źródłowe .80 obejmuje stop klienta 505/505, .81 obejmuje 577/578, po korekcie 22/23 i dwa fizyczne RED osierocenia procesu. Nie przypisywać .90. Do przeglądu docs-only z aktualnego MASTER wybrać nowe wpisy ośmiu rejestrów i odnośnik do źródłowych linii ponad dotychczasowe uzgodnienie, po porównaniu PR i nowszych wpisów. Wyłączyć patch_candidates, workflow, kod, testy, ZIP i lokalne dane.


## 2026-12-16 — CP5-B0 / TEST POSIX i finalizacja hosta

64 PASS POSIX na 74aea557. Test funkcjonalny dotyczy osobno d3cf854b. Nie rozszerza zakresu transferu docs-only. Zachować wcześniejsze rozliczenie CP10 i wyłączenia artefaktów TEST. Bez ponownej weryfikacji PR w tym kroku.


## 2026-12-16 — CP5-B0 / Admission i dostarczenie

27 patchy na cb2e1da7 dziedziczyło manifest źródła 5a51837d. 56 nowych i 7 zmienionych ścieżek przed patchami, kolejne 37 i 24 w patchach. Zgodność całego zbioru różnic z weryfikatorem. Osobno 14 plików CRLF na starcie, odtworzono bajty Git i sprawdzono tree. Metadane wyłącznie osobnych pochodnych TEST. Patch 28 poza transferem docs-only.


## 2026-12-16 — CP5-B0, pamięć długoterminowa, kandydaci 29–30

Dwa patche wyłącznie w patch_candidates. WIP bez integracji kodu. TEST 30 potwierdza odczyt L3 i kontekst MCP. Wymagane dalsze B0-P3/P4/P5, obserwator PostgreSQL, aktualny writer fence, niezależna authority, settlement pięciu domen i recovery. CP5-A bez przejścia. FENCED, reconciliation_complete=false, publication_allowed=false.

Dowody w EVIDENCE_MANIFEST.json pod cp5_b0_recall_20261216, checkpoint CP5-B0-RECALL-e96b-1216.

## 2026-12-22 CP5-B0 / 51–55 WIP

53 artefakty w kolejności chain.json od 069869afba9306aaa190c3d28226d7b750383458 zastosowano w niezależnym indeksie i odwrócono w odwrotnej kolejności z kontrolą wszystkich drzew, blobów i SHA-256. Brak konfliktów tekstowych w tej kolejności. Etap 51 i pomiary 55 bez własnego patcha. Indeks integration.json wiąże artefakty z modułami, testami, poprzednikami i wpisami źródłowymi wyników historycznych. Brak odrębnego tested SHA pozostaje UNKNOWN. Nie przypisano indywidualnych PASS na podstawie regresji zbiorczej.

T00-A/B PARTIAL, C zakres przyjęty z blokadą gate, D baseline i freeze otwarte, E plan warunkowy. Konieczne rozliczenie wymagań atomowych, odwrotnego mapowania i właścicieli skutków. B0 wymaga kolejno independent generation registry, durable snapshot recovery, B0-P3 restore paths, P4 mutation sinks i lock order, P5 fizycznych przerwań i recovery. Pozostają Independent Authority i reviewed pin, remote writer fence, settlement Phase2, Admission, Rest, Sync, Background. Bez powtórki PG16. CP5-A AUD-006 i 004/005 po B0. CP5-B AUD-001–003/014, generacje i FTS po A. CP5-C AUD-007–012, projection, lineage i retry po B. ST05-CLOSE wymaga również wcześniejszych Stage00–04, F01–08, F01-D.4 CP1–9 i OR01–06. CP10 zachowuje dotychczasowe zależności i osobną procedurę uzgodnienia źródeł. CP6 dopiero po zamknięciu ST05, Stage06–13 i AUD-013/015/016 w zakresie CP6. CP7 odbiór A–F, OR, CI i rollback. Potem kolejno A1 audyt, A2 konsolidacja, A3 MEMORY, A4 NLP, A5 ciągłość, A6 Studia, A7 pełny odbiór na finalnym SHA. Bez zmiany DAG i bez formalnej gotowości integracji.
