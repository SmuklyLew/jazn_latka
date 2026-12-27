# Jaźń na Windows x64

Uruchom **Instaluj.cmd** w rozpakowanym, zaufanym wydaniu w krótkiej ścieżce z prawem zapisu.
Nie uruchamiaj kodu bezpośrednio w ZIP. Przed rozpakowaniem sprawdź sumę wydania
u wydawcy. Wewnętrzny manifest wykrywa różnice względem paczki, sam nie uwierzytelnia autora.

1. Kreator szuka CPythona 3.14, 3.13 lub 3.12 x64 z Tk. Możesz wskazać konkretny python.exe
   przez PYTHON. Bez interpretera pojawi się pytanie o instalację 3.14 przez WinGet.
   Jeśli skrypty PowerShell są zablokowane, zainstaluj [Python x64 z Tk](https://www.python.org/downloads/windows/)
   i z katalogu SYSTEM uruchom polecenie poniżej z właściwą ścieżką. Nie zmieniaj polityki PowerShell.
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

```powershell
& 'C:\ścieżka\do\python.exe' -E -s -X utf8 -m tools.jazn_installer
```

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
