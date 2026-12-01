# JSS — migracja i odbiór funkcjonalny

Źródło: [STUDIO_MIGRATION.md](https://github.com/SmuklyLew/jazn_latka/blob/1bde4846a25535b35806568a9fc6ff5d71eec867/tools/jazn_run_studio/STUDIO_MIGRATION.md). Stan dokumentowany 0 pełnych, 10 częściowych, 2 nierozpoczęte. Nie jest to świeży pomiar GUI. Zachować legacy, kanoniczne usługi i wszystkie operacje.
| Studio | Pozostały zakres / gate |
|---|---|
| System | update workflow, cognition audit, ustawienia, rollback |
| Start | pełny task/service catalog, ownership, ustawienia, logs |
| Configuration | wszystkie ścieżki, dialogi i validation, CAS, preview/restore, unsaved draft, błędy i keyboard/DPI |
| Memory | źródła, import/selected, DB/provenance, affect/candidates, protocol, prywatne guards |
| Memory Rebuild | plan, status/progress, source picker, dialogs i cancel/resume |
| Test | expectation editor, filter/select, history/results, cancellation, JUnit i real evidence |
| Package Generator | plan, split/join, verify, settings, progress/cancel |
| Dependency | inventory, lock, offline verify, consent/install progress |
| Python Runtime | interpreter/bundle, verified selection, offline capability |
| Version Rebuild | read-only plus edycja, diff, backup, CAS, canonical sync i rollback |
| Chat Import/Export | dedykowany Qt, source review, import/export consent, validation, search |
| Memory Restore | dedykowany Qt, scan/plan/compare/restore, checkpoints, review/approval/recovery |

A6: dla każdej operacji mapowanie legacy action→Qt action→ta sama usługa; pozytywne i negatywne scenariusze, takie same ustawienia i skutki w syntetycznych danych, keyboard/DPI/offscreen oraz rzeczywiste okno Windows (layout clipping, fonty, accessibility, scale). Nie przypisywać offscreen testowi fizycznego renderingu. CLI forms i launcher legacy nie oznaczają GUI parity. Zmiany restore/private operations wymagają autoryzacji i obowiązujących fences, nie dublować logiki w GUI.
TPA: przed uruchomieniem niezmienny manifest wszystkich 22 przypadków zakresu, rzeczywiste izolowane procesy, selected interpreter, report TXT/JSON/JUnit i canonical RunStore/evidence. Rozdziel wynik regresji od full_gate. Każdy scenario ma SHA, environment, source, operator review i evidence hash; NOT_RUN/SKIP/BLOCKED widoczne. Nie zmieniać statusów ręcznie. Testy awarii zapisu, interrupted recovery, symlink/hardlink, zły PID i foreign daemon, brak dostępu do prywatnej MEMORY.

## Rewizja 2 — dowód parity
Dla każdej operacji legacy przypisać unikalny STU-case ID, źródłowy action/service symbol, odpowiadający Qt action, required scope, input/expected effect, negatywny case, screenshot tylko jako dodatkowy dowód renderingu, JUnit/JSON/TXT i actual OS. Zmiana layout lub pozytywny offscreen nie zalicza OR-F05/08. Wymagane 12/12 pełnych macierzy oraz brak utraty historycznych operacji; denominator zamrożony przed odbiorem. CP7 odbiera stabilizację, A6 parity, A7 powtarza rzeczywisty odbiór finalnego SHA. EV-12 i SYS-11 w rejestrze. Prywatne operacje nadal wymagają osobnej zgody.
