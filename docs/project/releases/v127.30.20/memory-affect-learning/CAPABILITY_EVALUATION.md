# Jaźń — metryki, baseline i ablation

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Nadrzędny [EV-01–13/NLG-V](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/CAPABILITY_EVALUATION.md) nadal obowiązuje. Progi i minimalny efekt pre-register po baseline i przed tuningiem; nie zmieniać zatwierdzonych.
| Obszar | Metryki | Oracle |
|---|---|---|
| Source fidelity | declared/qualified/imported, exact text/byte/graph/source | niezależny parser/fixture, roundtrip, konflikty |
| Retrieval | Recall@k z qrels, MRR, nDCG, exact source, temporal/correction accuracy | M-B0–B3; osobno QA |
| Autobiografia | false recall, wrong subject, abstention precision/recall, correct locator | LongMemEval jako wzorzec, PL synthetic, private Test04 po zgodzie |
| Spontaneous/sensory | relevance, false activation, suppression, correct modality | actual cue vs opis/no-source |
| Appraisal | F1, masked MAE, paraphrase stability, negation/subject, OOD | reguły vs model, frozen contrast pairs |
| Dynamika | max delta, replay determinism, time invariance, restore, trace | fake clock, crash, rejected/duplicate |
| Efekt | OFF/SHADOW/AB/ACTIVE ablation, bounded causal effect | stały model i dane, nie tylko styl |
| Trening | holdout, retention matrix, BWT/forgetting, error distribution | no training/replay vs learned, seeds |
| Zasoby | p50/95/99, peak RSS/VRAM/dysk, throughput, cold/warm, soak | rzeczywiste pomiary |
| Integracja | idempotence, exact accepted lineage, recovery, GUI parity | TPA/JUnit, actual Windows i Linux |

Twarde kryteria na zamrożonych zestawach: zero potwierdzonych cross-owner leak, synthetic→autobiographic claim, nieautoryzowanych zapisów i logicznych duplikatów po resume; 100% cytowanych source locatorów zgodnych w kontrolnym zbiorze; SQLite integrity_check ok, foreign_key_check bez naruszeń, właściwy FTS integrity-check. Wymagane binding i terminal text w pełnej macierzy. Nie uogólniać poza N/fixture/platformę. Non-inferiority lub pre-registered minimalny przyrost, paired CI gdy zasadne, per-stratum. KEEP po safety, jakości, kosztach i autoryzacji; REVISE przy braku dowodu; REJECT/OFF przy naruszeniu. Brak dowodu NOT_RUN/UNKNOWN/BLOCKED.
