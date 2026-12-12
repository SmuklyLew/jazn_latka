# Jaźń — Memory, Affect & Learning — pakiet koordynacyjny

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

## Cel i nadrzędność
Wspólny program MRS, MEMORY, semantyki, przypominania, skojarzeń, Emotion Engine, poznania i trenowalnych komponentów. Standard dokumentacyjny v127.30.20, nie osobne wydanie SYSTEMU ani alternatywny runtime. Oś MEM pozostaje osobno zatwierdzonym kontraktem. Pełne źródła zachowane w oryginalnych ścieżkach i blobach; pakiet jest ich operacyjną koordynacją, nie zastępuje wymagań.
MASTER `5adef1d6e3c911f9ccd0bf884b32c0364c866481`; DEV `09426375c3a8005193bfa910990134fa7c7f65e9` (.87); MEM `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24`. Lokalny .90 `16d0ba44dd3cfb5049913e4024c3eb1b6929d937` z raportów operatora, niepotwierdzony tutaj w lokalnym worktree. CP10 PENDING, RELEASE_BLOCKED. Nadrzędny [plan](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/IMPLEMENTATION_PLAN.md), [DAG](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/GATE_DEPENDENCIES.md), [zakres](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/RELEASE_SCOPE.md) i [ciągłość](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/DEVELOPMENT_CONTINUITY.md) pozostają wiążące. Na bazie MASTER katalog parent release i DEVELOPMENT_CONTINUITY jeszcze nie istnieją; przypięte linki celowo prowadzą do DEV do czasu rozliczenia #487/#488. Nie traktować nowego katalogu jako dowodu publikacji całego parent release.

## Mapa pakietu
| Dokument | Funkcja |
|---|---|
| [RELEASE_SCOPE](RELEASE_SCOPE.md), [INHERITED_REQUIREMENTS](INHERITED_REQUIREMENTS.md) | Zakres i źródłowe zobowiązania |
| [IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md), [GATE_DEPENDENCIES](GATE_DEPENDENCIES.md) | Etapy, produkty i warunki |
| [ARCHITECTURE_AUDIT](ARCHITECTURE_AUDIT.md), [ARCHITECTURE_DECISIONS](ARCHITECTURE_DECISIONS.md) | Stan, konflikty i decyzje |
| [MEMORY_REBUILD](MEMORY_REBUILD.md), [MEMORY_VERSIONING](MEMORY_VERSIONING.md) | Odbudowa, schemat, SYSTEM/MEM |
| [MEMORY_SEMANTICS](MEMORY_SEMANTICS.md), [MEMORY_ASSOCIATIONS](MEMORY_ASSOCIATIONS.md) | Indeksy, recall, rekonstrukcja |
| [EMOTION_ENGINE](EMOTION_ENGINE.md), [EMOTIONAL_MEMORY](EMOTIONAL_MEMORY.md) | Stan, appraisal, dynamika, rezonans |
| [COGNITION](COGNITION.md), [REST_REPLAY_DREAM](REST_REPLAY_DREAM.md) | Poznanie i konsolidacja |
| [LEARNING_AND_PLASTICITY](LEARNING_AND_PLASTICITY.md), [DATASET_AND_TRAINING](DATASET_AND_TRAINING.md) | BDH, trening, walidacja |
| [CAPABILITY_EVALUATION](CAPABILITY_EVALUATION.md), [ACCEPTANCE_MATRIX](ACCEPTANCE_MATRIX.md), [REQUIREMENTS_TRACEABILITY](REQUIREMENTS_TRACEABILITY.md) | Metryki, 105 źródłowych ID i mapowanie |
| [SECURITY_AND_AUTHORITY](SECURITY_AND_AUTHORITY.md), [COMPATIBILITY_AND_MIGRATION](COMPATIBILITY_AND_MIGRATION.md), [STUDIO_PARITY](STUDIO_PARITY.md) | Bezpieczeństwo, migracja, UI |
| [RESEARCH_SOURCES](RESEARCH_SOURCES.md) | Literatura i źródła |
| [IMPLEMENTATION_PROGRESS](IMPLEMENTATION_PROGRESS.md), [EVIDENCE_MANIFEST](EVIDENCE_MANIFEST.json), [DEFECT_REGISTER](DEFECT_REGISTER.md), [FINAL_REPORT](FINAL_REPORT.md) | Rejestr pomocniczy, dowody i odbiór |
| [SOURCE_INVENTORY](SOURCE_INVENTORY.json), [CONTINUATION](CONTINUATION.md) | Pochodzenie, handoff i kontynuacja |

Przed pracą: aktualny ref, AGENTS, właściwy parent plan, rejestr i checkpoint. Pierwszy dopuszczony gate, nie cała lista. Przy każdym istotnym etapie aktualizować kanoniczne rejestry aktywnej gałęzi wykonawczej. Ta gałąź nie daje zgody na import, trening, aktywację, testy prywatne ani merge.

## Aktualizacja koordynacyjna 2026-12-12
Obowiązkowy punkt wznowienia obu ścieżek: [SYSTEM_MEM_SYNC.md](SYSTEM_MEM_SYNC.md), [AUDIT_REPORT_20261212.md](AUDIT_REPORT_20261212.md). SYSTEM i MEM nadal na .87, MRS-P00 PARTIAL, integracja .88–.90 bez potwierdzenia; brak zgody na rozpoczęcie nowych funkcji. Zapis na aktywnych gałęziach pozostaje PENDING, do wykonania zgodnie z ochroną CP10 i kontraktem ciągłości. Nie mylić kandydata docs z formalnym checkpointem.

## Audyt spójności — 2026-12-12
[Raport](REQUIREMENTS_CONSISTENCY_AUDIT.md), [graf](REQUIREMENT_RELATIONS.json): 65 par w obydwu kierunkach, 105 planowanych indywidualnych mapowań. Odbiór całości, T00 i executable binding otwarte.

## Audyt literatury i licencji — 2026-12-12
[Audyt literatury](LITERATURE_AUDIT.md), [inwentarz bibliografii](LITERATURE_INVENTORY.json), [licencje](LICENSE_REGISTER.md). 41 rekordów publikacji, 16 technicznych, 22 rekordy praw; nie pełne teksty, replikacja ani clearance. Bez autoryzacji pobierania lub treningu.
