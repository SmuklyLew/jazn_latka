# Jaźń — kontrakt wersjonowania Memory Rebuild Studio

**Decyzja operatora:** 2026-12-12. **Status:** APPROVED DIRECTION / DOCS ONLY / IMPLEMENTATION NOT_RUN. **Zakres:** MRS-P00 i następne etapy według [planu MRS](MEMORY_REBUILD_STUDIO_UPDATE_PLAN.md). Nie jest to dowód wdrożenia ani zgoda na merge, aktywację MEMORY, release lub zmianę DAG.

## 1. Dwie linie, jeden SYSTEM

- SYSTEM: `update/127.30.10-to-127.30.20-wzmocnienie-ciaglosci`, potwierdzony zdalny punkt `09426375c3a8005193bfa910990134fa7c7f65e9`, PACKAGE_VERSION = `16.3.25.5.116.0.34.94.6.127.30.10.87`.
- Studio: `upgrade/MEM-0.1-memory-rebuild-studio`, osobna gałąź rozwoju od ww. SHA. Jest to baza organizacyjna, nie potwierdzenie zgodności lokalnego .90.
- Dokumentacja: [PR #489](https://github.com/SmuklyLew/jazn_latka/pull/489), docs-only od MASTER; osobno od kodu i innych PR. Na MEM utrzymywać ten sam plan i kontrakt oraz kanoniczne rejestry wydania.
- Nie tworzyć drugiego importera, runtime, lifecycle, finalizatora, authority ani magazynu MEMORY.

## 2. Numeracja i semantyka

| Rodzaj | Reguła |
|---|---|
| SYSTEM | istniejąca numeryczna linia, bez resetu: .87, .88, .89, .90, kolejne zatwierdzone numery |
| MEM w rozwoju | `MEM-0.1`, następnie `MEM-0.2`, `MEM-0.3` itd. |
| MEM po odbiorze | `MEM-F-1.0` — Final zatwierdzonego zakresu pierwszej aktualizacji |
| Kolejne cykle | np. `MEM-1.1`, `MEM-F-2.0`; jawna decyzja zakresu, bez automatycznego przeskoku |
| Etykieta operatorska | `<SYSTEM>.MEM-<major>.<minor>` lub `<SYSTEM>.MEM-F-<major>.<minor>` |
| Schema | niezależne identyfikatory formatu, według migracji i istniejącego kontraktu |

Przykłady wyłącznie ilustracyjne: `127.30.10.87.MEM-0.1`, `127.30.10.91.MEM-0.2`, `127.30.20.MEM-F-1.0`. Pełna etykieta zawiera cały prefiks SYSTEMU. Dotychczasowy PACKAGE_RELEASE_NAME nie znika; jego zachowanie i sposób projekcji audytować. Numer .91 nie jest przydzielony tym dokumentem. F nie oznacza PASS CP7/A7, wydania SYSTEMU, prywatnego odbioru ani gotowości autobiograficznej.

Zmiana samej dokumentacji nie zmienia wersji kodu. Każdy patch SYSTEMU zachowuje obowiązującą regułę podnoszenia wersji; nowa oś MEM nie jest wyjątkiem pozwalającym obejść kanoniczne AGENTS. Przed pierwszym patchem ustalić kompatybilny mechanizm jednoznacznego identyfikowania każdego buildu i właściwego numeru SYSTEMU. Nie rezerwować numerów .88–.90, które występują w lokalnych dowodach. Nie nadawać numeru MEM za samą obecność pliku lub brancha.

## 3. Techniczna reprezentacja i zgodność Pythona

W przypiętej bazie [version.py](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/latka_jazn/version.py) PACKAGE_VERSION jest numerycznym literałem; DISTRIBUTION_VERSION jest aliasem; PACKAGE_VERSION_FULL łączy numer z PACKAGE_RELEASE_NAME. [pyproject.toml](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/pyproject.toml) pobiera PACKAGE_VERSION przez setuptools. [version_contract.py](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/latka_jazn/version_contract.py) i version_number/version_slug parsują dotychczasowe formaty. [version_consistency_audit.py](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/latka_jazn/tools/version_consistency_audit.py) sprawdza metadane wielu komponentów. Dopisanie literalnego .MEM-0.1 do PACKAGE_VERSION jest niezgodne z formatem dystrybucji PEP 440.

Wymagana separacja:
- kanoniczny numer SYSTEMU zachowuje dotychczasową semantykę i format;
- proponowane źródłowe pola MEMORY_STUDIO_VERSION, MEMORY_STUDIO_STATUS (DEVELOPMENT/FINAL) oraz deterministyczna projekcja MEMORY_STUDIO_LABEL;
- wyświetlany identyfikator komponowany z SYSTEMU i MEM dokładnie według sekcji 2; brak MEM w legacy oznacza not recorded, nie domyślne 0.1;
- odrębna, zgodna z PEP 440 i unikalna wersja dystrybucyjna oraz identyfikator artefaktu. Kandydat dla kompatybilnych, niepublicznych buildów: `<SYSTEM>+mem.0.1` / `<SYSTEM>+mem.f.1.0`. To hipoteza do walidacji, nie zatwierdzony wybór formatu wheel. Nie używać local label jako jedynego warunku compatibility ani publikować na PyPI. Jeśli to niewłaściwe dla danego buildu, zastosować zgodny publiczny numer i jawny manifest komponentu. Nie wydawać dwóch różnych kodów pod identyczną tożsamością dystrybucji.
- dokładny build identity wiąże SYSTEM, MEM, SHA kodu, kontrakty, wersję schematu oraz hash manifestu. Numer wyświetlany nie zastępuje źródłowego SHA.
- nie rozszerzać parsera przez liberalny fallback, który akceptuje obcy runtime. Rozdzielić schema compatibility od identity i uzgodnić legacy migracje.

Źródła: [PyPA Version specifiers](https://packaging.python.org/en/latest/specifications/version-specifiers/), [PEP 440](https://peps.python.org/pep-0440/). Local version labels podlegają normalizacji; dopasowanie publicznego numeru nie musi uwzględniać local label. Weryfikacja exact build/lineage jest niezależna od resolvera pakietów.

## 4. Powierzchnie propagacji

| Powierzchnia | Wymaganie |
|---|---|
| MRS CLI/TUI/GUI oraz JSS | wspólne źródło etykiety, czytelny status i pełny numer |
| Monitor i diagnostyka | obserwowany komponent i wersja, brak fikcyjnego readiness |
| Raporty/Test Studio | tested SHA, SYSTEM, MEM, schema, execution/full gate |
| PACKAGE_INTEGRITY_MANIFEST i SOURCE_PROVENANCE | tylko kanoniczny generator, kod i rzeczywista lineage |
| Nazwa SYSTEM ZIP/wheel/EXE | unikalna, zgodna z formatem docelowym, bez kolizji Windows |
| MEMORY snapshot | wersja budującego MRS + SYSTEM + schema + źródło; nie nadpisywać historycznego provenance |
| MCP status / deployment/startup | spójna informacja komponentowa bez osłabienia pinowania instancji lub kontraktu |
| Markery, cache, checkpoint, katalogi | audyt porównań/slugów/legacy; brak kolizji lub niejawnego replay |
| SQLite | schema_version niezależne od etykiety MEM |

Nie zmieniać publicznego API, runtime policy ani schematów tylko dla wyświetlania. W razie koniecznej zmiany kontraktu przeprowadzić odrębną migrację, negatywne testy i zgodność wersji mieszanych. Używać jednego źródła wersji; nie ręcznie rozrzucać stałych.

## 5. Integracja MEM → SYSTEM

1. Przed patchem uzgodnić aktualny lokalny DEV i dowody .88–.90 z gałęzią SYSTEMU. Sprawdzić branch/HEAD, merge base, clean worktree, AGENTS, DEVELOPMENT_CONTINUITY, plan, manifest i checkpoint.
2. Pracować na tej samej gałęzi MEM w kolejnych sesjach; co istotny etap zapisać numer planowanego/zaimplementowanego MEM, zmienione pliki, testowany SHA, dowody, ograniczenia i następny krok. Nie tworzyć branch per sesja.
3. Przy aktualizacji SYSTEMU porównać zmiany obu gałęzi. Włączyć nowe zatwierdzone poprawki SYSTEMU do MEM bez utraty kodu, kontraktów i historii; konflikty rozliczyć przed zależną pracą.
4. Przy dołączaniu MEM do SYSTEMU przenieść razem kod, etykietę MEM, testy, dokumentację, migracje, dowody i źródłowy commit; dokładny diff, ponowna walidacja na docelowym HEAD. Nie integrować tylko etykiety ani prywatnych danych.
5. Użyć właściwego PR do gałęzi SYSTEMU, nie do MASTER z niedokończonym kodem. Merge po wymaganych checks i odrębnej zgodzie operatora; nie force-push, nie bypass. Wersja SYSTEMU nadal rośnie; zachować aktualny numer MEM aż do rzeczywistej kolejnej integracji.
6. Synchronizować kontrakty i Test Studio przez kanoniczne version_consistency_audit --sync-contracts / --check-contracts oraz sync_contract_catalog --write; zweryfikować czysty commit i wykonać release_metadata_sync według aktualnego AGENTS, idempotencję i kontrolę CI. Nie edytować ręcznie manifestu/provenance ani zmieniać workflow dla zielonego wyniku.
7. Zweryfikować rollback kodu, metadanych i kompatybilnych snapshotów bez cofania authority. Nie uruchamiać produkcji ani importu rzeczywistej MEMORY na podstawie tego kontraktu.

## 6. Macierz wersjonowania (lokalne ID, wszystkie NOT_RUN)

| ID | Wymóg |
|---|---|
| MEM-V01 | legacy bez MEM odczytywany bez fałszywej etykiety |
| MEM-V02 | dokładne etykiety DEVELOPMENT i FINAL, odrzucanie niepoprawnego formatu |
| MEM-V03 | niezmienny numer SYSTEMU przy projekcji, brak kolizji dwóch komponentów |
| MEM-V04 | packaging.version / setuptools build, wheel metadata i unikalność artefaktów |
| MEM-V05 | wersje .87/.90 i MEM-0.1/MEM-0.2 mają jednoznaczny build identity |
| MEM-V06 | wersje mixed/legacy: fail-closed na złej instancji, kontrakcie i lineage |
| MEM-V07 | generator metadanych, synchronizacja kontraktów, dwukrotna idempotencja |
| MEM-V08 | zgodność GUI/CLI/JSS/Monitor/MCP status i raportów z rzeczywistym źródłem |
| MEM-V09 | manifest snapshotu zawiera builder version i nie zmienia schema bez migracji |
| MEM-V10 | integracja obu kierunków na syntetycznej fixture, zachowanie kodu, testów i źródłowego SHA |
| MEM-V11 | błędny numer/niezgodny manifest/rollback — odmowa bez mutacji danych |
| MEM-V12 | Windows/Ubuntu, katalogi/slug/ZIP i odczyt przez zgodne narzędzia |
| MEM-V13 | checkpoint i resume — brak zamiany historycznego tested SHA na aktualny |
| MEM-V14 | próba nadania F bez pełnych wymaganych dowodów — brak promocji |

Przypisać do istniejących case IDs i testów (m.in. test_source_version_contract_sync.py, test_version_consistency_audit.py), zachować regresje. Nie zastępować 77 testów MRS ani istniejących gate. Freeze oracle, wymagania i środowisko przed wykonaniem. Osobno raportować packaging, MRS i SYSTEM, testy lokalne, CI oraz odbiór.

## 7. MEM-F-1.0

Warunek: zdefiniowany i zatwierdzony kompletny zakres aktualizacji MRS, wykonane wymagane scenariusze i bramki, zgodne metadane, integralność i wierność źródeł, odbiór na syntetycznej i w wymaganym zakresie rzeczywistej niezależnej MEMORY oraz potwierdzona zgodność z docelowym SYSTEMEM, rollback i akceptacja operatora. Jeżeli prywatny odbiór lub poprzednik CP7/A1–A7 wymagany dla danego zakresu jest BLOCKED, nie promować F. Nie odraczać wymagań obowiązkowych, nie przypisywać F automatycznej gotowości produkcyjnej.

## 8. Punkt wejścia 2026-12-12

Operator zatwierdził kierunek oraz przygotowanie oddzielnych gałęzi. MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; DEV `09426375c3a8005193bfa910990134fa7c7f65e9`. [DEVELOPMENT_CONTINUITY](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/DEVELOPMENT_CONTINUITY.md) istnieje już na wskazanym DEV, sekcja 6 wymaga uzgodnienia lokalnego kodu .88–.90 i dowodów przed następną implementacją. Lokalny worktree UNKNOWN; .90 SHA 16d0ba44dd3cfb5049913e4024c3eb1b6929d937 wcześniej GET 422, brak niezależnego odbioru. CP10 PENDING, RELEASE_BLOCKED. Nie zmieniono J-012/SYS-02, SYS-13 M/SYS-14 O ani DAG. Próba terminalowa zakończyła się ClientError przed procesem; nie wykonano generatorów, testów ani checkoutu. Budżet usage_unknown.

MRS-P00 PARTIAL; implementacja wersjonowania BLOCKED, MEM-V01–14 NOT_RUN, MRS-P01–P13 NOT_RUN; tested_sha=null. Gałąź MEM jest miejscem kontynuacji, nie zainstalowaną wersją MEM-0.1. Pierwszy krok: uzgodnić .90 i checkpoint, sprawdzić aktualne CI i pełną mapę konsumentów wersji, dopiero wykonać pierwszy atomowy patch z testami oraz kanoniczną synchronizacją metadanych. Dokumentacja nie zastępuje implementacji.
