# Jaźń — uczenie, BDH, MemPalace i plastyczność

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

Zapis rekordu, zmiana indeksu, adaptacja stanu podczas inferencji, trening parametrów i continual learning są różnymi operacjami. Pretrained LLM nie jest dowodem własnego treningu Jaźni.
| Hipoteza | Baseline / falsyfikacja |
|---|---|
| H-A1 mały appraisal model | reguły i frozen encoder; brak przyrostu PL lub gorsza abstention/podmiot |
| H-MEM dense/hybrid | FTS/LocalHash; wzrost recall bez QA/source fidelity nie wystarcza |
| H-BDH plastyczna asocjacja | stały encoder, zwykła pamięć asocjacyjna; brak przewagi/niestabilność |
| H-PLAST uczony modulator | brak plastyczności, stały modulator, zwykły replay i random control; forgetting, leak, koszt |

BDH preprint autorów raportuje konkurencyjność z GPT-2 w wybranych zadaniach przy skali 10M–1B, nie autobiografię ani trwałe uczenie między sesjami. MemPalace: oddzielić retrieval Recall@k od QA; niezależny preprint Dey/Viradecha przypisuje dużą część wyniku zachowaniu tekstu i embeddingom, nie metaforze przestrzennej. Porównać na tym samym corpus/filtrze/chunking/k; ablation. Differentiable Plasticity i Backpropamine badają uczenie plastyczności i modulacji; inspiracje, nie kod do skopiowania.
Własny uproszczony model kontrolny, nie implementacja BDH:
```text
H_next = clip(lambda(dt)*H + eta*m*outer(x,y), -Hmax, Hmax)
W_effective = W_base + alpha*H
```
W_base frozen w teście inferencji; H ograniczony, jawny reset, owner/session, decay, finite, bez prawa zapisu do MEMORY. Nauka eta/alpha/modulatora osobnym artefaktem. Porównać P0 no plasticity, P1 fixed modulation, P2 replay, P3 learned modulation i ablation afektu.
Continual learning: zadania T1…Tn, macierz a[i,j] po każdym etapie; BWT średnia a[n,j]-a[j,j] dla j<n; forgetting średnia max historycznej jakości na j minus jakość po n. Ujednolicić kierunek, kilka seedów, per task i koszt. Frozen holdout, no replay vs replay/balanced/learned; brak przecieku, kontrola resetu i dryfu. LoRA/QLoRA dopiero osobno po pomiarze konkretnej karty, zależności i licencji; nie gwarantować lokalnej wykonalności. SYS-16 E, P13 i EXP-07/08/13; nie krytyczna zależność startu.

## Rozdzielenie metod od kodu i wag
BDH/MemPalace kod MIT-style/MIT nie przesądza praw danych i wag; kod referencyjny Differentiable Plasticity oraz Backpropamine ma warunki non-commercial. Badanie metod i niezależna implementacja po audycie oraz osobnej zgodzie; nie importować kodu. [Rejestr](LICENSE_REGISTER.md) i [audyt literatury](LITERATURE_AUDIT.md). Wyniki RL/plastyczności/adapterów nie dowodzą zdolności autobiograficznych, świadomości ani dostępności sprzętowej konkretnego modelu.
