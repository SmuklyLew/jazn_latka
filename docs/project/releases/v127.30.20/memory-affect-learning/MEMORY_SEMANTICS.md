# Jaźń — semantyka, retrieval i generacje

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

SHA-256 zabezpiecza integralność, nie znaczenie. LocalHash/BLAKE2b to baseline cech, nie pretrained semantic encoder. FTS5/BM25 korzysta z realnej treści. Dense embedding/graf to projekcje, nie dowód prawdy.
| Wariant | Kontrola |
|---|---|
| M-B0 | FTS/BM25, LocalHash osobno i obecny tryb |
| M-B1 | dense local provider, ten sam corpus |
| M-B2 | lexical+dense, rank fusion np. RRF |
| M-B3 | temporal/relational i rerank treści, bez afektu; freeze |
| M-B4 | afekt SHADOW, brak wpływu widocznego |
| M-B5 | odrębne zatwierdzone A/B M-B3 vs M-B4 |

Identyczny corpus, chunking, qrels, k, scope, context budget, seeds i holdout. RRF suma 1/(k0+rank), k0 na dev; nie sumować arbitralnie BM25 i cosine. Polskie fleksje/diakrytyki, negacja, parafraza bez wspólnych słów, tytuł i wariant, czas zdarzenia vs importu, korekta i duplikaty eksportów. Normalizacja indeksu nie modyfikuje L0; truncation jawna, exact offsets i pełna treść.
Manifest generacji: corpus/owner, source revision/digest, config/model/provider, dimension, counts, finite float, IDs/rowid, FTS integrity i validation. Budować staging z kompletem, validate/readback, reader pin, atomowa publikacja existing registry. Nie mieszać generacji. Failure → poprzednia generacja lub jawny uprawniony fallback/odmowa. Test awarii i concurrent reader.
Ollama /api/embed, EmbeddingGemma i alternatywy lokalne wyłącznie kandydaci; PL-MTEB, polski holdout, revision, licencja, wymiary, normalizacja, koszt i zasoby. Bez auto download. MemPalace porównać, nie instalować jako konkurencyjną MEMORY. EXP-04/05, EV-01/02, T-R02/19/20, T-D07–09.

## Korekta interpretacji M-B4/M-B5
M-B4 SHADOW to ocena kandydatów bez wpływu na odpowiedź lub stan. M-B3 vs M-B4 może porównać rankingi offline, nie dowodzi przyczynowego efektu aktywnego afektu. M-B5 jako A/B z bounded ACTIVE wymaga oddzielnej zgody, freeze i kontraktu one-pass; nie jest automatycznym przełączeniem. Licencje lokalnych embeddingów rozliczyć per konkretne wagi, nie według runtime Ollama. [LICENSE_REGISTER](LICENSE_REGISTER.md).
