# Lokaler Betrieb und Recovery

Der explizit gewählte persistente Modus verwendet den macOS-LaunchAgent `local.klima.graphrag.8828` innerhalb der laufenden Benutzeranmeldung. Er bleibt beim Ende einer Codex-/Terminal-Sitzung bestehen. Er installiert keinen Autostart für die nächste Anmeldung, läuft nicht über Logout/Reboot hinweg und verwendet keine automatische Neustartschleife.

Im eingerichteten Repository:

```sh
./klima start
./klima status
./klima logs
./klima restart
./klima stop
```

`start` wartet bis zu 60 Sekunden auf die Ressourcen-Readiness der richtigen Laufzeitidentität. Wiederholtes Starten einer gesunden verwalteten Instanz ist idempotent. Ein registrierter, beendeter oder nicht bereiter Job verlangt Diagnose und einen ausdrücklich ausgelösten `restart`. Ein fremder Prozess auf 8828 wird weder übernommen noch beendet. `stop` entfernt ausschließlich den benannten LaunchAgent und wartet auf Portfreigabe sowie Jobentfernung.

```sh
curl --noproxy '*' --fail http://127.0.0.1:8828/healthz
curl --noproxy '*' --fail http://127.0.0.1:8828/readyz
```

`healthz` prüft HTTP-Liveness, ohne Sitzungen zu schreiben oder ein Modell zu laden. `readyz` prüft zusätzlich die exakten konfigurierten Modellinventare ohne Modellinitialisierung sowie die unveränderte Chatreserve: 15 GiB plus 64 MiB Budget. HTTP 507 mit `local_resource_reserve` bedeutet explizite Ressourcenblockierung. HTTP 503 mit `configured_model_backend_unavailable` kennzeichnet einen fehlenden Worker oder Modelldigest. Nach Klärung einen ausdrücklichen Neustart verwenden; kein Auto-Retry. Beide Endpunkte sagen `model_readiness=not_probed`: echte LLM-Verfügbarkeit ist durch eine echte Anfrage nachzuweisen. Ein 200 auf `/` allein bestätigt weder Inferenz noch Speicherkapazität. `runtime_id` identifiziert die gestartete Instanz; der Controller akzeptiert keine Antwort einer anderen Instanz als seinen Startnachweis.

Im Sandbox-Kontext kann selbst ein gesunder Host-Server als HTTP 000 erscheinen. Mit einem freigegebenen Host-GET beziehungsweise einem echten Browser zwischen Netzwerksandbox und fehlendem Listener unterscheiden. Bei HTTP 000 außerhalb der Sandbox: Status/Logs und `lsof -nP -iTCP:8828 -sTCP:LISTEN` prüfen. Keine fremden Portinhaber per `killall`, `pkill` oder Port-PID-Kill beseitigen.

Die privaten V3-Evaluation-/4B-Konfigurationen und bereits vorhandenen Modellstores werden wiederverwendet. Fehlende lokale Inputs, Qualifikationsbindungen, Portrechte und Reserven führen zu einem Startfehler; es gibt keinen Download, Crawl, Rebuild, Ersatzdatensatz oder gelockertes Gate. Der öffentliche Checkout enthält diese privaten Inputs nicht.

## Prozess- und Logvertrag

Launchd verwaltet die Supervisor-PID; der Supervisor hält einen Kernel-Lock und den konkreten Launcher-Prozesshandle. Der Launcher sperrt seine Laufzeit und prüft den Webport vor dem Start weiterer Dienste. Er führt den Webserver als konkretes Kind und behandelt SIGINT/SIGTERM mit geordnetem Shutdown. Er beendet nur eigene Ollama-Kinder; vorbestehende Worker bleiben erhalten. Die begrenzte Notfalleskalation nach Timeout betrifft ausschließlich konkrete eigene Kindhandles. Kernel-Locks werden bei Prozessende, auch nach SIGKILL, freigegeben; es werden keine gespeicherten PIDs blind beendet.

`generated/local-runtime/runtime.log` rotiert bei 1 MiB, mit drei Sicherungen: höchstens ungefähr 4 MiB. Auch einzelne Logrecords sind auf 8192 Zeichen begrenzt. Konfiguration und Logs bleiben ignoriert. Der rotierende Log-Supervisor und Launcher sind die zwei Verwaltungsprozesse; zusätzliche Inferenztransporte existieren nur während einer Anfrage und werden immer eingesammelt.

Das bestehende `.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json` bleibt der Vordergrundmodus. Er eignet sich für eine bewusst sitzungsgebundene Entwicklung. Bei eigener Beendigung werden seine Kinder jetzt geordnet beendet. Ein harter SIGKILL kann keinen Python-finally-Block ausführen; für den persistenten Modus ist launchd die äußere Prozessgrenze.

## Inferenzabbruch

Eine Chat-Anfrage trägt eine begrenzte `request_id`. Der authentisierte, CSRF-geschützte Endpunkt `POST /api/chat/conversations/{cid}/cancel/{request_id}` setzt den Abbruch nur für denselben Sitzungsinhaber und Chat. Auch ein erkannter Clientdisconnect setzt den Abbruch. Das Frontend fordert zuerst den Serverabbruch an und beendet dann seine Anzeigeanfrage.

Vorhandene lokale Provider laufen bei solchen Einzelturns in einem kurzen eigenen Transportprozess. Die Modellgewichte bleiben im vorhandenen Ollama-Worker. Abbruch oder Deadline beendet ausschließlich den eigenen Transport, schließt dessen HTTP-Verbindung und verhindert das Speichern eines abgebrochenen Turns. HTTP 499 ist der explizite Abbruchzustand. Providerfehler werden als ERROR behandelt; die Webanwendung bleibt bestehen. Gefrorene Provider-/Promptdateien und Qualifikationsartefakte wurden dafür nicht umgeschrieben.

Ollamas tatsächliches Reagieren auf den Verbindungsabbruch und die Freigabe des Modells sind eigene Beobachtungen, keine Garantie gegenüber jedem Backend. Bei einem Native-/OS-Ressourcenfehler kann kein Python-Wrapper Systemverfügbarkeit garantieren. Die vorhandenen 20-/15-Sekunden-Providerbudgets bleiben erhalten. Die äußere Turn-Deadline von 45 Sekunden lässt kontrollierte Providerfehler samt Persistenz zu; sie startet keine automatische zweite Inferenz.

Der neue gezielte Abbruchpfad gilt für einzelne General-/Research-/Combined-Turns. Native Methodenvergleichs-/Eval-Läufe werden dadurch noch nicht als vollständiger Job-Abbruchdienst verwaltet. Diese Grenze ist offen und wird nicht als INFERENCE_CANCELLATION_PASS für sämtliche Forschungsjobs ausgegeben.

## Ressourcen-Recovery

Die Readiness meldet auch einen später verschwundenen vorbestehenden Modellworker als HTTP 503. Ein am Port verfügbarer Prozess allein genügt nicht: Tags und Digest müssen passen.

Bei Reserveblockierung: `./klima status`, `./klima logs`, `curl /readyz` und freien Platz prüfen. Belegen Betriebssystem-Swap oder andere Anwendungen die Reserve, muss ausreichend physische Kapazität bereitstehen. In dieser Sitzung schwankte freier Platz zwischen unter 15 GiB und über 17 GiB; Swap wuchs zwischenzeitlich auf 8 GiB Allokation. Ein zusätzlicher APFS-Band im gleichen Container löst das nicht. Eine größere Betriebsreserve ist eine Kapazitätsmaßnahme; das bestehende Mindestgate wird nicht verändert. Keine automatische Cache-/Korpus-/Modellbereinigung oder Neustartschleife einführen.

Nach behobener Ursache `./klima restart` ausführen und beide GETs sowie eine echte Modellanfrage prüfen. Erst danach einen funktionsfähigen Assistant melden. Forschungspartner-/Cloudbetrieb bleibt bis zu gesonderter Freigabe und Rechtenachweis deaktiviert.

## Readiness-Semantik (Stand 18.11.2026)

`/healthz` belegt nur die Liveness. `/readyz` trennt drei Ebenen:

| Feld | Werte | Bedeutung |
|---|---|---|
| `liveness` | `alive` | Der Prozess antwortet |
| `resource_readiness` | `blocked` (HTTP 507) / `reserve_met_before_model_load` | Unverändertes Plattengate (15 GiB + 64 MiB), gemessen **vor** einem Modellladen |
| `inference_readiness` | `cold_first_turn_loads_model`, `partially_loaded_not_verified`, `warm_loaded_not_verified`, `backend_state_unknown`, `backend_unavailable` (HTTP 503) | Aus `/api/ps` gelesen. `readyz` lädt nie Gewichte und generiert nie. Kein Zustand bedeutet „Inferenz verifiziert“ |
| `model_state` | `[{model, port, loaded}]` | Je konfiguriertem Generator |
| `host` | Plattenfrei, `memory_free_percent`, Swap | Nur informativ, kein Gate |

Ein kalter erster Turn lädt Gewichte. Dabei kann der Swap wachsen, und auf diesem Mac sinkt dadurch der freie Platz im selben APFS-Container. Ein 200 auf `readyz` bei `cold_first_turn_loads_model` ist deshalb keine Assistant-Freigabe. Erst eine echte Modellanfrage belegt die Inferenz.

Reihenfolge bei parallelen Turns: Zuerst läuft `store.budget()` (507 `local_resource_reserve`), danach die Generatorsperre (429 „Local model worker busy“). Unterhalb der Reserve erhält ein zweiter Turn also 507 statt 429. Die beiden Fälle lassen sich am Status und am Body unterscheiden.

## iCloud-„dataless“-Dateien (nachgewiesen am 18.11.2026)

Das Repo liegt unter `~/Documents`, und dieser Ordner wird über den iCloud-File-Provider verwaltet. Nach dem Mac-Neustart waren 2 010 Dateien im Repo und in `.venv` sowie Laufzeitdaten im Nachbar-Repo `Klima_GraphRAG` ausgelagert (`ls -lO` zeigt `dataless`). Betroffen waren unter anderem das Embedding-Modell und `acquisition.sqlite`. Der launchd-Dienst scheiterte daran zweimal: erst beim numpy-Import mit `OSError: [Errno 11] Resource deadlock avoided`, dann mit `sqlite3.OperationalError: unable to open database`. Lesen aus einer interaktiven Shell materialisierte die Dateien. Danach startete der Dienst.

Prüfen und lesend materialisieren (verändert keine Inhalte und lädt keine Modelle aus dem Netz nach):

```sh
find . ../Klima_GraphRAG/generated/bavaria ../Klima_GraphRAG/generated/local-product-v1 \
  -flags +dataless -type f | wc -l
find .venv crawler research scripts tests -flags +dataless -type f -print0 | xargs -0 -n 20 -P 12 cat >/dev/null
```

Folgen für den Betrieb:
- Ausgelagerte Dateien erhöhen scheinbar den freien Platz. Im Nachbar-Repo waren rund 8 GB ausgelagert, davon 2,5 GB in `generated/local-models`. Eine Plattenmessung ist deshalb nur zusammen mit der Anzahl ausgelagerter Dateien aussagekräftig.
- macOS kann dieselben Dateien erneut auslagern. Dauerhafte Abhilfe wäre, das Repo außerhalb des iCloud-synchronisierten Ordners zu betreiben oder „Speicher optimieren“ für diesen Ordner abzuschalten. Beides entscheidet der Nutzer.
