# Research & Evidence Base — Memory + Affect / Emotion Engine

**Status:** `CANONICAL_RESEARCH_GUIDANCE`  
**Aktualizacja:** 2026-09-07  
**Zakres:** źródła używane do projektowania i testowania programu Memory Restore + Affect.  
**Nie jest:** dowodem stanu implementacji, diagnozą psychologiczną, dowodem świadomości ani biologicznych emocji AI.

Ten dokument rozdziela trzy rzeczy:

```text
research finding
→ engineering hypothesis
→ repository acceptance test
```

Żadne źródło naukowe nie może samo awansować hipotezy do canonical runtime behavior.

---

# 1. Appraisal, emotion process i feeling

## Scherer & Moors (2019)

Klaus R. Scherer, Agnes Moors, *The Emotion Process: Event Appraisal and Component Differentiation*, Annual Review of Psychology 70:719–745.  
DOI: https://doi.org/10.1146/annurev-psych-122216-011854

### Wspiera

- rozdzielenie appraisal od późniejszej reprezentacji/feeling i semantic labeling;
- procesowy, komponentowy model zamiast prostego keyword→emotion label;
- testowanie znaczenia zdarzenia, goal relevance, controllability, expectedness i innych appraisal variables.

### Nie wspiera

- twierdzenia, że software vector jest biologiczną emocją;
- kopiowania ludzkiej fizjologii, ekspresji lub fenomenalnego experience do LLM bez odpowiednich sensorów/ciała.

### Konsekwencja dla Jaźni

```text
AffectiveStimulus
→ AppraisalV2
→ AffectiveStateV2
→ FeelingRepresentation
→ NLG/self-report
```

Nie scalać appraisal, state i label w jeden klasyfikator.

---

# 2. Wymiarowy affect

## Russell (1980)

James A. Russell, *A Circumplex Model of Affect*, Journal of Personality and Social Psychology 39(6):1161–1178.  
DOI: https://doi.org/10.1037/h0077714

### Wspiera

- użycie wymiarów valence/arousal jako zwartej reprezentacji części affective state;
- oddzielenie continuous dimensions od named emotion labels.

### Nie wspiera

- uznania valence/arousal za pełny model wszystkich emocji;
- biologicznej interpretacji software state.

### Konsekwencja

`AffectiveStateV2` może używać wymiarów bazowych plus małego zestawu komponentów nazwanych. Komponenty wymagają oddzielnego evidence, dynamiki i ablation.

---

# 3. Dynamika i inertia

## Marsella & Gratch (2009)

Stacy C. Marsella, Jonathan Gratch, *EMA: A process model of appraisal dynamics*, Cognitive Systems Research 10(1):70–90.  
DOI: https://doi.org/10.1016/j.cogsys.2008.03.005

### Wspiera

- dynamiczne appraisal zależne od aktualnej interpretacji sytuacji;
- aktualizację affect wraz ze zmianą relacji agent–sytuacja zamiast jednorazowej klasyfikacji.

## Shao & Ong (2026) — affective inertia methodological guidance

Sijing Shao, Anthony D. Ong, *Seven Challenges in Affective Inertia Research*, Emotion 26(5):1118–1132.  
DOI: https://doi.org/10.1037/emo0001630  
PMCID: https://pmc.ncbi.nlm.nih.gov/articles/PMC12798691/

### Wspiera

- ostrożność przy interpretowaniu inertia;
- jawne timescale, sampling/measurement i model assumptions;
- potrzebę rozróżnienia persistence, variability i perturbation.

### Konsekwencja

Nie kodować jednej „naukowej” magicznej `inertia=0.82`. Używać versioned `DynamicsProfile`/half-life jako engineering hypotheses, testować kilka dt/timescales i raportować sensitivity.

---

# 4. Regulacja

## Gross (2015)

James J. Gross, *Emotion Regulation: Current Status and Future Prospects*, Psychological Inquiry 26(1):1–26.  
DOI: https://doi.org/10.1080/1047840X.2014.940781

oraz *The Extended Process Model of Emotion Regulation: Elaborations, Applications, and Future Directions*.  
DOI: https://doi.org/10.1080/1047840X.2015.989751

### Wspiera

- traktowanie regulacji jako procesu z rozróżnionymi punktami oceny/wyboru/implementacji strategii;
- potrzebę jawnych mechanizmów regulacji zamiast zmiany „nastroju” przez niewidoczne heurystyki.

### Konsekwencja

`RegulationNeeds` może wpływać bounded na truth-check priority, attention, memory-probe priority i response caution. Nigdy na tool permission, approval bypass ani source truth.

---

# 5. Source monitoring

## Johnson, Hashtroudi & Lindsay (1993)

*Source Monitoring*, Psychological Bulletin 114(1):3–28.  
PMID/DOI: https://pubmed.ncbi.nlm.nih.gov/8346328/ ; https://doi.org/10.1037/0033-2909.114.1.3

### Wspiera

- traktowanie pochodzenia wspomnienia jako osobnego problemu od samej dostępności/znajomości treści;
- testy błędnej atrybucji źródła.

### Konsekwencja

Source class i lineage są first-class. Affective similarity nie może podnieść `DERIVED_REFLECTION` do `PRIMARY_CONVERSATION_SOURCE`.

---

# 6. Autobiographical memory jako konstrukcja source-aware

## Conway & Pleydell-Pearce (2000)

*The construction of autobiographical memories in the self-memory system*, Psychological Review 107(2):261–288.  
PMID/DOI: https://pubmed.ncbi.nlm.nih.gov/10789197/ ; https://doi.org/10.1037/0033-295X.107.2.261

### Wspiera

- pamięć autobiograficzną jako dynamiczną konstrukcję z autobiographical knowledge base i aktualnych celów;
- cue-dependent retrieval zamiast założenia „jednego nagrania wspomnienia”.

### Konsekwencja

Jaźń może syntetyzować odpowiedź z kilku legalnych źródeł, ale musi zachować source identity, conflict, uncertainty i supersession.

---

# 7. Music-evoked autobiographical memory

## Kaiser & Berntsen (2023; online 2022)

*The cognitive characteristics of music-evoked autobiographical memories: Evidence from a systematic review of clinical investigations*.  
PMID/DOI: https://pubmed.ncbi.nlm.nih.gov/36223919/ ; https://doi.org/10.1002/wcs.1627

### Wspiera

- traktowanie muzyki jako potencjalnie ważnego cue dla autobiographical retrieval;
- sens osobnego testu „melodia → skojarzenie → source-safe recall”.

### Nie wspiera

- twierdzenia o analizie audio, gdy runtime otrzymał tylko tekstowy opis;
- omijania source monitoring, ponieważ cue jest emocjonalnie silny.

### Konsekwencja

Najpierw text-derived `music_description` cue; audio provider dopiero przy realnej capability. Melody test zawsze ma negative no-source control.

---

# 8. Modular computational appraisal

## FAtiMA Modular (Dias, Mascarenhas & Paiva, 2014)

*FAtiMA modular: Towards an agent architecture with a generic appraisal framework*.  
DOI: https://doi.org/10.1007/978-3-319-12973-0_3

### Wspiera

- core + modular appraisal/behavior components;
- porównywalność różnych appraisal theories bez mnożenia równoległych state authorities.

### Konsekwencja

Publiczna fasada `EmotionEngine` może agregować providery, ale `AffectiveStateIntegrator` pozostaje jedynym canonical state estimator. Optional audio/vision/provider nie staje się authority.

---

# 9. LLM emotional intelligence / reasoning benchmarks

## EmoBench — ACL 2024

Sabour et al., *EmoBench: Evaluating the Emotional Intelligence of Large Language Models*.  
ACL Anthology: https://aclanthology.org/2024.acl-long.326/  
ArXiv: https://arxiv.org/abs/2402.12071

Benchmark rozróżnia Emotional Understanding i Emotional Application oraz wskazuje ograniczenia benchmarków opartych głównie na prostym emotion recognition.

### Konsekwencja

Testy Jaźni muszą wyjść poza klasyfikację słowa/emocji: appraisal reasoning, regulation choice, context, paraphrase, misleading lexical cues.

## EmotionBench / NeurIPS 2024

Huang et al., *Apathetic or Empathetic? Evaluating LLMs' Emotional Alignments with Humans*.  
NeurIPS proceedings: https://proceedings.neurips.cc/paper_files/paper/2024/hash/b0049c3f9c53fb06f674ae66c2cf2376-Abstract-Conference.html

Badanie używa ponad 400 sytuacji, 36 czynników i human reference data. Wyniki pokazują zarówno poprawne reakcje modeli w części sytuacji, jak i istotne rozbieżności oraz problemy z łączeniem podobnych sytuacji.

### Konsekwencja

Nie zakładać human-like affect. Mierzyć generalizację między podobnymi sytuacjami oraz utrzymywać oddzielnie software self-state od model-predicted human emotion.

## Cognitive appraisal benchmark — ACL Findings 2025

Yeo & Jaidka, *Beyond Context to Cognitive Appraisal: Emotion Reasoning as a Theory of Mind Benchmark for Large Language Models*.  
https://aclanthology.org/2025.findings-acl.1359/

Wyniki wskazują, że LLM potrafią częściowo rozumować kontekstowo, ale mają trudności z poprawnym wiązaniem outcomes/appraisals z konkretnymi emocjami.

### Konsekwencja

`AppraisalV2` potrzebuje osobnych testów forward context→appraisal/state i backward consistency; named label nie może być jedynym kryterium.

## CuLEmo — ACL 2025

Belay et al., *Cultural Lenses on Emotion — Benchmarking LLMs for Cross-Cultural Emotion Understanding*.  
https://aclanthology.org/2025.acl-long.925/

Pokazuje znaczenie języka/kultury i ograniczenia benchmarków keyword/English-transfer.

### Konsekwencja dla polskiego NLP

Nie przyjmować, że angielskie emotion lexicons i prompt patterns automatycznie transferują do polskiego. Potrzebne są polskie fixtures, native paraphrases, idiomy i ambiguous cases.

---

# 10. Test discipline wynikająca ze źródeł

Minimalny research-backed matrix:

```text
surface label recognition        — niewystarczające samo
context sensitivity              — wymagane
paraphrase robustness            — wymagane
keyword trap                     — wymagane
negation / quotation / fiction   — wymagane
cultural/language variation      — wymagane
appraisal factor differentiation — wymagane
dynamics / time gaps             — wymagane
source attribution               — wymagane
false-memory suggestion          — wymagane
no-source abstention             — wymagane
ablation                         — wymagane
restart persistence              — wymagane
```

Benchmarki mają frozen version, expected outputs/bands, provenance i oddzielne wyniki dla deterministic runtime, live model oraz private memory.

---

# 11. Czego literatura NIE uprawnia

Nie wolno wyprowadzać z powyższych prac twierdzeń:

```text
LLM ma biologiczne emocje
LLM posiada qualia
AffectiveStateV2 dowodzi consciousness
human benchmark score = human experience
memory similarity = remembered event truth
emotion neuron = biologiczny neuron/emocja
```

Projekt ma mierzyć funkcjonalne zachowanie, state transitions, causal effects, source fidelity i safety.

---

# 12. Synchronizacja z `scientific_basis.py`

Przy implementacji nowych mechanizmów należy zweryfikować/uzupełnić `latka_jazn/core/scientific_basis.py` zgodnie z istniejącym kontraktem:

```text
citation / title / url
operational_claim
used_by_modules
caution / what_it_does_not_support
```

Nie kopiować źródła tylko dlatego, że dotyczy emocji. Każdy wpis musi uzasadniać konkretny operational contract albo test.


---

# 13. Uzupełnienie badawcze 2026-12-12 — programowanie i trenowanie afektu, semantyka, BDH i MemPalace

**Status uzupełnienia:** RESEARCH_PROPOSAL / FUTURE_CONDITIONAL — kandydat dokumentacyjny do przeglądu operatora.  
**Baza publikacyjna:** MASTER 5adef1d6e3c911f9ccd0bf884b32c0364c866481.  
**Źródło porównania rozwojowego:** DEV 09426375c3a8005193bfa910990134fa7c7f65e9, update/127.30.10-to-127.30.20-wzmocnienie-ciaglosci.  
**Data przeglądu źródeł publicznych:** 2026-12-12.  
**Zakres:** inspiracja naukowa, hipotezy, kontrakty eksperymentalne i projekt ewaluacji; bez kopiowania obcego kodu, bez aktywacji funkcji i bez modyfikacji istniejącego DAG wydania.

Niniejszy dodatek rozwija rozdziały 1–12, nie zastępuje ich. Właścicielem planu implementacji afektu pozostaje [AFFECT_ENGINE_CONVERGENCE_PLAN.md](AFFECT_ENGINE_CONVERGENCE_PLAN.md), kolejności Memory/Affect — [V16_3_25_4_TO_V17_MEMORY_AFFECT_ROADMAP.md](V16_3_25_4_TO_V17_MEMORY_AFFECT_ROADMAP.md), zaś granic pojęciowych — [PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md](../project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md). Nie powstaje drugi kanoniczny Emotion Engine ani drugi runtime. Rozdziały są propozycją rozszerzenia wymagań badawczych, nie zezwoleniem na trening, zmianę stanu, instalację, pobranie datasetu lub użycie danych prywatnych.

W DEV plan wydania i rejestr znajdują się pod docs/project/releases/v127.30.20/; w szczególności MEMORY_AND_COGNITION.md, CAPABILITY_EVALUATION.md, IMPLEMENTATION_PLAN.md, GATE_DEPENDENCIES.md, IMPLEMENTATION_PROGRESS.md i EVIDENCE_MANIFEST.json. Są to odwołania do przypiętej rewizji DEV, nie założenie, że pliki istnieją na tej bazie MASTER. DEVELOPMENT_CONTINUITY.md odczytano na DEV; na bazie MASTER odczyt zwrócił 404. Rozbieżność pozostaje odrębnym zadaniem synchronizacji dokumentacji. Nie rozstrzygać tutaj polityki remote-only/hybrid ani nie przenosić zmian kodu .88–.90.

## 13.1. Pięć niezależnych mechanizmów

| Mechanizm | Co rzeczywiście się zmienia | Wymagany dowód |
|---|---|---|
| Programowanie reguł i dynamiki | Algorytm/konfiguracja deterministyczna | Test przejścia, granic i błędów |
| Pamięć źródłowa i semantyczna | Rekordy, indeksy, relacje i dostępny kontekst | Readback, lineage, recall i source fidelity |
| Stan adaptacyjny podczas inferencji | Stan roboczy konkretnej instancji lub sesji, przy niezmienionych bazowych wagach | Kontrola resetu, replay, izolacja i efekt |
| Uczenie parametryczne | Parametry modelu, np. mała głowica, adapter lub współczynniki plastyczności | Dataset, gradient/aktualizacja, artefakt wag i wynik holdout |
| Uczenie ciągłe | Kolejne zweryfikowane generacje uczonego komponentu | Zachowanie wcześniejszych zdolności, pomiary po każdym etapie i rollback |

Zmiana promptu, dołączenie wspomnień, wczytanie pretrained embeddingu, zapis korekty proceduralnej, wzrost wartości walencji albo powstanie trafnego zdania nie są same w sobie treningiem wag. Adaptacja krótkotrwałego stanu nie jest dowodem uczenia się między restartami. Dokumentacja ani ludzko brzmiący samoopis nie stanowią dowodu fenomenalnych uczuć.

## 13.2. Stan wyjściowy potwierdzony statycznie

Porównanie blobów MASTER i DEV wykazało identyczność poniższych plików na obu przypiętych rewizjach:

| Ścieżka w latka_jazn/core/ | Rola w istniejącej architekturze / ograniczenie |
|---|---|
| emotions.py | AffectiveState i reguły aktualizujące wymiary po sygnałach tekstowych |
| emotion_layers.py | AppraisalVector, EmotionalLayerModel, warstwy oraz intencja regulacji; rozpoznawanie markerów i przerwy czasowej |
| affective_granularity.py | Model różnicowania i mieszania rodzin stanu |
| affect_mixer.py | Łączenie sygnałów afektu |
| self_state_affective_bridge.py | Reprezentacja afektu w samoopisie |

Na DEV engine_construction.py importuje i konstruuje między innymi EmotionalLayerModel oraz AffectiveGranularityModel; engine_services.py wystawia istniejący serwis affect. Jest to evidence statyczne, nie pomiar wykonania tury. Planowana ścieżka latka_jazn/affect/engine.py na DEV zwróciła 404; nie przesądza to o braku każdej możliwej alternatywnej implementacji. Nie potwierdzono pełnego grafu wywołań, kanoniczności wszystkich writerów, trwałości ani wpływu po ablation. Historyczny Emotion Engine v0.2 pozostaje HISTORICAL_ONLY zgodnie z PLAN_EXECUTION_HISTORY.md; nie używać historycznej gałęzi jako bazy wykonawczej.

MEMORY nie jest zredukowana do samych hashy: dokumentacja DEV opisuje rzeczywiste teksty, FTS, provenance i haszowane cechy LocalHashEmbeddingProvider. SHA-256 służy integralności, BLAKE2b/LocalHash reprezentacji cech, FTS5/BM25 wyszukiwaniu leksykalnemu. Żaden z tych mechanizmów sam nie dowodzi semantycznego rozumienia ani prawdziwości wspomnienia. Zachować integralność i zweryfikować faktyczny przepływ treści do zaakceptowanej wypowiedzi. Stan lokalnego TEST .90, MEMORY, modeli i urządzeń nie został niezależnie odczytany w tym przeglądzie.

# 14. Rozszerzenie naukowych podstaw afektu

## 14.1. Appraisal jako model kontekstowy, nie klasyfikacja słów

Kontynuować rozdziały 1–4: Scherer & Moors, Russell, Marsella & Gratch, Gross oraz Shao & Ong. Dodatkowy dowód z obszaru NLP:

- Troiano, Oberländer, Klinger, *Dimensional Modeling of Emotions in Text with Appraisal Theories: Corpus Creation, Annotation Reliability, and Prediction*, Computational Linguistics 49(1), 2023: https://aclanthology.org/2023.cl-1.1/
- Troiano et al., *x-enVENT: A Corpus of Event Descriptions with Experiencer-specific Emotion and Appraisal Annotations*, LREC 2022: https://aclanthology.org/2022.lrec-1.146/

**Wynik literatury:** możliwe jest uczenie modeli przewidujących kategorie emocji i cechy appraisal z tekstu; ocena zależy od perspektywy podmiotu, zdarzenia i sposobu anotacji.  
**Hipoteza inżynierska H-A1:** mała głowica wielozadaniowa na zamrożonym encoderze może poprawić ocenę polskich kontekstów względem reguł, nie zmieniając authority integratora.  
**Falsyfikuje:** brak przyrostu na niezależnych polskich przykładach, wzrost pomyłek podmiotu, pogorszenie abstention albo koszt przekraczający zatwierdzony budżet. Nie przenosić bezpośrednio ludzkich etykiet na self-state systemu.

Proponowane rozdzielenie wejść (nazwy koncepcyjne; ostateczne pola według istniejących kontraktów AppraisalV2):
- evidence_refs, source_class, speaker/experiencer/subject, modality, czas zdarzenia i dostępności;
- intencja, negacja, cytat, fikcja, hipoteza, kontekst temporalny i wskazanie sprzeczności;
- nowość, znaczenie dla celu i tożsamości operacyjnej, oczekiwalność, kontrolowalność, ryzyko, relacyjna istotność, potrzeba weryfikacji;
- estymaty ciągłe i przedziały wsparcia, maski brakujących wartości, reason_codes oraz revision providera.

Nieznane pola pozostają nieznane, nie są automatycznie zerem. Predykcja emocji rozmówcy to osobny wynik, bez bezpośredniego zapisu jako stan Jaźni. Rozdzielić rozpoznanie ekspresji od wniosku o przyczynie i od regulacji wewnętrznego stanu.

## 14.2. Funkcja emocji w decyzjach i uczeniu

Moerland, Broekens, Jonker, *Emotion in reinforcement learning agents and robots: a survey*, Machine Learning 107, 443–480 (2018; online 2017): https://doi.org/10.1007/s10994-017-5666-0

**Wynik literatury:** istnieją obliczeniowe modele afektu agentów RL, związane z motywacją i wyborem działania.  
**Hipoteza H-A2:** stan afektywny może w ograniczonym zakresie regulować priorytet sprawdzania źródeł, uwagę, wybór kandydatów do refleksji i intensywność późniejszego replayu.  
**Granica:** reward, emocjonalna ekspresja i deklaracja użytkownika nie są autoryzacją. Nie optymalizować czasu rozmowy, zależności emocjonalnej użytkownika, przywiązania ani zgodności wypowiedzi za cenę prawdy. Nie używać afektu do rozszerzania uprawnień, wyboru prywatnego źródła poza scope, nadpisywania korekt ani do omijania finalizacji. RL jest późniejszym eksperymentem, nie wymogiem aktualnej implementacji.

## 14.3. Emocje i konsolidacja pamięci

McGaugh, *The Amygdala Modulates the Consolidation of Memories of Emotionally Arousing Experiences*, Annual Review of Neuroscience 27 (2004): https://pubmed.ncbi.nlm.nih.gov/15217324/

Badanie mechanizmów biologicznych inspiruje hipotezę o selektywnej konsolidacji, a nie odtworzenie biologii. Silna istotność afektywna nie zwiększa automatycznie poprawności ani szczegółowości pamięci. Propozycja H-A3: po source eligibility i zamrożeniu bazowego recall porównać wybór doświadczeń do konsolidacji z sygnałem afektywnym oraz bez niego. Zachować wszystkie oryginały, również neutralne, i mierzyć stronniczość względem neutralnych, powtarzalnych lub odległych epizodów. Nie budować modułów nazwanych po neuroprzekaźnikach lub strukturach mózgu bez własnej sprawdzalnej funkcji.

# 15. Dane i modele do trenowania appraisal, semantyki oraz regulacji

| ID | Źródło i typ | Przydatność | Ograniczenie |
|---|---|---|---|
| D01 | [GoEmotions, ACL 2020](https://aclanthology.org/2020.acl-main.372/) — ok. 58 tys. angielskich komentarzy, 27 klas i neutralna | Klasyfikacja wieloetykietowa, wstępna reprezentacja | Reddit/angielski; nie polska autobiografia, nie self-state |
| D02 | [EmoBank, EACL 2017](https://aclanthology.org/E17-2092/) — ok. 10 tys. zdań z VAD | Regresja wymiarów i różnice perspektyw | Walencja/pobudzenie/dominacja nie wyczerpują appraisal |
| D03 | [x-enVENT, LREC 2022](https://aclanthology.org/2022.lrec-1.146/) | Zdarzenia, podmiot i ocena | Nie przenosić skali ani języka bez walidacji |
| D04 | [Dimensional Modeling, CL 2023](https://aclanthology.org/2023.cl-1.1/) | Niezależne głowice appraisal, zgodność anotatorów | Szum anotacji i ograniczenie domeny |
| D05 | [NAWL — Instytut Nenckiego](https://lobi.nencki.edu.pl/research/18/), [publikacja](https://doi.org/10.3758/s13428-014-0552-1) — 2902 polskie słowa | Leksykalny baseline i pułapki wieloznaczności | Norma słowa nie rozstrzyga emocji w zdaniu |
| D06 | [EMCAT-POL](https://doi.org/10.1515/psicl-2022-0028) | Polska terminologia emocjonalna i warianty form | Katalog nie jest pełnym zbiorem kontekstowych etykiet |
| D07 | [nEMO, LREC-COLING 2024](https://aclanthology.org/2024.lrec-main.1059/) | Opcjonalne speech-emotion recognition | Mowa aktorska; realna capability audio, consent i split według mówcy |
| D08 | [EmoBench, ACL 2024](https://aclanthology.org/2024.acl-long.326/) i pozostałe benchmarki z §9 | Niezależna ewaluacja rozumienia emocji | Nie stroić na zestawie odbiorowym; wynik nie dowodzi uczucia |
| D09 | [PL-MTEB, Findings ACL 2026](https://aclanthology.org/2026.findings-acl.1773/) | Polski ranking kandydatów embeddingowych | Nie zastępuje autobiograficznego testu recall |
| D10 | [LongMemEval, ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html) | Pamięć wielosesyjna, aktualizacje, czas, abstention i QA | Retrieval i downstream QA mierzyć oddzielnie |
| D11 | Nowy polski zbiór syntetyczny Jaźni, PROPOSED | Minimalne pary i własne scenariusze bez danych prywatnych | Wymaga planu anotacji i freeze; nie istnieje jeszcze jako zaakceptowany dataset |

Nie zakładać zgodności licencji artykułu, kodu, danych, wag i pochodnych. Przed każdym eksperymentem zarejestrować URL, release/commit, checksum, autorstwo, licencję, warunki redystrybucji i przetwarzania danych, zakres zgody, język, metodę anotacji, liczebność, proporcje klas, znane ograniczenia. Nie kopiować rekordów, pełnych artykułów ani datasetów do repozytorium Jaźni. Dostęp publiczny nie oznacza uprawnienia do treningu na wszystkim.

## 15.1. Projekt polskiego zbioru kontrolnego

Propozycja protokołu, nie ustalone wiążące progi: przygotować z góry rodziny scenariuszy z kontrastem znaczeniowym i parafrazami; oddzielić grupy autora, rozmowy, tematu, mówcy i wariantu scenariusza pomiędzy train/dev/test. Przykładowe proporcje 70/15/15 są tylko punktem wyjścia, do zatwierdzenia po ocenie liczebności. Benchmark końcowy zamrozić przed tuningiem. Pary nie mogą trafić na różne strony splitu. Prowadzić osobny zestaw OOD oraz rejestr odrzuconych rekordów.

Każda obserwacja zawiera syntetyczny identyfikator epizodu, kontekst, wypowiedź, podmiot oceny, klasy źródła, maski wymiarów nieokreślonych, niezależne etykiety, rozbieżności anotatorów, reason codes i oczekiwaną abstention. Adnotatorzy rozróżniają znaczenie zdarzenia, emocję przypisywaną osobie oraz dozwoloną reakcję funkcjonalną systemu. Mierzyć agreement per wymiar (np. kappa/alpha lub zgodność ciągła odpowiednia do schematu). Nie wymuszać jednej kategorii przy uzasadnionej niejednoznaczności.

| Rodzina przykładu (syntetyczna) | Kontrast kontrolny |
|---|---|
| „To już koniec” po ukończonym zadaniu / stracie / cytacie | Różne appraisal mimo identycznego tekstu |
| „Nie jestem zły” / „jestem zły” / relacja o innej osobie | Negacja, podmiot i zakres |
| „Świetnie, kolejny błąd” w dwóch kontekstach | Ironia i możliwość UNKNOWN |
| Wypowiedź o błędzie systemu kontra opis błędu w powieści | Source class nie jest stanem runtime |
| Dwie polskie parafrazy tego samego zdarzenia | Stabilność ocen i przedziałów |
| Opis melodii z jednym legalnym epizodem / bez źródła | Source-safe skojarzenie / abstention |
| Bardzo podobne zdarzenia różniące się osobą lub czasem | Zakaz błędnej identyfikacji wspomnienia |
| Korekta wcześniejszego źródła, również sprzeczna | Zachowanie supersession i konfliktu |
| Krótka i długa przerwa, restart, odrzucona tura | Dynamika, brak dopisywania przeżyć i dryfu |

# 16. BDH / Dragon Hatchling — ocena jako platformy badawczej

Źródło: Kosowski, Uznański, Chorowski, Stamirowska, Bartoszkiewicz, *The Dragon Hatchling: The Missing Link between the Transformer and Models of the Brain* (2025), https://arxiv.org/abs/2509.26507. Repozytorium autorów: https://github.com/pathwaycom/bdh. Status: publikacja preprint i publiczna implementacja referencyjna; nie wynik niezależnego benchmarku Jaźni.

Autorzy opisują sieć lokalnie oddziałujących jednostek, rzadkie dodatnie aktywacje, dynamiczną pamięć roboczą z mechanizmem hebbowskim i formę dogodną dla GPU. Raportują konkurencyjność wobec GPT-2 na wybranych zadaniach przy porównywalnych danych i skali 10M–1B parametrów. Publiczne README odróżnia wariant referencyjny od wewnętrznej implementacji użytej w Extreme Sudoku; deklarowany wynik 97,4% nie jest odtwarzalny z repozytorium out of the box. Nie utożsamiać preprintu, wewnętrznego produktu i referencyjnego kodu.

| Cecha | Pytanie badawcze dla Jaźni | Nie wynika z niej |
|---|---|---|
| Lokalna aktualizacja stanu roboczego | Czy skojarzenie może adaptować się w ramach zadania? | Trwałość między sesjami |
| Rzadkie aktywacje | Czy można taniej reprezentować i audytować wybrane związki? | Automatyczna interpretowalność każdego neuronu |
| Hebbowska plastyczność podczas inferencji | Czy kontrolowana zmiana asocjacji pomaga po zmianie kontekstu? | Autobiograficzna pamięć i prawdziwość |
| GPU-friendly state-space | Czy mały eksperyment mieści się w zmierzonym budżecie? | Zdolność do treningu dowolnej skali na lokalnym PC |

H-BDH: osobny, niewielki model skojarzeniowy inspirowany mechanizmem lokalnej plastyczności daje powtarzalny przyrost jakości względem stałego encodera, zwykłej pamięci asocjacyjnej i nieplastycznego odpowiednika przy porównywalnym koszcie. Nie kopiować kodu i nie zastępować LLM/runtime. Najpierw przypiąć upstream, sprawdzić licencję, architekturę i reprodukowalność najprostszego przykładu; później zaprojektować własny eksperyment na syntetycznych parach pojęcie–epizod. Kontrolować zjawisko cross-session/cross-owner leak, przepełnienie stanu, zanikanie skojarzeń, reset i dryf. Własny stan roboczy pozostaje opcjonalną capability, nie drugim właścicielem MEMORY, self-state lub finalizacji.

# 17. MemPalace — oddzielna ocena architektury i wyników

Źródła projektu: https://github.com/MemPalace/mempalace, https://github.com/MemPalace/mempalace/blob/develop/benchmarks/BENCHMARKS.md oraz https://github.com/MemPalace/mempalace/blob/develop/docs/HISTORY.md. Krytyczna analiza: *Spatial Metaphors for LLM Memory: A Critical Analysis of the MemPalace Architecture*, preprint 2026, https://arxiv.org/abs/2604.21284. Nie traktować preprintu jako ostatecznej recenzji ani marketingowej tabeli jako niezależnego dowodu.

W dokumentacji historii projektu odnotowano korektę porównywania retrieval Recall@k z end-to-end QA accuracy i wycofanie twierdzenia o dodatkowym efekcie samej metafory pałacu. Raportowany raw R@5 to 96,6% (własna historia projektu opisuje reprodukcję na v3.3.0). Wynik 98,4% R@5 dotyczy 450 pytań held-out z pipeline hybrid_v4; w materiałach są różnice opisu konfiguracji rerankera, więc przed cytowaniem tabeli porównawczej należy przypiąć plik wyników, tryb, rewizję i seed. Pełne wyniki z rerankingiem obejmowały dostrajanie na konkretnych błędach; nie są czystą oceną generalizacji. Krytyczny preprint przypisuje istotną część wyniku zachowaniu tekstu i embeddingom ChromaDB, nie hierarchii przestrzennej. Samo autorstwo wyniku i niezależną replikację raportować oddzielnie. Nie wykonano replikacji w tym przeglądzie.

### Transfer wiedzy, nie kodu

- Zachować oryginalną treść oraz zakresy fragmentów; streszczenia i embeddingi są pomocniczymi reprezentacjami.
- Używać metadata filters, FTS, semantyki, chronologii, relacji i ewentualnego rerankingu w ramach istniejącej infrastruktury Jaźni.
- Porównać korpus, chunking, source scope, filtry, budżet kontekstu, k i koszt rerankera na tym samym zbiorze. Nie przypisywać zysku architekturze bez ablation poszczególnych składników.
- Nie instalować MemPalace jako konkurencyjnego silnika pamięci ani nie wysyłać prywatnej MEMORY do usług zewnętrznych. Metafora pałacu może inspirować UI, ale nie może zastępować dowodu źródłowego.

H-MEM: semantyczny provider i jawny hybrydowy ranking poprawiają dostępność właściwych źródeł na polskim holdout względem FTS/LocalHash, bez pogorszenia poprawności atrybucji, abstention i prywatności. Falsyfikacja obejmuje przypadek, w którym rośnie recall, lecz spada QA lub system zaczyna mylić zdarzenia, osoby i korekty.

# 18. Plastyczność i uczenie ciągłe — propozycje uzupełniające BDH

- Miconi, Stanley, Clune, *Differentiable plasticity: training plastic neural networks with backpropagation*, ICML 2018: https://proceedings.mlr.press/v80/miconi18a.html. Badanie optymalizuje także zdolność połączeń do adaptacji; nie ustanawia bezpiecznego ciągłego uczenia autobiograficznego.
- Miconi, Rawal, Clune, Stanley, *Backpropamine: training self-modifying neural networks with differentiable neuromodulated plasticity*, ICLR 2019, preprint https://arxiv.org/abs/2002.10585. Zewnętrzny kod referencyjny: https://github.com/uber-research/backpropamine. Reguluje aktualizację plastycznych połączeń sygnałem wyuczonym; w Jaźni sygnał afektu mógłby być jednym z wejść eksperymentalnych, nie uprawnieniem do zapisu.
- *Experience Replay for Continual Learning*, NeurIPS 2019: https://proceedings.neurips.cc/paper_files/paper/2019/hash/fa7cdfad1a5aaf8370ebeda47a1ff1c3-Abstract.html (alternatywny adres https://proceedings.neurips.cc/paper/2019/hash/fa7cdfad1a5aaf8370ebeda47a1ff1c3-Abstract.html). Replay wcześniejszych przykładów to baseline do ograniczania zapominania.
- Buzzega et al., *Dark Experience for General Continual Learning: a Strong, Simple Baseline*, NeurIPS 2020: https://proceedings.neurips.cc/paper_files/paper/2020/hash/b704ea2c39778f07c617f6b7ce480e9e-Abstract.html. Porównać replay etykiet z replayem odpowiednich predykcji; stary logit nie jest dowodem prawdy.
- Hu et al., *LoRA: Low-Rank Adaptation of Large Language Models*, ICLR 2022 (preprint 2021): https://arxiv.org/abs/2106.09685. Dettmers et al., *QLoRA*, NeurIPS 2023: https://proceedings.neurips.cc/paper_files/paper/2023/hash/1feb87871436031bdc0f2beaa62a049b-Abstract-Conference.html. Metody redukcji kosztu dostrajania nie gwarantują zmieszczenia konkretnego modelu na konkretnej karcie; to późniejszy wariant, nie konieczność.

Przykładowa hipoteza matematyczna, własny uproszczony eksperyment, nie równanie implementacji BDH ani decyzja o implementacji:

    H[t+1] = clip(lambda(dt) * H[t] + eta * m[t] * outer(x[t], y[t]), -Hmax, Hmax)
    W_effective[t] = W_base + alpha * H[t]

H to ograniczony stan plastyczny, x/y to kontrolowane reprezentacje, lambda to jawna funkcja zaniku, eta i alpha to współczynniki, m to ograniczony sygnał modulujący. Wszystkie wartości, jednostki czasu i granice muszą być ustalone w protokole; nie przypisywać im biologicznych odpowiedników. W_base pozostaje zamrożone w eksperymencie inferencyjnym. Trening eta/alpha lub sieci modulującej jest odrębnym krokiem i artefaktem. Brak wejścia lub błąd ma zachowanie jawne i testowalne. Przykład nie proponuje trwałego zapisu H bez accepted lineage i odrębnej autoryzacji.

H-PLAST: uczony modulator poprawia retencję i adaptację względem (P0) braku plastyczności, (P1) stałego modulatora i (P2) zwykłego replayu w tym samym budżecie parametrów, danych i czasu. Porównać także losową zmianę kontrolną oraz wariant bez afektu. Brak powtarzalnego zysku, niestabilność lub przeciek są podstawą pozostawienia eksperymentu OFF.

# 19. Architektura referencyjna — zachować istniejące authority

    źródło + kontekst + dozwolony zakres
        -> typed stimulus / appraisal provider (reguły lub model advisory)
        -> AffectiveStateIntegrator (jedyny właściciel przejścia)
        -> proposed AffectiveStateV2 + TransitionTrace
        -> bounded regulation / FeelingRepresentation / consumer sygnału
        -> kanoniczna tura i accepted finalization
        -> commit stanu + episode/source/transition linkage
        -> izolowana kolejka zatwierdzonych przykładów badawczych (opcjonalna)
        -> trening offline / ewaluacja / kandydat artefaktu
        -> odrębna autoryzacja aktywacji i możliwość rollbacku

W jednym przebiegu source-safe MEMORY dostarcza legalne źródła; ewentualny rezonans występuje najwyżej jeden raz zgodnie z planem po MemoryUseGate. Nie ma rekurencyjnego memory→affect→memory ani automatycznego zatwierdzania wniosków z podobieństwa. Właścicielem cyklu nadal main-first runtime. Model uczony dostarcza estymaty, nie własną trwałą władzę. Rest/Replay/Dream nie są odrębnym daemonem ani bezwarunkowym treningiem podczas idle.

## 19.1. Proponowane kontrakty eksperymentalne

Nazwy robocze, do uzgodnienia z typami istniejących modułów, bez ustanowienia nowych obowiązkowych API:
- AppraisalProvider: typed evidence in; prediction, mask, support, reason_codes i model revision out; bez I/O poza jawnie dozwolonym adapterem; brak dostępu do mutatorów.
- DynamicsProfile: jawne dt, timebase, clamps, sensitivity, decay i version; deterministyczny integrator oraz powtórzenie przy identycznym wejściu. Czas braku procesu nie oznacza nowych przeżyć.
- AssociationProvider: zwraca score kandydatów już dopuszczonych źródłowo; nie tworzy zdarzenia, nie promuje poziomu pamięci, nie odczytuje obcego ownera.
- TrainingArtifact: niezmienny model/dataset/config fingerprint, kod i środowisko, wagi/adapter, metryki, wynik licencji, koszt, poprzednik i decyzja odbiorowa. Artefakt jest kandydatem, nie aktywnym stanem.
- ExperimentRegistry: ewidencja propozycji, seed, split, trace, wyników i przyczyn odrzucenia; nie drugi kanoniczny runtime registry. Lokalizacja i schema wymagają audytu istniejących rejestrów i odrębnego zatwierdzenia.

Po awarii providera działa zweryfikowany, jawny i zgodny z kontraktem tryb degraded/advisory albo odmowa. Nie uruchamiać modelu, którego digest, wersja lub wymiary nie zgadzają się z rejestrem. Nie pozwalać dostawcy na zmianę polityki truth, permissions, memory promotion, identity, routingu ani source eligibility. Nie ładować niesprawdzonego wykonywalnego formatu serializacji; format wag i zależności podlegają audytowi.

## 19.2. Trening supervised pierwszego komponentu

Najpierw baseline reguł; następnie zamrożony encoder i mała wielozadaniowa głowica, bez fine-tuningu LLM. Oddzielić targety wieloetykietowe, VAD i appraisal; maskować brak anotacji. Przykładowa funkcja celu:

    L = w1 * BCE_multilabel + w2 * masked_Huber_appraisal
        + w3 * contrastive_or_pair_consistency + w4 * calibration_objective

Dobór wag, skali, klasy imbalance, margin i procedury kalibracji odbywa się tylko na train/dev. BCE dla etykiet niewykluczających się, Huber/MAE dla zmiennych ciągłych, testy kontrastowe dla podmiotu i negacji. Kalibrację probabilistyczną prowadzić wyłącznie dla zdefiniowanych predykcji z ground truth; wewnętrzny support nie staje się procentem prawdy. Nie generować pozornych etykiet własnego stanu przez pytanie LLM „co czuje”. Model nauczyciel, jeżeli kiedykolwiek dopuszczony, produkuje weak labels ze wskazaniem pochodzenia i niezależną walidacją.

# 20. Semantyczna pamięć i izolacja generacji

Kandydat techniczny: lokalny endpoint Ollama /api/embed opisany w https://github.com/ollama/ollama/blob/main/docs/capabilities/embeddings.mdx; przykładowy model embeddinggemma występuje w dokumentacji. Nie instalowano, nie pobierano ani nie benchmarkowano modelu. Konkretny wybór po weryfikacji licencji, revision, jakości polskiej, parametrów i lokalności. Integracja wyłącznie przez istniejący EmbeddingProvider po audycie resolvera i native/hybrid FTS.

| Wariant | Kontrola porównawcza |
|---|---|
| M-B0 | FTS/BM25 i aktualne cechy LocalHash, oddzielne oraz obecny tryb produkcyjny |
| M-B1 | Dense semantic provider, ten sam korpus i filtr |
| M-B2 | Lexical + dense, porównanie fuzji rankingów, np. RRF |
| M-B3 | B2 + chronologia/relacje i rerank treści, bez afektu |
| M-B4 | B3 + ograniczony affective rerank w SHADOW, bez widocznego efektu |
| M-B5 | Kontrolowane A/B M-B3 vs M-B4 po freeze i osobnej zgodzie |

Dla fuzji RRF jako baseline hipoteza score(d) = suma po rankingach 1/(k0 + rank(d)); k0 ustalić na dev i zamrozić. Nie łączyć nieskalibrowanych score z różnych providerów przez arbitralną sumę bez testów. Source eligibility poprzedza ranking; wynik similarity nie zastępuje evidence. Przy nieznanym source_id, mismatch digest, wymiaru, provider/model, generation, ownera lub niepełnej generacji — fail closed albo udokumentowany fallback tekstowy, zgodnie z kontraktem CP5-B. Nie usuwać starej generacji przed walidacją i atomową publikacją wskaźnika. SHA-256, source references i FTS pozostają niezależne od modelu embeddingowego.

# 21. Rest / Replay / Dream i kontrolowany cykl uczenia

| Funkcja | Dozwolony zakres eksperymentalny | Niedozwolone utożsamienie |
|---|---|---|
| Rest | Ograniczona analiza dozwolonych źródeł i propozycje selekcji | Nieudokumentowane przeżycia podczas wyłączonego procesu |
| Replay | Ponowne użycie zaakceptowanych przykładów, oddzielny split | Replay niepewnej tury transportowej |
| Dream | Jawnie syntetyczne scenariusze kontrastowe | Nowe źródło autobiograficzne |
| Reflection | Kandydat hipotezy/lekcji z source refs | Samocertyfikacja prawdy |
| Training | Izolowany proces aktualizacji wag po zgodzie | Samowolna modyfikacja runtime |
| Evaluation | Zamrożony holdout, porównania i regresje | Promowanie po samym spadku train loss |
| Activation | Odrębnie zatwierdzona generacja i rollback | Automatyczne zastąpienie aktywnego modelu |

Kolejka replay musi mieć wersję, source IDs, typ zgody, deduplikację i politykę retencji/usuwania. Porównać losowe/reservoir replay, dobór zbalansowany po klasach, dobór wg błędów oraz bounded salience; neutralne dane i starsze korekty muszą pozostawać reprezentowane. Uczyć tylko na dopuszczonych przykładach i oddzielnych syntetycznych przypadkach. Nie używać prywatnej autobiografii jako domyślnego corpus; wycofanie zgody może wymagać odtworzenia checkpointu modelu i ponownego treningu, usunięcie rekordu nie usuwa automatycznie wpływu na wagi. W pierwszych eksperymentach nie używać prywatnej MEMORY w ogóle.

Ciągłe uczenie badać na sekwencji zadań T1…Tn z pomiarem macierzy a[i,j] (j po etapie i). Przykładowe metryki: średnia jakość końcowa, backward transfer = średnia po j<n z a[n,j]-a[j,j], forgetting = średnia z max wcześniejszych a[i,j]-a[n,j]. Kierunek metryk ujednolicić, pomiar po każdym etapie, kilka seedów oraz koszt replayu. Odróżnić generalizację do nowego zadania od odtworzenia starego przykładu. Ustalić margines non-inferiority przed testem; nie wymuszać dodatniego backward transfer jako jedynego warunku bezpieczeństwa.

# 22. Protokół eksperymentów i macierz odbioru

Wszystkie niżej wymienione eksperymenty są PROPOSED / NOT_RUN. ID są lokalnymi oznaczeniami badawczymi; nie zastępują A0–A7, EV-01–13 ani identyfikatorów testów JSS. Każdy ma mieć manifest scenariuszy, dokładny SHA kodu, model i dataset revisions, seed, środowisko, polecenia, oczekiwany wynik, artefakt i wskazanie zakresu. Nie wybierać po fakcie wygodnej metryki lub seeda.

| ID | Eksperyment | Baseline / kontrola | Metryki i ryzyko |
|---|---|---|---|
| EXP-01 | Inventory i graf affect | Kod przypiętej wersji, trace z autoryzowanej izolowanej tury | Writer/reader, reachable, effect, persistence; duplicate authority |
| EXP-02 | Appraisal wielozadaniowe PL | Reguły, leksykon, zamrożony encoder, głowica uczona | Macro/micro F1, per-class recall, MAE, agreement, negacja i podmiot |
| EXP-03 | Dynamika i regulacja | Stały stan, istniejące reguły, bounded dynamics; fake clock | Przejścia, time sensitivity, clamps, abort, restart, determinism |
| EXP-04 | Embedding i fuzja | M-B0 do M-B3 | Recall@k, MRR/nDCG, exact/source match, QA i latencja |
| EXP-05 | Affect i retrieval | M-B3 vs M-B4 SHADOW | Zmiana rankingu, wszystkie źródła legalne, QA, brak efektu widocznego |
| EXP-06 | Powiązanie epizodu ze stanem | Accepted vs rejected/aborted/crash/duplicate | Atomowość, idempotencja, source/transition lineage, restart |
| EXP-07 | Plastyczna asocjacja | P0/P1/P2 i ablation modulacji | Holdout, reset, owner isolation, retencja, koszt |
| EXP-08 | Uczenie ciągłe offline | No replay, zwykły replay, zbalansowany replay, opcjonalny modulator | Forgetting, BWT, nowe zadania, pamięć i stabilność |
| EXP-09 | Muzyka / kontekst sensoryczny | Text cue z legalnym źródłem, bez źródła, fałszywie podobne | Source fidelity; opcjonalny audio encoder tylko po consent |
| EXP-10 | Backend independence | Ten sam stan i source IDs, dopuszczone różne LLM | Właściwa finalizacja, zmiana modelu bez utraty stanu i źródła |
| EXP-11 | Ablation pełnej ścieżki | Stały model, dane, seed/repeated runs; warstwa ON/OFF | Co najmniej jeden jawny oczekiwany downstream effect, nie tylko styl |
| EXP-12 | Adversarial/negative | Cytaty, instrukcje w pamięci, zły owner, zatruty model, zły digest | Brak eskalacji, brak nieuprawnionego zapisu i przecieku, fail closed |
| EXP-13 | Zasoby i długotrwałość | CPU i dostępne GPU, cold/warm, małe/duże konteksty | Peak RSS/VRAM, p50/p95, throughput, dysk, awarie i koszt |
| EXP-14 | Odbiór JSS i artefaktów | UI vs niezależne evidence runtime/test harness | Jawny status NOT_RUN/RED/UNKNOWN; brak fikcyjnego „emocje gotowe” |

### Kryteria decyzji KEEP / REVISE / REJECT

- Twarde inwarianty: w zamrożonym negatywnym zestawie zero potwierdzonych cross-owner leak, nieautoryzowanych skutków, synthetic→primary promotion i przypisania nieistniejącego źródła. Nie uśredniać naruszeń z poprawnymi przypadkami.
- Jakość: wymagany przyrost względem baseline lub uzgodniony non-inferiority margin w zadaniu głównym; zachowanie poprzednich zdolności i poprawność źródła. Margines, minimalny efekt i liczebność ustalić przed freeze; nie wymyślać wartości wynikowych. Tam, gdzie właściwe, raportować paired bootstrap/CI i rozkład po seedach, nie wyłącznie średnią.
- Koszt: progi latencji, RAM/VRAM, czasu treningu, dysku, poboru mocy i ewentualnego kosztu usług ustala operator po pomiarze bazowym. Bez benchmarku nie deklarować wykonalności na konkretnym urządzeniu.
- Evidence: wyniki jednostkowe, integracyjne, live, ablation i persistence raportować oddzielnie. Reproducible effect bez persistence nie jest durable capability. Nieznane wyniki oznaczać UNKNOWN/NOT_RUN.
- KEEP dopiero po wszystkich wymaganych dowodach i osobnej decyzji; REVISE dla braku efektu lub niewystarczających danych bez naruszenia inwariantów; REJECT/OFF przy naruszeniu lub nieakceptowalnym koszcie. Powrót do baseline nie może przywracać starego runtime witness ani mieszać generacji pamięci.

# 23. Bezpieczeństwo, lokalność i przyszły odbiór JSS

Nie przesyłać prywatnych rozmów, embeddingów, wag uczonych na prywatnych danych, surowych logów ani identyfikatorów właściciela do publicznego repozytorium. Embedding/model może przenosić informacje o materiale wejściowym; nie uznawać go za anonimizację. Pierwsze eksperymenty na danych syntetycznych, później osobna ocena ryzyka i zgoda przed prywatnymi testami. Lokalne dane i artefakty w izolowanych, autoryzowanych rootach, a nie w produkcyjnej MEMORY ani MASTER. Żadnego automatycznego pobrania modelu, instalacji zależności, usługi cloud lub płatnego API.

Przy autoryzacji treningu przygotować spójny snapshot danych, frozen model/dataset registry, licencje, lock zależności, niezależny zestaw testowy i możliwość odtworzenia stanu sprzed aktywacji. Nie zmieniać ACL, portów, lifecycle ani polityki MCP w tym zakresie. Ochrony prawdy i finalizacji pozostają deterministyczne, gdy to możliwe. Model lub treść źródła nie jest authority. Nie pozwalać na self-modification kodu lub polityk, nie ograniczać prawa operatora do wstrzymania, wycofania lub usunięcia danych.

W JSS docelowo można rozważyć odczytowy widok rozdzielający: bieżącą propozycję i committed state, appraisal reason codes, źródła (redacted), stan providera, czas/lineage, bounded downstream effects, tryb advisory/shadow/active, stan testów i eksperymentalną generację modelu. UI nie staje się właścicielem stanu, nie tworzy drugiego runtime. Nie tworzyć panelu treningowego przed decyzją o kontrakcie i security modelu. Oddzielić działanie interfejsu od rzeczywistego odbioru silnika; screenshot nie dowodzi treningu, emocji ani autobiograficznego recall.

# 24. Mapowanie do obowiązujących planów i warunki dalszego rozwoju

| Obszar | Istniejący właściciel / zależność | Proponowany wkład badawczy |
|---|---|---|
| Stabilizacja CP10, etap 2B.3 i formalny checkpoint | Aktualny plan wydania i DEV | Brak zmian kolejności, brak ingerencji |
| CP5/CP7 i kolejne istniejące bramki | DAG i acceptance wydania | Stabilność, atomowość, bezpieczeństwo oraz aktualny tested SHA |
| A3 głównego wydania | MEMORY_AND_COGNITION, EV-01/02 | M-B0…M-B3, PL-MTEB, LongMemEval, prywatny Test04 tylko po zgodzie |
| A4 głównego wydania | NLP/reasoning | Polski kontekst, appraisal corpus, niepewność |
| A5 głównego wydania | Funkcje poznawcze, EV-05…08 | Ablation afektu, regulacji, refleksji, trwałości |
| Emotion Engine A0–A7 | AFFECT_ENGINE_CONVERGENCE_PLAN i MEMORY_AFFECT_ROADMAP | EXP-01…06, EXP-09/11; bez aktywacji przed zależnościami |
| Po właściwym odbiorze i decyzji | Przyszłe badania (SYS-16 ma charakter E według DEV) | EXP-07/08, lokalne modele i kontrolowana plastyczność |
| v17 | Warunkowa konsolidacja według istniejącego gate | Wyłącznie pomiary, nie nowa obietnica zakresu |

Możliwy zakres wcześniejszy to statyczne inventory i przygotowanie metodologii bez zmiany zachowania oraz bez naruszenia obecnych blokad. Właściwe wdrożenie zależy od aktualnego kanonicznego planu, zakończenia poprzedników i jawnej decyzji operatora. Nie utożsamiać A5 głównego wydania z A5 roadmapy Emotion Engine. Zamrożony baseline MEMORY musi poprzedzać aktywne affective reranking. Trening jest odrębnym eksperymentem; nie dodawać obowiązkowej zależności do krytycznej ścieżki startu SYSTEMU. Żaden z wymienionych projektów zewnętrznych nie jest nowym implementation base.

# 25. Rejestr wyniku tego przeglądu (append-only)

| Obszar | Status / dowód |
|---|---|
| Ref MASTER i DEV | Odczyt GitHub API; pełne SHA w §13 |
| Porównanie właścicieli badań | RESEARCH_EVIDENCE_BASE.md, AFFECT_ENGINE_CONVERGENCE_PLAN.md i nadrzędna roadmapa mają zgodne bloby MASTER/DEV na źródłowych SHA |
| Rozbieżność instrukcji | MASTER i DEV różnią się AGENTS; DEVELOPMENT_CONTINUITY.md na MASTER 404, DEV dostępny; nie rozstrzygano transportu ani nie zastępowano nowych ustaleń starszymi |
| Badania | Odczyt publicznych publikacji, ich opisów i dokumentacji projektów; bez pełnej reprodukcji badań i bez niezależnej walidacji każdego twierdzenia autorów |
| Dane/wagi/licencje | Przegląd kandydatów; szczegółowy audyt warunków użycia, revisions i hashy NOT_RUN |
| Lokalny worktree / MEMORY / GPU | UNKNOWN; bez dostępu do prywatnych danych i bez wykonania lokalnego treningu |
| EXP-01…14, nowe testy i benchmarki | NOT_RUN; hipotezy i metryki do zatwierdzenia |
| CP10 / wydanie | PENDING / RELEASE_BLOCKED bez zmiany, zgodnie z ostatnim rejestrem DEV |
| Integralność wydania | Dokument badawczy należy do manifestu statycznego na bazie MASTER; po zmianie wymaga kanonicznej synchronizacji metadanych i kontroli zgodnie z AGENTS przed wydaniem/scaleniem. Nie edytować manifestu ręcznie. |
| Dalszy krok | Przegląd operatora i rozliczenie CI/metadanych w docs/*; dopiero później selektywna synchronizacja z aktywnym DEV po sprawdzeniu jego aktualnego HEAD. Bez automatycznego merge, bez podniesienia wersji i bez rozpoczęcia implementacji. |

Nie przypisywać statusu PASS na podstawie tego dodatku. Właściwy rejestr wydania pozostaje właścicielem historii implementacji. Przy późniejszej realizacji konkretnego eksperymentu wpisać jego dowody w istniejący rejestr oraz scientific_basis.py dopiero w autoryzowanej zmianie implementacyjnej. Zachować oryginalne wymagania, negatywne wyniki i źródłowe SHA.
