# Łatka / Jaźń

Etap v111: [ConversationRunner i przełączenie legacy dialogue](docs/reports/JAZN_V16_3_25_5_111_CONVERSATION_RUNNER_PROGRESS.md). Closeout real-host: [v112 evidence](docs/reports/JAZN_V16_3_25_5_112_V111_CLOSEOUT_REAL_HOST_EVIDENCE.md).
To checkpoint weryfikacji; pełna gotowość wydania wymaga terminalnych wyników wszystkich bramek.

Eksperymentalny lokalny system rozmowny budowany wokół **zweryfikowanego runtime, źródłowej pamięci, tożsamości, narzędzi, provenance i mierzalnych bramek prawdy**. Jaźń nie jest samym promptem ani pojedynczym modelem LLM.

## Instalator Windows

Wersja testowa. Najpierw przeczytaj [warunki odbioru](INSTALL_WINDOWS.md).
Po dopuszczeniu wydania użyj w pełnym folderze SYSTEMU `py install.py --check`,
a następnie `py install.py`. Wymagany CPython 3.12–3.14 x64 z Tk i pip.

## Jaźń Studio — zintegrowany panel operatorski

Nowe **Jaźń Studio 1.0** łączy status runtime, lokalne MCP,
diagnostykę Cloudflare HTTPS, zarządzanie ustawieniami i bezpieczny podgląd
przyszłych aktualizacji z istniejącymi Studiami Konfiguracji, Testów i Pamięci.

Na Windows po zainstalowaniu/aktualizacji SYSTEM uruchom:

~~~powershell
& "D:\\.AI\\.venv\\Scripts\\python.exe" -X utf8 tools/jazn_studio.py --ui window
~~~

Dostępne są również tryby tekstowe, JSON, smoke oraz odrębny build EXE bez
prywatnej MEMORY. Szczegóły i granice autoryzacji opisuje
[Jaźń Studio — instrukcja](docs/tools/JAZN_SYSTEM_STUDIO.md).
To narzędzie operatorskie i nie jest alternatywnym control plane wobec main.py.

## Najważniejsza zasada

> Prawda runtime i źródeł ma pierwszeństwo przed stylem odpowiedzi.

Styl, pierwsza osoba, nazwa folderu, ZIP, sam marker, SQLite ani obecność kodu nie dowodzą aktywnej Jaźni. ChatGPT nie wykonuje systemu przez samo czytanie AGENTS lub manifestów: uruchamia wyłącznie jawnie dostępny proces albo autoryzowane narzędzia MCP; kod Python jest właścicielem zachowania systemu. Aktywność wymaga zweryfikowanego procesu/tury zgodnie z `AGENTS.md` i właściwym runbookiem.

## Wejście dla agentów i hostów

1. przeczytaj [`AGENTS.md`](AGENTS.md) — jest krótkim routerem odpowiedzialności;
2. dla hosta ChatGPT użyj [`AGENTS.chatgpt.md`](AGENTS.chatgpt.md);
3. dla zmian repozytorium użyj [`AGENTS.codex.md`](AGENTS.codex.md);
4. dla backendu Ollama użyj [`AGENTS.ollama.md`](AGENTS.ollama.md).

Instrukcje projektu ChatGPT są wyłącznie cienkim loaderem prowadzącym do lokalnego `AGENTS.md`. Kanoniczny tekst loadera operatorskiego: [`docs/runtime/CHATGPT_PROJECT_INSTRUCTIONS.txt`](docs/runtime/CHATGPT_PROJECT_INSTRUCTIONS.txt).

**Kontrakty generowania, narzędzi i finalizacji:** [`docs/runtime/TURN_FINALIZATION_CONTRACTS.md`](docs/runtime/TURN_FINALIZATION_CONTRACTS.md) — jeden indeks źródeł, warunków bezpieczeństwa i testów.

`AGENTS.codex.md` jest projektowym runbookiem wskazywanym przez root `AGENTS.md`; nie należy zakładać, że każda niestandardowa nazwa instrukcji zostanie automatycznie odkryta przez host bez routera lub konfiguracji.

## Bieżący stan projektu

- jedyne kanoniczne źródło wersji: [`latka_jazn/version.py`](latka_jazn/version.py);
- kanoniczny układ repozytorium i polityka zależności: [`docs/project/REPOSITORY_LAYOUT_AND_DEPENDENCY_POLICY.md`](docs/project/REPOSITORY_LAYOUT_AND_DEPENDENCY_POLICY.md);
- kanoniczne założenia tożsamości, pamięci i ciągłości: [`docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md`](docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md);
- bieżący snapshot mastera i aktywnych linii pracy: [`docs/project/CURRENT_STATE.md`](docs/project/CURRENT_STATE.md);
- główny program wykonawczy v16: [`docs/plans/V16_3_25_4_TO_V17_MEMORY_AFFECT_ROADMAP.md`](docs/plans/V16_3_25_4_TO_V17_MEMORY_AFFECT_ROADMAP.md);
- warunkowy kierunek v17: [`docs/plans/V17_PLUS_SYSTEM_EVALUATION.md`](docs/plans/V17_PLUS_SYSTEM_EVALUATION.md);
- historia wydań i decyzji: [`docs/project/RELEASE_TIMELINE.md`](docs/project/RELEASE_TIMELINE.md);
- lokalny runtime bez `OPENAI_API_KEY`: [`docs/runtime/LOCAL_RUNTIME_NO_API_KEY.md`](docs/runtime/LOCAL_RUNTIME_NO_API_KEY.md).

Nie wpisuj numeru aktualnej wersji ręcznie w dokumentach operacyjnych jako drugiego źródła prawdy. Gdy potrzebny jest snapshot historyczny, zapisuj go jawnie z datą i SHA.

## Starter użytkownika i centralny dispatch

`run.py` jest publicznym **cienkim starterem**, natomiast `main.py` jest jedynym centralnym control plane systemu. Starter nie implementuje lifecycle, routingu ani komend; przekazuje argv do `main.py`.

```text
run.py
├─ --version                  -> dependency-free fast path startera
└─ main.py                    -> centralny control plane
   ├─ host-preflight / dependency bootstrap
   ├─ lifecycle + runtime overlays
   ├─ restart / reload / runtime-bootstrap / host-finalize
   ├─ latka_jazn.cli          -> parser i usługi komend
   └─ runtime / memory / cognition / affect / host bridges
```

Domyślne `python -X utf8 run.py` prowadzi do kanonicznej rozmowy. `python -X utf8 run.py <komenda> ...` przekazuje tę samą komendę do `main.py`. Bezpośrednie `main.py` pozostaje możliwe dla testów/integracji, ale użytkownik nie musi znać jego flag zgodnościowych.

## Architektura w skrócie

```text
użytkownik
  -> host / ingress
  -> run.py / thin launcher
  -> main.py / central control plane
  -> pre-response + capability + authority gates
  -> zweryfikowany runtime Jaźni
  -> task/identity/self-state context
  -> source-aware memory + retrieval + NLP evidence
  -> model capability adapter / host bridge
  -> truth/provenance/finalization gates
  -> final_visible_text
  -> trwały commit ciągłości dopiero po zaakceptowanej finalizacji
```

LLM jest **silnikiem generatywnego rozumowania/języka i capability używaną przez runtime**, ale nie jest właścicielem prawdy, pamięci trwałej, uprawnień, promotion L3 ani provenance. Te granice pozostają po stronie deterministycznego runtime.

ChatGPT, Codex i Ollama pełnią różne role wokół tego samego systemu:

- ChatGPT może być hostem, kanałem odpowiedzi i powierzchnią zewnętrznych narzędzi;
- Codex/agent kodujący zmienia repozytorium, ale sam edit/commit nie jest aktywacją runtime;
- Ollama jest backendem językowym generującym kandydata, a nie właścicielem identity/memory lineage.

v109 rozdziela przygotowanie usług (`RuntimeCompositionRoot`) od czystego
wiązania silnika (`JaznEngine`). Phase-2 hosta obsługuje `FinalizationService`:
trwała akceptacja dokładnego kandydata poprzedza projekcje do dziennika i historii.
Stan wdrożenia i rzeczywiste wyniki bramek opisuje
[raport v109](docs/reports/JAZN_V16_3_25_5_109_LIFECYCLE_FINALIZATION_PROGRESS.md).

v110 prowadzi turę przez `TurnOrchestrator` i osobne komponenty kontekstu,
pamięci, afektu, routingu, syntezy, walidacji, recovery i zapisu. Stan walidacji
wydania opisuje [raport v110](docs/reports/JAZN_V16_3_25_5_110_TURN_PIPELINE_PROGRESS.md).

## Pamięć

Docelowa pamięć jest źródłowa i rozdziela co najmniej:

- RAW/L0 — źródła, warianty i dokładne provenance;
- L1 — ograniczony stan roboczy/wake;
- L2 — pamięć krótkoterminowa i kandydaci wymagający polityki/review;
- L3 — pamięć długoterminowa tylko po jawnym request/decision/ledger.

Samo istnienie poprawnej bazy nie oznacza pamięci `ACCEPTED`. Program v16 rozróżnia stany `BUILDABLE -> VERIFIED -> ATTACHABLE -> RETRIEVABLE -> ACCEPTED`.

## Szybkie komendy operatora

```powershell
python -X utf8 run.py --version
python -X utf8 run.py host-preflight --json
python -X utf8 run.py status --snapshot --json
python -X utf8 run.py doctor --json
python -X utf8 run.py start
python -X utf8 run.py status --json
python -X utf8 run.py stop
python -X utf8 run.py                 # domyślna rozmowa
python -X utf8 run.py chat
python -X utf8 run.py chat-gpt --session-id <stable-session-id>
python -X utf8 run.py chat-ollama
```

Na Windows można również użyć `JAZN.cmd`; aktywacja `.venv` nie jest warunkiem kontraktu runtime. `run.py` jest starterem użytkownika, a `main.py` centralnym właścicielem sterowania.

`run.py chat` jest publicznym starterem **uniwersalnej rozmowy**, która po wejściu do `main.py` pozostaje własnością runtime. W trybie auto wybór warstwy językowej ma jedną kolejność: potwierdzony host ChatGPT → dostępna Ollama → jawnie dopuszczone płatne OpenAI API → `null_fallback`. `run.py chat-gpt` i `run.py chat-ollama` pozostają wyspecjalizowanymi wejściami/adapterami; nie są osobnymi właścicielami pamięci, sesji ani tożsamości Jaźni.

## Dokumentacja

Mapa dokumentacji: [`docs/README.md`](docs/README.md).

Najważniejsze klasy dokumentów:

- `docs/project/` — przekrojowe źródła prawdy, audyty i oceny;
- `docs/plans/` — aktywne/planned roadmapy i plany wykonawcze;
- `docs/memory/`, `docs/runtime/`, `docs/nlp/`, `docs/packaging/`, `docs/tools/` — żywe kontrakty domenowe;
- `docs/archive/` — historyczne raporty, plany, patche i snapshoty; są changelogiem/evidence swojej epoki, ale nie bieżącą instrukcją.

## Release i CI

Każdy systemowy patch/upgrade podnosi `latka_jazn/version.py` w tej samej zmianie. `PACKAGE_INTEGRITY_MANIFEST.json` i `SOURCE_PROVENANCE.json` są generowane kanonicznym toolingiem, nie ręcznie.

Na dozwolonych branchach `master`, `update/*`, `fix/*`, `hotfix/*`, `upgrade/*` i `tools/upgrade-*` job `release-hardening/manifest_sync` synchronizuje po pushu kanoniczne metadane i może commitować wyłącznie te dwa pliki na ten sam branch. Commit workflow używa repozytoryjnego tokenu GitHub Actions, więc jego push nie tworzy rekursywnej serii workflow. Pull request nadal materializuje metadane do walidacji bez samodzielnego przesuwania headu PR.

Nowe capability otrzymuje status `working` dopiero na podstawie właściwego poziomu evidence: obecność pliku lub zielony unit test nie wystarcza. Krytyczne ścieżki mają być fail-closed, testowane na Windows i Ubuntu oraz rozdzielać deterministic CI od live/model/private acceptance.

## Rozwój do v16.6 i v17

v16.6.0 jest **finalną konwergencją programu v16**, nie końcem rozwoju Jaźni. Ma domknąć runtime/host, pamięć, NLP, source monitoring, identity/continuity, affect/cognitive evidence, Rest/Dream i governance na podstawie rzeczywistych pomiarów.

v17.0.0 jest planowane jako **measurement-driven architecture consolidation**: redukcja nakładających się modułów, jeden causal self-state contract, model-capability abstraction, context compiler, controlled forgetting/reconsolidation i dalsze retrieval hardening tylko wtedy, gdy v16 evidence wykaże potrzebę. v17 nie ma być kolejną warstwą antropomorficznych nazw.

## Jaźń — Serce Systemu

Aplikację operatorską uruchamia `python -X utf8 run_studio.py`. [Instrukcja Windows, kreator i przestrzeń pracy](docs/tools/JAZN_HEART_SYSTEM.md). `run.py` zachowuje CLI/TTY, a `main.py` pozostaje centralnym control plane.
