# Jaźń — SYSTEM/MEM, schemat i build identity

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

[Kontrakt źródłowy](https://github.com/SmuklyLew/jazn_latka/blob/03849efab1d8d0aac45d588bb11860ff4acd1983/docs/memory/MEMORY_STUDIO_VERSIONING_CONTRACT.md) — decyzja 2026-12-12. MEM-0.1, MEM-0.2…; final MEM-F-1.0 dopiero po pełnym zakresie MRS, właściwych dowodach i operatorze. Nie jest PASS CP7/A7.
| Pole | Semantyka |
|---|---|
| PACKAGE_VERSION | istniejący numeryczny SYSTEM, patch według AGENTS |
| MEM version/status/label | odrębna projekcja; legacy bez wartości = not recorded |
| Schema | niezależny identyfikator kompatybilności |
| Build identity | SYSTEM + MEM + SHA + contracts + schema + manifest digest |
| Dystrybucja | PEP440/setuptools, unikalny artefakt; lokalny suffix tylko hipoteza |

Audyt version.py/version_contract/version_number/slug/pyproject, audit, startup/deployment/MCP, JSS/MRS/Monitor, katalog testów, ZIP/wheel/EXE/cache/checkpoint/snapshot i legacy. Nie przydzielać .91, nie dopisywać literalnego .MEM do PACKAGE_VERSION, nie stosować liberalnego fallbacku tożsamości. MEM gałąź `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24` zsynchronizować dopiero po uzgodnieniu .88–.90. W obu kierunkach diff, preservation, pełna walidacja docelowego SHA, zgoda. MEM-V01–14, [PyPA](https://packaging.python.org/en/latest/specifications/version-specifiers/). Format dystrybucji, schema migration i registry wymagają późniejszej decyzji. F nie promować przy otwartym obowiązkowym gate.
