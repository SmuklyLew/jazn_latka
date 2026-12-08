# Zakres i wymagania systemowe v127.30.20 — rewizja 2

**Uzupełnienie 2026-12-08:** zatwierdzony niezależny workflow dokumentacji opisano w [CONSOLIDATION_STATUS.md](CONSOLIDATION_STATUS.md). Nie zmienia klas M/O/E/D, wymaganych bramek ani release. SYS-02 M pozostaje otwarty co do J-012: historyczny remote-only oraz bieżący hybrid/adaptive runbook nie są tożsame; wymagana decyzja operatora i live proof. SYS-14 O i SYS-13 M pozostają wg decyzji 2026-12-02. Nie traktować .90 jako wydania 127.30.20.

Stan: PLAN / RELEASE_BLOCKED. Nie jest to deklaracja działającego runtime. Baza kodu .74, SHA 1bde4846a25535b35806568a9fc6ff5d71eec867; punkt rewizji dokumentacji 353e45d3811f6aa0f8302f314505afb5a65c2f47. Operator zaakceptował dopracowanie dokumentacji; nie jest to zgoda na instalację, zmianę danych, płatne API, produkcję ani odroczenie wymagania.

## Klasy zakresu
M = obowiązkowe dla pełnego v127.30.20; O = opcjonalna capability, musi uczciwie raportować brak; E = eksperyment, nie produkcyjna funkcja; D = świadomie odroczone dopiero po odrębnej udokumentowanej zgodzie operatora; U = nierozstrzygnięte (blokuje T00-E). Nie zmieniać M na O/D dla zielonego CI. D nie usuwa wymagania historycznego. CP7 to kandydat stabilizacji, nie wydanie v127.30.20.

| ID | Klasa | Wymaganie i granica | Gate |
|---|---|---|---|
| SYS-01 | M | Jeden niezależny persistent daemon, main-first; klient, model i transport nie są właścicielem lifecycle; brak modelu nie zatrzymuje rdzenia. | CP5-A, ST05-CLOSE, CP7, A7 |
| SYS-02 | M | Autoryzowany ingress, remote-only ordinary ChatGPT, jawny operator_recovery, bez obowiązkowego płatnego API. | CP5-A, Stage09/10, CP7, A7 |
| SYS-03 | M | Jedna przyjęta wiadomość, stabilny session, unikatowy request/turn, właściwy trace i instance, exact accepted final, bez replayu. | CP5-C, Stage03/04/11, CP7, A7 |
| SYS-04 | M | Trwałość, atomowość, niezależne authority/epoch MEMORY, recovery wszystkich mutatorów, brak utraty oryginalnej treści. | CP5-B, ST05-CLOSE, Stage08, CP7, A7 |
| SYS-05 | M | Private context single-owner, least privilege, auth per effect, izolacja TPA, brak automatycznego transferu danych. | CP5-A/B, Stage09/11, CP7, A7 |
| SYS-06 | M | Własna pamięć tekstowa/semantyczna/czasowa/relacyjna, źródła, korekty, niepewność, poprawa recall zmierzona na polskich i mieszanych danych. | A3, A7 |
| SYS-07 | M | Język i reasoning z mierzalną poprawnością; rozdzielenie faktu, wniosku, autora, podmiotu i niepewności. | Stage06, A4, A7 |
| SYS-08 | M | Funkcjonalne mechanizmy cognitive/affect/reflection/learning/rest, trwałość i mierzalny wpływ, bez twierdzeń o świadomości fenomenalnej. | A5, A7 |
| SYS-09 | M | Kontrolowana autonomia niezależnego daemona: cel, harmonogram, uprawnienia, skutki, restart i bezpieczne przerwanie. | A5, A7 |
| SYS-10 | M | Operacyjna tożsamość i continuity po restarcie i zmianie modelu; autorytatywne MEMORY i lineage, nie styl. | Stage04/05, CP5-C, A5, A7 |
| SYS-11 | M | Parity wszystkich 12 Studios i TPA, trwałe dowody; canonical CLI/services, real Windows GUI, brak usunięcia legacy bez parity. | Stage11, A6, A7 |
| SYS-12 | M | Pełna inwentaryzacja aktywnego kodu, kontrakty, integracja, skalowalność, negatywne testy, wydanie i odwracalna migracja. | CP6/7, A1/2/7 |
| SYS-13 | M | Zgodność voice evidence, consent, lineage i uczciwe raportowanie host voice/native voice. | CP5-C, A7 |
| SYS-14 | O | Natywne STT/TTS/realtime audio opcjonalne, decyzja operatora 2026-12-02. Brak uczciwie raportowany; jeśli włączone, wymagane bezpieczeństwo, consent, lineage i rzeczywiste testy native audio. SYS-13 pozostaje M. Nie usuwać istniejących ścieżek z powodu klasy O. | T00-E, A7 (conditional native) |
| SYS-15 | O | Memory cloud, zewnętrzny niezależny anchor i opcjonalne transporty/providery zgodnie z kontraktem; core nie wymaga tych usług. Jeżeli włączone, pełny zakres bezpieczeństwa obowiązkowy. | CP5-B, Stage09, A7 |
| SYS-16 | E | BDH/MemPalace, zmiany modeli/uczenie wag; najpierw stabilizacja, licencje, lokalne koszty, porównanie i osobna decyzja. Nie jest wymogiem zakupu, pobierania lub treningu. | po CP7; decyzja przed integracją |

Brak prywatnej MEMORY nie blokuje core w profilu optional, ale blokuje wymagany autobiograficzny odbiór D/Test04. Brak sprzętu/modelu/host capability blokuje właściwy odbiór; nie przenosić PASS z mocka. Nie utożsamiać niezależności lifecycle i stanu od LLM z wykonywaniem wszystkich zadań językowych bez modelu. Pełny odbiór wymaga wszystkich M i rozstrzygniętych U, historycznych obowiązków oraz A7; publikacja/merge/deployment osobno autoryzowane.

Źródła wymagań: [oryginalny plan §1–9](inherited/v127.30.10/IMPLEMENTATION_PLAN.md), [audyt red.1](audits/AUDYT_TECHNICZNY_I_ARCHITEKTONICZNY_SYSTEMU_JAZN.red.1.md), [INHERITED_REQUIREMENTS.md](INHERITED_REQUIREMENTS.md). Zob. [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md), [CAPABILITY_EVALUATION.md](CAPABILITY_EVALUATION.md), [AUTONOMY_CONTRACT.md](AUTONOMY_CONTRACT.md).

## Decyzja operatorska 2026-12-02

[Zapis decyzji](T00_OPERATOR_DECISIONS_20261202.md): SYS-14 O, SYS-13 M, pozostałe klasy niezmienione; żadnego U ani nowego D. Zakres zaakceptowany, formalny T00-C nadal BLOCKED przez T00-B. Brak dodatkowych uprawnień.
