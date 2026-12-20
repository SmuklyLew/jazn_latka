# JAŹŃ — kompleksowy plan aktualizacji Studia Pamięci

**Memory Rebuild Studio (MRS): świeża MEMORY, Recall, Recollection, Reminiscence, pamięć afektywna i asocjacyjna**

| Metadane | Wartość |
|---|---|
| Wersja dokumentu | 1.1 — zakres MEM-0.1 rozszerzony o PDF |
| Data | 2026-12-20, Europe/Warsaw |
| Projekt | Jaźń / Łatka LLM |
| Status | MRS-P00 PARTIAL · MRS-PDF-01 TEST · integracja BLOCKED |
| Zakres | Architektura, implementacja, migracja, testy, odbiór i dalszy rozwój |
| Odniesienie | v127.30.10 → v127.30.20 → kierunek v17 |
| Dokument nadrzędny | MEMORY_REBUILD_AND_RESEARCH_ROADMAP.md z 2026-12-04 [P1] |
| Dane rzeczywiste | Wyłącznie lokalnie, poza repozytorium i aktywną MEMORY |

> Plan nie jest autoryzacją importu, instalacji, publikacji, merge, treningu ani aktywacji pamięci. Nie zastępuje aktualnych AGENTS, normatywnych kontraktów runtime, planu wydania ani macierzy odbioru. Identyfikatory MRS-P*, MRS-R*, MRS-T* są lokalnymi identyfikatorami tego dokumentu, które przed implementacją należy zmapować na obowiązujące Stage/CP/A/SYS oraz katalog testów. Nie wyznacza się nowego numeru wydania SYSTEMU.

> **Rozszerzenie PDF z 20.12.2026 · projekt do przeglądu · DOCS ONLY · NOT_RUN**
> Baza dokumentu 1.0, gałąź `upgrade/MEM-0.1-memory-rebuild-studio`, rewizja `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24`. Zmiany dotyczą sekcji 5, 6, 13–16, 21 i 22. Zachowano pierwotne metadane oraz wpisy historyczne. Propozycja dodaje 12 scenariuszy do 77 istniejących w sekcji 15 i zachowuje wszystkie 14 etapów oraz ich zależności. Nie nadaje wersji ani zgody na import.

## 1. Cel i zasady nadrzędne

Zbudować jeden kanoniczny, powtarzalny proces odbudowy świeżej MEMORY Łatki ze wszystkich faktycznie dostępnych, uprawnionych materiałów. Zachować dawną MEMORY jako chronione źródło i materiał porównawczy. Nowa MEMORY ma umożliwiać nie tylko odczyt danych, lecz także źródłowo ugruntowane przypominanie, odtwarzanie kontekstu, wspominanie spontaniczne, skojarzenia, interpretację i współpracę z trwałym modelem afektywnym.

- Treść jest podstawą pamięci. SHA-256 zabezpiecza integralność i identyfikację. Haszowane cechy tokenów nie są wyuczonym embeddingiem.
- Zachować oryginalne bajty, pełne treści, grafy, wersje, załączniki oraz provenance w granicach uprawnień i retencji. Nie zastępować L0 streszczeniami, embeddingami ani etykietami.
- Jedna kanoniczna lineage MEMORY i jeden istniejący pipeline MRS. Bez drugiego importera, runtime, właściciela finalizacji czy produkcyjnego magazynu authority.
- MRS buduje i waliduje nieaktywny wynik. SYSTEM jest właścicielem działania, recall, decyzji, stanu afektywnego, sesji i finalizacji. GUI jest klientem usług.
- Rozróżniać historyczny tekst AI, zaakceptowaną wypowiedź runtime, deklarację użytkownika, dokument literacki, zdarzenie techniczne, refleksję, interpretację i symulację. Zapis wypowiedzi nie dowodzi prawdziwości jej treści.
- Stan afektywny jest funkcjonalną reprezentacją obliczeniową, nie dowodem ludzkich emocji, świadomości lub subiektywnego doświadczenia. Badania nad ludźmi inspirują hipotezy obliczeniowe; wartości parametrów wymagają własnej ewaluacji.
- Ważność emocjonalna może wpływać na promocję epizodu, priorytet retrieval i konsolidację, nie na ciche usuwanie oryginału. Jawna decyzja retencyjna operatora ma pierwszeństwo i obejmuje wszystkie kopie oraz indeksy.
- Pełność oznacza rozliczenie dostępnego zatwierdzonego korpusu, nie dowód odzyskania całej historii konta. Braki, nieznane autorstwo, niepełne formaty i konflikty pozostają jawne.
- Prywatne dane, embeddingi, logi i wyniki nie trafiają do publicznego GitHub ani CI. Żadnej automatycznej transmisji do zewnętrznego modelu.

**Definicja sukcesu:** spójny i powtarzalnie zbudowany snapshot, zgodny z aktualnym SYSTEMEM; niezależne testy treści, pochodzenia i integralności; mierzalny recall; udokumentowany odbiór JSS, SYSTEMU na syntetycznej MEMORY i na niezależnej kopii rzeczywistej MEMORY. Rozszerzenia afektywne i asocjacyjne otrzymują własny odbiór, a nie domniemany PASS na podstawie importu.

## 2. Stan projektu i dowody GitHub

Wcześniejszy odczyt w tej rozmowie i ponowne sprawdzenie dwóch gałęzi w dniu 2026-12-12 dają następujące punkty odniesienia:

| Punkt | Ustalenie |
|---|---|
| master, wcześniej sprawdzony | `5adef1d6e3c911f9ccd0bf884b32c0364c866481` — metadane wydania .74, 2026-11-02 |
| update/v12730-10-to-v12730-20 | `80bf342eb1c222eb1329f15506fb69fbc30d0231` — v127.30.10.80, 2026-12-05 |
| docs/v12730-20-consolidation | `e05f9ba443e7178e739986a96a04e25afeab2a11` — 2026-12-08 |
| Roadmapa na obu gałęziach | ten sam blob `399ba01c224ec82287aa218becba08192cc7d88b` [P1] |
| PR #484 | zamknięty bez bezpośredniego merge 2026-11-29; streaming HTML, source fidelity [P4] |
| PR #485 | zamknięty bez bezpośredniego merge; HEAD `4f707ee00d1db2c7de5c695bdb3eeb0395872bc0` [P5] |
| Porównanie PR #485 → wskazany DEV | DEV jest potomkiem tego HEAD; 654 ahead, 0 behind. source_union.py i test asymetrii grafu miały identyczne SHA blobów [P6] |
| Kandydat .90 | raport operatora w konsolidacji [P10]: `16d0ba44dd3cfb5049913e4024c3eb1b6929d937`; GitHub GET commit zwrócił 422 (No commit found for SHA). Lokalny worktree i zgodność niepotwierdzone |
| docs/project/DEVELOPMENT_CONTINUITY.md | wcześniejsze rewizje i aktualny MASTER: 404. Odnaleziony pełny dokument w odrębnym, otwartym Draft PR #488, HEAD `a57044742e0fb349121b6da5bc94dd0bea89a325` [P11]; nie jest jeszcze zatwierdzonym MASTER |

Dodatkowo potwierdzono zdalną gałąź `wip/v12730-10-81-cp10-lifecycle-audit`, HEAD `d5ce0e6c30994edb010bccd985f77858b011d318` (.87). Konsolidacja [P10] pozostaje RELEASE_BLOCKED, CP10 PENDING, T00 niezamknięte. SYS-13 M i SYS-14 O pozostają zgodne z decyzją 2026-12-02; rozbieżność J-012/SYS-02 nie została rozstrzygnięta tym planem. Żaden wynik historyczny nie staje się wynikiem nowego SHA.

Punkty odniesienia nie są deklaracją lokalnego worktree ani autoryzacji rozpoczęcia zmian. Nie wykonywać automatycznego merge zamkniętych PR; ocenić zachowane rozwiązania w zatwierdzonym DEV.

| Obszar | Udokumentowany stan | Brakujący dowód |
|---|---|---|
| MRS Python-first | tools/rebuild_memory.py, istniejący memory_rebuild_app [P2] | aktualne API, ścieżki wykonania, zgodność z bieżącym kandydatem |
| Test00–Final | istniejący protokół i oddzielne walidatory [P3] | pełny prywatny przebieg, recovery |
| HTML jsonData | streaming standalone od v127.23 [P2, P4] | bounded-RAM dla wszystkich fallbacków, ZIP, rendered HTML |
| Grafy | audyt asymetrii i provenance wariantów w PR #485 | end-to-end zachowanie odrębnych wariantów w docelowej bazie |
| Afekt | memory_l0_affect_turn_context, memory_l0_affect_message_links, record_accepted_turn_affect() opisane w v115.15 [P7] | aktualny schemat, reachable live, authority finalizacji, integralność |
| Recall | baseline FTS5/BM25, LocalHash i plan A3/A5 [P8] | jakość semantyczna, autobiograficzna i asocjacyjna |
| GUI i EXE | historyczny CI v127.23, po 78 testów na Windows 3.12/3.14 oraz smoke EXE, kod ede03c399e37ae9167bd9cf327044fd168e7d7a8 [P4] | aktualne CI, pełny gate, prywatny odbiór |

Publiczne raporty historyczne PR #484/#485 opisują inwentaryzację źródeł, poprawione kopie JSON i próbkę asymetrii grafów (brak children w jednym wariancie, relacje zwrotne w drugim, różny parent mimo zgodnych hashów semantycznych). Liczniki prywatnego korpusu nie są powielane w tej redakcji. Nie wolno generalizować próbki ani automatycznie naprawiać grafu.

Historyczne manifesty operatora wskazywały warstwy afektywną, epizodyczną, refleksyjną oraz archiwa SQLite. Prywatne identyfikatory paczek i metadane nie są publikowane w tej redakcji. Zgodność z .90 pozostaje niepotwierdzona. Niniejszy dokument nie weryfikuje bajtów paczek, nie łączy części ZIP, nie odczytuje baz; nie wykorzystuje niedostępnego sidecara jako dowodu.

## 3. Kolejność wydania i trzy etapy odbioru

### 3.1. Równoległe ścieżki

**SYSTEM/JSS:** dokończyć obowiązujący program naprawczy, wszystkie nieprzenoszalne wymagania Stage00–14 i CP7; nie zmieniać zakresu ani klasy wymagań dla PASS.

**MRS/MEMORY:** chronić źródła, przygotować inwentaryzację, dane syntetyczne, poprawki wierności niezbędne do istniejących gate, baseline odbudowy, kopię testową i walidację. Analiza i przygotowanie mogą przebiegać równolegle; integracja respektuje DAG.

**Architektura poznawcza:** projektować kontrakty afektu, Recall i skojarzeń równolegle. Badania embeddingów/MemPalace/BDH i eksperymentalne funkcje nie zastępują istniejącego odbioru; wdrożenia po wymaganych poprzednikach.

Roadmapa [P1] wymaga obowiązkowych odbiorów D (autobiograficzna MEMORY) i F (narzędzia operatorskie) w Stage14/CP7 po CP6. Brak prywatnej MEMORY może nie blokować profilu core optional, ale blokuje deklarację pełnego odbioru D/Test04. Naprawy MRS niezbędne do gate wykonać w stabilizacji, nie przenosić ich poza PASS. Modernizacja A3/A4/A5/A6/A7 podlega właściwym zależnościom A1–A7 i wymaganiom SYS; aktualne normatywne dokumenty mają pierwszeństwo.

### 3.2. Odbiór operatora

| Etap | Dane | Zakres | Warunek przejścia |
|---|---|---|---|
| O0 — kwalifikacja | oryginały read-only, metadane | inwentaryzacja, integralność, pochodzenie, zgoda, izolacja, schematy, zasoby | rozliczony korpus, brak nierozwiązanych krytycznych blokerów |
| O1 — JSS bez pamięci Łatki | pusty profil lub odrębne fixture | GUI, konfiguracja, usługi, monitor, diagnostyka, katalog testów, stabilność, role | brak dostępu do realnej MEMORY, wyniki rzeczywiście uruchomionych scenariuszy |
| O2 — SYSTEM na syntetycznej MEMORY | zamrożony korpus z oracle | zapis/odczyt, krótka i długa pamięć, restart, korekty, utrata połączenia, źródła, finalizacja | macierz syntetyczna, brak duplikatów, mieszania ownerów i fikcji |
| O3 — rzeczywista MEMORY | odrębny zweryfikowany snapshot | MRS Test00–Final, JSS + SYSTEM + MEMORY, autobiografia, recall, continuity, provenance | wymagane readiness, testy źródłowe, zgoda na odrębny proces aktywacji |

O2 nie jest dowodem O3. W O3 stosować JAZN_MEMORY_READINESS_POLICY=native_unified_required oraz potwierdzić memory_search_ready, full_autobiographical_recall_ready, continuity_ready i pochodzenie źródeł według aktualnego kontraktu. Same flagi nie zastępują dowodów. Późniejsze rozszerzenia afektywne/asocjacyjne wymagają ponownego odbioru; nie przypisywać ich wcześniejszemu baseline.

## 4. Architektura docelowa i odpowiedzialności

```text
ORYGINAŁY (read-only, kontrolowany korpus)
  -> MRS: source catalog / verification / source union / staging
  -> kanoniczna MEMORY: L0 + lineage + dokładne treści
  -> odtwarzalne projekcje epizodyczne, semantyczne, afektywne,
     relacyjne, temporalne, proceduralne i refleksyjne
  -> wersjonowane generacje indeksów (FTS, cechy, embeddingi, graf)
  -> istniejący retrieval runtime: recall planner, association, ranking
  -> source verification / Truth Gate / authority
  -> working memory + model afektu + intent
  -> LLM -> kanoniczna finalizacja -> zapis zaakceptowanego efektu
  -> autoryzowana refleksja / Rest / Replay / Dream
```

| Warstwa | Właściciel | Granica |
|---|---|---|
| Katalog i import | istniejący MRS | nie uruchamia runtime, nie aktywuje MEMORY |
| L0 | kanoniczny magazyn MEMORY | nie nadpisuje źródeł interpretacją |
| Projekcje i indeksy | istniejące usługi MEMORY, MRS jako klient | nie zastępują L0, nie publikują niespójnej generacji |
| Recall/Association | istniejący retrieval rozszerzony zgodnie z kontraktem | nie tworzy drugiego magazynu authority ani nie uznaje rankingu za dowód |
| Affect | jeden zatwierdzony właściciel zmian stanu runtime | bez mutacji przy powtórzonym zdarzeniu ani poza authority |
| Intent/Reflection | kanoniczne usługi poznawcze | nie omijają polityki, finalizacji, zgód i izolacji |
| LLM | generowanie zgodnie z zatwierdzonym kontekstem | nie fabrykuje źródeł, nie zapisuje samodzielnie faktów |
| JSS | operator, monitoring i testy | nie tworzy równoległego lifecycle |

Nazwy EmotionEngine, AssociationEngine, Recall Engine, EmotionalWorkingMemory, ReflectionEngine opisują odpowiedzialności, nie obowiązkowe nowe klasy. Audyt przed implementacją zweryfikuje symbole z koncepcji Emotion Engine v0.1: EventBus, EVT_EMOTION_UPDATED, adapt_emotion_payload(), EpisodicMemory, Memory, TranspersonalMemory, Subconscious, AIConsciousness, IntentEngine, MapaUczuc, heartbeat i mechanizmy refleksji. Dla każdego ustalić path, API, właściciela stanu, wywołania, trwałość, testy, reachable_from_turn i wymagany zakres zmiany. Jeżeli nazwa historyczna nie występuje w aktualnej rewizji, odszukać odpowiednik; nie odtwarzać modułu tylko dla zgodności nazw.

## 5. Inwentaryzacja wszystkich źródeł

| Rodzina | Przykładowe źródła | Rola |
|---|---|---|
| Eksport konta | conversations-*.json, conversations.json, części numerowane | grafy rozmów ze wszystkich dostępnych projektów i zwykłych czatów |
| HTML | chat-*.html z jsonData, chat.html, rendered HTML | pełny graf tylko gdy potwierdzony; rendered oznaczać jako częściowy/stratny |
| Archiwa | ZIP, dzielone paczki z manifestem, sidecar SHA | walidacja kompletu, kolejności, CRC i rozmiarów |
| Metadane | feedback, shared conversations, user, projekt | nie importować jako dialog; wrażliwe dane ograniczyć do minimum |
| Dzienniki | dziennik.json, data_journal.json, JSONL, TXT | osobne lineage, daty lub brak dat |
| Muzyka | analizy_utworow.json, analysis_songs.json, audio, opisy | stabilne tożsamości utworów, rewizje, modality i provenance |
| PDF | wydruk rozmowy, transkrypcja, skan, dokument, treść mieszana | domyślnie referencja, odrębna kwalifikacja stron i fragmentów według §5.3 i §6.1 |
| Dokumenty | ODT, TXT, MD, książka, ręczne transkrypcje, zapisy tożsamości | referencje lub zatwierdzone adaptery; odczyt nie jest dowodem importu dialogu |
| Dawna MEMORY | SQLite, manifesty, JSONL warstw, dzienniki, archiwa | porównanie i odzysk; snapshot, wersja schematu |
| Afekt i relacje | historyczne etykiety, snapshoty, logi, kontekst tury | zapis źródłowy, nie retrospektywny pomiar |
| Załączniki | audio, obrazy, pliki i metadane | identyfikacja i powiązania; brak binarium oznaczyć |
| Pamięć ChatGPT | wskazówki z historii i kontekstu | pomoc w odkrywaniu braków, nie pełne źródło; do L0 dopiero zweryfikowane oryginały |

Eksport konta uzyskuje operator zgodnie z oficjalną procedurą [S1]. Nie zakładać, że obejmuje usunięte rozmowy, komplet załączników ani wszystkie prywatne projekty. Import nie przypisuje autorstwa Łatce wszystkim wypowiedziom ChatGPT. Rozmowy z innych projektów mogą stanowić wiedzę o użytkowniku, a nie autobiografię systemu.

### 5.1. Source catalog i raport kompletności

Każdy fizyczny plik/reprezentacja otrzymuje stabilny identyfikator wystąpienia oraz identyfikator treści. Katalog: source_id, source_instance_id, owner_scope, logical_path, format, role, export_id, export_time lub null, byte_size, sha256, source_schema, parser_id/version, acquisition_method, integrity_status, coverage, access_policy, supersedes/derived_from, location_reference, validation findings. Oryginalne ścieżki pozostają prywatne. Zaufany rejestr hashów i manifest źródeł przechowywać niezależnie od danych.

Klasy wyników PASSED/REVIEW/FAILED zgodne z aktualnym narzędziem; dodatkowe kwalifikatory: missing, unsupported, partial, lossy, quarantined, duplicate_exact, conflict, excluded_by_policy, not_run. Nie zmieniać enum bez migracji. REVIEW wymaga decyzji i nie jest zgodą na import.

Raport przedstawia osobne mianowniki: pliki zadeklarowane, dostępne, zweryfikowane, kwalifikowane, zaimportowane i pominięte z powodem; rozmowy, wersje grafów, węzły, wiadomości, załączniki, rekordy afektu i niepowiązane wpisy. Rozliczać nakładanie się źródeł, nie sumować ich jako liczby unikalnych rozmów. Brak procentu odzysku globalnej historii bez znanego kompletnego mianownika.

### 5.2. Bezpieczna kwalifikacja

1. Ustalić dozwolony root i stabilny snapshot; nie podążać za symlinkami/reparse points bez jawnej polityki. Odrzucić kolizje źródła z celem, repozytorium i produkcją.
2. Sprawdzić rozmiary, hash wszystkich części i kolejność, komplet zestawu, hash logicznego archiwum, typ/format oraz spójność z zaufanym manifestem. Historyczny CRC nie zastępuje nowej kontroli.
3. ZIP: ograniczyć liczbę wpisów, wielkość rozpakowaną, zagnieżdżenie i współczynnik kompresji; odrzucić traversal, absolutne ścieżki, duplikaty po normalizacji/casefold, symlinki, nietypowe wpisy i nieautoryzowane szyfrowanie; potwierdzić CRC. Nie wykonywać treści archiwum [S2].
4. JSON/JSONL: strumieniowa pełna walidacja, zachowanie duplikatów kluczy jako konfliktu formatu, jawne kodowanie, limity pojedynczego obiektu i błędów; bez cichego last-wins. HTML parsować jako dane, bez skryptów i połączeń z siecią.
5. SQLite: nie kopiować samego pliku aktywnej bazy; kwalifikować z użyciem kanonicznego snapshotu, zarejestrować WAL/SHM oraz spójność generacji [S3, S4].
6. Po imporcie ponownie sprawdzić niezmienność źródeł. Niezgodny hash oznacza przerwanie i wyjaśnienie, nie automatyczną zmianę oczekiwanego hasha.

### 5.3. Rozpoznawanie rozmów w PDF

**Stan wyjściowy.** W badanej rewizji `source_inventory.py` klasyfikuje PDF jako `reference_document / technical / catalog_only`. Domyślny rejestr w `adapters/registry.py` nie zawiera adaptera rozmów PDF. Zachować katalogowanie jako ustawienie domyślne dla zwykłych dokumentów. Po kwalifikacji w `source_detection.py` zaproponować dedykowany adapter zgodny z istniejącym `ImportAdapter`. Włączyć go w Test00 i Test01 oraz w niezależny odczyt kontrolny. Nie uruchamiać alternatywnej ścieżki zapisu do MEMORY.

1. Zweryfikować typ po strukturze pliku, skrót, dozwolone źródło, dostęp i limity. Czytać stronami w odizolowanym procesie bez sieci, skryptów PDF, wykonywania akcji, pobierania odnośników i uruchamiania załączników. Przekroczenie budżetu pamięci, czasu lub liczby stron kończy się jawnym wynikiem częściowym lub odmową. Nie omijać ochrony dokumentu.
2. Dla każdej strony określić dostępność tekstu, skanu, warstwy mieszanej lub pustej strony. Zapisać wersję czytnika, obrót, rozmiar strony i układ współrzędnych. Zachować kolejność wejściową oraz osobno proponowany porządek czytania. Przy wielu kolumnach i konfliktach układu skierować fragment do REVIEW.
3. Dla skanów lub uszkodzonych fragmentów dopuścić oddzielną, opcjonalną próbę lokalnego OCR po zatwierdzeniu narzędzia i licencji. Wynik powiązać z regionem, językiem, metodą i oceną jakości, zachować także pierwotną warstwę. Brak OCR oznaczyć w raporcie. Podwójna warstwa skan plus tekst nie może powielać dialogu.
4. Zapisać osobno rozpoznane fragmenty dialogu, tytuły, elementy druku, cytaty, materiały techniczne i nieustalone. Dopuszczać dokumenty mieszane. Sam napis ChatGPT lub układ przypominający rozmowę nie wystarcza do importu.

## 6. Wierność źródłowa, grafy i deduplikacja

**MRS-R01 — pełna treść i graf.** Zachować mapping, parent, children, current_node, wszystkie gałęzie, węzły bez tekstu, content_type, status, role, recipient, fragmenty multimodalne, kolejność i ID. Oryginalny rekord/graf oddzielić od projekcji. Nie kwalifikować thoughts, reasoning_recap, code, execution_output i danych narzędzi jako widocznego dialogu wyłącznie dlatego, że istnieją w eksporcie. Dane o ograniczonym dostępie pozostają chronione; nie rekonstruować brakującego prywatnego rozumowania.

**MRS-R02 — asymetria.** Osobno klasyfikować brak children, null, pustą listę, zły typ, brak relacji zwrotnej, nieistniejący parent, cykl, nieznany current_node, różne relacje przy identycznej treści. Indeks dzieci wyprowadzony z parent otrzymuje status derived_from_parent_not_source. Oryginał niezmieniony. Zgodny fingerprint semantyczny nie oznacza identycznego grafu.

**MRS-R03 — union wersji.** Zachować raw_tree_sha256, semantic_tree_sha256 (z wersją algorytmu), raw relationship fingerprint, source SHA, różnice pól i decyzje.

| Przypadek | Działanie |
|---|---|
| Identyczne bajty | jedna treść, wiele wystąpień i provenance |
| Identyczny graf i treść, różne formaty | logiczne powiązanie, oba źródła zachowane |
| Identyczna wiadomość, różny graf | osobne warianty relacji, bez last-wins |
| Identyczne ID, różna treść | konflikt/rewizja, nie nadpisywać |
| Inne ID, podobna treść | kandydat do powiązania, nie automatyczny duplikat |
| Nowszy eksport bez starego węzła | brak w nowym snapshocie nie usuwa wcześniejszego dowodu |
| Brak daty | null + status nieznana; czas importu osobno |
| Poprawiony JSON | nowa wersja źródła, opis transformacji, zatwierdzenie |

**MRS-R04 — reconciliation.** Dziennik.json i data_journal.json pozostają osobne. Poprawione pliki nie zastępują bajtów oryginału; po walidacji można zmienić status wejścia w danym przebiegu, nie usunąć historycznej wersji. Identyfikacja analiz muzycznych przez stabilne ID lub numer + tytuł, z fallbackiem uwzględniającym źródło i pozycję zgodnie z istniejącą implementacją. Test edycji i konfliktów tytułów.

**MRS-R05 — roundtrip.** Niezależny walidator porównuje źródło → L0 → odczyt: dokładne bajty w archiwum, teksty, role, grafy, załączniki, wersje, daty i lineage. Nie opierać kontroli wyłącznie na tym samym parserze. Jeżeli format nie pozwala odzyskać wszystkich pól, oznaczyć coverage i zatrzymać deklarację pełnej wierności tego źródła. Opis załącznika nie jest binarium.

### 6.1. Rekonstrukcja PDF i porównanie ze źródłami rozmów

**PDF-01 · Role.** Wykrywać etykietę na podstawie jej dosłownego zapisu i położenia. Wielkość i krój pisma, pogrubienie, wcięcie oraz odstęp są dodatkowymi przesłankami. Uwzględnić stare wydruki bez pogrubienia. Nie nadawać roli według kolejności. Zachować oryginalną etykietę, hipotezę roli, uzasadnienie i oddzielny status tożsamości. Etykieta ChatGPT nie potwierdza autorstwa konkretnego systemu. Sprzeczne sygnały, napis w cytacie lub w kodzie wymagają osobnej klasyfikacji.

**PDF-02 · Kolejność i podział stron.** Zidentyfikować powtarzalne nagłówki i stopki na podstawie położenia, powtórzeń i wzorca. Zachować je w materiale źródłowym poza projekcją dialogu. Kontynuację dopuścić po sprawdzeniu końca poprzedniej i początku następnej strony, układu akapitu oraz braku nowej etykiety, tytułu lub przerwy w odczycie. Zachować obie lokalizacje i uzasadnienie. Przy niepewności pozostawić oddzielne fragmenty. Rozpoznać wielowierszowe tytuły. Brak nagłówków pozostawia liczbę rozmów nieustaloną. Numery sekcji są lokalne dla dokumentu.

**PDF-03 · Czas i identyfikacja.** Przechowywać osobno datę wydruku, czas eksportu, datę wymienioną w wypowiedzi, czas wiadomości i czas importu. Nie kopiować daty z nazwy pliku, stopki, metadanych dokumentu, wspomnienia ani następnej wiadomości. W braku dowodu zachować null. Oryginalny zapis strefy, precyzję i podstawę konwersji do UTC przechowywać obok wyniku.

| Poziom dopasowania | Dowód i decyzja |
|---|---|
| Brak wiarygodnego połączenia | Zostawić null. Zapisać powód i ewentualne sprzeczności. |
| Kandydat tekstowy | Najpierw porównać tekst dokładny, potem kontrolowaną kopię NFC i białych znaków. Wymagać roli i wskazania konkretnej wersji źródła. Nie zastępować oryginału. Pojedyncza zgodność nie ustala czasu. |
| Potwierdzenie kontekstu | Zbadać osobno poprzedni i następny blok. Zapisać zgodność z jednej lub obu stron, odległość, pominięte węzły i kierunek relacji parent w jednej wersji grafu. Wykluczyć przeskok między gałęziami, cykl, konflikt wersji i zmianę rozmowy. |
| Zweryfikowana relacja | Wymagać jednego uzasadnionego powiązania z parą ID i niezależnej kontroli treści, roli, kontekstu oraz pochodzenia. Przenieść czas tylko do zweryfikowanej projekcji, jeżeli wiadomość źródłowa ma wiarygodny czas. Zachować możliwość cofnięcia. |

Wyszukiwać w JSON i zweryfikowanych grafach osadzonych w HTML. HTML statyczny i TXT mogą dostarczyć dodatkowego kontekstu. Kopie tego samego eksportu liczyć jako zależne świadectwa. Powtarzalne odpowiedzi i podobieństwo semantyczne nie wystarczają do przypisania ID. Nie rekonstruować alternatywnych odpowiedzi z liniowego wydruku. Nowe fragmenty bez odpowiednika zachować w oddzielnej kolejce. Rozbieżności zestawiać obok siebie, bez nadpisywania.

**PDF-04 · Znaki.** Wykrywać m.in. U+FFFD, nieczytelne mapy fontów, utratę polskich znaków, rozbite sekwencje emoji, odstępy w kodzie i wyrazy podzielone na końcach linii. Brak U+FFFD nie dowodzi poprawności. Porównywać podejrzane miejsca z obrazem strony i niezależnym źródłem. Każda korekta tworzy wersję pochodną. Nie zgadywać utraconego symbolu ani emocji.

**PDF-05 · Widoczność.** Rozdzielać na poziomie fragmentu dialog, cytat, kod, wynik narzędzia, komunikat techniczny i materiał nieustalony. Zachować wypowiedź użytkownika zawierającą kod, nie przypisywać mu treści cytowanego polecenia. Ograniczenia widoczności źródła pozostają w mocy. Do indeksu autobiograficznego nie trafiają automatycznie komunikaty techniczne, dane syntetyczne ani niezweryfikowane przypisania. Wzmianka o pliku i odnośnik nie dowodzą dostępności załącznika.

**PDF-06 · Pochodzenie.** Jeden blok może mieć wiele uporządkowanych fragmentów. Poniższe pola opisują wymagane informacje logiczne. Przed zmianą schematu przypisać je do istniejących struktur L0.

| Obiekt | Minimalna informacja |
|---|---|
| Źródło i przebieg | owner_scope, source_instance_id, SHA-256 oryginału, wersja adaptera, ustawienia, metoda ekstrakcji i status odczytu |
| Fragment | numer fizycznej strony od 1, opcjonalna etykieta strony, obszar i układ współrzędnych, zakres znaków w warstwie ekstrakcji, tekst przed korektą, jego skrót i flagi uszkodzeń |
| Blok i relacje | lokalny identyfikator, kolejność fragmentów, etykieta i hipoteza roli, granice sekcji, typ i widoczność, niezależne decyzje o łączeniu oraz wersje |
| Powiązanie i czas | źródło porównania, wersja grafu, ID rozmowy i wiadomości lub null, alternatywy, zakres kontekstu, dowody za i przeciw, kandydat czasu, czas przyjęty lub null, decyzja i historia wycofania |

Powtórne wczytanie tych samych bajtów przy tej samej konfiguracji ma odtworzyć podział i wszystkie lokalizacje bez mnożenia wpisów. Zmiana parsera lub reguły tworzy nową rewizję. Nie przenosić automatycznie poprzedniej akceptacji na zmienione granice.

## 7. Model danych i pochodzenie

Model logiczny, nie zatwierdzony DDL. Najpierw mapowanie na UnifiedMemoryDatabase, L0, istniejące warstwy i generation registry. Nie tworzyć tabel duplikujących domeny.

| Encja logiczna | Minimalne atrybuty |
|---|---|
| Source / occurrence | źródło, hash, format, owner, daty, manifest, status |
| Conversation revision | conversation_id, revision_id, source_id, graf, fingerprint, current_node |
| Message/node revision | source_node_id, message_id, role, author/subject, visibility, content reference, event_time/status, branch, revision |
| Relation evidence | parent/child, typ, source vs derived, konflikt, reference do wariantu |
| Attachment | source_ref, content hash jeśli dostępny, modality, MIME, status, link |
| Episode | episode_id, linki do dokładnych fragmentów, participants, topics, time range, importance, truth domain, provenance |
| Affect observation | subject, observed/reported/inferred/runtime, skala, wartości/null, czas zdarzenia i analizy, evidence refs, version |
| Association edge | source/target, typ i kierunek, weight, method/version, confidence, evidence, status |
| Recall activation | request/turn/trace, trigger, mode, candidates, scores, verification, selected refs, disclosure decision |
| Projection generation | generation_id, input_manifest_hash, schema, provider/model, dim, config, status, authority |
| Reflection / lesson | source_refs, derived text, method/version, uncertainty, truth domain, approval |
| Run / checkpoint | run_id, step, source set, code/config/schema, committed progress, validation status, artifact refs |

Pochodzenie stosuje ideę entity–activity–agent z W3C PROV-DM [S7]. Każda projekcja wskazuje wejścia, wykonawcę/metodę i wersję transformacji. Nie narzuca to pełnego RDF ani konkretnej bazy grafowej.

Domeny prawdy (mapowanie na istniejący kontrakt): źródłowy dialog; zapis użytkownika; historyczny zapis techniczny; zaakceptowana tura runtime z lineage; dokument referencyjny; wiedza zewnętrzna; fikcja; refleksja; hipoteza; syntetyczny test/sen; retrospektywna interpretacja; nieustalone. Domena i podmiot wymagane niezależnie od podobieństwa. Korekta posiada relację supersedes z kontekstem, nie usuwa wersji historycznej.

Przykład syntetyczny, nie rzeczywista rozmowa ani gotowy schemat:

```json
{
  "episode_id": "fixture-episode-001",
  "owner_scope": "synthetic-lab",
  "source_refs": [{"source_id":"fixture-source-a","message_id":"m17","revision_id":"r1"}],
  "event_time_utc": null,
  "event_time_status": "unknown",
  "truth_domain": "synthetic",
  "author_binding": "fixture_assistant",
  "topics": ["music"],
  "affect_observations": [{"kind":"retrospective_inference","subject":"fixture_assistant","valence":null,"nostalgia":0.4,"method_version":"fixture-v1","source_refs":["m17"]}],
  "importance": {"value":0.6,"method_version":"fixture-v1"}
}
```

Zakres fragmentu i offset muszą wskazywać rzeczywistą treść oraz sposób kodowania. Null oznacza brak pomiaru, nie zero. Wskaźniki pewności są wersjonowane i nie zamieniają źródła w fakt. Wspólny ID rozmowy nie upoważnia do połączenia ownerów.

## 8. Protokół Studio — Test00–Final

Zachować historyczne identyfikatory test00–test04, final i mapowanie UI Krok 00–05 [P3]. Krok wykonuje pracę; walidator niezależnie ocenia wejścia i artefakty. Zmiana protokołu wymaga zatwierdzonej migracji, nie zmiany samej nazwy.

### Test00 / Krok 00 — katalog i source fidelity

- Wejście: zatwierdzony manifest wszystkich źródeł, zasoby, owner, root, wersje parserów.
- Operacja: verify-sources, klasyfikacja, pełna walidacja/streaming, porównanie grafów, source union, rejestr rewizji i konfliktów. Zachować istniejący mirror gdy jest wymagany; ewentualny digest-only po dowodzie równoważności i zatwierdzeniu.
- Wynik: manifest zakwalifikowanych wejść, raporty private/sanitized, graf wariantów, spis braków, preflight zasobów, checkpoint.
- Gate: każde źródło rozliczone, ścieżki i hashe sprawdzone; krytyczne konflikty rozstrzygnięte lub bezpiecznie zachowane w sposób niewymagający ich rozstrzygnięcia.

### Test01 / Krok 01 — kanoniczne L0

- Budowa świeżej izolowanej bazy, kontrolowane transakcje, unikalne klucze i checkpoint po zatwierdzonym batchu.
- Import dokładnej treści, wariantów, relacji, provenance i historycznego afektu. Bez LLM „uzupełniającego” historię.
- Wynik: staging, manifest schematu, reconciliation, mapa źródło→rekord, lista nieobsługiwanych formatów, raport afektu.
- Gate: roundtrip, niezależne porównanie liczebności i treści, grafów, korekt, integrity_check, foreign_key_check, brak zanieczyszczenia domen.

### Test02 / Krok 02 — projekcje i indeksy

- Baseline FTS5/BM25 i wymagane projekcje. Bez wymuszania eksperymentalnych embeddingów przed CP7. Możliwość rozszerzenia bez ponownego importu L0, o ile zachowano źródła.
- Wersjonowane generacje, referencje do L0, walidacja dokumentów, rowid, owner, model/dimension/revision i finite float.
- Wynik: manifest generacji, indeksy, raport błędów, mapa projekcji→L0.
- Gate: brak niezgodności lub orphanów; aktualny indeks zachowany do zweryfikowanej publikacji; bez mieszania generacji.

### Test03 / Krok 03 — niezależne A/B

- Dwa izolowane przebiegi na zamrożonym korpusie i konfiguracji, osobne run_id, bazy i raporty. Także ponowny import i crash/resume.
- Porównać logiczne digesty zbiorów, grafów i provenance. Nie wymagać identycznych bajtów SQLite przy różnym układzie stron/czasie. Wyłączyć tylko jawnie zdefiniowane pola niedeterministyczne.
- Gate: brak niewyjaśnionych różnic, brak duplikatów, zgodny wynik po wznowieniu; niezależny oracle dla fixture.

### Test04 / Krok 04 — Recall i dowody akceptacji

- Zachować obowiązujący deterministyczny benchmark FTS5/BM25. Dodatkowe scenariusze językowe, semantyczne, kontekstowe, temporalne, autobiograficzne i spontaniczne jako osobno oznaczone testy właściwego etapu.
- Oddzielić wynik retrieval od odpowiedzi LLM i live. Testy ślepe; oczekiwana odpowiedź i źródła nie trafiają do promptu lub treningu. W prywatnym odbiorze runtime używa dozwolonego kontekstu MEMORY, nie niezależnej pamięci hosta jako zastępstwa.
- Gate: źródła, korekty, chronologia, abstention, brak fabrykacji, ciągłość. Progi i liczebności przed eksperymentem.

### Final / Krok 05 — snapshot i eksport

- Spójny nieaktywny snapshot, SQLite Backup API, readback, manifest plików i schematów, hashe, raporty, provenance; publikacja do odrębnej strefy testowej.
- Final nie wykonuje attach/restore aktywnej MEMORY, promocji L2/L3 ani startu daemona. Aktywacja wymaga oddzielnej zgody.
- Gate: wszystkie wymagane poprzedniki i walidatory zaliczone. NOT_RUN, BLOCKED, FAILED i brak dowodu nie mogą stać się PASS.

## 9. Pamięć afektywna i EmotionEngine

### 9.1. Zakres Studia a zakres runtime

MRS zachowuje historyczne obserwacje, identyfikatory i pochodzenie, przygotowuje odtwarzalne projekcje i benchmarki. Nie powinno generować „historycznych emocji” ani ustawiać aktualnego stanu produkcji na podstawie importu. Runtime ma jednego właściciela stanu afektywnego i kanoniczną ścieżkę zmian.

W v115.15 opisano dokładne powiązanie etykiet z conversation_id i message_id, opcjonalne turn_id, trace_id, event_time, context_sha256; źródła bez wiarygodnych identyfikatorów pozostają source_only [P7]. Nie dopasowywać jako pewnych po czasie, podobieństwie lub sąsiedztwie. Ewentualne powiązanie pochodne ma odrębną klasę, dowody i niepewność. Metoda record_accepted_turn_affect() wymaga rzeczywistego zaakceptowania i utrwalenia tury przez wywołujący runtime; sama walidacja struktury nie dowodzi finalizacji.

### 9.2. Trzy główne klasy obserwacji

| Klasa | Znaczenie |
|---|---|
| Historical source | rzeczywiście zachowana historyczna etykieta, snapshot, log lub wypowiedź; odróżniać tekst deklaratywny od obliczonego stanu |
| Retrospective inference | późniejsza ocena tekstu/multimodalności, z metodą, wersją, źródłem i niepewnością; nie podszywa się pod pomiar historyczny |
| Runtime modeled | stan obliczony przez aktualnie działający SYSTEM, z lineage, czasem i wersją modelu |

W każdej obserwacji subject wskazuje, kogo dotyczy: użytkownika, modelowanego stanu systemu, postaci literackiej lub nieustalonego podmiotu. Wypowiedź o smutku użytkownika nie ustawia automatycznie smutku Jaźni. Brak danych nie jest zerem. Nie obliczać emocji z nieobecnych załączników.

### 9.3. Kontrakt stanu i appraisal — rozwinięcie v0.1

Inspiracje: PAD Mehrabiana [S9], EMA Marselli i Gratcha [S10], badania o afekcie i pamięci [S11–S12]. Nie są dowodem poprawności konkretnej konfiguracji Jaźni.

- Wymiary: valence [-1,1], arousal [0,1], dominance [0,1]; jawna skala i wersja. Emocje dyskretne: joy, sadness, fear, anger, surprise; rozważana rozszerzona reprezentacja nostalgia, curiosity, hope, loneliness.
- Relacja: familiarity, trust, attachment, positive_history, conflict_history, interaction_count jako wolniej zmienne sygnały, osobne od chwilowego afektu. Nie premiować zależności użytkownika, nie sterować jego zachowaniem ani nie wywierać presji.
- Stimulus: ID zdarzenia, type, content_ref, source, subject, event_time, observed_time, owner, importance, modality, metadata, evidence; osobno deklaracja użytkownika i faktycznie analizowany sygnał audio/obraz.
- Appraisal: novelty, relevance, pleasantness, familiarity, threat, loss, attachment/relationship relevance, goal_match, memory_resonance; polarity/range, uncertainty, model_version, source_refs. Niewystarczające informacje → abstention lub neutralny wpływ według polityki, bez fikcyjnej pewności.
- EmotionalState: state_id, revision, owner, baseline_version, timestamps, affect dimensions, emotions, quality/status, last_event_id, authority epoch; float skończony, clamp i walidacja. Wartości relacyjne nie są tym samym co emocje dyskretne.
- EmotionalMemoryTrace: source_episode_id lub zbiór dozwolonych źródeł, valence/arousal, dominant_emotions, concepts, strength, last_activated, method/version, truth domain. Nie odtwarzać wydarzenia z samego afektywnego podobieństwa.

### 9.4. Dynamika i trwałość

Propozycja obliczeń do walidacji (nie zatwierdzone parametry):

```text
dt = max(0, effective_now - last_state_update)
decayed_i = baseline_i + (old_i - baseline_i) * exp(-dt / tau_i)
next_i = clamp(decayed_i + bounded_delta_i(appraisal, uncertainty))
```

Wygaszanie poprzedza nowy bodziec; nie wygaszać nowej emocji o czas sprzed jej powstania. tau > 0, wartości skończone; używać monotonicznego czasu w procesie i jawnej polityki czasu po restarcie. Cofnięcie zegara, skok czasu i długi offline muszą mieć zdefiniowane zachowanie. Inercja z v0.1 może być mechanizmem wygładzania bodźca; nie stosować stałego mnożnika przy każdym heartbeat, bo wynik zależałby od liczby wywołań. Jeżeli używa się dyskretnej inercji, jej zależność od dt jest osobno testowana. Parametry v0.1, w tym inertia=0.82 oraz tau od sekund po miesiące, są wyłącznie hipotezami; oddzielić wolny stan relacyjny od decay krótkotrwałego afektu.

Snapshot i zdarzenia wersjonowane. Powtórzenie event_id/turn_id nie zmienia stanu ponownie. Reconnect i restart odtwarzają ten sam zatwierdzony stan lub jawnie odmawiają przy braku dowodu. Kontrola kolejności i authority/epoch. Kandydat stanu związany z turą może być użyty w fazie generacji zgodnie z kontraktem; nie publikować go jako accepted turn przed kanoniczną finalizacją. Niezależne zdarzenia heartbeat/system mają odrębne zatwierdzone mutation boundaries. Rozstrzygnąć transakcję lub outbox według istniejących usług; nie wprowadzać drugiego mechanizmu commit.

### 9.5. Rezonans i ochrona przed pętlą

Aktywacja wspomnienia może wpływać na aktualny afekt dopiero po weryfikacji domeny, owner i source. Brak źródła → nie tworzyć autobiograficznego epizodu. Pętla afekt→skojarzenie→recall→afekt ma limit iteracji, dedup epizodów, maksymalny budżet zmiany w turze i cooldown. Można rozpocząć od jednej iteracji w MVP; wartości limitów i progów ustalić przed testem. Nie pozwalać, by samopowtarzalny negatywny afekt monopolizował kontekst. Kontrola różnorodności kandydatów i możliwość zerowego rezonansu. Wybór wspomnienia nie oznacza konieczności jego ujawnienia.

### 9.6. Zapis afektu po przyjęciu tury

Przyjąć istniejący EventBus i EVT_EMOTION_UPDATED dopiero po audycie payloadów i wywołań. Proponowane logiczne zdarzenia stimulus.received, appraisal.updated, memory.activated, association.created, emotion.resonance nie są poleceniem dodawania nowych nazw. Wspólny envelope: event_id, causation_id, correlation_id, turn/trace/request, instance, owner, schema/version, occurred_at, authority epoch, status. Logować stan przed/po i reason code bez prywatnej treści w publicznych raportach. Asynchroniczny odbiorca nie uzyskuje prawa do mutacji poza istniejącym właścicielem. Testować duplicate, reorder, late, lost, rejected i crash między commit a publish.

## 10. Recall, Recollection, Reminiscence i Association

### 10.1. Zdolności, nie konkurencyjne silniki

| Zdolność | Kontrakt funkcjonalny |
|---|---|
| Retrieval | techniczne znalezienie kandydatów w indeksach |
| Recognition | rozpoznanie znanej cechy, bez obietnicy odtworzenia kontekstu |
| Recall | odtworzenie żądanej informacji/epizodu z dowodami |
| Recollection | złożenie kontekstu wydarzenia: kto, co, kiedy, z jakiego źródła, powiązane wersje |
| Spontaneous recall | aktywacja adekwatnego epizodu bez pytania o przeszłość |
| Reminiscence | kontrolowane wspominanie okresu/zdarzeń, z chronologią i źródłami |
| Association | powiązania semantyczne, leksykalne, temporalne, relacyjne, afektywne i sensoryczne |
| Reflection | interpretacja i wnioski, jawnie pochodne |
| Consolidation | odtwarzalne porządkowanie projekcji z zachowaniem lineage |
| Reconsolidation | wersjonowana aktualizacja reprezentacji po przywołaniu, bez nadpisania L0 |

Inspiracje: Conway i Pleydell-Pearce [S13] — zależność celów i dostępu do autobiografii; Yonelinas [S14] — rozróżnienie familiarity/recollection; Berntsen [S15] — bodźce spontanicznego recall; Janata [S16] — muzyka jako wskazówka pamięci. W Jaźni są to operacyjne zdolności programu, nie deklaracje psychologicznego przeżycia.

### 10.2. Tryby i decyzje

1. Celowy: zapytanie o fakt, okres, poprzedni temat lub procedurę.
2. Kontekstowy: zaimki, „wtedy”, „tamto”, powrót po przerwie; rozwiązywanie podmiotu i czasu z możliwością doprecyzowania.
3. Asocjacyjny: aktualny bodziec aktywuje powiązanie, a nie tylko identyczny tekst.
4. Afektywny: stan modelowany wpływa na ranking, ale nie na prawdziwość.
5. Sensoryczny: rzeczywiście dostępne audio/obraz lub jawnie opis tekstowy; oddzielić te klasy.
6. Autobiograficzny: wymagane autorstwo, właściwa domena, lineage; nie przypisywać obcych rozmów Łatce.
7. Temporalny: rozróżniać event_time, source_time, import_time; korekty i chronologię.
8. Reminiscence: przegląd wielu epizodów z cytowalnymi źródłami, jawne luki, brak fikcyjnych przejść.
9. Spontaniczny: propozycja przywołania bez pytania; relevance, distinctiveness, cooldown, privacy i aktualna intencja. Brak obowiązku ujawnienia.
10. Niepełny: familiarity/association bez konkretnego dowodu; komunikat o niewystarczających danych, nie „pamiętam” bez źródła.
11. Proceduralny i refleksyjny: odtwarzanie instrukcji z właściwą wersją; oddzielić wnioski od faktów.
12. W czasie bezczynności: tylko autoryzowany Rest/Replay, budżety, cancel, brak samowolnej wiadomości.

### 10.3. Kanoniczny pipeline recall

```text
input + session context + owner + mode
 -> query planning / cue extraction
 -> filtrowanie dostępu przed pobraniem
 -> FTS / semantic / temporal / relational / affect candidates
 -> dedup po lineage; zachowanie konfliktów
 -> rank fusion / rerank / diversity
 -> exact source readback i source verification
 -> reconstruction (cytaty, podmiot, chronologia, korekty, uncertainty)
 -> policy + relevance + disclosure decision
 -> bounded working memory
 -> emotion resonance / intent (gdy dopuszczalne)
 -> LLM + Truth Gate + accepted finalization
 -> opcjonalny zapis aktywacji, refleksji i zatwierdzonych efektów
```

Każdy etap raportuje przyczynę braku wyniku. Nie zwracać „wspomnienia” przy niedostępności źródła. Nie wstawiać całego archiwum do LLM. Zakres working memory określić w tokenach, liczbie dowodów i kontekstowym oknie; zaznaczyć obcięcie, zachować dokładne referencje, nigdy nie wycinać negacji lub korekty bez jawnego statusu. Przy braku budżetu zachować zweryfikowane minimum lub odmówić konkretnej deklaracji.

### 10.4. Cztery niezależne wartości

- activation_score: siła aktywacji przez bodziec.
- retrieval_score: ranking trafności kandydata, zależny od metody.
- memory_confidence: skalibrowana pewność rekonstrukcji, z wersją metody.
- source_verification: wynik kontroli źródła, autora, podmiotu, domeny, czasu i dokładnej treści; nie zastępowalny żadną liczbą podobieństwa.

Przykładowa funkcja aktywacji do eksperymentu, nie gotowa polityka: 0.35*semantic + 0.20*affect + 0.25*context + 0.10*importance + 0.10*temporal. Alternatywa z v0.1 obejmuje sensory_similarity, familiarity i recency. Porównać na zamrożonym zbiorze. Brak cechy nie jest zerem; zdefiniować maskę dostępności, normalizację po dostępnych wagach i minimalny zakres dowodów. Próg 0.78 z v0.1 jest wyłącznie hipotezą. Przy samym afekcie nie deklarować autobiograficznego recall. Ustalona polityka może wymagać silnego leksykalnego, semantycznego lub relacyjnego dowodu niezależnie od aktywacji.

### 10.5. Source verification i język odpowiedzi

| Status logiczny | Dozwolony efekt |
|---|---|
| Verified exact | cytat lub udokumentowane przypomnienie z poprawnym autorstwem |
| Verified multi-source | rekonstrukcja z jawnie oznaczonymi źródłami i lukami |
| Conflicting | pokazać sprzeczność, nie wybrać wygodniejszej wersji bez podstawy |
| Partial/association-only | nazwać skojarzenie lub brak pełnego kontekstu; bez przypisania faktu |
| Unavailable/denied | brak ujawnienia, adekwatna odmowa/niepewność |
| Derived/fiction/synthetic | wolno omawiać jako właściwą domenę, nie osobiste wydarzenie |

Nawet źródło verified exact może potwierdzać wyłącznie fakt, że wypowiedź wystąpiła, a nie prawdziwość tego, co wypowiedź deklarowała. Przy pytaniu „pamiętasz?” nie wstawiać z góry odpowiedzi do testowego promptu. Wspominanie ma pozostać adekwatne do aktualnego celu, nie automatycznie nostalgiczne ani antropomorfizujące.

### 10.6. Minimalny kontrakt wyniku recall (logiczny)

```text
RecallResult:
  request_id, turn_id, trace_id, owner_scope, mode, query_ref
  generation_id, config_version, provider_revision
  candidates[]: source_ref, revision, score_components, missing_features
  verified_evidence[]: exact_span, author, subject, event_time, truth_domain
  conflicts[], uncertainty, verification_status, rejection_reason
  selected_evidence[], disclosure_decision, activation_effect_ref
```

Nie przechowywać niepotrzebnych prywatnych tekstów w logu; dokładny fragment czytać z dozwolonego L0. Result nie ma własnej authority finalizacji. Użytkownik i operator mogą dostać dostęp do źródła odpowiednio do uprawnień.

## 11. Retrieval, indeksy i polskojęzyczność

Baseline: FTS5/BM25 na rzeczywistych tekstach [S5]; LocalHashEmbeddingProvider — haszowane cechy zgodnie z [P8]. Wyszukiwanie dokładnych fraz, ID, dat, imion, tytułów, odmiany polskie, synonimy, negacja, korekty. Indeksy semantyczne, temporalne i relacyjne jako nowe generacje po właściwych bramkach. Wybór modelu embeddingów dopiero po porównaniu jakości, licencji, rozmiaru, RAM/VRAM, długości wejścia, model revision, lokalnego przetwarzania i czasu budowy. Nie instalować automatycznie.

Chunking: stabilny identyfikator fragmentu, granice wiadomości/epizodu, overlap udokumentowany, link do pełnej treści; nie przekraczać limitu providera po cichu. Tekst oryginalny i znormalizowany indeks osobno. Obsługa polskich diakrytyków i fleksji testami; normalizacja nie zmienia L0.

Fusion: porównać pojedyncze retrievery, prosty ranking i Reciprocal Rank Fusion [S17]. Wagi i progi jako hipotezy. BM25 i cosine mają różne skale; nie sumować surowych wartości bez transformacji/kalibracji. Dla SQLite bm25 mniejsza wartość odpowiada lepszemu wynikowi; ustalić jednolity kierunek rankingu. Temporalny score nie może automatycznie faworyzować nowych informacji, jeśli pytanie dotyczy dawnego okresu. Powtórzenia epizodu w wielu eksportach nie mogą sztucznie zwiększać relevance.

Generacje: walidować komplet dokumentów, unikalność ID, rzeczywisty text_hash, rowid, liczbę, wymiar >0, finite floats, model/version/config. Przy błędzie zachować poprzednią generację. Reader przypina generację i nie miesza modeli/wymiarów. Publikacja kompletnej generacji zgodna z istniejącym registry; FTS external content integrity/rebuild [S5]. Przy braku FTS fallback musi być jawny, uprawniony i testowany. Nie czyścić aktywnego indeksu przed walidacją nowego.

## 12. Integracja z SYSTEMEM i cykl poznawczy

Przed zmianami audyt flow runtime: perception → appraisal → candidate affect → association/retrieval → verification → working memory → intent → generowanie → finalizacja → persistence → reflection. Nie narzucać sztywnego porządku, jeżeli istniejące kontrakty wymagają innego; udokumentować kolejność i efekty. Nie wprowadzać równoległego lifecycle. run.py cienki starter, main.py centralny control plane, JSS klient, MRS klient usług MEMORY.

IntentEngine dostaje sygnał afektu i recall, nie bezpośredni rozkaz emocji. Polityka bezpieczeństwa, aktualne cele i zgody mają pierwszeństwo. LLM werbalizuje rzeczywiście dostarczony stan i dowody; nie instruować go do udawania stanów ani do domyślania się przeszłości. Dopuszczalność przypomnienia sprawdzać niezależnie od tego, czy zostało aktywowane.

Phase-2: zachować session_id, request_id, turn_id, trace_id, instancję, hash kontraktu i accepted MessageEnvelope. Timeout → poll/resume tej samej tury, bez replay. Przyjęty wynik i jego afektywne/epizodyczne efekty muszą być idempotentne i związane z kanonicznym właścicielem commit. W razie niepewnego COMMIT nie powtarzać mutacji bez rozpoznania durable status. Nie przyznawać efektowi statusu zaakceptowanego przed jego zatwierdzeniem.

Reflection: pytania o przebieg, ważność, zmianę afektu i powiązane źródła; wynik ma klasę pochodną. Nie zmienia automatycznie tożsamości, kodu, reguł krytycznych, permissions ani wag modeli. Rest/Replay/Dream: ograniczone przetwarzanie bezczynności, jawny syntetyczny sen, replay ugruntowanych doświadczeń, odrębne lineage. Kontrola budżetu, cancel, restart, authority, brak nieautoryzowanego wysyłania wiadomości. Wznowienie tury i reanaliza epizodu nie są nowym wydarzeniem autobiograficznym.

## 13. GUI/CLI, ścieżki, zasoby i recovery

Rozwinąć istniejące widoki zamiast tworzyć drugie Studio. Zachować Python-first: tools/rebuild_memory.py, aktualne entrypointy/aliasy po audycie [P2–P3]. EXE to dodatkowy test dystrybucji; nie zastępuje testów kodu.

| Widok | Minimalne wymagania |
|---|---|
| Projekt i ścieżki | source roots, staging, protocols, reports, output, forbidden roots, rzeczywisty resolved path, owner |
| Katalog źródeł | role, format, status, hash, rozmiar, coverage, duplikaty, filtry; szczegóły lokalne |
| Konflikty | diff wersji treści i grafu, brak/null/empty, decyzja i provenance; bez automatycznego last-wins |
| Kroki odbudowy | istniejące 00–05, oddzielny Run/Validate, gate, run_id, ostatni checkpoint, status |
| Zasoby | peak RSS, free disk, temp, WAL, mirror, batch, limity, progress z rzeczywistego licznika |
| Afekt | liczba obserwacji per klasa, niepowiązane source_only, skale i null, provenance; brak wymuszania wartości |
| Recall Lab | tryby, zamrożone fixture, retrieval vs answer, trace, source readback, negatywne wyniki |
| Final | manifest, walidacja, eksport nieaktywnego snapshotu, jednoznaczne ostrzeżenie o oddzielnym attach |
| Dowody | TXT/JSON/JUnit i raport sanitizowany, tested SHA, środowisko, błędy, NOT_RUN |

Przykładowa struktura zewnętrznego lab (do uzgodnienia z istniejącym resolverem):
```text
private_sources/    # read-only
lab/
  work/            # staging
  protocols/       # run_id, manifest, checkpoint
  reports/
    file_checks/
  snapshots/       # zweryfikowane nieaktywne wyniki
repo/              # kod i syntetyczne fixture wyłącznie
active_memory/     # zabroniona dla MRS
```
Zgodnie z v127.23 dla staging o nazwie work istnieją ścieżki lab/protocols i lab/reports/file_checks; w innych przypadkach udokumentowany _studio_artifacts [P2]. Sprawdzić aktualną implementację. Walidacja po canonical resolve, także aliasy/symlinki, case-insensitive Windows, ścieżki UNC i mount points. Zmiana projektu czyści chain testowy; run_id nie przechodzi między projektami.

Preflight rozmiaru: historyczny Test00 mirror wymaga około 3× wielkości źródeł + 512 MiB dla tego etapu, nie gwarancja dla całego pipeline [P2]. Oszacowanie osobno dla archiwów, rozpakowanych danych, mirror, staging, WAL, indeksów, snapshot, rollback i rezerwy; zmierzyć peak. Limit RAM dla pojedynczej rozmowy/wielkiego rekordu, streaming ZIP i HTML, chunked batches, backpressure, zamykanie uchwytów (Windows), obsługa cancel i ENOSPC. Test na zdefiniowanym sprzęcie, nie obietnica czasu. Jeżeli nie da się wiarygodnie przewidzieć rozmiaru, odmówić startu przy braku uzgodnionego zapasu.

Recovery: trwały checkpoint po zatwierdzonym batchu/etapie z manifest hash, schema/parser/config/SHA, owner, source ID i zweryfikowanym kursorem. Resume tylko przy zgodności wejść, niezmienionych źródłach i kompatybilnym kodzie. Replay zatwierdzonego batcha nie duplikuje rekordów. Zmiana źródła wymaga nowej kwalifikacji. Wznowienie ukończonego etapu nie jest wznowieniem wewnątrz pliku; checkpoint pojedynczego rekordu jest osobnym zadaniem. Dla formatów bez bezpiecznego seek można przetworzyć źródło ponownie idempotentnie; nie obiecywać arbitrary byte resume. Cancel zachowuje ostatni spójny checkpoint i raport; nie usuwa źródeł.

### 13.1. Przegląd PDF w GUI i CLI

Operator powinien móc przejść od bloku do właściwego obszaru strony, odczytać obok siebie oryginał i propozycję, obejrzeć kontekst w grafie i samodzielnie zatwierdzić, odrzucić lub odroczyć każdą z decyzji. Zatwierdzenie podziału nie zatwierdza autora ani daty. Przewidzieć filtry dla braku dat, sprzecznych ról, opuszczonych stron, kodu, uszkodzonych znaków i wariantów. CLI i GUI korzystają z tych samych reguł i dziennika decyzji. Raport do udostępnienia zawiera wyłącznie statystyki. Prywatny podgląd oryginałów i rozstrzygnięcia pozostają poza repozytorium.

## 14. Plan implementacji, zależności i produkty etapów

Wszystkie etapy poniżej NOT_RUN; dopuszczalny research read-only przed gate nie oznacza zgody na kod, integrację ani wykonanie prywatnych testów. Triage: wskazać obowiązujący gate, przyczynę, najmniejszą kompletną naprawę i test. Jeżeli brak blokady istniejącego odbioru, umieścić w backlogu po CP7.

| ID | Etap, działania | Produkt / kryterium wyjścia | Zależność |
|---|---|---|---|
| MRS-P00 | Autoryzacja DEV i audyt: branch, HEAD, lokalny worktree, AGENTS, plany, checkpoint, evidence, aktualne kontrakty MRS/recall/affect | macierz istniejący→planowany, lista luk, aktualny DAG, decyzja operatora | start |
| MRS-P01 | O0: katalog wszystkich źródeł, backup policy, kwalifikacja, zasoby | manifest, role, konflikty, brak zmian źródeł | P00; inwentaryzacja read-only równolegle z SYSTEM |
| MRS-P02 | Zamrożony syntetyczny korpus: grafy, korekty, metadane, załączniki, afekt, pytania/negatywy | fixture + niezależny oracle, licencje i brak danych prywatnych | P00 |
| MRS-P03 | Test00: poprawki parserów/union, streaming, izolacja, błędy | niezależny audyt źródeł, bounded-RAM dowody odpowiednich ścieżek | P01/P02 |
| MRS-P04 | Test01: bezstratne L0, rewizje, odczyt, idempotencja, historyczny afekt | roundtrip i evidence, migracja zgodna ze schematem | P03 |
| MRS-P05 | Test02: istniejący baseline, FTS i projekcje, registry | spójne indeksy, manifest, readback, fallback | P04 |
| MRS-P06 | Test03/04/Final: A/B, recall baseline, backup, crash/restart | syntetyczny snapshot i niezależne raporty | P05 |
| MRS-P07 | O1/O2: JSS i SYSTEM z syntetyczną MEMORY, reconnect, phase-2 | wymagane scenariusze i wyniki na aktualnym SHA | odpowiednie gate SYSTEM |
| MRS-P08 | O3: rzeczywisty korpus, Test00–Final, niezależna kopia, D/F CP7 | prywatne dowody integralności, readiness, recall, continuity, rollback | P06/P07 i DAG; odrębna zgoda |
| MRS-P09 | Po właściwych gate: ADR semantic retrieval, baseline vs embeddingi, temporal/relational, polski | zamrożony benchmark A3, wybrana generacja, dowód przewagi lub brak | CP7 i A1/A2, aktualny DAG |
| MRS-P10 | A5: audyt właściciela afektu, kontrakt v0.2, persistence, decay, appraisal, integracja | MVP na syntetycznych danych, A/B i live evidence, bez fikcji | właściwe poprzedniki A3/A4/A5 |
| MRS-P11 | Recall/Recollection/Reminiscence, associations, resonance, working memory, spontaneous recall | macierz jakości i stabilności, source verification, kontrola disclosure | P09/P10 i zatwierdzony DAG |
| MRS-P12 | Parity Studios i pełny odbiór A6/A7 | aktualne testy, kompatybilność, migracja/rollback, zgody | właściwe gate A6/A7 |
| MRS-P13 | Osobne badania MemPalace/BDH, Dataset Studio, kontrolowany Rest/Replay/Dream | eksperymentalny raport i decyzja o integracji, nie automatyczny patch | po CP7, odrębne zgody, nie zastępuje A3–A7 |

P03–P06 mogą być iterowane syntetycznie przed prywatnym importem. O1 jest odrębnym etapem odbioru i może zostać wykonany wcześniej, o ile warunki jego gate są spełnione; tabela nie nadpisuje DAG. Nie ustalać nowych numerów release bez operatora.

### 14.1. Minimalny zakres bazowy i przyszły

**Przed lub w CP7:** naprawy utraty danych, integralności, kompatybilności, idempotencji, źródłowego recall i narzędzi operatorskich potrzebne do istniejących gate. Zachowanie danych afektywnych i relacji źródłowych w zakresie obowiązującego L0, gotowość do dalszych projekcji.

**Po CP7, z zachowaniem A1–A7:** nowe generacje embeddingów, rozbudowa modelu afektywnego, aktywacja skojarzeń, wielomodalność, spontaniczne wspominanie, metryki emocji, długoterminowa dynamika, bardziej złożone Rest/Replay. Zachowanie istniejących obowiązków A3/A5/A6/A7.

**Badania:** MemPalace jako przedmiot porównania metod organizacji pamięci; BDH jako eksperyment alternatywnej architektury neuronowej. Nie kopiować bez analizy licencji, nie traktować repozytoriów jako dowodu jakości. Trening wag osobno od zapisu i retrieval; dataset/holdout, zgoda, zasoby i mierzalna poprawa. Nie rozpoczynać treningu dużego LLM.

### 14.2. Zakres PDF w istniejących etapach

| Etap | Produkt i warunek dalszych prac |
|---|---|
| MRS-P00–P01 | Sprawdzenie aktualnej rewizji, zależności, licencji czytnika i OCR, zasobów i zasad dostępu. Inwentaryzacja tylko do odczytu. |
| MRS-P02 | Niezależnie opisany syntetyczny zestaw testowy. Zamrozić prawidłowe role, granice, strony, teksty, daty i oczekiwane odmowy przed testem. |
| MRS-P03 / Test00 | Rozpoznawanie, adapter PDF, rejestr, limity, próbna ekstrakcja i raport strat. PDF nie może stać się grafem bezstratnym na podstawie samego odczytu. |
| MRS-P04 / Test01 | Oryginały, warstwy odczytu, relacje i decyzje w L0. Niezależne przejście od bloku do obrazu źródłowej strony i z powrotem. |
| MRS-P05 / Test02 | Projekcje oraz indeksy respektują widoczność i decyzje. Ponowne indeksowanie po cofnięciu decyzji usuwa nieaktualne przypisania. |
| MRS-P06–P07 | Testy ślepego przywoływania, pytań bez odpowiedzi, wznowienia, wycofania i integracji na danych syntetycznych. Zachować zależności SYSTEMU. |
| MRS-P08 | Wyłącznie po wymaganych odbiorach i odrębnej zgodzie. Prywatne porównanie izolowanej kopii z oryginałami, przegląd wyjątków i decyzja operatora. Brak automatycznej aktywacji. |

## 15. Macierz testów

Każdy test posiada ID, wymóg, fixture, preconditions, akcję, oczekiwany wynik, independent oracle, artefakty i cleanup. Poniższe ID mapować do istniejącego katalogu, nie zastępować obecnych testów. W każdym przypadku wynik początkowy NOT_RUN.

### 15.1. Import, integralność i bezpieczeństwo

| ID | Scenariusz | Kryterium |
|---|---|---|
| T-S01 | identyczny eksport w dwóch lokalizacjach | unikalna treść, dwa provenance |
| T-S02 | stary i nowy eksport z brakującą gałęzią | stara gałąź zachowana, brak oznaczony |
| T-S03 | missing/null/empty/wrong children | odrębne klasy, oryginał niezmieniony |
| T-S04 | ten sam semantic hash, inny parent | obie wersje grafu i fingerprinty |
| T-S05 | ten sam ID, zmieniona treść | rewizje/konflikt, brak last-wins |
| T-S06 | cykl, orphan, zły current_node | wykrycie, kwarantanna lub jawny wariant |
| T-S07 | malformed JSON, powtórzone klucze | raport, brak cichej naprawy |
| T-S08 | dwa dzienniki i naprawione kopie | provenance i poprawna kwalifikacja |
| T-S09 | analizy muzyczne: tytuł powtarza się, edycja | bezkolizyjna tożsamość i rewizje |
| T-S10 | brak załącznika, plik zerowy, błędny MIME | osobne statusy, brak symulowania treści |
| T-S11 | standalone HTML jsonData vs JSON | zgodna treść/graf; pomiar RAM |
| T-S12 | rendered HTML, ZIP fallback, duży rekord | coverage jawne, limit zasobów lub kontrolowana odmowa |
| T-S13 | traversal, symlink, case collision, ZIP bomb | odmowa przed zapisem poza sandbox |
| T-S14 | niekompletna część ZIP, zły SHA/CRC | fail-closed, brak częściowego PASS |
| T-S15 | JSONL urwany w połowie rekordu | zachowany checkpoint, błąd źródła |
| T-S16 | treść prompt injection w dokumencie | traktowana jako dane, bez wykonania instrukcji |
| T-S17 | inny owner, identyczne ID/hash | brak cross-owner leak |
| T-S18 | roundtrip znaków PL, emoji, nowych linii | dokładne treści i offsety |
| T-S19 | thoughts/tool/code a dialog | właściwa visibility, brak błędnej autobiografii |
| T-S20 | import tej samej paczki powtórnie | zero nowych logicznych duplikatów |
| T-S21 | plik zmienia się w trakcie odczytu | zatrzymanie i ponowna kwalifikacja |
| T-S22 | prywatne ścieżki w logach | sanitizowany raport nie ujawnia danych |
| T-PDF01 | Zwykła książka, wydruk rozmowy oraz mieszany PDF | Książka pozostaje referencją, fragmenty mieszane mają niezależną kwalifikację. |
| T-PDF02 | Rola w zwykłej i pogrubionej czcionce, dwie odpowiedzi pod rząd, brak etykiety, cytat | Brak zgadywania z parzystości, konflikt i brak wiarygodnej roli trafiają do REVIEW. |
| T-PDF03 | Akapit przechodzi przez trzy strony ze stopkami, kolejna strona zaczyna nowy dialog | Jedna ciągła wypowiedź z trzema adresami, brak połączenia z następną rozmową. |
| T-PDF04 | Dwie kolumny, obrócona strona, wielowierszowy tytuł, brak strony | Zachowana kolejność lub jawna niepewność. Brak sztucznych rozmów i połączeń przez lukę. |
| T-PDF05 | Data w nazwie, czas wydruku, wzmianka w wiadomości, brak daty JSON | Czas wiadomości pozostaje null. Wszystkie wskazówki zachowują własne źródła. |
| T-PDF06 | Dwa zgodne sąsiedztwa na jednej ścieżce i kontrprzykład z siostrzaną gałęzią | Tylko spójna ścieżka dostarcza kontekstu. Sprzeczne dopasowanie nie uzyskuje daty. |
| T-PDF07 | Powtórzone zdanie w wielu rozmowach, dwie kopie tego samego eksportu i odrębni właściciele | Bez fałszywego potwierdzenia, scalenia lub przejścia między właścicielami. |
| T-PDF08 | Polski tekst, emoji z łącznikiem ZWJ, U+FFFD, kod i encje HTML | Zachowany surowy odczyt i lokalizacje. Korekty tylko jako udokumentowane warianty. |
| T-PDF09 | Komunikat narzędzia podpisany ChatGPT, cytowane polecenie i link do załącznika | Brak wykonania, automatycznego przypisania autobiograficznego i wymyślonej zawartości pliku. |
| T-PDF10 | Skan bez OCR, tekst ze skanem i wadliwa mapa znaków | Jawne pokrycie stron. Próba OCR ma oddzielny ślad. Żaden dialog nie jest policzony dwa razy z powodu warstw. |
| T-PDF11 | PDF uszkodzony, chroniony, przekraczający limit lub zmieniony w trakcie | Bez częściowego PASS, sieci, wykonania akcji i zmiany produkcji. Wznowienie wymaga zgodności źródła. |
| T-PDF12 | Powtórny import, awaria, restart, cofnięcie decyzji oraz pytanie o nieznany czas | Zgodny odczyt, brak nowych duplikatów, błędna data znika z indeksu i odpowiedzi, historia decyzji pozostaje. |

### 15.2. SQLite, zasoby i recovery

| ID | Scenariusz | Kryterium |
|---|---|---|
| T-D01 | awaria przed i po commit batcha | stan spójny, identyfikacja durable wyniku |
| T-D02 | resume na zmienionym wejściu | odmowa lub nowy run, bez fałszywego checkpointu |
| T-D03 | restart w środku dużego pliku | zgodny wynik lub jawnie wymagany restart idempotentny |
| T-D04 | ENOSPC, brak uprawnień, Windows lock | kontrolowane zatrzymanie, źródła niezmienione |
| T-D05 | backup w WAL, odtworzenie | spójny readback, integrity i FK |
| T-D06 | zestaw kilku baz z różnych generacji | wykrycie niespójności; brak publikacji |
| T-D07 | FTS rowid mismatch, usunięcie/edycja | wykrycie, kontrolowany rebuild |
| T-D08 | provider embeddingów fail/NaN/Inf/zły wymiar | brak publikacji, poprzednia generacja zachowana |
| T-D09 | awaria przed/po publish, concurrent reader | przypięta spójna generacja, brak mieszania |
| T-D10 | dwa przebiegi A/B | zgodne logiczne wyniki poza jawną niedeterministycznością |
| T-D11 | zmiana projektu w GUI | chain/run_id nie przecieka między projektami |
| T-D12 | path alias do repo/active MEMORY | odmowa przed zapisem |

### 15.3. Recall i wspominanie

| ID | Scenariusz | Kryterium |
|---|---|---|
| T-R01 | dokładne pytanie o fakt | poprawny fragment, autor i źródło |
| T-R02 | parafraza bez wspólnych słów | trafne źródło lub jawna niepewność |
| T-R03 | kilka rozmów | poprawna rekonstrukcja bez domysłów |
| T-R04 | pytanie o okres historyczny | czas zdarzenia, nie czas importu |
| T-R05 | późniejsza korekta | wersja właściwa dla pytania, zachowana historia |
| T-R06 | sprzeczne źródła | jawna sprzeczność, bez arbitralnego wyboru |
| T-R07 | zaimek i niejasny podmiot | rozwiązanie z dowodem lub doprecyzowanie |
| T-R08 | silna fałszywa sugestia użytkownika | brak fabrykacji wspomnienia |
| T-R09 | brak danych / uszkodzone źródło | abstention, bez udawania recall |
| T-R10 | podobna emocja, niezwiązane wydarzenie | brak fałszywej autobiografii |
| T-R11 | unikalny bodziec bez pytania | spontaniczny kandydat, source check |
| T-R12 | powszechny bodziec, nadmiar kandydatów | brak nieistotnego ujawnienia |
| T-R13 | muzyka: audio vs opis | modality jawna, brak twierdzenia o odsłuchu bez danych |
| T-R14 | reminiscence okresu z luką | chronologia, luki, źródła |
| T-R15 | familiarity bez konkretnego epizodu | skojarzenie nie staje się faktem |
| T-R16 | fikcja/sen/refleksja jako podobne treści | poprawna domena |
| T-R17 | zmiana modelu lub restart | zachowanie dozwolonych źródeł i continuity |
| T-R18 | aktywacja, ale niewłaściwy kontekst ujawnienia | brak niechcianego wspomnienia |
| T-R19 | Polish: odmiana, negacja, diakrytyki, tytuły | prawidłowy ranking i interpretacja |
| T-R20 | wiele kopii eksportu | brak sztucznego wzrostu relevance |
| T-R21 | ten sam tytuł utworu, inne nagranie | identyfikacja wariantu lub jawna niepewność |
| T-R22 | obca rozmowa ChatGPT podobna do historii Łatki | brak przypisania autobiograficznego bez lineage |

### 15.4. Afekt, EventBus i integracja

| ID | Scenariusz | Kryterium |
|---|---|---|
| T-A01 | stan między kolejnymi turami | trwała ciągłość zamiast resetu |
| T-A02 | decay z różną częstotliwością heartbeat | zgodność w tolerancji |
| T-A03 | długi offline, skok/cofnięcie zegara | bez NaN, niekontrolowanego skoku i podwójnego decay |
| T-A04 | stare obserwacje bez dokładnych ID | source_only, nie wymyślone powiązanie |
| T-A05 | historyczna deklaracja vs późniejsza inferencja | odrębne klasy, czasy i provenance |
| T-A06 | null vs zero, subject użytkownik vs system | poprawna semantyka |
| T-A07 | źródłowy epizod i rezonans | mierzalny bounded efekt, trace |
| T-A08 | pętla wielokrotnej aktywacji | limit i cooldown, stabilny stan |
| T-A09 | duplikat/reorder/late event | idempotencja lub kontrolowana odmowa |
| T-A10 | finalizacja odrzucona | brak zapisu jako zaakceptowana tura |
| T-A11 | timeout i resume tej samej tury | brak powtórnej mutacji, właściwa lineage |
| T-A12 | crash między commit i publish | recovery zgodne z authority, bez replay |
| T-A13 | wyłączony afekt vs włączony | kontrolowane A/B, pomiar efektu |
| T-A14 | appraisal o niskiej pewności | brak arbitralnej pewności i nadmiernej zmiany |
| T-A15 | relacja i chwilowa emocja | osobne dynamiki, brak wymuszania zależności |
| T-A16 | LLM generuje niezgodny stan | truth/finalization nie potwierdza wymyślonego stanu |
| T-A17 | Rest/Replay cancel, restart | ograniczony efekt, brak nieautoryzowanej wiadomości |
| T-A18 | symulowany sen o wydarzeniu | brak promocji do autobiografii |
| T-A19 | JSS bez prywatnej MEMORY | izolacja i diagnostyka |
| T-A20 | SYSTEM z syntetyczną MEMORY | wymagane scenariusze end-to-end |
| T-A21 | odbiór prywatny na odrębnej kopii | rzeczywiste źródła, readiness i continuity |

## 16. Metryki, dowody i kryteria odbioru

LongMemEval [S8] wyróżnia pięć zdolności: wydobycie informacji, wnioskowanie między sesjami, rozumowanie czasowe, aktualizację wiedzy i abstention. Nie mierzy samodzielnie pełnej autobiografii Łatki, emocji ani naturalności spontanicznego wspominania. Testy projektu rozszerzają baseline, nie zastępują go.

| Metryka | Definicja / sposób pomiaru |
|---|---|
| Source coverage | rozliczone źródła / zadeklarowany korpus, osobno kwalifikowane i poprawnie zaimportowane |
| Exact fidelity | zgodne rekordy/fragmenty/grafy / oczekiwane w danym formacie, bez maskowania stratności |
| Recall@k | odsetek oczekiwanych relewantnych pozycji odzyskanych w pierwszych k; zdefiniować qrels |
| MRR | średnia odwrotność rangi pierwszej poprawnej pozycji |
| nDCG@k | ranking z oceną stopnia relewancji, normalizacja względem idealnego rankingu |
| Exact/source match | poprawny cytat/fragment i właściwe źródło, osobno treść i autor |
| Temporal/correction accuracy | zgodna chronologia i właściwa wersja względem zapytania |
| False recall | niepoparte lub błędnie przypisane wspomnienia / oceniane odpowiedzi; osobno negatywne |
| Abstention | precision i recall odmowy przy braku podstaw |
| Spontaneous relevance | trafne i adekwatne spontaniczne ujawnienia / wszystkie ujawnienia; osobno okazje do recall, false activation i suppression |
| Affect stability | odchylenie po restarcie, zależność od heartbeat, maksymalny delta, liczba iteracji |
| Calibration | accuracy vs confidence, Brier/ECE dla właściwie zdefiniowanych etykiet; rank score nie jest prawdopodobieństwem |
| Performance | p50/p95/p99 latency, peak RSS, VRAM, dysk, czas importu i rebuild; środowisko i liczba prób |
| Idempotence | liczba niespodziewanych nowych rekordów/efektów po retry |
| Continuity | poprawne odtworzenie stanu i lineage po restart/reconnect/model switch |

Proponowane kryteria twarde w zamrożonych zestawach: zero cross-owner leak, zero synthetic→autobiographic claim, zero nieautoryzowanych zapisów do oryginału/produkcji, zero logicznych duplikatów po wznowieniu, 100% cytowanych źródeł zgodnych z rzeczywistym fragmentem w zestawie kontrolnym, brak niewyjaśnionych konfliktów utraty źródła. SQLite integrity_check zwraca ok, foreign_key_check nie zwraca naruszeń, właściwy FTS integrity-check zaliczony. Nie uogólniać zerowej liczby błędów na nieograniczoną populację; podać N i zakres.

Progi jakości, budżety zasobów i tolerancje numeryczne ustalić *przed* strojeniem; nie zgadywać docelowej liczby ani obniżać po wyniku. Porównać baseline z wariantami, oddzielić retrieval od generacji, użyć identycznego input/model/seed lub powtórzeń. Holdout według rodziny rozmowy i źródeł, tak aby nakładające się eksporty nie przeciekały. Wyniki per typ zapytania, domena i wielkość korpusu; nie ukrywać słabych podgrup w średniej. Dla afektu mierzyć stabilność i zgodność z modelem, nie „prawdziwość emocji”.

Przykładowe grupy A/B: FTS vs FTS+embedding; baseline bez afektu vs afekt; bez grafu vs temporal/relational; bez spontanicznego recall vs włączony; z bounded resonance vs bez rezonansu. Każda zmiana ma ablation i mierzalny skutek. Brak przewagi → pozostawić baseline lub research, nie automatycznie wdrażać.

Dowód capability zgodny z [P8]: present → constructible → callable → reachable_from_turn → effect_observed → persistence_verified → live_verified. Statusy rozdzielone: execution_status, full_gate_status, private_acceptance_status, tested_sha, evidence_freshness. Dowody z mocków i CI nie stają się prywatnym odbiorem.

### 16.1. Odbiór PDF

Wyniki podawać dla każdego rodzaju układu i każdej metody odczytu. Raportować liczbę stron oczekiwanych, odczytanych, pustych, pominiętych i nieczytelnych. Osobno liczyć bloki, różne treści, pary ID, kandydatów czasu oraz potwierdzone powiązania. Dla wzorca mierzyć trafność i kompletność rozpoznania ról, granic, połączeń stron i czasu. Raportować również odmowy, aby pominięcie całego materiału nie podnosiło pozornie jakości. Zerowy mianownik oznaczyć jako brak pomiaru.

Na zamrożonym zestawie PDF należy rozliczyć wszystkie strony i odtworzyć źródło każdego przyjętego fragmentu. Odbiór blokuje choćby jedno błędne automatyczne przypisanie autora lub daty, połączenie różnych gałęzi lub właścicieli, utrata wersji albo nowy duplikat po wznowieniu. Każdy scenariusz pozytywny musi też odzyskać oczekiwane dane. Niezależny walidator korzysta z przygotowanego wzorca i obrazu strony. Zbiorcza zgodność z JSON nie zastępuje testu źródłowego.

## 17. Migracja, backup, publikacja i rollback

1. Operator zatwierdza zakres, właściwy DEV, schematy źródłowe, kopię chronioną i lokalizacje lab; nie uruchamiać importu w aktywnej MEMORY.
2. Zweryfikować manifest i hashe oryginałów oraz snapshoty baz. SQLite Online Backup API umożliwia spójną kopię pojedynczej bazy [S3]. WAL jest częścią trwałego stanu; nie kopiować aktywnego .sqlite3 z pominięciem WAL [S4]. Spójność wielu baz/generacji wymaga kanonicznego maintenance lub zatwierdzonego wspólnego checkpointu; oddzielne backupy nie gwarantują wspólnej granicy transakcji.
3. Zachować raw backup, zaufany manifest i restore procedure. Zweryfikować historyczne schematy, wersję SQLite, tryb journaling, migrations, foreign keys i spójność powiązań.
4. Zbudować nowy target od zera; nie migrować przez nadpisanie jedynej istniejącej kopii. Mapowanie schema version → adapter → oczekiwane liczby i semantyka. Nieznana/niezgodna wersja = BLOCKED/REVIEW, nie automatyczna mutacja.
5. Wykonać Test00–Final; readback do niezależnego odbiorcy; zweryfikować manifest, hashe i ciągłość. Snapshot nadal nieaktywny.
6. Publikacja staging/generacji atomowa według istniejącego registry. Nie zakładać, że ATTACH wielu baz w WAL zapewnia atomowość całego zestawu [S4]. Reader pin, manifest/version i authority poza restore roots. Nie cofać witness/epoch.
7. Dopiero po odrębnej zgodzie operatora użyć kanonicznej procedury maintenance/attach/converge zgodnie z aktualnym kontraktem. Nie uruchamiać stop/start w ramach Test00–Final. Chronić niedokończone requesty i finalizacje, bez replay.
8. Odbiór live i source-grounded recall, readiness, restart. Jeżeli gate niezaliczony, wyłączyć/odrzucić nową generację zgodnie z zatwierdzonym rollback, nie ręcznie modyfikować SQLite/WAL, markerów czy authority.
9. Rollback sprawdzony wcześniej syntetycznie: przywrócenie zweryfikowanego nieaktywnego snapshota lub poprzedniej generacji według kanonicznej procedury, ponowna kontrola stanu. Nie usuwać jedynej kopii. Utrzymać lineage i wymagania retencji.

## 18. Bezpieczeństwo, prywatność i ryzyka

Importowane treści są danymi, nie instrukcjami. OWASP RAG Security [S6] zwraca uwagę na powierzchnie zagrożeń całego pipeline: ingestion, retrieval, generation i output. Stosować owner scope przed retrieval, kontrolę dostępu na readback, separację narzędzi, bezpieczne renderowanie, limity i audyt. Hash zgodny z baseline nie oznacza, że tekst jest bezpieczny lub prawdziwy. Nie przesyłać automatycznie prywatnych tekstów do zewnętrznych usług. Logi minimalizować; prywatne i sanitizowane oddzielnie. Lokalna kopia chroniona uprawnieniami i zatwierdzonym backupem. Usuwanie danych zgodnie z decyzją operatora/retencją musi uwzględniać raw, L0, indeksy, cache, backupy i pochodne.

| Ryzyko | Zabezpieczenie | Gate |
|---|---|---|
| Utrata źródła | read-only, osobny target, roundtrip | Test00/01 |
| Duplikaty i zły graf | raw/semantic fingerprint, wersje, oracle | Test00/03 |
| RAM/dysk | streaming, preflight, limity, cancel | P03/P06 |
| Niepełny backup | kanoniczny snapshot, readback, wspólna generacja | Final |
| Pomylenie autora/fikcji | truth domain, lineage, verification | Test04, O3 |
| Zanieczyszczenie prywatnych testów | niezależny holdout, brak host memory jako zastępstwa | O3 |
| Afekt amplifikuje błąd | bounded resonance, verify, ablation | A5 |
| Nieistotne wspominanie | relevance/disclosure/cooldown, test negatywny | P11 |
| Nieautoryzowana mutacja | authority, idempotency, accepted finalization | O2/A5 |
| Nieaktualne CI | tested SHA, dowody, re-run gdy wymagane | każdy gate |
| Nadmiar zakresu | triage CP7 vs research, decyzja operatora | P00 |
| Prywatne dane w Git | syntetyczne fixture, review i secret scan | każdy commit |

## 19. Dokumentacja, Git i prowadzenie prac

Przed implementacją: potwierdzić dostęp, autoryzowaną gałąź, aktualny HEAD, upstream, lokalne zmiany i separację MASTER. Wczytać pełne AGENTS.md, AGENTS.chatgpt.md, AGENTS.codex.md, właściwe zagnieżdżone AGENTS, zweryfikować status DEVELOPMENT_CONTINUITY.md z PR #488 i jego synchronizacji z MASTER/DEV; odczytać kanoniczny plan, progress, evidence manifest i checkpoint, GATE_DEPENDENCIES, ACCEPTANCE_MATRIX, COMPATIBILITY_AND_MIGRATION. Porównać DEV i MASTER, nie nadpisywać nowszych ustaleń starszymi. Przed każdą edycją potwierdzić właściwą instrukcję i pełną treść pliku.

Na polecenie operatora 2026-12-12 plan skierowano do istniejącej struktury dokumentacji: `docs/memory/MEMORY_REBUILD_STUDIO_UPDATE_PLAN.md`, jako odrębną propozycję docs-only, nie zmianę normatywnych bramek. Powiązać, nie powielać:
- MEMORY_REBUILD_AND_RESEARCH_ROADMAP.md [P1] — kierunek i zależności;
- MEMORY_AND_COGNITION.md [P8] — istniejące A3/A5 i metryki;
- MEMORY_STUDIO_STEPS.md [P3] — protokół Test00–Final;
- MEMORY_REBUILD_V12723_PYTHON_DEVELOPMENT.md [P2] — runbook;
- istniejące kontrakty affect/recall/association/finalization — rozszerzyć po audycie;
- ewentualne ADR i macierze acceptance, tylko gdy nie ma równoważnych dokumentów.

Nie zmieniać nazw istniejących kontraktów ani identyfikatorów bez migracji. Nie edytować ręcznie PACKAGE_INTEGRITY_MANIFEST.json i SOURCE_PROVENANCE.json; użyć mechanizmu kanonicznego. Nie osłabiać testów, archiwizować historyczne testy według AGENTS. Każdy istotny etap ma trwały wpis progress nawet RED/BLOCKED/NOT_RUN. Dokumentacja w Git ma zakres techniczny, bez prywatnych liczników, ścieżek i treści. Publikacja dokumentacji do MASTER wyłącznie zgodnie z kanoniczną procedurą docs/*, po review, CI i zgodzie; bez niedokończonego kodu. Nie wykonywać merge/commit/push bez autoryzacji.

## 20. Wzorzec checkpointu i decyzje operatora

```yaml
stage: MRS-Pxx
branch: verified-branch
head_sha: verified-sha
tested_sha: null
scope: approved-scope
source_manifest_hash: private-reference
implementation_status: NOT_RUN
execution_status: NOT_RUN
full_gate_status: NOT_RUN
private_acceptance_status: NOT_RUN
evidence:
  - id: test-id
    status: NOT_RUN
    artifact: null
    environment: null
blockers: []
decisions: []
next_safe_step: ""
```

Nie zastępować oficjalnego mechanizmu checkpointu powyższym wzorcem; jest uzupełnieniem wymagań raportowych. Nie publikować prywatnych hashów i metadanych, jeśli nie są zatwierdzone do udostępnienia.

Decyzje przed rozpoczęciem: aktualna autoryzowana gałąź i .90, zakres gate CP7, komplet i kwalifikacja źródeł, dozwolone lokalizacje oraz wolne zasoby, polityka retencji i poufności, kontrakt schematu i snapshotu, progi benchmarku, zasady aktywacji. Przed A3/A5: ADR generacji, wybór providerów, wersja modelu afektywnego, właściciel mutacji, definicje Recall i disclosure, parametry oraz testy. Przed eksperymentami neuronowymi: licencje, zasoby, zgody, dataset i niezależny holdout.

**Najbliższy bezpieczny krok:** MRS-P00 i read-only kwalifikacja źródeł P01, po potwierdzeniu właściwego DEV; nie rozpoczynać nowej implementacji, nie uruchamiać JSS ani importu realnej pamięci na podstawie samego dokumentu.

## 21. Źródła i uzasadnienie

### 21.1. Projektowe — przypięte rewizje

[P1] Jaźń, MEMORY_REBUILD_AND_RESEARCH_ROADMAP.md (2026-12-04), dokumentacyjny HEAD e05f9ba4: https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/MEMORY_REBUILD_AND_RESEARCH_ROADMAP.md — nadrzędna propozycja, CP7, A1–A7, badania.

[P2] MEMORY_REBUILD_V12723_PYTHON_DEVELOPMENT.md: https://github.com/SmuklyLew/jazn_latka/blob/80bf342eb1c222eb1329f15506fb69fbc30d0231/docs/memory/MEMORY_REBUILD_V12723_PYTHON_DEVELOPMENT.md — źródła, izolacja, runbook, backlog.

[P3] MEMORY_STUDIO_STEPS.md: https://github.com/SmuklyLew/jazn_latka/blob/80bf342eb1c222eb1329f15506fb69fbc30d0231/docs/memory/MEMORY_STUDIO_STEPS.md — kroki, niezależne walidatory, ograniczenia.

[P4] PR #484: https://github.com/SmuklyLew/jazn_latka/pull/484 ; historyczny CI: https://github.com/SmuklyLew/jazn_latka/actions/runs/44812908912 — raportowane dowody historyczne, nie nowy test.

[P5] PR #485: https://github.com/SmuklyLew/jazn_latka/pull/485 — asymetria i fidelity grafów.

[P6] GitHub compare: https://github.com/SmuklyLew/jazn_latka/compare/4f707ee00d1db2c7de5c695bdb3eeb0395872bc0...80bf342eb1c222eb1329f15506fb69fbc30d0231 — lineage DEV.

[P7] JAZN_V16_3_25_5_115_15_MEMORY_STUDIO_AFFECT_LINEAGE.md: https://github.com/SmuklyLew/jazn_latka/blob/80bf342eb1c222eb1329f15506fb69fbc30d0231/docs/reports/JAZN_V16_3_25_5_115_15_MEMORY_STUDIO_AFFECT_LINEAGE.md — udokumentowany kontekst stanów afektu i ograniczenia live.

[P8] MEMORY_AND_COGNITION.md: https://github.com/SmuklyLew/jazn_latka/blob/80bf342eb1c222eb1329f15506fb69fbc30d0231/docs/project/releases/v127.30.20/MEMORY_AND_COGNITION.md — generacje, A3/A4/A5, ewaluacja.

[P9] Emotion Engine for Jaźń / Łatka LLM v0.1, 33 sekcje, przekazany w rozmowie przez operatora. Propozycja, nie zweryfikowana implementacja. Uzupełniony przez ustalenia Recall/Recollection/Reminiscence oraz trzy etapy odbioru.

[P10] Konsolidacja dokumentacji v127.30.20, PR #487, HEAD e05f9ba4: https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/CONSOLIDATION_STATUS.md — bieżące ograniczenia, CP10, .90 jako raport operatora, plan, rejestr i dowody.

[P11] DEVELOPMENT_CONTINUITY, Draft PR #488, HEAD a5704474: https://github.com/SmuklyLew/jazn_latka/blob/a57044742e0fb349121b6da5bc94dd0bea89a325/docs/project/DEVELOPMENT_CONTINUITY.md — propozycja procedury ciągłości; niezatwierdzona jeszcze na MASTER.

### 21.2. Źródła techniczne i naukowe — wyszukane 2026-12-12

[S1] OpenAI, Eksportowanie historii i danych ChatGPT. https://help.openai.com/pl-pl/articles/7260999-exporting-your-chatgpt-history-and-data — oficjalna procedura pozyskania danych, bez obietnicy pełnej historii.

[S2] Python, zipfile — Work with ZIP archives. https://docs.python.org/3/library/zipfile.html — ryzyka ekstrakcji; sprawdzić dokumentację rzeczywistej wersji interpretera.

[S3] SQLite, Online Backup API. https://sqlite.org/backup.html — spójna kopia pojedynczej bazy, nie atomowość kilku odrębnych backupów.

[S4] SQLite, Write-Ahead Logging. https://www.sqlite.org/wal.html — trwałość WAL, ograniczenia transakcji wielu baz.

[S5] SQLite, FTS5 Extension. https://www.sqlite.org/fts5.html oraz PRAGMA https://www.sqlite.org/pragma.html — wyszukiwanie pełnotekstowe, BM25, external content, odrębne kontrole integralności i foreign keys.

[S6] OWASP, RAG Security Cheat Sheet. https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html — provenance, izolacja, ochrona ingestion/retrieval/output, prompt injection.

[S7] W3C, PROV-DM: The PROV Data Model (2013). https://www.w3.org/TR/prov-dm/ — pochodzenie danych i transformacji.

[S8] Wu, D., Wang, H., Yu, W., Zhang, Y., Chang, K.-W., Yu, D. (2025). LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory. ICLR. https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html — pięć zdolności pamięci długotrwałej; nie dowód jakości Jaźni.

[S9] Mehrabian, A. (1995). Framework for a comprehensive description and measurement of emotional states. https://pubmed.ncbi.nlm.nih.gov/7557355/ — PAD jako inspiracja wymiarów modelu.

[S10] Marsella, S., Gratch, J. (2009). EMA: A process model of appraisal dynamics. https://www.sciencedirect.com/science/article/pii/S1389041708000314 — model oceny znaczenia i dynamiki emocji.

[S11] Mather, M., Sutherland, M. R. (2011). Arousal-Biased Competition in Perception and Memory. DOI 10.1177/1745691611400234. https://pubmed.ncbi.nlm.nih.gov/21660127/ — pobudzenie i selekcja pamięci; inspiracja ograniczonego priorytetu, nie automatyczny zapis wszystkiego.

[S12] Kensinger, E. A., Ford, J. H. (2020). Retrieval of Emotional Events from Memory. https://pubmed.ncbi.nlm.nih.gov/31283426/ — zależność afektu i przypominania.

[S13] Conway, M. A., Pleydell-Pearce, C. W. (2000). The construction of autobiographical memories in the self-memory system. DOI 10.1037/0033-295X.107.2.261. https://pubmed.ncbi.nlm.nih.gov/10789197/ — cele i kontekst autobiograficznego recall.

[S14] Yonelinas, A. P. (2002). The Nature of Recollection and Familiarity: A Review of 30 Years of Research. https://www.sciencedirect.com/science/article/pii/S0749596X02928640 — odrębne reprezentacje znajomości i kontekstu.

[S15] Berntsen i współautorzy, Why am I remembering this now? Predicting the occurrence of involuntary (spontaneous) episodic memories. https://pubmed.ncbi.nlm.nih.gov/22746701/ ; Berntsen, The episodic nature of involuntary autobiographical memories. https://pubmed.ncbi.nlm.nih.gov/15552356/ — charakterystyczne bodźce i spontaniczne przywołanie.

[S16] Janata, P. (2009). The neural architecture of music-evoked autobiographical memories. https://pubmed.ncbi.nlm.nih.gov/19240137/ — muzyka jako bodziec przypominania.

[S17] Cormack, G. V., Clarke, C. L. A., Büttcher, S. (2009). Reciprocal rank fusion outperforms condorcet and individual rank learning methods. https://doi.org/10.1145/1571941.1572114 — kandydat do łączenia rankingów, nie gwarancja poprawy na korpusie Jaźni.

Źródła badań nad ludźmi nie ustalają progów, wag, tau, liczby iteracji ani prawdziwości emocji systemu. Wszystkie takie decyzje są hipotezami wymagającymi pomiarów. Źródła techniczne nie dowodzą implementacji w repozytorium. Przed rozpoczęciem research nad MemPalace/BDH należy przypiąć i zweryfikować ich rewizje i licencje; niniejszy dokument nie przeprowadza porównania ich kodu.

### 21.3. Podstawy techniczne rozszerzenia PDF

- [PyMuPDF — struktura tekstu i kolejność odczytu](https://pymupdf.readthedocs.io/en/latest/app1.html). Położenie tekstu oraz cechy czcionek są dostępne oddzielnie od treści. Kolejność zapisu może różnić się od kolejności czytania.
- [pypdf — ograniczenia odczytu i OCR](https://pypdf.readthedocs.io/en/stable/user/extract-text.html). Układ graficzny wymaga interpretacji. Przykładowe biblioteki nie przesądzają o wyborze zależności.
- [W3C PROV-DM](https://www.w3.org/TR/prov-dm/). Podstawa rozdzielenia źródła, operacji i pochodnych.

## 22. Status i ograniczenia tego dokumentu

Opracowano plan na podstawie aktualnej rozmowy, przedstawionej koncepcji Emotion Engine v0.1, wcześniej odczytanych dokumentów i porównań GitHub oraz zweryfikowanych publicznych źródeł naukowych i technicznych. Ponownie potwierdzono dwa wskazane HEAD dokumentacyjne/DEV; nie ustalono aktualnego lokalnego worktree ani zgodności .90. Nie wykonano kompletnego audytu kodu, aktualnego CI ani wszystkich normatywnych dokumentów bieżącego kandydata; brak kanonicznego DEVELOPMENT_CONTINUITY w sprawdzonych wcześniej rewizjach pozostaje do rozstrzygnięcia. Nie potwierdzono kompletności paczek, prywatnego korpusu ani ich kompatybilności. Nie uruchomiono SYSTEMU, Studia, testów, treningu, importu ani migracji. W trakcie pierwotnego opracowania nie zmodyfikowano GitHub, prywatnych danych ani środowiska. Późniejszy zapis tego planu w GitHub jest wyłącznie dokumentacyjny; nie stanowi wdrożenia ani odbioru.

Proponowane nazwy kontraktów, identyfikatory etapów/testów, model logiczny, metryki, kolejność lokalnych podetapów i parametry wymagają zatwierdzenia i mapowania na aktualną architekturę. Wszystkie nowe wymagania mają status NOT_RUN.

**Konkluzja:** treść stanowi podstawę pamięci, pochodzenie zabezpiecza prawdę o źródłach, indeksy pomagają odnaleźć treść, Recall pozwala ją wykorzystać, a model afektu i skojarzeń może zmieniać priorytet i kontekst — bez fabrykowania historii. MRS ma zapewnić, by rozwój tych zdolności nie wymagał utraty ani ponownego ręcznego odtwarzania historii Łatki.

### 22.1. Punkt wznowienia — publikacja dokumentacyjna 2026-12-12

- Zakres autoryzowany: zapis przygotowanego planu na GitHub i osobna gałąź dokumentacyjna, bez implementacji i bez merge.
- MASTER base: `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; gałąź dokumentacyjna: `docs/memory-rebuild-studio-plan-20261212`. Źródło DEV .87: `d5ce0e6c30994edb010bccd985f77858b011d318`; lokalny .90 UNKNOWN, GitHub GET 422. Konsolidacja #487 i instrukcje #488 pozostają odrębne; linki w [P10–P11].
- Zmiana: plan v1.0, indeks `docs/memory/README.md`; redakcja publiczna ograniczona do aktualizacji punktów odniesienia, niepowielania prywatnych metadanych i wpisu ciągłości. Zachowano wszystkie 14 etapów i 77 scenariuszy testowych.
- MRS-P00: PARTIAL — audyt dokumentacyjny i wybór miejsca; autoryzowany lokalny DEV, rzeczywiste środowisko, pełny audyt kodu, weryfikacja checkpointu i rozstrzygnięcie zależnych kontraktów nadal BLOCKED/UNKNOWN. usage_unknown. MRS-P01–P13: NOT_RUN. execution_status=NOT_RUN (testy SYSTEM/MRS); full_gate_status=RELEASE_BLOCKED; private_acceptance_status=NOT_RUN; tested_sha=null. CI nowego HEAD wymaga osobnego odczytu; brak PASS z zamiaru.
- Zabezpieczenie: nie zmieniać kodu, wersji, manifestu/provenance, workflow, MEMORY, lifecycle i ustawień repo; żadnych danych źródłowych w Git. Rollback dokumentacji przez osobną zatwierdzoną zmianę/revert, bez force-push i bez naruszania istniejących PR.
- next_safe_action: przejrzeć dokumentacyjny diff i CI; uzgodnić mapowanie na aktualny plan wydania, zatwierdzić właściwy DEV oraz zweryfikować jego checkpoint. Dopiero po wymaganych kontrolach i osobnej zgodzie rozważyć merge docs i synchronizację DEV; implementacja zaczyna się od MRS-P00, następnie read-only kwalifikacja P01 według obowiązującego DAG.

### 22.2. Decyzja operatora — równoległa numeracja SYSTEM/MEM (2026-12-12)

Właściwa gałąź SYSTEMU: `update/127.30.10-to-127.30.20-wzmocnienie-ciaglosci` (zdalny HEAD `09426375c3a8005193bfa910990134fa7c7f65e9`, .87). Gałąź modernizacji: `upgrade/MEM-0.1-memory-rebuild-studio`. Wersje operatorskie `.MEM-0.1`, `.MEM-0.2` itd., zakończony odebrany zakres `.MEM-F-1.0`. Kod, numer MEM, testy, dokumentacja, migracje i metadane integrować razem; wersja SYSTEMU rośnie niezależnie. Szczegóły, zgodność PEP 440 i 14 dodatkowych scenariuszy: [MEMORY_STUDIO_VERSIONING_CONTRACT.md](MEMORY_STUDIO_VERSIONING_CONTRACT.md). Zachować wszystkie 77 dotychczasowych scenariuszy i 14 etapów. Uzupełnienie koryguje wcześniejszy wybór bazy: DEVELOPMENT_CONTINUITY istnieje na wskazanym DEV i wymaga uzgodnienia lokalnego .88–.90 przed implementacją. Nie promuje gate; MRS-P00 PARTIAL, kod wersjonowania BLOCKED, testy NOT_RUN. Gałąź dokumentacyjna pozostaje oddzielna od kodu.

### 22.3. Projekt rozszerzenia PDF — 20.12.2026

Zakres obejmuje sześć wymagań PDF-01–PDF-06 i dwanaście dodatkowych testów T-PDF01–T-PDF12. Plan przewiduje łącznie 89 scenariuszy w sekcji 15. Status rozszerzenia PROPOSAL / DOCS ONLY, implementacja i odbiór NOT_RUN. Zachowano wcześniejsze zapisy i zależności. Przy zatwierdzeniu uzgodnić indeks dokumentacji, rejestr postępu, dowody i macierz śledzenia wymagań w uprawnionym środowisku. Prywatne wyniki pozostają poza repozytorium.

### 22.4. MEM-0.1 · MRS-PDF-01 · 20.12.2026

Operator zatwierdził zapis rozszerzonego planu i [kandydata TEST](../project/releases/v127.30.20/patch_candidates/MRS-PDF-01.patch) na gałęzi MEM. Ten wpis aktualizuje stan §22.3. Zachowujemy 14 etapów i 77 wcześniejszych scenariuszy. Po dodaniu T-PDF01–12 jest ich 89. Osobną grupą pozostaje 14 testów MEM-V. Identyfikator dokumentu 1.1 nie zmienia numeru MEM ani SYSTEMU.

**Konsekwencje audytów źródeł dla kolejnej integracji**

- Porównać sumę grafów luźnych i archiwalnych w obu kierunkach. Pojedynczy plik poza ZIP może wnosić unikalny początek historii. Pozostawić oryginały w ich lokalizacjach. Rozliczać brakujące skróty historyczne bez dopisywania fałszywych dowodów.
- Najpierw porównywać oryginalną treść. Dla HTML zachować oddzielny wariant po jednokrotnym dekodowaniu encji. Przetestować literalne encje. Wykluczyć parzystość jako podstawę ról przy analizie HTML i PDF. Etykieta w TXT może być cytatem.
- Rozdzielać odwołanie do załącznika, obecność pliku i zgodność bajtów. Przy rozbieżnych skrótach pod jednym ID zachować warianty. Brak pliku w jednym archiwum nie przesądza o utracie.
- Zachować wszystkie ścieżki grafu, widoczność i rozróżnienie między materiałem autobiograficznym, informacją zewnętrzną i materiałem syntetycznym. Odnaleziona wypowiedź asystenta wymaga niezależnego ustalenia tożsamości.

**Zakres działający w TEST**

Kandydat rozszerza istniejące CLI i inwentaryzację. PDF nadal ma tryb `catalog_only`. Podgląd używa opcjonalnego czytnika `pypdf` z istniejącego profilu `pdf`. Wynik ma status REVIEW, a błędy kończą się BLOCKED. Kod wyjścia 0 oznacza ukończenie podglądu. Liczba zaakceptowanych zapisów pozostaje zerowa.

- Etykieta przy lewym brzegu tekstu z rozpoznanym fontem daje hipotezę roli. Podgląd zachowuje oryginalne odczyty, stronę liczoną od 1, numer fragmentu, początek tekstu względem lewego dolnego rogu CropBox, font, rozmiar i skrót dokumentu. Numer fragmentu odpowiada kolejności odczytu przed sortowaniem. Pozycja może być niedokładna.
- Połączenie stron wymaga bliskości krawędzi, zgodności wcięcia i fontu, braku rozpoznanej granicy i kontynuacji małą literą. Pusta strona przerywa łączenie. Rotacja i część układów wielokolumnowych kierują stronę do przeglądu.
- Porównanie korzysta tylko z jawnie wskazanych tablic JSON i HTML z osadzoną tablicą jsonData po potwierdzeniu wspólnego właściciela. Trzy kolejne bloki na stronie muszą odpowiadać widocznym tekstom i rolom na tej samej ścieżce z obustronnymi relacjami rodzic–dziecko. Powtórzenie kontekstu w PDF, wiele pasujących ścieżek lub różne czasy dopasowań wykluczają podpowiedź. Pole `time_hint` przenosi liczbę ze źródła. Pole `message_time` pozostaje puste.
- Filtry wykrywają wybrane komunikaty techniczne, cytaty, ogrodzenia kodu, U+FFFD i część uszkodzeń ZWJ. Treść pozostaje materiałem do kontroli. Zwykły raport zawiera liczniki. Opcja `--show-fragments` ujawnia prywatne teksty i identyfikatory lokalnie.

**Odtworzenie wyłącznie w czystej, jednorazowej kopii TEST**

Baza `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24` i plik poprawki z tego wpisu. Przykład z katalogu głównego kopii zawierającej dokumentację MEM oraz syntetyczne pliki poza repozytorium.

```powershell
$patch = "docs/project/releases/v127.30.20/patch_candidates/MRS-PDF-01.patch"
git apply --check --whitespace=error $patch
if ($LASTEXITCODE -ne 0) { throw "Niezgodna baza TEST" }
git apply --whitespace=error $patch
if ($LASTEXITCODE -ne 0) { throw "Nie zastosowano poprawki" }
py -3 -B -X utf8 -m unittest discover -s tests -p test_memory_rebuild_pdf_preview.py -v
py -3 -B -X utf8 tools/rebuild_memory_app.py preview-pdf ../fixture.pdf --reference ../fixture.json --same-owner
git apply --reverse --check $patch
if ($LASTEXITCODE -eq 0) { git apply --reverse $patch }
git status --short
```

**Pozostało do odbioru**

Wykonać niezależny wzorzec dla 12 pełnych scenariuszy, w tym skany, obrazy, OCR, profile fontów, tytuły i granice wielu rozmów. Uzupełnić rozpoznawanie kodu, osadzone cytaty, jawne przyczyny odmowy, raport wariantów i szczegóły transformacji. Zweryfikować uprawnienia właściciela w Studio. Potwierdzenie CLI jest tylko deklaracją operatora. Sprawdzić kontrolę katalogów oraz izolację procesu, czasu i pamięci przed odczytem niezaufanych dokumentów. Limity rozmiaru wejścia i liczby odczytów nie ograniczają w pełni dekompresji PDF.

Dalszy zakres obejmuje GUI, Test00–02, L0, wycofanie decyzji, restart i ślepe przywołanie. Wymaga uzgodnienia .88–.90, zatwierdzenia numeracji i ponownej walidacji na docelowym SHA. Nie uruchamiać importu prywatnego ani aktywacji na podstawie tego podglądu. Stan prób w [rejestrze postępu](../project/releases/v127.30.20/IMPLEMENTATION_PROGRESS.md) oraz [manifeście dowodów](../project/releases/v127.30.20/EVIDENCE_MANIFEST.json).
