# Jaźń na Windows x64 • 87.11

**Wersja testowa. Dystrybucja wstrzymana.** Avast zgłosił IDP.Generic dla
Instaluj.cmd z wydania 87.4. Plik został wycofany. Pozostaw go w kwarantannie.
Po alercie zatrzymaj instalację. Nie zmieniaj zasad ochrony ani wykonywania skryptów.
Przed odbiorem potrzebne są analiza dostawcy, zaufany wydawca i izolowany Windows.

## Pierwsze uruchomienie po dopuszczeniu wydania

Zainstaluj wcześniej [CPython dla Windows](https://www.python.org/downloads/windows/)
3.12–3.14 x64 z Tcl/Tk, venv, ensurepip i pip. Zachowaj cały katalog SYSTEMU.
W jego głównym folderze wykonaj w PowerShell kolejno kontrolę i start kreatora.

```powershell
py install.py --check
py install.py
```

Jeżeli używasz polecenia python, możesz zastąpić nim py. Sam plik .py wymaga interpretera.
Kontrola sprawdza pliki startowe, importy i utworzenie okna na Windows. Opcja
`--check --json` daje wynik maszynowy. Nie instaluje pakietów, nie bada autentyczności
wydania i nie zastępuje testu końcowego. Jawne PYTHON musi wskazywać pełną ścieżkę
do bazowego python.exe. Bez niego kreator sprawdza pythonLocation, bazę uruchamiającego
interpretera, rejestr PythonCore i typowe katalogi instalacji.

1. Wybierz **Nowa instalacja**. Sprawdź system, procesor, pamięć, grafikę i Pythona.
   Odczyt sprzętu jest orientacyjny. Brak danych o grafice nie wyklucza instalacji.
2. **Zalecana** obejmuje Jaźń i JSS. **Niestandardowa** dodaje wybór testów,
   MCP i polskiego NLP oraz kompletnego zestawu bibliotek offline. MCP wymaga
   osobnej konfiguracji uwierzytelniania. Instalator nie wystawia serwera w sieci.
3. Wybierz miejsce. Domyślnie program proponuje nowy folder Jazn w lokalnym
   katalogu aplikacji użytkownika. Można wskazać inny dysk i zmienić nazwę.
   Katalog nadrzędny musi istnieć. Źródło i poprzednie kopie zostają oddzielne.
   Wymagana przestrzeń na zależności i modele zależy od wybranej konfiguracji.
   Dla nowej kopii proponujemy port Jaźni 38787 i port lokalnego MCP 38788.
   Zmienisz je w kroku Folder. Podaj dwie różne liczby od 1024 do 65535.
   Sprawdzenie dostępności dotyczy chwili kontroli. Instalator nie rezerwuje portów.
   W JSS możesz zmienić adres Jaźni i port MCP w Ustawieniach. Zmiana dotyczy
   kolejnego uruchomienia. Jawne argumenty poleceń mają pierwszeństwo.
   Istniejące instalacje zachowują swoje ustawienia. Ollama ma własną konfigurację.
4. Wybierz lokalny model z listy albo wpisz nazwę z tagiem. Puste pole pomija ten krok.
   Kreator sam odczytuje listę modeli. Jeśli lokalne API odrzuca połączenie, w typowej
   instalacji Windows możesz uruchomić aplikację Ollama przyciskiem po potwierdzeniu.
   Test Qwen3 wyłącza rozumowanie tylko dla krótkiej próby. Nie zmienia trybu rozmowy.
   W trybie online samodzielny kreator może za zgodą zainstalować Ollamę przez WinGet
   i pobrać model. W JSS użyj zainstalowanej Ollamy. Zapis ustawień wymaga próby generacji.
5. Możesz dołączyć sprawdzoną paczkę MEMORY. Wskaż folder zawierający manifest i wszystkie
   części. Bez paczki prywatna baza nie jest tworzona. Pamięć można dołączyć później.
   Przy nowej instalacji z paczką możesz wybrać pusty folder docelowy MEMORY na
   dysku programu, poza folderami SYSTEM i paczki. Pozostawienie pola pustego
   wybiera domyślną lokalizację. JSS i terminal tej samej instalacji korzystają
   z konfiguracji SYSTEM. Klient MCP korzysta z pamięci obsługującej go instancji.
   Sprawdź ewentualne nadpisania środowiskowe oraz wybrany profil.
   Pomiędzy instalacjami nie kopiujemy automatycznie prywatnej bazy. Przed zmianą
   wersji zabezpiecz aktualną pamięć. Unikaj równoczesnego zapisu z dwóch instancji.
6. Sprawdź podsumowanie przed potwierdzeniem. W trakcie pracy możesz rozwinąć szczegóły.
   Końcowy test sprawdza profile, pip, okno JSS, host-preflight, integralność i doctor.
   Dopiero po sukcesie można otworzyć JSS. Daemon nie uruchamia się automatycznie.

## Obsługa istniejącej kopii

- **Wznów lub dodaj składniki** korzysta z osobnej kopii instalatora w dokładnie tej samej wersji.
  Wybierz poprzedni folder docelowy. Zachowywane są już zweryfikowane profile. Pobranie
  przerwane przed utworzeniem środowiska można powtórzyć. Niekompletne .venv bez
  zgodnych znaczników wymaga naprawy. Po alercie ochrony nie ponawiaj operacji.
- **Naprawa** wymaga tego samego numeru wersji, **Aktualizacja** nowszego wydania.
  Wskaż poprzedni SYSTEM i nowy folder. Zachowaj starszą instalację do wycofania zmian.
  Wybierz ponownie ustawienia. Nie kopiujemy środowiska, baz ani sekretów ze starej wersji.
- **Sprawdź instalację** sprawdza rdzeń i JSS bez pobierania. W JSS kreator jest
  dostępny przez menu Plik → Instalacja i aktualizacja Jaźni.
- **Odinstaluj program** usuwa tylko niezmienione pliki programu z rozpoznanej kopii.
  Potrzebny jest oddzielny instalator tego samego wydania. Zachowujemy pliki użytkownika,
  historię, MEMORY, ustawienia, .venv, magazyn bibliotek i modele. Nie odzyskasz całego
  zajętego miejsca. Zmiana pliku programu wstrzymuje usuwanie przed pierwszym zapisem.
  Nie zamykamy procesów. Przed konserwacją zamknij JSS i upewnij się, że runtime nie działa.

## Diagnostyka hosta

Brak Instaluj.cmd w nowych wersjach jest zamierzony. Sprawdzenie samego hosta w PowerShell:

```powershell
$PSVersionTable.PSVersion
Get-ExecutionPolicy -List
Get-AuthenticodeSignature -LiteralPath .\setup.ps1 | Select-Object Status
```

Odmowa odczytu zasad, brak zaufania do wydawcy lub alert zabezpieczeń zatrzymują odbiór.
Podpis EXE nie nadaje podpisu skryptowi PowerShell. Na stanowisku wymagającym podpisanych
skryptów wydawca musi uwzględnić podpis źródła przed tworzeniem manifestu. Bez wyjątku w polityce.
W dopuszczonym środowisku testowym tryb setup.ps1 -Mode doctor -Json wykonuje diagnostykę,
a -Mode gui otwiera kreator. Na nowym komputerze oczekiwane są requires_setup i environment_ready=false.
Kreator szuka CPythona 3.12–3.14 x64 z Tk, venv, ensurepip i pip. Jawne wskazanie PYTHON lub
pythonLocation ma pierwszeństwo. Wyłącznie skrypt PowerShell może za zgodą zainstalować Pythona przez WinGet.

## Pierwsza rozmowa

1. W JSS sprawdź wymagane składniki, wybierz model i motyw, zatwierdź zapis.
   Opcjonalna brama MCP nie jest potrzebna do lokalnej rozmowy.
2. Na Pulpicie wybierz **Sprawdź Jaźń**. Jeśli usługa jest zatrzymana,
   otwórz **Sterowanie procesami**, zaznacz **Jaźń**, kliknij **Start**.
   Wróć na Pulpit i ponów kontrolę. Nie uruchamiaj drugiej instancji.
3. Kliknij **Sprawdź model**, następnie **Połącz i otwórz czat**.
   Odpowiedź testowa Ollamy potwierdza jedynie działanie API.
4. Jeśli wynik jest niepewny, wybierz **Wznów wynik**. Po potwierdzonej porażce
   **Zamknij nieudaną turę** zapisuje raport i nie ponawia wiadomości.
   W **Czacie lokalnym** wybierz **Raporty błędów rozmowy** i **Kopiuj opis**.
   Pełny plik w folderze raportów zawiera prywatne identyfikatory.
