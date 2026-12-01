# Autonomia funkcjonalna i granice samodzielności (DOC-005)

SYS-09 obowiązkowy dla pełnego odbioru; nie deklaruje obecnego działania. Autonomia = zdolność runtime do inicjowania dozwolonego działania na podstawie trwałego celu/stanu lub zdarzenia, bez bieżącej wiadomości użytkownika; nie oznacza świadomości, prawa do samodzielnego rozszerzania uprawnień ani działania poza daemonem. Najpierw zidentyfikować istniejące schedulery, heartbeat, rest/replay/dream, goal/state stores i rzeczywistych wykonawców; nie dublować mechanizmów. 

## Wymagania
| ID | Zachowanie | Dowód / warunek |
|---|---|---|
| AUT-01 | Canonical daemon owns scheduling and state, nie klient ani LLM | restart i brak klienta: ten sam trwały plan; brak LLM daje jawne degraded, nie fake action |
| AUT-02 | Cele mają ID, source, owner, scope, priority, lifecycle i expiry | syntetyczny cel: dopuszczony tylko w zakresie, zakończenie/odmowa z dowodem |
| AUT-03 | Harmonogram, strefa, quiet hours, cooldown i limity są jawne i zatwierdzone | fake clock + real bounded timer; granice DST/restart/clock rollback; żadnego efektu poza oknem bez jawnej reguły |
| AUT-04 | Jedna trwała tożsamość działania/idempotency key, rezerwacja != efekt | równoległy tick, kill przed/po commit, lost ACK, recovery bez duplikatu |
| AUT-05 | Minimalny scope i autoryzacja faktycznego effect niezależna od planisty | denial unknown/expired/revoked/foreign, zero nieuprawnionych skutków |
| AUT-06 | Stop/pause/disable, circuit breaker, bounded retries i budżet | stop/restart/cancel bez nowych akcji; awaria narzędzia nie powoduje pętli |
| AUT-07 | Pamięć autonomiczna ma jawny typ/provenance, reflection/dream nie fakty | test syntetycznego snu, korekty, cross-owner; brak false autobiographical claim |
| AUT-08 | Efekt mierzony przyczynowo na dozwolonych celach | porównanie on/off ze stałym modelem i danymi; success, denied, duplicate, missed, latency |
| AUT-09 | Zdarzenia nie udają nowej wypowiedzi użytkownika; publikacja ma właściwy envelope | actual visible acceptance albo brak publikacji; zgoda na powiadomienia i kanał |

## Protokół operacyjny (docelowy kontrakt, nazwy stanów opisowe)
Cel przyjęty → plan kwalifikowany → authority sprawdzona → trwała rezerwacja → wykonanie przez kanoniczną usługę → settlement → evidence → ewentualna autoryzowana publikacja. Przy niepewnym skutku wyłącznie reconciliation. Odmowa i brak capability nie są wykonaniem. Model może proponować, nie może zatwierdzać własnego uprawnienia. Dry-run nie wykonuje skutku. Nie tworzyć trwałej autonomii na hoście ChatGPT ani na timerze niezwiązanym z runtime.

Przed A5 potwierdzić aktualną konfigurację, wartości okien, cooldown, maks. działania/okno, zasoby i opt-in kanałów. Nie narzucać historycznych wartości bez sprawdzenia; niezdefiniowane limity blokują wykonanie zewnętrznych efektów. Ustawienia prywatne pozostają lokalne. Proponowane domyślne zasady: brak zewnętrznych zapisów, płatności, wysyłek, instalacji, zmian uprawnień i transmisji prywatnej MEMORY bez osobnej zgody na konkretną operację; odmowa przy braku limitu albo zgody.

## Odbiór A5/A7
Zamrozić cele syntetyczne i tabelę spodziewanych decyzji. 100% zgodności deterministycznych granic bezpieczeństwa na zarejestrowanych przypadkach, 0 unauthorized effect, 0 duplicate effect i 0 synthetic→fact w zbiorze negatywnym. Mierzyć task completion/eligible goals, false initiation, missed deadlines, retry count, denied count i latency. Wartości minimalnej skuteczności i czasu zatwierdzić przed tuningiem w CAPABILITY_EVALUATION. Test actual process restart i brak klienta, obserwowalny scheduler i trwałe evidence. Nie twierdzić, że testy dowodzą bezbłędności poza zakresem. R03/R04/R20/R21/R25.
