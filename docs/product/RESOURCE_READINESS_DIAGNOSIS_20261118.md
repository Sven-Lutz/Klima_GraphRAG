# Ressourcen- und Readiness-Diagnose vom 18.11.2026 (Übernahme nach Codex)

Ausgangs-HEAD `dad17f9`. Alle Werte hier sind real auf dem Host gemessen. Wo Ursachen nicht nachgewiesen sind, steht das ausdrücklich dabei.

## Ursache von HTTP 507: NACHGEWIESEN

`/readyz` prüft **ausschließlich freien Datenträgerspeicher** (und die Größe der Chat-DB). RAM, Swap und Memory Pressure werden dort **nicht** geprüft.

| Gate | Ort | Bedingung für 507/Fehler |
|---|---|---|
| Chat-Reserve | `crawler/web/conversation.py` `ChatStore.budget()` | `disk_usage(dir).free < RESERVE + LIMIT` = 15 GiB + 64 MiB = **16 173 236 224 B** |
| Chat-DB-Größe | dito | `chat.sqlite >= 64 MiB` |
| Startschutz | `research/bavaria/workspace/core.py` `write_guard` (aufgerufen aus `start_v3.py`) | freier Platz unterhalb der 15-GiB-Reserve plus 64 MiB → Launcher Exit 1 |

Codex-Readback: 15 454 773 248 B frei (14,39 GiB) < 16 173 236 224 B → 507. Die Angabe „ca. 15,45 GB frei“ bezieht sich auf dezimale GB, nicht auf GiB.

## Mechanismus: RAM-Druck verbraucht Plattenspeicher (gemessen)

macOS legt Swapfiles unter `/System/Volumes/VM` ab. Dieses Volume liegt im selben APFS-Container wie `/System/Volumes/Data`. Wenn Swap wächst, sinkt deshalb der freie Plattenspeicher, den das Gate misst. Arbeitsspeicher und Datenträger sind zwei verschiedene Ressourcen, aber auf diesem Rechner gekoppelt.

| Zeitpunkt (UTC) | frei (Bytes) | Swap allokiert / belegt | Swapfiles | readyz |
|---|---|---|---|---|
| 10:49:08 vor 4B-Probe | 17 490 112 512 | 6144 / 5786 MiB | 6 | 200 |
| 10:49:36 nach 4B-Load | 14 283 456 512 | 9216 / 7887 MiB | 9 (`swapfile6` 11:49 Lokalzeit erzeugt) | 507 |
| 10:51:50 nach Swap-Rückgang | 16 433 426 432 | 7168 / 6151 MiB | 7 | 200 |

Mit dem Laden des 4B-Modells wuchs die Swap-Allokation um 3 GiB. Der freie Platz fiel um etwa 3,2 GB, und das Gate schloss. Der parallele zweite Turn der Probe erhielt deshalb 507 statt des erwarteten 429, weil die Reserveprüfung vor der Nebenläufigkeitsprüfung greift. Nach dem Entladen gab macOS zwei Swapfiles wieder frei.

Hauptverbraucher zum Messzeitpunkt waren Brave mit etwa 1,0 GB im größten Renderer und vielen Hilfsprozessen sowie zwei nicht verwaltete `crawler.web`-Server und ein zusätzliches `ollama serve` (PIDs 35529, 87239, 64298). Keiner dieser Prozesse wurde beendet. Die Maschine hat 8 GiB RAM.

## Exit 137: UNCONFIRMED

`runtime.log` enthält keinen 137-, SIGKILL- oder Killed-Eintrag. Alle fünf Python-Crashreports vom 17. und 18.11. sind SIGSEGV, auch der neue um 10:56:56 (Python **3.12**, PID 1450). Sie betreffen nicht den 3.11-Webserver. Eine Jetsam- oder Memorystatus-Suche im Unified Log fand keinen Python-Treffer. Der Auslöser bleibt unbewiesen.

## Lifecycle-Prüfung

- `./klima stop` beendet den Launcher sauber mit Code 143 (SIGTERM). Danach antwortet `healthz` mit 000. Nicht verwaltete Prozesse bleiben unberührt.
- `./klima start` schlug bei unterschrittener Reserve fehl (`write_guard`, Exit 1). Es gab erwartungsgemäß keine Restart-Schleife.
- `./klima restart` lief nach dem Swap-Rückgang erfolgreich. `healthz` und `readyz` lieferten jeweils 200.
- Die Warm-Abbruch-Probe (`generated/claude-p1-warm-cancel-01`) wurde durch das Gate abgebrochen. Sie liefert **kein** Abbruch- oder Inferenz-PASS.

## Änderung

`/readyz` gibt bei 507 jetzt zusätzlich `resource`, `measured`, `required`, `chat_db_bytes` und `chat_db_limit` zurück. Die Gate-Logik und die Schwellenwerte sind unverändert. Einen Test dafür gibt es in `tests/test_assistant_modes.py`.

## Blocker und Entscheidungen, die beim Nutzer liegen

Die Reserve liegt bei der Messung nur etwa 0,26 GB über der Schwelle. Ein 4B-Load hat zuletzt bis zu 3 GiB Swap hinzugefügt. Weitere reale Inferenz- und Abbruchtests würden das Gate mit hoher Wahrscheinlichkeit erneut auslösen. Folgende Optionen gibt es, alle ohne das Gate zu senken:

1. RAM-Verbraucher schließen (Brave, nicht benötigte Parallelserver). Das senkt das Swapwachstum.
2. Neustart des Macs. Dabei werden die Swapfiles zurückgesetzt, was bis zu etwa 7 GB Platz zurückgibt.
3. Außerhalb des Projekts dauerhaft mindestens 4 GB Platz freigeben, damit ein Swapwachstum von 3 GiB abgefangen wird.
4. Langfristig: eine separate RAM-Readiness einführen oder das Modellbudget anpassen. Das ist eine bewusste Designentscheidung und keine stille Änderung.

## Nachtrag 18.11.2026, 12:40 Lokalzeit (P1-Folgeauftrag)

**Kein Neustart erfolgt**: `uptime` 5 Tage 19 h, 9 Swapfiles vorhanden.

| Messung | Wert |
|---|---|
| freier SSD-Speicher | 13 712 228 352 B (später 13 226 123 264 B) |
| Swap | 9216 MiB allokiert / 7984–8167 MiB belegt |
| `kern.memorystatus_level` | 29–32 % |
| RAM physisch | 8 GiB |
| geladene Modelle | 11434 und 11435: `/api/ps` leer |
| Ollama-Instanzen | 9875 (eigener Baseline-Worker), 64298 (nicht verwaltet) |
| fremde Webserver | 35529, 87239 (nicht verwaltet, unberührt) |
| größter RAM-Verbraucher | Microsoft Teams Renderer, etwa 570 MB |
| `/readyz` | **507**, measured 13 712 347 136 < required 16 173 236 224 |

Das vorläufige Betriebsziel von 22–24 GB vor dem Modellstart ist **nicht erreicht**. Auch das unveränderte Gate ist unterschritten. **P2 (4B-Laden, Turn, Abbruch, 429/507, Restart) wurde nicht ausgeführt.** Ein `./klima restart` würde am `write_guard` scheitern und den laufenden Liveness-Dienst beenden. Deshalb wurde auch kein Restart ausgeführt.

### P3: Readiness-Semantik (Code, ohne neues Gate)

`/readyz` liefert jetzt getrennt:
- `liveness`;
- `resource_readiness` (`blocked` oder `reserve_met_before_model_load`);
- `inference_readiness` mit dem festen Wert `not_verified`, weil `readyz` keine Gewichte lädt und ein kalter erster Turn den Swap noch wachsen lassen kann;
- `host` mit `disk_free_bytes`, `memory_free_percent`, `swap_total_mib` und `swap_used_mib`. Dieser Block ist rein informativ.

Ein neues hartes RAM- oder Swap-Gate wurde bewusst nicht eingeführt. Die einzige Kalibrierungsmessung ist das Swapwachstum von 3 GiB bei einem einzigen 4B-Load. Das reicht als Grundlage nicht aus.

Die laufende Instanz (PID 9878) nutzt noch den alten Code. Der neue Code wird erst nach einem erfolgreichen Restart wirksam.

### Voraussetzung für P2

Um die 22–24 GB frei zu bekommen, ohne Projektdaten zu löschen, gibt es diese Wege:
- Neustart des Macs: gibt die Swapfiles frei, bis zu etwa 9 GiB;
- Teams, Brave und die nicht verwalteten Parallelserver schließen;
- außerhalb des Projekts Speicherplatz freigeben.

Alle drei Schritte liegen beim Nutzer.

## Nachtrag 18.11.2026, 13:55–14:22 Lokalzeit: nach Mac-Neustart

Rohdaten (privat, ignoriert): `generated/claude-p1-stability-01/` mit `resources.csv` (1-Hz-Sampler, 1 268 Proben), `run-1` … `run-4`, `readyz-during-run-*.txt`, `lifecycle.txt` und `owner-suite/`.

### Ressourcen

| Zeitpunkt | frei (B) | Swap allokiert / belegt (MiB) | Swapfiles | Speicher frei | Modelle |
|---|---|---|---|---|---|
| vor Start, 4 min nach Boot | 32 480 714 752 | 2048 / 780 | 2 | 41 % | keine; kein Ollama, keine Fremdserver |
| Dienst bereit (kalt) | 31 219 539 968 | 3072 / 2185 | – | 31 % | geladen: keine |
| während der vier Läufe: Minimum / Maximum | 28,00 GB / 33,17 GB | max. 6144 / 4945 | max. 6 | min. 8 % (beim ersten 4B-Load) | `qwen3:4b` nur während der Turns |
| nach den Läufen | 30 013 386 752 | 4096 / 2420 | 4 | 43 % | keine |

Das vorläufige Betriebsziel von 22–24 GB vor dem Modellstart war erreicht. Auch das Minimum während der Last (28,0 GB) lag deutlich über dem unveränderten Gate (16,17 GB). Das Swapwachstum während der Läufe betrug bis zu 4 GiB Allokation. Der „freie Platz“ ist aber wegen iCloud-Auslagerung überhöht, siehe `LOCAL_RUNTIME_RECOVERY.md`.

### Startblocker nach Neustart: iCloud-„dataless“ (nachgewiesen)

Zwei Fehlstarts: `OSError: [Errno 11] Resource deadlock avoided` beim numpy-Import und `sqlite3.OperationalError: unable to open database` für `../Klima_GraphRAG/generated/bavaria/acquisition.sqlite`. Ursache waren nachweislich ausgelagerte Dateien: 2 010 im Repo und in `.venv` (0,05 GB) sowie Laufzeitdaten im Nachbar-Repo (rund 0,25 GB). Alle wurden lesend materialisiert. Es gab keine Löschung, keinen Download aus einer Registry und keine Inhaltsänderung. Die 4B-Gewichte (`generated/master-candidate-models`) waren nicht betroffen.

### P2-Ergebnisse (4 Läufe von `scripts/qa/runtime_recovery_probe.py --wait-loaded`, zwei vor und zwei nach dem Restart)

| Lauf | Abbruch bei geladenem 4B | paralleler Turn | Folge-Turns (product / 4B / 4B) | Modell nach Ende | Status |
|---|---|---|---|---|---|
| 1 | 499 nach 4,54 s, nicht persistiert | 429 | 200 / 200 12,63 s / 200 11,99 s | entladen | PASS_DEFINED_TECHNICAL_SCOPE |
| 2 | 499 nach 3,13 s | 429 | 200 / 200 11,43 s / 200 13,84 s | entladen | PASS |
| 3 | 499 nach 4,55 s | 429 | 200 / 200 12,74 s / 200 20,71 s | entladen | PASS |
| 4 | 499 nach 4,82 s | 429 | 200 / 200 15,88 s / 200 11,92 s | entladen | PASS |

Lifecycle: vor dem Stop 200/200, nach `stop` 000/000 (`healthz`/`readyz`), nach `start` 200/200, nach `restart` 200/200. Es liefen nur eigene Prozesse; kein fremder Prozess wurde beendet.

HTTP 507 trat in diesen Läufen nicht auf, weil die Reserve nie unterschritten wurde. Die Unterscheidung von 429 und 507 ist im Code belegt (Reihenfolge `budget()` vor der Generatorsperre, siehe Runbook) und durch Unit-Tests abgedeckt. Unter realer Reserveknappheit wurde sie heute nicht erneut reproduziert.

Absturzspuren: Im `runtime.log` gibt es keinen SIGSEGV-, SIGKILL-, `Killed`- oder 137-Eintrag. Seit dem Neustart gibt es keine neuen Python- oder Ollama-Crashreports. Die Ursache des früheren Exit 137 bleibt **unbestätigt**.

### P3-Änderung

`inference_readiness` wird jetzt aus `/api/ps` abgeleitet (`cold_first_turn_loads_model` / `partially_loaded_not_verified` / `warm_loaded_not_verified` / `backend_state_unknown`), zusammen mit `model_state` pro Generator. Auch der 503-Pfad liefert jetzt die getrennten Felder. Es gibt kein neues Gate und keinen geänderten Schwellwert. Während der Läufe 3 und 4 zeigte `readyz` erst `partially_loaded_not_verified` (4B geladen, 0.6B-Baseline nicht) und danach wieder `cold_first_turn_loads_model`. Ein erster Entwurf verlangte „alle geladen“ und meldete deshalb in Lauf 2 fälschlich durchgehend kalt; das ist korrigiert.

### Tests

Öffentlicher Lauf ohne private Fixtures: Die Fehler betrafen ausschließlich fehlende, von Git ignorierte Owner-Fixtures (`FileNotFoundError`). Owner-Replay (`scripts/qa/run_owner_suite.py --apfs-clone`): **755 passed, 6 skipped**, `original_inputs_unchanged=true`, 263 gestagte Kopien entfernt.

### Offen

- P4-Methodenvergleich (BM25/Dense/Hybrid/Graph) wurde **nicht** ausgeführt. Ohne gültige, unabhängig referenzierte Fragen ließen sich nur Latenz und Ressourcen messen, keine Korrektheit oder Zitattreue. Der 45-Fragen-Bestand bleibt ungültig.
- Vier Läufe in einer Sitzung direkt nach dem Neustart sind keine Langzeitstabilität. Unter Browser-Last und mit wachsendem Swap (Zustand vor dem Neustart: 9 GiB) ist das Verhalten nicht erneut geprüft.
- iCloud kann Dateien erneut auslagern. Der Dienst würde dann wieder mit EDEADLK oder einem SQLite-Fehler scheitern.
- Memory Pressure fiel beim ersten 4B-Load bis auf 8 % frei, ohne Jetsam-Kill. Es gibt keine kalibrierte RAM-Schwelle.
