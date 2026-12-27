# Jaźń na Windows x64 • 87.8

**Wersja testowa. Dystrybucja wstrzymana.** Avast zgłosił IDP.Generic dla
Instaluj.cmd z wydania 87.4. Plik został wycofany. Pozostaw go w kwarantannie.
Po alercie zatrzymaj instalację. Nie zmieniaj zasad ochrony ani wykonywania skryptów.
Przed odbiorem potrzebne są analiza dostawcy, zaufany wydawca i izolowany Windows.

## Pierwsze uruchomienie po dopuszczeniu wydania

1. Wybierz **Nowa instalacja**. Sprawdź system, procesor, pamięć, grafikę i Pythona.
   Odczyt sprzętu jest orientacyjny. Brak danych o grafice nie wyklucza instalacji.
2. **Zalecana** obejmuje Jaźń i JSS. **Niestandardowa** dodaje wybór testów,
   MCP i polskiego NLP oraz kompletnego zestawu bibliotek offline. MCP wymaga
   osobnej konfiguracji uwierzytelniania. Instalator nie wystawia serwera w sieci.
3. Wybierz miejsce. Domyślnie program proponuje nowy folder Jazn w lokalnym
   katalogu aplikacji użytkownika. Można wskazać inny dysk i zmienić nazwę.
   Katalog nadrzędny musi istnieć. Źródło i poprzednie kopie zostają oddzielne.
   Wymagana przestrzeń na zależności i modele zależy od wybranej konfiguracji.
4. Wybierz lokalny model z listy albo wpisz nazwę z tagiem. Puste pole pomija ten krok.
   W trybie online samodzielny kreator może za zgodą zainstalować Ollamę przez WinGet
   i pobrać model. W JSS użyj zainstalowanej Ollamy. Zapis ustawień wymaga próby generacji.
5. Możesz dołączyć sprawdzoną paczkę MEMORY. Wskaż folder zawierający manifest i wszystkie
   części. Bez paczki prywatna baza nie jest tworzona. Pamięć można dołączyć później.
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
pythonLocation ma pierwszeństwo. Bez Pythona może za zgodą użyć WinGet.

## Dla wydawcy

Na czystej, sprawdzonej rewizji polecenie `python -m tools.jazn_windows_release <nowy-katalog-bezwzględny>`
przygotowuje katalog payload i projekt Jazn.iss dla Inno Setup 6. Wybierz krótki, prywatny katalog
poza repozytorium. Podstawą są wyłącznie statyczne pliki manifestu. Sprawdź katalog przed kompilacją.
Po dopuszczeniu źródeł skompiluj projekt kompilatorem ISCC z narzędziem podpisującym JaznPublisher
skonfigurowanym przez wydawcę. Zweryfikuj wynik poleceniem `signtool verify /pa /v <plik.exe>`.
Projekt wymaga testu na czystym Windows. Tymczasowe źródło służy wyłącznie kreatorowi.
Za utrzymanie kopii docelowej odpowiada kreator, a nie deinstalator tymczasowego źródła.

Źródła: [Microsoft](https://learn.microsoft.com/windows/win32/uxguide/win-wizards),
[PowerShell](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_signing),
[Inno Setup](https://jrsoftware.org/inno-setup/documentation/topic_setup_signtool.htm),
[PEP 514](https://peps.python.org/pep-0514/), [pip](https://pip.pypa.io/en/stable/topics/secure-installs/),
[Avast](https://support.avast.com/article/use-antivirus-quarantine/).
