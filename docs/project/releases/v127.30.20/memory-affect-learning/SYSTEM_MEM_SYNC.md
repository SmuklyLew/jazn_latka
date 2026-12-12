# Jaźń — wspólny punkt synchronizacji SYSTEM / MEM / Memory, Affect & Learning

**2026-12-12 — DOCS CANDIDATE.** Nie jest formalnym checkpointem lokalnego DEV. Nie zmienia gate, wersji, zgód, routingu ani stanu runtime. [Punkt wejścia](README.md) · [Audyt](AUDIT_REPORT_20261212.md).

## 1. Stan zweryfikowany zdalnie i stan zgłoszony lokalnie

| Obszar | Stan | Dowód i granica |
|---|---|---|
| MASTER | `5adef1d6e3c911f9ccd0bf884b32c0364c866481` (.74 wg rejestru DEV) | odczyt GitHub; stabilny kod, nie aktualne wydanie |
| SYSTEM DEV ASCII | `09426375c3a8005193bfa910990134fa7c7f65e9` | version.py: 16.3.25.5.116.0.34.94.6.127.30.10.87; formalny CP10 PENDING |
| MEM DEV | `f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24` | 2 commity przed SYSTEM, 0 za; 5 plików docs i 2 generowane metadane; identyczny blob version.py; brak zmiany kodu |
| MRS-P00 | PARTIAL | wpis mrs_parallel_versioning_20261212 w rejestrze MEM; P01–P13 NOT_RUN; MEM-V01–14 NOT_RUN |
| .88/.89/.90 | lokalna historia według operatora | 0066f6944482504a5ee3d303f249e01cd658ee00 → 3a88989424187fa9eed7b6036da6608f824d2c34 → 16d0ba44dd3cfb5049913e4024c3eb1b6929d937; oryginalne SHA, nie odtwarzać patchy |
| Etap 2B.2 | ref ASCII potwierdzony; przygotowanie DEV zgłoszone przez operatora | raport zdalny i raporty PowerShell/Codex, nie niezależny odczyt lokalnego dysku |
| Etap 2B.3 i pieczęć | NOT_RUN / BLOCKED w ostatnim potwierdzonym punkcie | nie ma raportu pomyślnego wykonania; aktualny lokalny stan UNKNOWN |
| Integracja .88–.90 | brak zdalnego potwierdzenia, ostatni raport NOT_RUN | DEV nadal .87; nie wnioskować o nieobserwowanym lokalnym merge |
| Budżet Codex | usage_unknown w tej sesji | poprzedni raport: 5% tygodniowej, później 98% 5h; nie aktualizować domysłem |
| Wydanie | RELEASE_BLOCKED | CP10, T00 i późniejsze obowiązki nierozliczone |

Źródła: [SYSTEM progress](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/IMPLEMENTATION_PROGRESS.md), [SYSTEM evidence](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/releases/v127.30.20/EVIDENCE_MANIFEST.json), [DEV continuity §6](https://github.com/SmuklyLew/jazn_latka/blob/09426375c3a8005193bfa910990134fa7c7f65e9/docs/project/DEVELOPMENT_CONTINUITY.md), [MEM progress](https://github.com/SmuklyLew/jazn_latka/blob/f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24/docs/project/releases/v127.30.20/IMPLEMENTATION_PROGRESS.md), [MEM evidence](https://github.com/SmuklyLew/jazn_latka/blob/f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24/docs/project/releases/v127.30.20/EVIDENCE_MANIFEST.json), [MEM plan](https://github.com/SmuklyLew/jazn_latka/blob/f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24/docs/memory/MEMORY_REBUILD_STUDIO_UPDATE_PLAN.md), [MEM versioning](https://github.com/SmuklyLew/jazn_latka/blob/f2c6cc3a1bea2a3dc30524b40f4221f76bb36e24/docs/memory/MEMORY_STUDIO_VERSIONING_CONTRACT.md).

Zachować historyczne RED .88/.89, wyniki 26/26 na working tree przed commitem i dwa fizyczne przebiegi .90 po 1 PASS, wyłącznie w ich rzeczywistym zakresie. Nie przypisywać .90 historycznego CI .87, nie deklarować ukończenia CP10, pełnej regresji, private MEMORY ani gotowości autobiograficznej. Raport CI 48183086061 jest historyczny, failure na 5a51837de585bf098583e131985dad4eb9cafe3d wg raportu operatora; szczegółowa przyczyna UNKNOWN.

## 2. Kolejne kroki SYSTEM — właściciel aktywny DEV

| Kolejność | Działanie | Warunek / stop |
|---|---|---|
| S1 | Odczytać aktualny licznik obu pul, sprawdzić refy, rzeczywisty CWD, AGENTS, prawa .git i autoryzację | brak wiarygodnego stanu lub próg operatora = BLOCKED; bez nowych dużych operacji |
| S2 | Odczytać i zweryfikować pełne oryginalne checkpointy 2B/2B.1/2B.2 i .90, bundle SHA-256, 9 plików WIP oraz chroniony TEST; odświeżyć diff źródeł | nie dotykać WIP/TEST; bez powtórnego importu przy niepewnej historii |
| S3 | 2B.3: rozliczyć DEV-REGISTER-ENTRIES.md, DEV-EVIDENCE-ENTRY.json i historyczne wyniki w kanonicznym rejestrze; metadata sync; osobno autoryzowana publikacja niezbędna do pieczęci | zatwierdzony nowy bazowy SHA może się zmienić; nie przypisywać starych testów nowemu SHA |
| S4 | Formalne create_checkpoint.py i verify_checkpoint.py --online --json wg kontraktu | niezależnie zapisany expected manifest SHA, TLS, root i branch; CHECKS_OK nie jest CP10 PASS |
| S5 | Ponownie porównać obie historie i oryginalny bundle; merge --no-ff --no-commit .90 na zatwierdzonym DEV; staged blob/parents/scope; lokalny commit dopiero przy zgodności | zachować .88–.90 i obydwu rodziców; 12/33 ścieżek to historyczny pomiar, nie stała po zmianie bazy |
| S6 | Synchronizacja wersji/kontraktów/TPA/metadanych, odbiór operatorski i osobna zgoda na push | bez .91 i bez automatycznej publikacji; formalny CP10 nadal PENDING |
| S7 | Rozliczyć otwarte CP10/Stage05: cross-instance authorization, crash during phase-2, monotonic stop deadline, rozszerzona regresja Windows/Ubuntu, Pyright, metadata/CI i operator | nie powtarzać zaliczonych patchy; ocenić aktualny SHA i obowiązujące pozostałe wymagania |
| S8 | Dalej wyłącznie zgodnie z istniejącym DAG: T00, CP5, ST05-CLOSE, CP6, CP7, A1–A7 | nie pomijać gate, P0 ani D/F; CP7 nie jest pełnym wydaniem A7 |

Dokładne zlecenie 2B.3 i checkpoint operatora mają pierwszeństwo przed tym indeksem. Nie rozpoczynać zależnej operacji bez wymaganej zgody na zapis/push i rozstrzygnięcia warunków formalnej pieczęci. Lokalne ścieżki, prywatne artefakty i hash manifestu checkpointu pozostają poza GitHub.

## 3. Kolejne kroki MEM — właściciel osobna gałąź MEM

| Kolejność | Działanie | Warunek |
|---|---|---|
| M1 | MRS-P00: przy wznowieniu odczytać bieżący SYSTEM progress/evidence, aktualny checkpoint i ten handoff; potwierdzić własne SHA i version consumers | do zakończenia wymaganego uzgodnienia .88–.90 nie rozpoczynać patcha MEM |
| M2 | Po uzgodnieniu i autoryzacji zsynchronizować MEM z aktualnym SYSTEM, zachowując obie historie i 2 commity MEM; ponownie rozliczyć diff, metadane i testowane SHA | nie merge'ować MASTER jako substytutu SYSTEM, nie force-push |
| M3 | Rozliczyć approved direction wersjonowania, mapę konsumentów i MEM-V01–14; dopiero pierwszy atomowy patch w zgodzie z AGENTS | MEM-0.1 to obecnie etykieta planu, nie aktywna wersja; format dystrybucji do decyzji |
| M4 | P01–P08 wg właściwych poprzedników, Test00–Final, wymagane D/F w CP7 | kwalifikacja read-only może być wcześniejsza tylko w dopuszczonym zakresie; prywatny odbiór na kopii za zgodą |
| M5 | P09/A3, P10/P11 w A5 po A4, P12/A6/A7; P13/SYS-16 E osobno | baseline recall przed afektem; one-pass po MemoryUseGate; bez automatycznego treningu |
| M6 | MEM → SYSTEM dopiero po uzgodnieniu zakresu, code/tests/docs/migrations/version/metadata i kontroli odbioru | żadnego samodzielnego MEM-F lub release bez pełnych dowodów |

## 4. Protokół dwukierunkowej informacji (wymagany przed zależną pracą)

- SYSTEM po każdym istotnym etapie aktualizuje własne IMPLEMENTATION_PROGRESS i EVIDENCE_MANIFEST, odnotowuje source SHA, stan 2B.3/CP10, następny krok, gotowość do synchronizacji MEM i link do aktualnej dokumentacji MAL. Nie kopiować prywatnych dowodów do Git. 
- MEM przed rozpoczęciem zadania porównuje aktualny SYSTEM SHA z zapamiętanym; po swoim etapie aktualizuje własne kanoniczne rejestry: SYSTEM base, MEM HEAD, różnica kodu/dokumentacji, MEM-P/MEM-V/tested SHA, blocker, wymagania wobec SYSTEM i następny krok. Nie nadpisywać wpisów SYSTEM.
- Wspólny handoff jest kandydatem dokumentacyjnym, nie nowym nadrzędnym rejestrem. Po odbiorze docs PR selektywnie zsynchronizować go z obiema aktywnymi gałęziami i dodać link/wpis append-only w ich istniejących kanonicznych rejestrach; w razie nowych wpisów rozliczyć nowszy stan. Do czasu rzeczywistego zapisu na DEV/MEM status synchronizacji = PENDING. Nie przesuwać przypiętego DEV w trakcie chronionego CP10, nie zmieniać MEM przed procedurą uzgodnienia. Na początku kolejnej sesji odczytać ten dokument z przypiętego zaakceptowanego docs SHA (lub PR z etykietą candidate), obok aktualnych rejestrów.
- Przed merge docs: sprawdzenie overlap PR, aktualnej bazy i SHA, wymagane checks na aktualnym HEAD lub test merge SHA wg GitHub, kanoniczna release metadata sync w autoryzowanym środowisku. Żadna publikacja docs nie zalicza testu SYSTEM.

**Formalny status:** CP10 PENDING · RELEASE_BLOCKED · MRS-P00 PARTIAL · implementacja MAL NOT_RUN · synchronizacja aktywnych DEV/MEM PENDING.
