
# AUDYT TECHNICZNY I ARCHITEKTONICZNY SYSTEMU JAŹŃ

## Metadane audytu

- Data: 2026-12-01
- Repozytorium: https://github.com/SmuklyLew/jazn_latka
- Branch: `fix/v12730-10-66-operator-acceptance-hardening`
- Wersja: v127.30.10.72
- HEAD: `84454d1066788e5ce187594fed83bd23cf8846e2`
- Tree: `9ad0fcc21c2dfc3be1075264d3114f2ec0441233`
- Tryb: audyt statyczny, read-only
- Status: PARTIAL_AUDIT
- Modyfikacje repozytorium: brak
- Modyfikacje prywatnej MEMORY: brak

## Cel audytu

Audyt obejmuje:

- poprawność implementacji;
- błędy funkcjonalne i architektoniczne;
- brakujące moduły i funkcje;
- moduły niekompletne;
- rzeczywistą osiągalność funkcji;
- zależności między komponentami;
- integralność i bezpieczeństwo danych;
- jakość MEMORY, NLP i reasoning;
- funkcje poznawcze i afektywne;
- lifecycle, transport, finalizację i recovery;
- zgodność implementacji z założeniami projektu;
- kompletność testów oraz odbioru operatorskiego.

Obecność kodu, zaliczenie testów ani poprawność SHA-256 nie stanowią samodzielnie dowodu sprawności całego systemu.

---

# 1. Inwentaryzacja repozytorium

Źródło:

https://github.com/SmuklyLew/jazn_latka/tree/84454d1066788e5ce187594fed83bd23cf8846e2

| Obszar | Liczba plików |
|---|---:|
| Pliki poza katalogami archiwalnymi | 2324 |
| Pliki kodu i skryptów | 1786 |
| Kod poza katalogiem tests | 939 |
| Pliki kodu w tests | 847 |

Wykluczono katalogi nazwane `archive`, `archives` i `.archives`.

## 1.1. Główne obszary kodu

| Obszar | Liczba plików |
|---|---:|
| Core | 298 |
| Narzędzia wewnętrzne | 167 |
| Narzędzia zewnętrzne / Studio | 153 |
| MEMORY | 86 |
| NLP | 48 |
| MCP | 30 |
| NLP Reasoning | 20 |
| Adaptery modeli | 18 |
| Bootstrap | 17 |
| Pakowanie | 17 |
| Zależności | 12 |
| Runtime | 10 |

Liczby oznaczają inwentaryzację plików, a nie liczbę przeanalizowanych funkcji.

Skala repozytorium uzasadnia audyt systemowy, szczególnie w zakresie granic odpowiedzialności i potencjalnego dublowania mechanizmów.

---

# 2. Błędy i niedociągnięcia wykryte w kodzie

## 2.1. Klasyfikacja priorytetów

| Priorytet | Znaczenie |
|---|---|
| P0 | Potencjalnie krytyczne ryzyko bezpieczeństwa lub integralności |
| P1 | Istotny problem funkcjonalny, architektoniczny lub dotyczący danych |
| P2 | Problem jakościowy, wydajnościowy lub utrudniający utrzymanie |

Priorytety są oceną ryzyka. Nie oznaczają automatycznie potwierdzenia awarii w działającym runtime.

Wszystkie ścieżki kodu odnoszą się do wskazanego HEAD.

## AUD-001 — Fałszywy wynik odbudowy indeksu wektorowego

- Priorytet: P1
- Obszar: MEMORY
- Status: wykryty statycznie
- Plik: `latka_jazn/memory/vector_index.py`
- Funkcja: `VectorIndex.rebuild()`

### Problem

Funkcja zestawia dokumenty z wektorami za pomocą:

```python
zip(rows, vectors)
```

Następnie zwraca:

```python
len(rows)
```

Niepełny wynik providera może spowodować zapis mniejszej liczby wektorów niż liczba raportowanych dokumentów.

Przykładowo: provider zwraca 80 wektorów dla 100 dokumentów. Funkcja zapisuje 80, ale raportuje 100.

Przed zapisem usuwany jest poprzedni indeks.

### Zalecenia

- Walidacja liczby wektorów.
- Walidacja ich wymiarów.
- Walidacja wartości liczbowych.
- Zachowanie poprzedniej generacji w przypadku błędu.
- Atomowa aktywacja kompletnego indeksu.
- Testy niepełnej odpowiedzi providera.

---

## AUD-002 — Niespójność indeksów MEMORY

- Priorytet: P1
- Status: wykryty statycznie
- Plik: `latka_jazn/memory/hybrid_retriever.py`
- Funkcje: `rebuild()`, `search()`

### Problem

Indeks tekstowy jest zatwierdzany przed odbudową osobnej bazy wektorowej.

Niepowodzenie drugiej operacji może pozostawić dwie różne generacje danych.

Wyniki są łączone według `document_id` bez porównania `text_hash`.

W rezultacie dopasowanie obliczone dla dawnej treści może zostać przypisane nowej treści.

### Zalecenia

- Wspólna tożsamość generacji indeksów.
- Weryfikacja hashy dokumentów podczas łączenia wyników.
- Atomowa aktywacja kompletnej generacji.
- Zachowanie poprzedniej poprawnej generacji.
- Testy awarii pomiędzy aktualizacją obu indeksów.

Niezależne transakcje w osobnych bazach SQLite nie zapewniają wspólnej atomowości.

Źródło:

https://www.sqlite.org/atomiccommit.html

---

## AUD-003 — Nieprawidłowa kolejność aktualizacji FTS5

- Priorytet: P1
- Status: wykryty statycznie; wymaga reprodukcji SQL
- Plik: `latka_jazn/memory/hybrid_retriever.py`
- Funkcja: `rebuild()`

### Problem

Kod najpierw usuwa rekordy tabeli `hybrid_documents`, a następnie zawartość indeksu FTS5 skonfigurowanego w trybie external content.

Taka kolejność może prowadzić do niespójności indeksu podczas kolejnych odbudów.

### Zalecenia

- Wykorzystanie kanonicznego mechanizmu FTS5 `rebuild`.
- Prawidłowa synchronizacja rekordów i `rowid`.
- Kontrola integralności indeksu.
- Testy wielokrotnej odbudowy.
- Testy na docelowych wersjach SQLite.

Źródło:

https://www.sqlite.org/fts5.html

---

## AUD-004 — Zbyt liberalna agregacja gotowości runtime

- Priorytet: P1
- Status: wykryty statycznie
- Plik: `latka_jazn/runtime/capability_matrix.py`

### Problem

`_daemon_core_ready()` może uznać rdzeń za gotowy na podstawie stanu `running` lub `active`, nawet bez jawnego pozytywnego `runtime_core_ready`.

`_daemon_finalization_ready()` może odziedziczyć gotowość rdzenia.

Dostępność transportu jest wyliczana z osiągalności daemona, a nie bezpośrednio ze wszystkich dowodów autoryzacji.

Narusza to rozdzielenie pojęć:

- istnienie procesu;
- osiągalność endpointu;
- gotowość rdzenia;
- autoryzacja;
- gotowość finalizacji;
- zaakceptowana odpowiedź.

### Zalecenia

- Jawne dowody gotowości konkretnej capability.
- Rozdzielenie `ready`, `unavailable` i `unknown`.
- Zakaz promowania nieznanego stanu poprzez gotowość innej warstwy.
- Audyt wszystkich wywołujących.
- Testy sprzecznych i niekompletnych dowodów.

---

## AUD-005 — Niepełne rozpoznawanie stanu procesów Windows

- Priorytet: P1
- Status: wykryty statycznie
- Plik: `latka_jazn/core/process_identity.py`
- Funkcja: `process_is_alive()`

### Problem

Funkcja zwraca `False` również wtedy, gdy:

- nie powiedzie się `OpenProcess`;
- nie powiedzie się `GetExitCodeProcess`;
- wystąpi wyjątek.

Brak możliwości obserwacji procesu nie oznacza, że proces zakończył działanie.

### Zalecenia

Rozróżnienie stanów:

- `alive`;
- `dead`;
- `unknown`.

Zachowanie fingerprintu procesu oraz audyt konsekwencji dla:

- supervisora;
- lifecycle;
- restartu;
- cleanup TPA;
- blokad MEMORY.

Źródło:

https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-openprocess

---

## AUD-006 — Granica autoryzacji narzędzi

- Priorytet: P0 do weryfikacji
- Status: potencjalne ryzyko; wymaga analizy osiągalności
- Pliki:
  - `latka_jazn/core/tool_access_gate.py`
  - `latka_jazn/core/tool_execution_controller.py`

### Problem

Klasyfikacja operacji zapisującej opiera się na słowach występujących w nazwie akcji.

Jawne przekazanie `write_action=False` zastępuje wynik klasyfikacji.

Kontroler przyjmuje callback, którego wykonanie nie jest w tej metodzie związane z zatwierdzonymi argumentami operacji.

Stwarza to ryzyko niezgodności pomiędzy planem autoryzacji a rzeczywistą czynnością.

Nie potwierdzono możliwości wykorzystania problemu przez zewnętrznego klienta.

### Zalecenia

- Kanoniczny rejestr operacji i uprawnień.
- Domyślna odmowa nieznanych operacji.
- Powiązanie zgody z konkretnymi argumentami.
- Powiązanie zgody z identyfikatorem żądania.
- Weryfikacja rzeczywistej operacji niezależnie od deklaracji modelu.
- Kontrola granic zaufania.
- Testy bezpieczeństwa i regresji.

Źródło:

https://genai.owasp.org/

---

# 3. Dalsze wykryte problemy

## AUD-007 — Możliwość nadpisania zakończonego zadania MCP

- Priorytet: P1
- Plik: `latka_jazn/mcp/task_resume.py`
- Linie: 501–549

Zakończone zadanie nadal pozwala nadpisać wynik, jeżeli jego status pozostaje taki sam.

Zalecane: niezmienność wyniku terminalnego, z dopuszczeniem wyłącznie idempotentnego zapisu identycznego rezultatu.

## AUD-008 — Przejściowy błąd transportu staje się terminalny

- Priorytet: P1
- Plik: `latka_jazn/mcp/task_resume.py`
- Linie: 728–817

Wyjątek podczas odpytywania runtime może trwale oznaczyć zadanie jako nieudane, mimo że przyczyna była przejściowa.

Zalecane: rozróżnienie błędów transportowych, nieznanego wyniku i rzeczywiście zakończonej awarii. Wznowienie tego samego requestu bez replayu wiadomości.

## AUD-009 — Niepełna weryfikacja odzyskiwanej projekcji

- Priorytet: P1
- Plik: `latka_jazn/core/finalization_projection_recovery.py`

Odzyskiwanie istniejącej projekcji nie przeprowadza pełnej ponownej weryfikacji skrótu jej zawartości.

Zalecane: weryfikacja integralności materiału projekcji, jej lineage i trwałego rekordu źródłowego.

## AUD-010 — Obcinanie identyfikatorów lineage

- Priorytet: P1
- Plik: `latka_jazn/core/epistemic_decision_ledger.py`

Bezpośrednia metoda zapisu obcina identyfikatory do 160 znaków. Różne identyfikatory mogą zostać sprowadzone do tej samej wartości.

Zalecane: walidacja długości przed zapisem i odrzucanie niepoprawnych identyfikatorów zamiast ich modyfikowania.

## AUD-011 — Nieprawidłowa walidacja zweryfikowanych lekcji

- Priorytet: P1
- Plik: `latka_jazn/core/operational_learning_memory.py`

Konwersja `bool()` może uznać tekst `"false"` za pozytywną weryfikację lekcji.

Zalecane: rygorystyczna walidacja typów i schematów lekcji operacyjnych.

## AUD-012 — Niespójne wiązanie identyfikatorów tury

- Priorytet: P1
- Plik: `latka_jazn/core/voice_e2e_verification.py`

Wybierany jest pierwszy dostępny identyfikator zamiast porównania wszystkich jego wystąpień.

Zalecane: odrzucanie sprzecznych identyfikatorów oraz jednoznaczne wiązanie dowodów z bieżącą turą.

## AUD-013 — Nieskalowalne wyszukiwanie wektorowe

- Priorytet: P2
- Plik: `latka_jazn/memory/vector_index.py`

Wyszukiwanie wykorzystuje pełne skanowanie wektorów. Stwarza to ryzyko rosnącego zużycia RAM i czasu.

Zalecane: benchmark rzeczywistej skali MEMORY, ograniczenie pamięci roboczej i rozważenie wydajniejszego indeksowania na podstawie pomiarów.

## AUD-014 — Nieprawidłowe oznaczenie fallbacku wyszukiwania

- Priorytet: P2
- Plik: `latka_jazn/memory/hybrid_retriever.py`

Zastępcze wyszukiwanie `LIKE` może być nadal raportowane jako FTS.

Zalecane: jawne rozróżnienie trybów wyszukiwania, przyczyn fallbacku i jakości dostępnego mechanizmu.

## AUD-015 — Niedokładna mapa odpowiedzialności modułów

- Priorytet: P2
- Plik: `latka_jazn/core/module_responsibility_map.py`

Klasyfikacja opiera się między innymi na nazwach ścieżek. Skanowanie nie zapewnia wystarczającego rozdzielenia kodu aktywnego, historycznego oraz środowiska.

Zalecane: inwentaryzacja kanonicznych modułów, graf importów i wywołań, rozdzielenie implementacji aktywnych, pomocniczych, historycznych i eksperymentalnych.

## AUD-016 — Narastający koszt odzyskiwania projekcji

- Priorytet: P2
- Plik: `latka_jazn/core/finalization_projection_recovery.py`

Przeszukiwanie historii JSONL podczas zapisu projekcji może powodować narastający koszt obsługi kolejnych tur.

Zalecane: indeksowanie rekordów według lineage, ograniczenie skanowania oraz testy wydajności na rosnącej historii.

## 3.1. Zastrzeżenie

AUD-001–016 stanowią ustalenia analizy statycznej. Ich występowanie w rzeczywistych ścieżkach runtime oraz pełne konsekwencje wymagają testów wykonawczych.

---

# 4. MEMORY — fundamentalny problem architektoniczny

## 4.1. Hashowanie a reprezentacja semantyczna

Plik:

`latka_jazn/memory/embedding_provider.py`

Klasa:

`LocalHashEmbeddingProvider`

Mechanizm wykorzystuje haszowanie tokenów do wektora o domyślnie 256 wymiarach.

Nie jest to wyuczony model semantyczny.

| Haszowanie cech | Embedding semantyczny |
|---|---|
| Deterministyczna reprezentacja tokenów | Wyuczone reprezentacje |
| Niski koszt obliczeniowy | Koszt zależny od modelu |
| Ograniczona reprezentacja znaczeń | Możliwość reprezentowania relacji znaczeniowych |
| Ryzyko kolizji cech | Jakość zależna od danych i modelu |
| Brak treningu semantycznego | Wykorzystanie wyuczonej przestrzeni reprezentacji |

Przykładowo słowa „kot”, „kotka” i „zwierzę” mają relacje znaczeniowe, których haszowanie samych tokenów nie musi odtworzyć.

Nie oznacza to, że cała MEMORY operuje wyłącznie na hashach. Istnieją również mechanizmy tekstowe, źródłowe, wyszukiwawcze i warstwy pamięci.

SHA-256 powinien nadal służyć integralności, identyfikacji i provenance. Nie należy utożsamiać skrótu kryptograficznego ze znaczeniem treści.

## 4.2. Obszary wymagające rozbudowy lub potwierdzenia

- Lokalny model embeddingów przystosowany do języka polskiego.
- Wersjonowanie modelu, wymiarów i generacji indeksu.
- Wyszukiwanie leksykalne, semantyczne, czasowe i relacyjne.
- Rozpoznawanie sprzecznych wspomnień.
- Obsługa późniejszych korekt.
- Rozróżnianie źródeł informacji.
- Pomiar trafności i kompletności recall.
- Ochrona przed fałszywymi wspomnieniami.
- Izolowanie materiału syntetycznego od rzeczywistych wydarzeń.

## 4.3. Ewaluacja pamięci

Rekomendowany zewnętrzny wzorzec:

LongMemEval:

https://arxiv.org/abs/2410.10813

Zakres:

- wydobywanie informacji;
- wnioskowanie między sesjami;
- rozumowanie czasowe;
- aktualizowanie wiedzy;
- abstention;
- trafność pamięci długotrwałej.

Benchmark zewnętrzny nie zastępuje prywatnego autobiograficznego Test04.

Źródło dotyczące haszowania cech:

https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.FeatureHasher.html

---

# 5. Moduły poznawcze, rozumowanie i uczenie się

Obecność rozbudowanego kodu poznawczego nie dowodzi jego rzeczywistego wpływu na odpowiedź.

| Obszar | Ocena i wymagany audyt |
|---|---|
| Cognitive Integration | Istnieją testy strukturalne. Potrzebny dowód wpływu na zachowanie. |
| Reasoning | Rozróżnić rozumowanie runtime i modelu językowego. |
| Operational Learning | Istnieje pamięć lekcji operacyjnych. Wykryto błąd walidacji. |
| Metapoznanie | Kalibracja ocen pewności i pomiar błędnych przekonań. |
| NLP | Pomiar jakości rozpoznawania znaczeń i intencji. |
| Affect | Testy przyczynowego wpływu stanu afektywnego na decyzje. |
| Refleksja | Pomiar wpływu na przyszłe zachowanie i zachowania provenance. |
| Rest / Replay / Dream | Konsolidacja, izolacja materiału syntetycznego i wpływ na przyszłe tury. |
| Tożsamość | Dowód ciągłości po restartach, zmianach modelu i transportu. |

## 5.1. Hierarchia dowodów działania

```text
present
    ↓
constructible
    ↓
callable
    ↓
reachable_from_turn
    ↓
effect_observed
    ↓
persistence_verified
    ↓
live_verified
```

Znaczenie:

1. Moduł istnieje w kodzie.
2. Można go poprawnie skonstruować.
3. Można wykonać jego funkcje.
4. Jest osiągalny podczas kanonicznej tury.
5. Powoduje mierzalny efekt.
6. Efekt pozostaje utrwalony, jeżeli wymaga tego kontrakt.
7. Działanie potwierdzono w rzeczywistym runtime.

Źródło projektowe:

`docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md`

https://github.com/SmuklyLew/jazn_latka/blob/84454d1066788e5ce187594fed83bd23cf8846e2/docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md

Nie należy wymyślać nowego kontraktu naukowego bez potrzeby. Najpierw należy konsekwentnie zrealizować istniejący.

Funkcjonalne mechanizmy poznawcze i afektywne nie stanowią dowodu biologicznej ani fenomenalnej świadomości.

---

# 6. Moduły istniejące, lecz niezaimplementowane funkcjonalnie

Przeanalizowano wszystkie dziesięć plików katalogu:

`latka_jazn/voice/`

## 6.1. Natywna warstwa głosowa

| Moduł | Rzeczywista implementacja |
|---|---|
| RealtimeVoiceAdapter | Deklaracja klasy, brak obsługi audio |
| SpeechToTextInputAdapter | Deklaracja klasy, brak transkrypcji |
| TTSOutputAdapter | Zwraca `not_configured` i brak audio |
| AudioSessionLedger | Struktura danych, nie kompletny trwały dziennik |
| VoiceConsentPolicy | Deklaracja polityki |
| VoiceIdentityPolicy | Deklaracja polityki |
| VoiceStyleProfile | Deklaracja profilu |
| VoiceTruthBoundary | Deklaracja granic |
| TextOutputAdapter | Zwraca otrzymany tekst |

Natywna warstwa głosowa pozostaje w dużej mierze szkieletem przyszłej architektury.

Kod jawnie informuje o jej ograniczeniach, dlatego nie należy traktować wszystkich tych przypadków jako ukrytych awarii.

Nie wolno jednak zaliczać tej warstwy do działających natywnych zdolności Jaźni.

Głos udostępniony przez hosta ChatGPT również nie dowodzi działania własnego systemu głosowego Jaźni.

---

# 7. NLP — nieukończona integracja zasobów

Plik:

`latka_jazn/nlp_reasoning/adapters/resource_placeholders.py`

Zawiera deklaracje opcjonalnych zasobów językowych:

- Słowosieć;
- WSJP;
- NKJP;
- NKJP1M;
- Walenty;
- Stanza;
- spaCy;
- HerBERT;
- PLLuM;
- Bielik.

Nie oznacza to, że wszystkie ich adaptery są niezaimplementowane. Część posiada odrębne moduły.

Należy rozdzielić:

1. Istnienie adaptera.
2. Dostępność zależności.
3. Dostępność zasobu językowego.
4. Faktyczne wykorzystanie podczas tury.

Potrzebna jest wspólna macierz rzeczywistych zdolności językowych, a nie jedynie katalog nazw potencjalnie obsługiwanych technologii.

---

# 8. Jaźń System Studio — nieukończona migracja

Źródło:

`tools/jazn_run_studio/STUDIO_MIGRATION.md`

## 8.1. Udokumentowany stan migracji

| Stan | Liczba Studios |
|---|---:|
| Ukończone | 0 |
| Częściowo zmigrowane | 10 |
| Migracja nierozpoczęta | 2 |

Jest to stan zadeklarowany w dokumentacji migracji, nie nowy pomiar wszystkich funkcji GUI.

## 8.2. Pozostały zakres

| Studio | Udokumentowany pozostały zakres |
|---|---|
| System | Aktualizacje, ustawienia, audyty poznawcze |
| Start | Pełny katalog zadań i ustawień |
| Configuration | Dialogi, ścieżki i obsługa błędów |
| Memory | Import, affect, kandydaci, protokoły |
| Memory Rebuild | Planowanie i przebieg operacji |
| Test | Historia, przegląd wyników, anulowanie |
| Package Generator | Planowanie, postęp i strukturalne wyniki |
| Dependency | Inwentaryzacja, lockfile, instalacja |
| Python Runtime | Zarządzanie interpreterami |
| Version | Edycja, synchronizacja, rollback i kopie |
| Chat Import/Export | Dedykowany interfejs Qt |
| Memory Restore | Dedykowany interfejs Qt |

Qt powinno korzystać z tych samych usług kanonicznych co CLI i wcześniejsze interfejsy.

Nie należy dublować logiki biznesowej ani usuwać działających interfejsów przed potwierdzeniem pełnej zgodności ich następców.

---

# 9. Docelowy kierunek architektury

Nie rekomenduje się przepisywania Jaźni od podstaw.

Rekomenduje się uporządkowanie odpowiedzialności istniejących komponentów.

## 9.1. Proponowany model odpowiedzialności

Poniższy diagram jest propozycją, a nie zweryfikowanym grafem aktualnych zależności.

```mermaid
flowchart TD
    A[ChatGPT] --> I[Autoryzowany ingress]
    B[JSS / CLI] --> I
    C[MCP] --> I
    I --> R[Persistent Runtime]

    R <--> N[NLP i intencje]
    R <--> P[Rozumowanie i planowanie]
    R <--> T[Tożsamość i ciągłość]
    R <--> F[Affect i metapoznanie]
    R <--> M[MEMORY i konsolidacja]
    R <--> U[Autoryzowane narzędzia]

    R --> L[Adapter modelu językowego]
    L --> V[Walidacja i finalizacja]
    V --> D[Trwały zapis i lineage]
    D --> O[Zaakceptowana odpowiedź]
```

## 9.2. Nadrzędna zasada architektury

Jedna odpowiedzialność, jeden kanoniczny właściciel operacji i jeden autorytatywny stan.

- Interfejsy nie przejmują funkcji runtime.
- Adaptery nie ustalają samodzielnie tożsamości.
- Recovery nie wykonuje ponownie zaakceptowanych tur.
- Model językowy nie nadaje samodzielnie uprawnień.
- MEMORY zachowuje provenance i lineage.
- Finalizacja pozostaje własnością kanonicznego runtime.
- Operacje zmieniające stan podlegają kontroli aplikacji.

Źródło:

https://genai.owasp.org/

---

# 10. Czego brakuje do kompleksowego odbioru systemu?

Nie przesądza się, że poniższe mechanizmy są całkowicie nieobecne w repozytorium. Część może istnieć fragmentarycznie.

Wymagana jest ich weryfikacja jako kompletnych zdolności systemowych.

| Mechanizm | Wymagany rezultat |
|---|---|
| Graf zależności i wywołań | Cykle, martwy kod i nieosiągalne funkcje |
| Rejestr odpowiedzialności | Rozdzielenie modułów kanonicznych, pomocniczych, historycznych i eksperymentalnych |
| Testy ablacyjne | Pomiar zachowania z wyłączonymi warstwami poznawczymi |
| Fault injection | Symulowanie przerwania zapisu, procesu, sieci i finalizacji |
| Benchmark MEMORY | Trafność i kompletność recall |
| Benchmark NLP | Jakość rozpoznawania intencji i znaczeń |
| Testy bezpieczeństwa | Izolacja danych, kontrola uprawnień i niezaufane źródła |
| Testy długotrwałe | Wyciek pamięci, uchwytów i degradacja wydajności |
| Macierz pełnego odbioru | Dowody działania funkcji na właściwym SHA |

---

# 11. Stan GitHub Actions w chwili audytu

## 11.1. Wyniki

- Zaliczone workflow: 10/11.
- Niezaliczone workflow: 1/11.

Wyniki dotyczą przebiegów patcha .72 zapytanych dla SHA:

`261689b999ece7017699fe225f86ff09af38ee8a`

Nie stanowią niezależnego kompletu wyników CI dla późniejszego HEAD `84454d1066788e5ce187594fed83bd23cf8846e2`.

| Workflow | Wynik | Run ID |
|---|---|---:|
| Release Hardening | SUCCESS | 46689506129 |
| Pyright Active Tree Audit | SUCCESS | 46689505606 |
| Persistent Runtime E2E | SUCCESS | 46689505547 |
| Runtime Performance Regression | SUCCESS | 46689505541 |
| MCP Conformance | SUCCESS | 46689505753 |
| MCP Container Smoke | SUCCESS | 46689505567 |
| Memory Cloud | SUCCESS | 46689505816 |
| Stable Test Contracts | SUCCESS | 46689506443 |
| Monitor Windows / Ubuntu | SUCCESS | 46689505537 |
| JavaScript Node 24 | SUCCESS | 46689505476 |
| Host Spawn / Memory Convergence | FAILURE | 46689505307 |

## 11.2. Szczegóły niezaliczonego workflow

https://github.com/SmuklyLew/jazn_latka/actions/runs/46689505307

| Zadanie | Wynik | Job ID |
|---|---|---:|
| Ubuntu | SUCCESS | 142792672090 |
| Windows | SUCCESS | 142792672576 |
| Docker | SUCCESS | 142792672720 |
| macOS | CANCELLED | 142792672598 |

Nie wykryto niezaliczonej asercji testowej w zadaniach Windows, Ubuntu ani Docker.

Zadanie macOS zostało anulowane. Przyczyna anulowania nie została ustalona.

Nie można ogłosić stabilnego checkpointu 11/11.

---

# 12. Proponowana kolejność dalszej modernizacji

| Etap | Zakres |
|---|---|
| CP5 — dokończenie | Integralność, autoryzacja, finalizacja, idempotencja, recovery |
| CP6 — integracja | Zależności, osiągalność modułów i regresje |
| CP7 — odbiór | Pełne CI oraz rzeczywisty odbiór operatorski |
| A1 — audyt architektury | Pełny graf modułów, funkcji i wywołań |
| A2 — konsolidacja | Eliminowanie zbędnych implementacji i konfliktów odpowiedzialności |
| A3 — MEMORY | Trafność semantyczna, provenance, recall i konsolidacja |
| A4 — NLP i reasoning | Jakość przetwarzania języka i rozumowania |
| A5 — funkcje poznawcze | Affect, refleksja, metapoznanie, uczenie operacyjne |
| A6 — Studios | Pełna zgodność funkcjonalna Qt |
| A7 — odbiór systemowy | Testy długotrwałe, bezpieczeństwo i scenariusze użytkowe |

Dopiero po ustabilizowaniu podstaw należy rozważyć głębszą modernizację inspirowaną BDH, MemPalace lub innymi architekturami pamięci.

Nie należy kopiować obcych architektur bez sprawdzenia ich przydatności, licencji, kosztów i zgodności z kontraktami Jaźni.

---

# 13. Źródła i ograniczenia audytu

## 13.1. Źródła projektowe

- Repozytorium:
  https://github.com/SmuklyLew/jazn_latka

- Analizowany commit:
  https://github.com/SmuklyLew/jazn_latka/commit/84454d1066788e5ce187594fed83bd23cf8846e2

- `AGENTS.md`
- `AGENTS.codex.md`
- `AGENTS.chatgpt.md`
- `docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md`
- `docs/project/REPOSITORY_LAYOUT_AND_DEPENDENCY_POLICY.md`
- `tools/jazn_run_studio/STUDIO_MIGRATION.md`

Ścieżki źródłowe odnoszą się do analizowanego commita, nie do zmieniającego się HEAD gałęzi.

## 13.2. Źródła techniczne i naukowe

### SQLite FTS5

https://www.sqlite.org/fts5.html

Zakres: integralność indeksów tekstowych i external content.

### SQLite Atomic Commit

https://www.sqlite.org/atomiccommit.html

Zakres: atomowość operacji i odzyskiwanie.

### Python sqlite3

https://docs.python.org/3/library/sqlite3.html

Zakres: transakcje i obsługa połączeń.

### Microsoft OpenProcess

https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-openprocess

Zakres: obserwacja procesów i uprawnienia Windows.

### Scikit-learn FeatureHasher

https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.FeatureHasher.html

Zakres: haszowanie cech tekstowych.

### LongMemEval

https://arxiv.org/abs/2410.10813

Zakres: ewaluacja pamięci długotrwałej.

### OWASP GenAI Security Project

https://genai.owasp.org/

Zakres: bezpieczeństwo aplikacji AI, uprawnienia i granice zaufania.

### NIST Secure Software Development Framework

https://csrc.nist.gov/projects/ssdf

Zakres: bezpieczne projektowanie i rozwój oprogramowania.

## 13.3. Ograniczenia

Niniejszy dokument NIE stanowi zakończonego audytu całego kodu źródłowego.

Zinwentaryzowano 1786 plików kodu i skryptów, ale nie przeanalizowano semantycznie wszystkich funkcji w tych plikach.

Część większych wyników odczytu została ograniczona przez interfejs.

Dwie próby uzyskania lokalnego środowiska wykonawczego podczas audytu zakończyły się błędem `ClientError`.

Nie wykonano własnych:

- testów wykonawczych;
- pełnej analizy grafu wywołań;
- testów ablacyjnych;
- benchmarków MEMORY;
- pełnego odbioru operatorskiego.

Wykorzystano GitHub API, dokumentację techniczną i analizę statyczną.

Statusy CI pochodzą z obserwowanych przebiegów GitHub Actions, a nie z samodzielnego uruchomienia testów podczas audytu.

Priorytety usterek, proponowany model odpowiedzialności i kolejność dalszej modernizacji są rekomendacjami audytora.

Nie zmieniono żadnego pliku w repozytorium ani prywatnej MEMORY.

---

# 14. Ocena końcowa

Jaźń nie jest już małym programem, któremu wystarczy dopisać kilka funkcji.

Jest rozbudowaną architekturą programową, której największym wyzwaniem staje się spójność wszystkich istniejących mechanizmów.

## Trzy najważniejsze obszary

### I. Integralność operacyjna

- Lifecycle.
- Autoryzacja.
- Idempotencja.
- Finalizacja.
- Recovery.
- Trwałość danych.
- Wiarygodność dowodów.

### II. Rzeczywista jakość pamięci

- Semantyka treści.
- Trafność recall.
- Pamięć autobiograficzna.
- Relacje i kontekst.
- Pochodzenie informacji.
- Chronologia.
- Sprzeczności i korekty.

### III. Rzeczywisty wpływ modułów poznawczych

- Rozumowanie.
- Uczenie operacyjne.
- Metapoznanie.
- Affect.
- Refleksja.
- Konsolidacja.
- Ciągłość.

Na obecnym etapie większą wartość przyniesie dopracowanie, połączenie i zweryfikowanie istniejących funkcji niż nieustanne dodawanie kolejnych modułów.

System powinien nie tylko posiadać kod opisujący określoną zdolność, lecz rzeczywiście potrafić z tej zdolności korzystać.

---

**STATUS: PARTIAL_AUDIT — FULL_SYSTEM_ACCEPTANCE_PENDING**