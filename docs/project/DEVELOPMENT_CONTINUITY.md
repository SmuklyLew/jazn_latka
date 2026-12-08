# Ciągłość prac rozwojowych Jaźni — kontrakt operacyjny

Decyzja operatora 2026-12-08. Dotyczy wszystkich agentów programujących, hostów, sesji oraz pracy ręcznej. Jest procedurą rozwoju repozytorium, nie pamięcią autobiograficzną Jaźni, implementacją runtime ani zmianą autoryzacji hosta.

## 1. Niezmiennik i kryterium ukończenia

**Kod, testy, dowody i dokumentacja stanowią jeden logiczny etap prac.** Nawet GREEN testów nie oznacza ukończenia etapu, jeśli kanoniczny rejestr na aktualnej gałęzi roboczej nie odpowiada jego rzeczywistemu stanowi. Dotyczy także RED, BLOCKED, SKIPPED, NOT_RUN, zmiany założeń, decyzji, błędnych prób, przerwania i zmiany sesji. Zapisuj istotne zmiany w trakcie pracy, najpóźniej przed kolejnym etapem, przekazaniem pracy lub zakończeniem sesji. Nie czekaj na końcowy merge całej aktualizacji.

## 2. Start i wznowienie

1. Zweryfikuj uprawnienia, repozytorium, rzeczywistą gałąź, HEAD, stan worktree i upstream w zakresie dostępnej capability; GitHub API nie dowodzi lokalnego stanu. Przy braku dowodu wpisz UNKNOWN.
2. Odczytaj właściwe AGENTS, obowiązujący plan, rejestr postępu, decyzje, ostatni checkpoint oraz dowody dla konkretnego zakresu. Porównaj stan dokumentacji aktywnej gałęzi z MASTER i ewentualnym zatwierdzonym docs PR. MASTER jest kanoniczną opublikowaną dokumentacją, ale nie może nadpisać nowszych lokalnych ustaleń lub dowodów. Rozbieżności rozlicz przed zmianą zależnego kodu; nie zgaduj.
3. Ustal source SHA, zakres, wymagania/gate, warunki RED/GREEN i następny zatwierdzony krok. Nie twórz nowej gałęzi tylko z powodu zmiany sesji; użyj autoryzowanej gałęzi. Nie uruchamiaj produkcyjnego runtime w celu uzupełnienia dokumentacji.

## 3. Zapis na aktualnej gałęzi

Przy każdym istotnym etapie aktualizuj istniejący kanoniczny rejestr wydania (dla obecnej modernizacji: [IMPLEMENTATION_PROGRESS](releases/v127.30.20/IMPLEMENTATION_PROGRESS.md), [EVIDENCE_MANIFEST](releases/v127.30.20/EVIDENCE_MANIFEST.json), w odpowiednim zakresie [traceability](releases/v127.30.20/REQUIREMENTS_TRACEABILITY.md), [defekty](releases/v127.30.20/DEFECT_REGISTER.md), [decyzje](releases/v127.30.20/ARCHITECTURE_DECISIONS.md), [macierz odbioru](releases/v127.30.20/ACCEPTANCE_MATRIX.md)). Plan i DAG zmieniaj tylko po uzasadnionej decyzji operatora. Nie twórz konkurencyjnego rejestru jako zastępstwa.

Minimalny zapis etapu:
- data i identyfikator wymagania/gate; rzeczywisty branch, bazowy HEAD i źródło dokumentów;
- wersja SYSTEMU, zakres, zmienione pliki, uzasadnienie i zatwierdzone decyzje, odrzucone hipotezy/ryzyka;
- testowany SHA lub jawny uncommitted working tree wraz z identyfikatorem patcha/treści, platforma, środowisko, polecenia, wyniki i liczby PASS/FAIL/SKIP/ERROR/NOT_RUN; rozróżnij execution_status, full_gate_status, CI i odbiór fizyczny;
- ścieżki/identyfikatory dowodów, ich dostępność i sprawdzone hashe; żadnych sekretów, prywatnej MEMORY ani nieautoryzowanych logów;
- stan pozostałych wymagań, blokery, aktualny poziom zgody i konkretny następny krok; wskazanie sposobu wznowienia.

Rejestr postępu jest append-only; korekty przez nowy wpis wskazujący poprzedni, nie przez usunięcie RED. Oryginały checkpointów i dowodów zachowuj. Nie przypisuj testów nieaktualnemu/nowemu SHA. SHA commita dokumentacyjnego odnotuj po zapisie w kolejnym checkpointcie lub metadanych PR, bez samoodniesienia do nieistniejącego SHA. Rozróżnij testowany kod, commit dokumentacji, final metadata SHA i końcowy HEAD. Zapis w rozmowie nie zastępuje pliku w repozytorium. Jeśli brak uprawnień lub zapisu, zachowaj dostępny lokalny checkpoint i zgłoś BLOCKED dla formalnego zamknięcia; nie twierdź, że dokumentacja została wypchnięta.

## 4. Dwa cykle Git, jedna historia dokumentacyjna

- DEV (fix/*, wip/*, update/* itd.): kod, testy i dokumentacja aktualizowane razem na wskazanej gałęzi; commit/push wyłącznie w granicach zgody. Zachowuj historię. Na koniec ograniczonego etapu sprawdź różnice, zapisz checkpoint i potwierdź rzeczywisty ref.
- docs/*: odgałęziaj od bieżącego MASTER, selektywnie przenoś wyłącznie zweryfikowane dokumenty z DEV. Nie przenoś wykonywalnych testów, skryptów, konfiguracji, workflow ani kodu SYSTEMU. Przypnij source SHA i rozlicz różnice, zachowaj historyczne oryginały. Instrukcje AGENTS jako pliki operacyjne poza zwykłym katalogiem wydania wymagają jawnie zatwierdzonego zakresu i odpowiednich kontroli; nie przemycaj ich jako niezwiązanej zmiany.
- MASTER: aktualna zatwierdzona dokumentacja niezależnie od stabilnego kodu. Docs-only PR można scalać niezależnie od odbioru kodu, po sprawdzeniu zakresu, aktualnego HEAD, wszystkich obowiązujących checks i autoryzacji. Nie scalaj całej gałęzi DEV w celu aktualizacji dokumentacji. Nie omijaj czerwonego CI ani nie zmieniaj ochrony repo bez zgody.
- Po zatwierdzeniu docs PR synchronizuj dokumentację aktywnych gałęzi wybiórczo, bez nadpisywania nowszych zapisów DEV i bez cofania kodu. W razie równoległych zmian porównaj wymagania, wspólną historię, SHA i decyzje. Konflikt nierozstrzygnięty blokuje zależną pracę.
- Nie rozbijaj dokumentacji na niepowiązane checkpointy. W kanonicznym rejestrze utrzymuj indeks i link do wszystkich dowodów. Osobne audyty są uzupełnieniem, nie zastępstwem.

## 5. Kontrola przed zamknięciem etapu i CI

Sprawdź: zapis wymagania i wyniku (także RED), źródło i środowisko, zachowanie wcześniejszych wpisów, linki, format/JSON, zakres zmienionych plików, git diff --check jeśli dostępny terminal, zgodność lokalnego i zdalnego stanu jeśli możliwe, oraz aktualne CI. Dla statycznych plików pakietu używaj wyłącznie kanonicznej synchronizacji metadanych; nie edytuj ręcznie manifestu/provenance. Zmiana samych instrukcji/dokumentacji nie podnosi wersji runtime; każda zmiana SYSTEMU nadal wymaga podniesienia wersji i właściwych kontraktów.

Jeśli dany warunek nie został wykonany, podaj NOT_RUN/UNKNOWN lub BLOCKED i przyczynę. Lokalny test nie zastępuje wymaganego CI, a dokumentacja nie zastępuje wykonania kodu. Przed przerwaniem pracy zostaw ostatni spójny checkpoint i nie rozpoczynaj kolejnego etapu na podstawie samej rozmowy.

**Plan automatyzacji (PENDING):** osobny przegląd zakresu statycznego pakietu i istniejących workflow; zaprojektować kontrolę ciągłości (obowiązkowe pola, powiązanie ze źródłem, wykrycie brakującego wpisu przy zmianach kodu, wyjątki dla czystych metadanych, testy pozytywne/negatywne) oraz proporcjonalny docs-only CI, bez osłabienia bramek. Ustalić baseline i wymagane checks przed zmianą konfiguracji. Nie jest to wdrożony mechanizm, nie zmienia branch protection ani nie wyłącza obecnych workflow. GitHub status checks: https://docs.github.com/en/pull-requests/reference/status-checks ; wymagane kontrole: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches .

## 6. Obecny punkt wznowienia (2026-12-08)

Gałąź update/127.30.10-to-127.30.20-wzmocnienie-ciągłości wywodzi się z zdalnego .87 `d5ce0e6c30994edb010bccd985f77858b011d318`. Dokumentację przeniesiono wybiórczo z kandydata docs PR #487, `e05f9ba443e7178e739986a96a04e25afeab2a11`; PR pozostaje oddzielnym procesem, a jego treść nie jest jeszcze zatwierdzonym stanem MASTER. Kod .88–.90 jest lokalny; ostatni fizyczny GREEN .90 `16d0ba44dd3cfb5049913e4024c3eb1b6929d937` pochodzi z raportów operatora. Nie oznacza dostępności tego kodu na tej gałęzi ani odbioru CP10. Przed następną implementacją uzgodnić lokalny kod i dowody z autoryzowaną gałęzią DEV; nie powtarzać już wykonanych zmian .88–.90 na starszym kodzie. Dalsza numeracja wg planu wydania, bez deklaracji 127.30.20 jako gotowego wydania.

Otwarta różnica remote-only/hybrid/adaptive ingress pozostaje odrębnym zadaniem J-012/SYS-02. Niniejsza procedura nie rozstrzyga routingu, nie aktywuje SYSTEMU i nie zastępuje runtime continuity. 
