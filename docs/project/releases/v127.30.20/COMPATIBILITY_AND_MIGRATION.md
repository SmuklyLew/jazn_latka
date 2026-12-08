# Kompatybilność, migracja i rollback

**Uzupełnienie 2026-12-08:** oddzielny merge docs/* nie jest migracją runtime, MEMORY, kontraktów deployment ani zmianą wersji. Przed dystrybucją rozliczyć ewentualny wpływ docs na manifest statycznego pakietu kanonicznymi narzędziami. J-012 pozostaje otwarty (historyczny remote-only vs aktualny hybrid/adaptive); brak zgody na zmianę polityki hosta w tym PR. Zob. [CONSOLIDATION_STATUS](CONSOLIDATION_STATUS.md).

SYS-04/10/12. Dokument wymaga planu, nie uprawnia do migracji produkcji. Przed zmianą schema/config/protocol: inwentaryzacja aktualnych formatów, canonical readers/writers, version/manifest/provenance, feature gates i zależności; rozdziel SYSTEM, MEMORY, operator state, runtime workspace, .settings i prywatne .settings_local. Zidentyfikować formaty legacy, current, forward-unknown; unknown nie interpretować jako poprawne. Każda migracja ma dry-run z syntetycznymi danymi, backup/restore test, lock order/authority i decyzję operatora.

| Obszar | Kryterium kompatybilności / rollback |
|---|---|
| SYSTEM | czysty checkout, canonical metadata sync, zgodność version/startup/deploy/test catalog; audytowany revert i nowe CI, brak ręcznej edycji manifestu |
| MEMORY | osobna verified kopia/snapshot, integrity_check + foreign_key_check, provenance real bytes, niezależny registry poza restore roots; rollback nie cofa witness/epoch i nie powtarza niepewnego COMMIT |
| Indeksy | po zmianie modelu/revision/dimension/treści kompletna generacja; stary czytelnik nie miesza danych; walidacja przed publish; brak bezpiecznej generacji = degraded/blocked |
| Accepted turns | zachowanie oryginalnej lineage i tekstu, weryfikacja historycznego schematu, brak rehash dla wymuszenia PASS |
| MCP | wersja protokołu i scope jawne; legacy nie obniża auth; aplikacyjny session/request niezależny od transportu |
| Ustawienia | A/B/C dependency policy, selected venv; .settings/local resolver bez przenoszenia sekretów; host remote-only zmiana jawnie autoryzowana |
| Studios | legacy pozostaje do pełnej parity, shared service, eksport/import i cancel/recovery; rollback nie usuwa evidence |
| Autonomia | pause/disable, trwałe cele i reservations; restart bez duplikacji; zgody nie rozszerzają się automatycznie po migracji |

Macierz: stary format→nowy, nowy→odmowa starego jeśli brak forward compatibility, ponowne uruchomienie tej samej migracji, awaria przed/po granicy, uszkodzony backup, obcy owner, brak miejsca, niekompletna generacja, niezgodny manifest, cleanup. Utrata zasilania wymaga odrębnego dowodu od process kill; Windows/POSIX różne gwarancje fsync. Nie uruchamiać na prywatnej MEMORY ani active daemon bez odrębnego okna maintenance i zgody. Zachować downgrade compatibility tam, gdzie jest kontrakt; brak bezpiecznego downgrade opisuje blokadę, nie próbę wymuszenia. R06/R08/R09/R10; zob. SECURITY_AND_AUTHORITY i ADR-002.
