# DEVELOPMENT_CONTINUITY — kanoniczna procedura ciągłości prac

## 1. Zakres i źródło prawdy

Dokument dotyczy wyłącznie PROGRAMOWANIA i technicznej DIAGNOSTYKI rozwojowej. Nie uruchamia SYSTEMU, nie nadaje uprawnień i nie jest promptem tożsamości. Obowiązują instrukcje platformy, bieżące polecenie operatora, [AGENTS.md](../../AGENTS.md), [AGENTS.chatgpt.md](../../AGENTS.chatgpt.md), [AGENTS.codex.md](../../AGENTS.codex.md) i instrukcje zagnieżdżone w zakresie zmian.

- MASTER (gałąź `master`) jest źródłem zatwierdzonej dokumentacji i osobno odebranego stabilnego kodu. Dokument w PR nie staje się zatwierdzonym MASTER przez samo otwarcie PR.
- Autoryzowany DEV, przypięty do rzeczywistego HEAD, jest źródłem wykonywalnego kodu, kontraktów i dowodów dla bieżącego zadania. Nie zakładaj aktywnej gałęzi z nazwy, daty ani wcześniejszej rozmowy.
- Zweryfikowana aktualna dokumentacja DEV może zawierać nowsze decyzje i dowody. Porównaj je z MASTER; zachowaj historię i zatwierdzone ustalenia. Nierozstrzygnięty konflikt blokuje zależną implementację. Sam nowszy commit nie oznacza zatwierdzenia.
- Repozytorium nie jest aktywnym SYSTEMEM. Zdalny SHA nie dowodzi lokalnego worktree ani środowiska uruchomieniowego.

## 2. Wejście do każdej sesji

1. Ustal repozytorium, autoryzowaną gałąź i zakres, rzeczywisty HEAD, upstream i lokalny stan drzewa (jeśli dostępny). Przypnij także aktualny MASTER. Przy dostępie tylko przez GitHub wpisz lokalny stan UNKNOWN. Brak autoryzowanego DEV blokuje implementację; read-only audyt może korzystać z przypiętych źródeł.
2. Odczytaj w całości AGENTS.md, AGENTS.chatgpt.md, AGENTS.codex.md i niniejszy dokument z właściwej rewizji; sprawdź właściwe AGENTS poddrzew i instrukcje specjalistyczne. Porównaj z MASTER. Nie powtarzaj pełnego odczytu, gdy bieżący SHA i kompletne treści są już zweryfikowane w sesji.
3. Ustal obowiązujące wydanie i odczytaj pełny plan, postęp, manifest dowodów, macierz/graf zależności oraz ostatni właściwy checkpoint. Nie wybieraj zakresu na podstawie samego numeru wersji. Brak dokumentu, niespójny SHA lub nieustalony następny krok = BLOCKED.
4. Sprawdź środowisko, interpreter, uprawnienia i ograniczenia; nie przenoś niezweryfikowanego checkpointu. Nie instaluj zależności ani nie uruchamiaj produkcji bez zgody.
5. Przy wznowieniu z checkpointu użyj [procedury DEV_CHECKPOINT_TOOLS](../tools/DEV_CHECKPOINT_TOOLS.md), jeśli narzędzia rzeczywiście istnieją w autoryzowanym checkout. Zweryfikuj źródłowy SHA, hashe, aktualny stan, ograniczenia i następny krok. Nie oznaczaj poprzednich testów jako wykonanych na nowym HEAD. Brak narzędzia = automatyczna weryfikacja BLOCKED, nie pozorny PASS.
6. Zapisz krótki punkt wejścia (UTC, repo, MASTER SHA, DEV branch/HEAD, worktree, wersja, etap, status checkpointu, budżet/usage_unknown, ograniczenia, następny krok). Jeśli źródła lub zgody nie wystarczają, ogranicz się do odczytu i raportu blokady.

## 3. Praca i checkpointy

Realizuj obowiązujący plan bez pomijania bramek. Przy każdym istotnym etapie aktualizuj dokumentację **bieżącej autoryzowanej gałęzi**. Wpis musi wskazywać wymaganie/gate, źródło i testowany SHA lub niezacommitowane bloby, rzeczywisty zakres, wyniki i artefakty (z hashami gdy dostępne), execution_status, full_gate_status, niewykonane/pominięte testy, blokady, decyzje operatora, rollback i next_safe_action. Zachowuj poprzednie wpisy; korektę dopisz jawnie. RED, BLOCKED, NOT_RUN i UNKNOWN są równie istotne jak PASS. Sama rozmowa ani commit dokumentacyjny nie jest dowodem testu.

Przed przerwaniem pracy zachowaj checkpoint zgodnie z AGENTS.codex.md. Nie deklaruj formalnego zamknięcia etapu bez zapisu i dowodów. Przy niedostępnym liczniku budżetu oznacz usage_unknown; nie zgaduj procentów.

## 4. Synchronizacja dokumentacji

Przenoś zatwierdzone docs przez nową gałąź docs/* utworzoną od aktualnego MASTER. Przypnij źródłowe SHA, sprawdź dokładny diff i zachowaj historię. Nie przenoś niedokończonego kodu, workflow, konfiguracji, MEMORY, danych prywatnych ani manifestów wydania. Sprawdź linki, format, obowiązujące CI i aktualność HEAD. Merge wyłącznie po zgodzie operatora i wymaganych kontrolach, bez obejścia ochrony. Po merge porównaj i zsynchronizuj aktywny DEV w odrębnej autoryzowanej operacji; nie nadpisuj nowszych dowodów. Nie zmieniaj version.py ani metadanych ręcznie; integralność dystrybucji rozlicz kanonicznie.

Kanoniczna treść instrukcji projektu ChatGPT: [CHATGPT_PROJECT_INSTRUCTIONS.txt](../runtime/CHATGPT_PROJECT_INSTRUCTIONS.txt), limit 5000 znaków. Po zatwierdzeniu operator kopiuje dokładną treść pliku do ustawień projektu i sprawdza zgodność. Git commit nie aktualizuje ustawień ChatGPT automatycznie. Różnice wymagają jawnego uzgodnienia, nie cichego fallbacku.

## 5. Punkt odniesienia audytu 2026-12-09 (historyczny, nie automatyczny wybór gałęzi)

- MASTER przy audycie: [5adef1d6e3c911f9ccd0bf884b32c0364c866481](https://github.com/SmuklyLew/jazn_latka/commit/5adef1d6e3c911f9ccd0bf884b32c0364c866481).
- Źródło instrukcji DEV: [d5ce0e6c30994edb010bccd985f77858b011d318](https://github.com/SmuklyLew/jazn_latka/commit/d5ce0e6c30994edb010bccd985f77858b011d318), gałąź wip/v12730-10-81-cp10-lifecycle-audit, wersja źródłowa .87. Bloby trzech AGENTS i loadera identyczne z wcześniej odczytanym DEV .80.
- [PR #487](https://github.com/SmuklyLew/jazn_latka/pull/487), HEAD [e05f9ba443e7178e739986a96a04e25afeab2a11](https://github.com/SmuklyLew/jazn_latka/commit/e05f9ba443e7178e739986a96a04e25afeab2a11): odrębna konsolidacja 64 dokumentów. W chwili audytu otwarty, nie scalony; 5/7 uruchomionych workflow SUCCESS, package-distribution-cleanroom i memory-cloud optional capability release gate FAILURE. Nie oznacza akceptacji ani zgody na merge. Nie zmieniano tego PR.
- Plan i dowody v127.30.20 w przypiętej konsolidacji: [README](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/README.md), [CONSOLIDATION_STATUS](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/CONSOLIDATION_STATUS.md), [IMPLEMENTATION_PLAN](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/IMPLEMENTATION_PLAN.md), [IMPLEMENTATION_PROGRESS](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/IMPLEMENTATION_PROGRESS.md), [EVIDENCE_MANIFEST](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/EVIDENCE_MANIFEST.json), [checkpoint CP10](https://github.com/SmuklyLew/jazn_latka/blob/e05f9ba443e7178e739986a96a04e25afeab2a11/docs/project/releases/v127.30.20/CP10_2_A_6_3_5D_DEVELOPMENT_CHECKPOINT.md). Przed pracą sprawdź aktualność i zatwierdzenie.
- Lokalny .90 jest raportem operatora z konsolidacji, nie niezależnie zweryfikowanym checkoutem. CP10 PENDING, T00 niezamknięte, RELEASE_BLOCKED. Nie zmieniono DAG ani statusów odbioru.

## 6. Rejestr prac nad instrukcjami

2026-12-09 — propozycja docs-only. Odczyt i porównanie MASTER i DEV wykazały różnicę hybrid/adaptive kontra remote-only oraz brak DEVELOPMENT_CONTINUITY.md (404) na sprawdzonych gałęziach. MASTER nie zawiera również narzędzi create_checkpoint.py i verify_checkpoint.py. Przeniesienie runbooków z DEV jest kandydatem do przeglądu, nie wdrożeniem funkcji. Docelowy remote-only wynika z planu (korekta 2026-11-24), instrukcji obecnego projektu i DEV; J-012/SYS-02 pozostają otwarte do jawnego uzgodnienia operatora i rzeczywistych testów zgodności. Nie przypisuj aktualnemu MASTER zachowania remote-only na podstawie docs.

Zakres propozycji: AGENTS.md, AGENTS.chatgpt.md, AGENTS.codex.md, CHATGPT_PROJECT_INSTRUCTIONS.txt, DEVELOPMENT_CONTINUITY.md i dokumentacja checkpointów. Kod, wersja, manifest/provenance, produkcja, MEMORY i PR #487 bez zmian. Testy runtime NOT_RUN; CI nowej rewizji do sprawdzenia; lokalny worktree UNKNOWN; automatyczny checkpoint NOT_RUN. Następny krok: zweryfikować diff, linki i limit loadera, przejrzeć propozycję i jej CI, uzgodnić politykę, dopiero potem autoryzowane scalenie docs i synchronizacja DEV. Ustawienia projektu ChatGPT pozostają czynnością operatora.
