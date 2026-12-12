# Jaźń — MRS: source fidelity, odbudowa i snapshot

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Źródło szczegółowe: [MRS](https://github.com/SmuklyLew/jazn_latka/blob/03849efab1d8d0aac45d588bb11860ff4acd1983/docs/memory/MEMORY_REBUILD_STUDIO_UPDATE_PLAN.md) §4–8, §13–18. Istniejący Python-first tools/rebuild_memory.py, nie drugi importer.
| Warstwa | Kontrakt |
|---|---|
| Katalog | source ID, format, role, owner, wersja, timestamp lub jawny brak, rozmiar, SHA-256, coverage i status |
| Kwalifikacja | read-only, safe paths/CRC, limity, reparse/traversal/collisions, brak automatycznego wykonywania danych |
| Graf | ID, parent/children, alternatywne gałęzie, content parts, visibility, daty, autor, załączniki lub jawne braki |
| L0 | pełny tekst i wersje, missing/null/empty różne, exact dedup z zachowaniem provenance; nie last-wins |
| Projekcje | odtwarzalne z L0, generacje, locator i hash, nie jedyny magazyn treści |
| Raport | declared/qualified/imported/rejected, per-format i per-class, graph, logical digests, RAM/dysk |

Test00 katalog/union i niezależny oracle, Test01 roundtrip/lineage/FK/idempotencja, Test02 projection/FTS i generacje, Test03 dwa izolowane A/B i logiczne porównanie (jawne nondeterminism), Test04 FTS/BM25 baseline z osobnym retrieval/answer/live/private, Final spójny nieaktywny snapshot i readback; nie attach. Każdy format i duży rekord wymaga własnego dowodu.
Preflight osobno archive+staging+mirror+WAL+index+snapshot+rollback, RAM najdłuższego rekordu, limity/temp. Historyczny szacunek 3× +512 MiB dotyczy Test00 mirror, nie całego procesu. Streaming, bounded batch, cancel, locks/ENOSPC. Checkpoint po durable batch/stage z manifest hash, source ID, cursor, schema, parser/config/SHA, owner. Zmiana źródła → rekwalifikacja; arbitrary mid-record resume niepotwierdzone. Nie usuwać oryginałów. Testy T-S01–22, T-D01–12 oraz pełny Test00–Final.
