# Jaźń — kanoniczny Silnik Emocji v2

**Status:** DOCS_CANDIDATE / PROPOSED / IMPLEMENTATION NOT_RUN. **Data:** 2026-12-12. Bez nowego numeru SYSTEMU. Podporządkowane obowiązującemu wydaniu, bez zmiany DAG, klas SYS i zgód. [Punkt wejścia](README.md).

[Właściciel planu](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/plans/AFFECT_ENGINE_CONVERGENCE_PLAN.md) — pełne 977 linii. E0–E3, M0/A4, M1, M2/A5, M3/A6, M4/A7 i v16.6 acceptance, inne namespace niż A1–A7 wydania. Historyczne v0.1/v0.2 zachować, nie drugi state.
## Kontrakty
- EmotionEngine (planowana fasada core latka_jazn/affect/), AffectiveStateIntegrator (jedyny estimator), AffectiveStateV2 (jedyny durable output), FeelingRepresentation (read-only derived). canonical_affect_source_count == 1 po cutover.
- EvidenceRef: ID, source_class, locator, support_kind/score, reasons; support != probability of truth. AffectiveStimulus: schema/id, turn/trace, timestamp, kind, source class, digest, semantic/intent tags, evidence; nie utożsamiać emocji rozmówcy z self-state.
- Pre-memory AppraisalV2: novelty, pleasantness, goal relevance/conduciveness, identity, familiarity, expectedness, certainty, controllability, closeness, loss/threat/boundary risk, salience, memory_probe_need, correction/conflict/prediction error. Maski, support i przyczyna. Nie dodawać retrieval-derived resonance.
- Integrator: deterministyczne przejście, finite/clamp, explicit clock/dt, baseline, uncertainty, time sensitivity, version i TransitionTrace. Proposed != committed. Nie wymyślać przeżyć offline.
- SelfState/Homeostasis/Salience/Feeling i AffectMixer jako bounded consumers/realizer według planu; brak drugiego globalnego EventBus, truth/authority pozostają niezależne.

## Dynamika i trwałość
Propozycja MRS: baseline+(old-baseline)*exp(-dt/tau), następnie bounded_delta; tau dodatnie i finite. Nie gotowa konfiguracja v2. Uzgodnić legacy scales, brak vs zero, clock skew, restart, future timestamp; nie stały mnożnik per heartbeat bez dt. Accepted commit wiąże state/trace/episode z request/epoch. Abort/timeout/resume nie powodują powtórnej mutacji, recovery czyta durable status.
## Odbiór
E0 inventory bez zmiany widocznej; E1 typed SHADOW po NLP PL; E2 dynamics/persistence/replay; E3 cutover+ablation; M0 linkage bez rerank, M1 frozen Recall, M2 SHADOW, M3 A/B, M4 one-pass/OFF; acceptance po pełnym gate. Testy T-A01–21, EXP-01/02/03/05/06/11/12, EV-06/08/13, pełne §22–27 v2. Nie deklarować fenomenalnych uczuć na podstawie tekstu, telemetry ani stanu modelowanego.
