# Memory domain documentation

Aktualne dokumenty architektoniczne i domenowe pamięci Jaźni.

## Current

- `MEMORY_RECOVERY_CURRENT.md` — bieżąca linia recovery/wake/L1-L3;
- `MEMORY_REBUILD_V16_ARCHITECTURE.md` — modularna architektura v16+;
- `REBUILD_MEMORY_APP.md` / `REBUILD_MEMORY_APP_UI.md` — aplikacja i Studio;
- `MEMORY_REBUILD.md` / `MEMORY_REBUILD_SETTINGS.md` — operator i ustawienia;
- `CHATGPT_EXPORT_MEMORY_IMPORT.md` / `HTML_MEMORY_INGEST.md` — ingress źródeł;
- `MEMORY_REBUILD_TEST00_RECALL.md` — source fidelity i Recall baseline;
- `VERIFIED_MEMORY_RESTORE.md` — zweryfikowana ścieżka restore;
- `MEMORY_RECOVERY_WAKE_STATE.md` — recovery/wake-state i granice L1/L2/L3;
- `MEMORY_RESTORE.md` — bieżąca zgodność nazwy starego operatora.

Aktywne kontrakty operatorskie, których stabilna ścieżka jest testowana przez repo, znajdują się w `../tools/`, w szczególności `MEMORY_SQLITE_TEST_04.md` i `PRIVATE_MEMORY_VALIDATION.md`.

Jawnie historyczne audyty, stare Stage4 i noty PR validation są w `../archive/tools/memory-rebuild/`.

## Propozycje rozwojowe (nie są dowodem odbioru)

- [Plan aktualizacji Studia Pamięci v1.1](MEMORY_REBUILD_STUDIO_UPDATE_PLAN.md) — pełna odbudowa MEMORY, źródła, Recall/Recollection/Reminiscence, afekt i skojarzenia; 14 etapów i 89 scenariuszy, w tym 12 dla PDF. MRS-P00 PARTIAL. Kandydat PDF w izolowanym TEST, integracja BLOCKED. Nie zmienia istniejącego DAG ani bramek CP7/A1–A7. Punkt wznowienia i ograniczenia w sekcji 22.4 planu. Powiązane propozycje: [konsolidacja #487](https://github.com/SmuklyLew/jazn_latka/pull/487) i [ciągłość #488](https://github.com/SmuklyLew/jazn_latka/pull/488).
- [Kontrakt wersjonowania SYSTEM/MEM](MEMORY_STUDIO_VERSIONING_CONTRACT.md) — decyzja operatora 2026-12-12, dwie osie rozwoju, integracja i 14 dodatkowych testów wersjonowania; implementacja NOT_RUN/BLOCKED.
