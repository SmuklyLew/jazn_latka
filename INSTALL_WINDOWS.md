# Jaźń na Windows x64

**Wydanie testowe 87.7. Odbiór Windows wstrzymany.** W wersji 87.4 Avast zgłosił
IDP.Generic. Zablokowany plik Instaluj.cmd wycofano. Nie przywracaj go, nie wyłączaj
ochrony i nie wprowadzaj wyjątków. Nie kontynuuj instalacji po alercie.
Potrzebna jest analiza dostawcy i odbiór w izolowanym środowisku Windows.
Podpis wydawcy nie jest potwierdzony. Zgodność z manifestem nie zastępuje analizy.

## Jak rozpoznać etap błędu

Brak `Instaluj.cmd` od wersji 87.5 jest zamierzony. Nie kopiuj tego pliku z poprzedniego wydania.
Jeśli PowerShell nie rozpoznaje tej nazwy, instalator jeszcze się nie uruchomił.

Do sprawdzenia samego hosta użyj w katalogu klonu poniższych poleceń odczytu.
Wykonaj je w tej samej powłoce, która zwróciła błąd. Windows PowerShell i PowerShell 7
mogą działać w różnych warunkach. Nie wysyłaj pełnych logów zawierających dane prywatne.

```powershell
$PSVersionTable.PSVersion
Get-ExecutionPolicy -List
Get-AuthenticodeSignature -LiteralPath .\setup.ps1 | Select-Object Status
git status --short --branch
git rev-parse HEAD
```

Odmowa odczytu zasad, brak zaufania do wydawcy lub alert ochrony zatrzymują odbiór.
Skontaktuj się z administratorem lub dostawcą ochrony. Nie obniżaj ustawień zabezpieczeń.
Sam status podpisu nie dowodzi przyczyny odmowy.

## Zasady odbioru po wyjaśnieniu alertu

Wyłącznie w zaufanej, dopuszczonej do testów kopii na odizolowanym Windows:
etap diagnostyczny to `setup.ps1` z parametrami `-Mode doctor -Json`.
Po udanym sprawdzeniu hosta tryb kreatora to `-Mode gui` tego samego skryptu.
Nie uruchamiaj go w razie blokady. `ok` w raporcie oznacza ukończenie diagnostyki.
Na czystej kopii oczekiwane są `requires_setup` i `environment_ready=false`.
Przycisk **Sprawdź źródło** pokazuje wykryte moduły i stan znaczników bez pobierania.
Pełna kontrola wymaga trybu **Test** po instalacji.

Dokumentacja producentów:
[zasady PowerShell](https://learn.microsoft.com/powershell/module/microsoft.powershell.security/get-executionpolicy),
[podpisy](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_signing),
[rejestr Pythona](https://peps.python.org/pep-0514/),
[bezpieczne instalacje pip](https://pip.pypa.io/en/stable/topics/secure-installs/).


Kreator wymaga zaufanego wydania w krótkiej ścieżce z prawem zapisu.
Nie uruchamiaj kodu bezpośrednio w ZIP. Przed rozpakowaniem sprawdź sumę wydania
u wydawcy. Wewnętrzny manifest wykrywa różnice względem paczki, sam nie uwierzytelnia autora.

1. Kreator szuka CPythona 3.14, 3.13 lub 3.12 x64 z Tk, venv, ensurepip i pip. Możesz wskazać konkretny python.exe
   przez PYTHON. Drugim jawnym wyborem jest katalog `pythonLocation` (np. z actions/setup-python). Błędne wskazanie przerywa operację. Przy automatycznym wyszukiwaniu bez interpretera pojawi się pytanie o instalację 3.14 przez WinGet.
   Jeżeli PowerShell odmówi wykonania skryptu, przerwij operację. Nie zmieniaj polityki PowerShell.
2. Przy pierwszej instalacji pozostaw pole poprzedniego SYSTEMU puste.
   Wybierz internet albo folder zweryfikowanego zestawu wheelhouse dla wybranych profili,
   systemu i wersji Pythona. Core i JSS są wymagane. TPA, MCP i polski NLP są opcjonalne.
   MCP wymaga późniejszej konfiguracji uwierzytelniania. Profile instalują biblioteki.
3. Opcjonalnie wpisz model lokalny wraz z tagiem, np. qwen3:4b. W trybie online samodzielny
   instalator może użyć WinGet (Ollama.Ollama) i pobrać model. Poczekaj na uruchomienie aplikacji
   Ollama. Jeżeli API nie odpowiada, użyj menu Start lub Usług JSS i ponów operację.
   W JSS dostępne jest użycie istniejącej Ollamy. [Instalator producenta](https://ollama.com/download/windows)
   jest dostępny również bez WinGet. Kreator zapisuje model po udanej generacji.
4. Opcjonalnie wskaż oddzielny folder z kompletną, zaufaną paczką MEMORY i manifestem.
   Dołączenie korzysta z run.py memory-attach z kontrolą CRC. Nie wskazuj samej bazy.
   Puste pole pomija dołączenie. Nie oznacza to potwierdzenia ciągłości pamięci.
5. Sprawdź operacje i potwierdź. Po kontroli zależności, próbie okna JSS, host-preflight
   i run.py doctor wybierz **Uruchom JSS**. Daemon nie startuje automatycznie.
   Po ręcznym uruchomieniu w Usługach ponów tryb Test, aby sprawdzić także stan live.

### Wznowienie i granice odzyskiwania

W trybie online najpierw powstaje Core z JSS. Każde rozszerzenie wymaga osobnego
sprawdzonego zestawu obejmującego poprzednie profile. Po błędzie transportu lub
rozwiązania zależności dodatku kreator może sprawdzić następny dodatek, ale nie
potwierdzi całej instalacji. Błąd integralności, ochrony lub zapisu przerywa operację.
Powtórne uruchomienie zachowuje gotowe profile i ponownie weryfikuje zestawy zgodne
z kontraktem. Nie gwarantuje wznowienia częściowo przesłanego pliku od ostatniego bajtu.
Tryb offline używa jednego kompletu. Niepełne środowisko bez znaczników pozostaje
zablokowane. Wymaga przeglądu i osobnego, sprawdzonego wydania.
Przy braku packaging pobieranie natywne wymaga dokładnie wersji 26.4 z przypiętą
sumą SHA-256. Zmiana tej wersji wymaga aktualizacji i ponownej weryfikacji.
Źródła w [PyPI](https://pypi.org/pypi/packaging/26.4/json),
[pip](https://pip.pypa.io/en/stable/topics/secure-installs/) i
[Avast](https://support.avast.com/article/use-antivirus-quarantine/).

## Konserwacja

- **Plik → Instalacja i aktualizacja Jaźni** otwiera kreator z JSS. Po zmianie ustawień
  uruchom JSS ponownie. Nie wykonuj instalacji przy działającym runtime.
- **Instalacja** dodaje brakujące profile do poprawnego .venv bez wymuszania aktualizacji.
- **Naprawa** wymaga czystego wydania tej samej wersji. **Aktualizacja** wymaga
  uruchomienia kreatora z nowszego wydania. W obu trybach wskaż poprzedni katalog
  zawierający run.py i czytelny PACKAGE_INTEGRITY_MANIFEST.json. Kreator tworzy obok
  nowy katalog, sprawdza jego pliki i buduje nowe .venv w docelowym miejscu.
  Nie przenosi starego środowiska, ustawień, sekretów ani baz. Wybierz ponownie profile,
  model i opcjonalną paczkę MEMORY. Jeżeli stary manifest jest nieczytelny, wybierz
  Instalację w osobnym czystym katalogu. Zachowaj stary katalog.
- Przełączenie polega na otwarciu nowego JSS po udanym teście. Aby wrócić, zamknij nowe JSS
  i otwórz poprzednie po upewnieniu się, że nie działa drugi runtime. Nie uruchamiaj dwóch
  instancji na jednej pamięci. Przy błędzie zachowaj niekompletny folder do diagnostyki.
  Wycofanie nie odinstalowuje wspólnych programów Windows ani pobranych modeli.
- Tryb **Test** nie instaluje pakietów. Wyłącz sieć w kreatorze, wyczyść pola katalogów
  i zaznacz profile do sprawdzenia. Diagnostyka techniczna w katalogu instalacji
  jest dostępna przez `.\.venv\Scripts\python.exe -X utf8 run.py doctor --json`.
