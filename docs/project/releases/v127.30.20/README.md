# JAŹŃ v127.30.20 — dokumentacja kontynuacji

> **2026-12-15 · RELEASE_BLOCKED · po batch 23** — [postęp](IMPLEMENTATION_PROGRESS.md) i [manifest](EVIDENCE_MANIFEST.json) cp5_b0_review_20261215 uzupełniają poniższy stan 01–20. Łącznie 25 patchy. Windows TEST 3d5b9c16 528 PASS i 67 SKIP. WSL 64 PASS na wcześniejszym 1f29b13f. Pakiet review-14 dotyczy wyłącznie 7b4824c3. Bez niezależnej akceptacji i publikacji. Zakres 66 ścieżek do ponownej kontroli z najnowszymi wpisami, patche i pakiet poza MASTER.

> **2026-12-15 · RELEASE_BLOCKED** — [Konsolidacja](CONSOLIDATION_STATUS.md) i [postęp](IMPLEMENTATION_PROGRESS.md) obejmują batch 01–20. [Manifest](EVIDENCE_MANIFEST.json) wiąże 22 patche z dowodami TEST. CP5-B0 pozostaje FENCED. Poniższe datowane stany zachowują znaczenie historyczne.

> **Aktualizacja 2026-12-08 — konsolidacja:** bieżący punkt wejścia to [CONSOLIDATION_STATUS.md](CONSOLIDATION_STATUS.md). Zdalne źródło dokumentów .87, lokalny kandydat .90 (26 celowanych + 2 fizyczne PASS), formalny CP10 PENDING, wydanie 127.30.20 RELEASE_BLOCKED. Poniżej zachowano historyczną bazę i wszystkie wcześniejsze wymagania. MASTER ma zawierać zatwierdzoną dokumentację niezależnie od niedokończonego SYSTEMU; proces docs/* w dokumencie konsolidacji. Historyczne patche i harnessy: [HISTORICAL_ARTIFACT_INDEX](HISTORICAL_ARTIFACT_INDEX.md); pełny [inwentarz źródła](SOURCE_INVENTORY_20261208.json).

**Status: PLAN / RELEASE BLOCKED / brak wdrożenia.** Data: 2026-12-01.
Bazą jest v127.30.10.74, commit 1bde4846a25535b35806568a9fc6ff5d71eec867, tree 5d4be7833c6575048c0e0a70a1a9701784a92ac8. Gałąź robocza: fix/v12730-10-to-v12730-20.
Wersja docelowa 127.30.20 nie jest deklaracją aktywnego runtime. Niniejsza zmiana jest dokumentacyjna; nie podnosi numeru w version.py. Kod i kontrakty źródłowe pozostają bazowe. Pierwszy patch SYSTEM w nowej linii musi podnieść i zsynchronizować wersję zgodnie z AGENTS.

## Jak rozpocząć pracę

1. Przeczytaj nadrzędny AGENTS.md i AGENTS.codex.md; dla konkretnego zakresu właściwe runbooki oraz kontrakty. Zweryfikuj branch, HEAD, worktree i uprawnienia.
2. Przeczytaj [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) oraz [INHERITED_REQUIREMENTS.md](INHERITED_REQUIREMENTS.md). Zachowaj wszystkie wcześniejsze zobowiązania; identyczne kopie poprzednich dokumentów znajdują się w [inherited/v127.30.10](inherited/v127.30.10).
3. Odczytaj [audyt red.1](audits/AUDYT_TECHNICZNY_I_ARCHITEKTONICZNY_SYSTEMU_JAZN.red.1.md) i [DEFECT_REGISTER.md](DEFECT_REGISTER.md). Nie traktuj ustaleń statycznych jako dowodu eksploatacji.
4. Wybierz pierwszy niezaliczony gate zgodnie z zależnościami; zobacz [IMPLEMENTATION_PROGRESS.md](IMPLEMENTATION_PROGRESS.md) i [ACCEPTANCE_MATRIX.md](ACCEPTANCE_MATRIX.md). Nie rozpoczynaj Stage 06 przy otwartym Stage 05.
5. Ustal metody i dowody według [ARCHITECTURE_AUDIT.md](ARCHITECTURE_AUDIT.md), [SECURITY_AND_AUTHORITY.md](SECURITY_AND_AUTHORITY.md), [MEMORY_AND_COGNITION.md](MEMORY_AND_COGNITION.md), [STUDIO_PARITY.md](STUDIO_PARITY.md) i [RESEARCH_SOURCES.md](RESEARCH_SOURCES.md). Zapisuj dowody w istniejących kanonicznych mechanizmach, indeks w [EVIDENCE_MANIFEST.json](EVIDENCE_MANIFEST.json); [FINAL_REPORT.md](FINAL_REPORT.md) nie jest jeszcze raportem odbioru.

## Rozdzielenie historii
- Etapy 00–14 oryginalnego planu v127.30.10 pozostają wiążącymi zobowiązaniami zakresu. Stage 05, F01-D.4 oraz jego CP1–CP9 nie są tym samym co CP0–CP7 operator-acceptance-hardening.
- Historyczny PC OR01–06 (2026-11-26, commit 282dc4e...) i późniejszy OR-01–07 (wersja .65) są odrębnymi odbiorami. Nie przenosić PASS między nimi.
- Odbiór CI .74: 11/11 dla źródłowego 12b58118..., późniejszy HEAD metadanych 1bde4846... zweryfikowany w głównych zadaniach; nie oznacza odbioru nowej gałęzi ani F01-D.4.
- Wszystkie 16 AUD pozostają do rozliczenia; 13 otwartych, 3 częściowo zabezpieczone (005,009,010). Nie podważa to zaliczonych regresji CP0–CP5 w ich wcześniejszym zakresie.
- Nie rewiduj archiwalnych dokumentów. Sprzeczne lub nieaktualne informacje rozstrzygaj w nowych wpisach z SHA, datą, dowodem i uzasadnieniem; brak dowodu pozostaje UNKNOWN/NOT_RUN/BLOCKED.

Dokumenty są dla programisty/operatora, nie promptem tożsamości. Wykonanie wymaga kodu, autorytatywnego runtime i dowodów. Nie modyfikuj master, produkcji ani prywatnych danych bez odrębnego zlecenia.

## Rewizja 2 — dokumenty uzupełniające (2026-12-01)
- [Zakres i wymagania systemowe](RELEASE_SCOPE.md): M/O/E/D/U, pełne wydanie != stabilizacja.
- [Zależności gate](GATE_DEPENDENCIES.md): T00-A–E, CP5-B0, Stage14 w CP7, A7 końcowy odbiór.
- [Traceability](REQUIREMENTS_TRACEABILITY.md): SYS/AUD/J/F/OR, mapowanie do testów i obowiązek rozliczenia atomowych wpisów.
- [Decyzje architektoniczne](ARCHITECTURE_DECISIONS.md): kontrakty i warunkowe decyzje, nie pozorne wdrożenie.
- [Ewaluacja](CAPABILITY_EVALUATION.md), [autonomia](AUTONOMY_CONTRACT.md), [migracja](COMPATIBILITY_AND_MIGRATION.md).
T00 pozostaje PARTIAL; kolejnym zadaniem jest rozliczenie źródłowych wpisów i akceptacja progów oraz zakresu głosu, a nie patch SYSTEM. W razie sprzeczności stosować nadrzędne wymagania operatora i szczegółowy DAG, odnotować konflikt przed pracą. Historyczne kopie i audyt pozostają niezmienione.

## Ciągłość prac rozwojowych — decyzja 2026-12-08

Obowiązuje [kontrakt ciągłości rozwoju](../../DEVELOPMENT_CONTINUITY.md). Każdy etap implementacji, diagnostyki i odbioru dokumentuj na bieżącej gałęzi DEV, niezależnie od docs-only PR do MASTER. Brak zapisu blokuje zamknięcie etapu. Nie zmienia to planu, numeracji, wymaganych bramek ani statusu CP10.

## Uzupełnienie architektury NLG i dowodów zdolności — 2026-12-08 (kandydat dokumentacyjny)

Przed dalszą implementacją uwzględnić rozdzielenie właściciela stanu, planowania wypowiedzi, modelowej realizacji językowej i kanonicznej finalizacji. [ARCHITECTURE_AUDIT](ARCHITECTURE_AUDIT.md) zawiera przypięty przekrój MASTER/DEV i mapę do audytu; [MEMORY_AND_COGNITION](MEMORY_AND_COGNITION.md) uściśla przepływ treści, [CAPABILITY_EVALUATION](CAPABILITY_EVALUATION.md) proponuje przypadki NLG-V01–08 jako rozszerzenia istniejących EV, a [ACCEPTANCE_MATRIX](ACCEPTANCE_MATRIX.md), [REQUIREMENTS_TRACEABILITY](REQUIREMENTS_TRACEABILITY.md), [SECURITY_AND_AUTHORITY](SECURITY_AND_AUTHORITY.md) i [RESEARCH_SOURCES](RESEARCH_SOURCES.md) wiążą je z dotychczasowymi wymaganiami.

To uzupełnienie nie zastępuje planu, nie zmienia DAG ani klas SYS, nie zamraża nowych progów i nie nadaje uprawnień do eksperymentu na MASTER. Pełny odbiór CP10 nadal PENDING; T00 niezamknięty. RELEASE_BLOCKED. Następny krok pozostaje uzgodnieniem lokalnego .90 i oryginalnych dowodów z autoryzowanym DEV oraz rozliczeniem CI.

## 2026-12-14 — RELEASE_BLOCKED · reconciliation at 3c6c98fc

Current evidence takes precedence over older snapshot counts. See [progress](IMPLEMENTATION_PROGRESS.md), [evidence](EVIDENCE_MANIFEST.json) entry docs_reconciliation_3c6c98fc and [consolidation](CONSOLIDATION_STATUS.md). CP5-B0 batches 01–20 cover 22 reversible patches. Isolated TEST 7b4824c3eb13d2d764641330b5d3cdd83e108833 recorded 509 passed, 67 skipped across disjoint reports. No WIP runtime activation. T00-A/B partial, T00-E blocked, CP10 pending. No acceptance or deployment.
