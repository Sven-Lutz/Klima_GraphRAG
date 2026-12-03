# Produkt- und Forschungsarbeitsstand vom 18.11.2026

**Status: technische Teilabnahme, Gesamtmission offen.** Die unabhängige UX-Abnahme und der gemeinsame wissenschaftliche Benchmark sind nicht erteilt. Insbesondere sind schwankende lokale Kapazität, die kalte 4B-Inferenz und die korrigierte Cross-Branch-Benchmarkgrundlage echte Grenzen. Die Gates unten sind kein selbst vergebenes Excellence-Label.

## Git und Eingriffsgrenze

Ausgangs-HEAD `db61e7c`, Branch `feat/conversational-research-v3`, initial sauber. Vorhandene Commits `c4e804d` und `db61e7c` bleiben erhalten. Neue Änderungen werden lokal versioniert; den finalen Stand liefert `git log -1 --oneline` beziehungsweise die Abschlussantwort. Keine Remoteänderung, kein Merge, kein Push, Deployment, Tunnel, AWS-Objekt oder neuer Modelldownload.

Geschützte Corpus-/Original-/Indexbestände wurden nicht neu aufgebaut oder beschrieben. Der vollständige Owner-Replay las 263 explizite Originalinputs mit insgesamt 240455904 Bytes, legte nur temporäre eigene Testkopien an und bestätigte anschließend `original_inputs_unchanged=true`, `staged_copies_removed=263`, `changed_copies_preserved=[]`. Das ist der Nachweis für diese 263 Testinputs, kein erfundenes Vollhashinventar sämtlicher privaten Dateien. Produkt-/Testgespräche und QA-Ausgaben verbleiben unter ignorierten generierten Pfaden.

## Nachgewiesene Ursachen und offene Hypothesen

- Beim ersten Host-Audit antwortete der vorhandene Prozess auf 8828 bereits HTTP 200. Der Sandbox-Curl meldete dagegen HTTP 000 trotz sichtbarem LISTEN-Socket. Netzwerkisolation ist für diese konkrete widersprüchliche Beobachtung nachgewiesen; sie erklärt nicht automatisch den früher vom Nutzer beobachteten kompletten Ausfall.
- Der alte Launcher lief mit Webserver als Kind unter einem sitzungsgebundenen Elternprozess. Er hatte keinen SIGTERM-/SIGINT-Shutdownvertrag für den Webserver, keinen persistenten Servicebesitzer, Start-Healthcheck oder sicheren Doppelstartschutz. Das ist eine nachgewiesene Lifecycle-Lücke. Eine frühere Codex-Sitzungsbeendigung als Auslöser des gemeldeten Exit 137 bleibt plausibel, aber unbewiesen.
- Exit 137 ist mit SIGKILL vereinbar. Der konkrete Sender beziehungsweise Kernelgrund ist nicht nachgewiesen. Gefundene Python-Crashreports betrafen Python 3.12/SIGSEGV und belegen keinen SIGKILL des Python-3.11-Webservers. Ein eng begrenzter Suchlauf in den relevanten Sitzungsprotokollen lieferte keinen eindeutigen zuordenbaren 137-Beleg. Kein OOM als Tatsache ausgegeben.
- Lokale Ressourcenblockierung ist real reproduziert: Speicherreservefehler in Tests und HTTP 507 bei Sitzungs-/Turn-Persistenz. Freier Platz schwankte unter 15 GiB bis über 17 GiB, bei 8 GiB physischem RAM und zwischenzeitlich 8 GiB allokiertem Swap. Zusammenfall mit Modell-/Browserläufen ist beobachtet; nicht jede Schwankung wird einem einzelnen Prozess zugeschrieben. Eigene geprüfte fehlgeschlagene Testreste belegten nur 17 MB; keine unautorisierte allgemeine Bereinigung durchgeführt.
- Ein kalter 4B-Turn erreichte das alte 20-Sekunden-HTTP-Limit und gab 504 zurück; der Server blieb erreichbar. Andere reale 4B-Anfragen gelangen. Das sind Ressourcen-/Latenzgrenzen, kein Nachweis garantierter Inferenzstabilität.
- Ein realer Browser-Replay fand die neuen geöffneten Rechercheoptionen über einer Quellenreferenz. Der Klick wurde vom Overlay abgefangen. Die Optionen schließen jetzt beim Senden und beim Vergleichsstart; die Testreise öffnet die Vergleichsoptionen später bewusst wieder.
- Es gab keinen nachgewiesenen fremden Portkonflikt. Der anfängliche vorhandene Server wurde nur nach Prüfung von Kommando und Eltern-Kind-Beziehung geordnet migriert. Co-residente Server auf anderen Ports und vorbestehende Ollama-Worker blieben unangetastet.

## Implementierte Änderungen

1. Expliziter macOS-LaunchAgent-Modus über `./klima start|stop|restart|status|logs`, ohne KeepAlive/Restart-Schleife. Startprüfung, Instanzidentität, Kernel-Locks, Portvorprüfung, konkrete Kindhandles, Signalbehandlung und begrenzte rotierende Logs. Liveness und Ressourcen-Readiness sind getrennt. [Betriebsvertrag](LOCAL_RUNTIME_RECOVERY.md).
2. Anfragegebundener serverseitiger Einzelturn-Abbruch und Disconnect-Erkennung. Ein kurzer eigener Providertransport ist die Abbruch-/Nativefehlergrenze; ein Abbruch wird vor Persistenz geprüft. Keine Veränderung der gefrorenen Provider-/Promptdateien oder alten Qualifikationsartefakte. Die technische Ausführungsart ist damit ein neuer Engineeringfaktor, kein neues unabhängiges Qualitätslabel.
3. Strukturell geänderte Chatoberfläche: eingeklappte Forschungsnavigation, mobile Sidebar, zentrale Nachrichten, eigener kompakter Auto-Grow-Composer, Rechercheoptionen als temporäres Panel, dezente Aktionen und Trace unter „Mehr“, Quellen-Drawer. Durchgängig Light-only; alle vorhandenen Arbeitsräume bleiben erreichbar. Die Fähigkeitsbeschreibung ist kürzer und nennt konkrete Einstiege.
4. Lesender Audit des tatsächlichen zweiten Branch-HEAD und isolierte Codegegenbeispiele. Keine ungeprüfte Modulübernahme. Separates Drei-Klassen-Metrikmodul mit expliziten Nennern, ERROR-Spalte und fehlenden Referenzen als null. Unbeschriftete Holdout-Kandidaten wurden vor Experimenten auf ihnen eingefroren. (Vergleichsbericht nicht veröffentlicht.)
5. [Architekturentscheidung zu AWS](../adr/0001-keep-storage-retrieval-and-inference-separate.md): Speicherung, Retrieval und Inferenz bleiben getrennt; keine Migration oder Ressourcenanlage.

## Die Pflichtfrage und reale Antwortbeispiele

Die berichtete Evidenzlücke für „Was kannst du mir denn sagen?“ ließ sich am tatsächlichen HEAD im automatischen Modus nicht reproduzieren. Bereits die Baseline routet diese Formulierung als `product` mit `PRODUCT_CAPABILITIES_NOT_MUNICIPAL_FACTS`, ohne Retrieval und mit `query_plan.method=NONE`. Der Ergebniszustand ist GENERAL_ANSWER. Diese Produktfähigkeiten werden bewusst deterministisch beschrieben; der Antwortbeleg weist deshalb `product-capabilities-v1` und **nicht** eine angebliche 4B-Inferenz aus. Ein expliziter Experiment-/Researchmodus bleibt eine andere Anfrage. Ein alter Prozessstand oder expliziter Modus ist als Ursache des früheren Screenshots nicht nachgewiesen.

Der reale neunzügige Chrome-Lauf im aktuellen Backendstand enthält zusätzlich echte Qwen3-4B-Inferenz für „Erkläre mir RAG.“ und eine quellengebundene Teilantwort auf die Wärmeplanungsfrage. Der Modelltext erklärt RAG als Retrieval-Augmented Generation mit abgerufener externer Information; dies ist ein echtes Antwortbeispiel und keine unabhängige Qualitätsschätzung. Die kommunale Antwort identifiziert den beauftragten Akteur in Nennslingen; der nachfolgende Organisationswunsch benutzt den gebundenen Eltern-Graph statt neu erfundener Beziehungen. Die Rohantworten und Originalpassagen bleiben privat in `generated/runtime-assistant-final-01/turns-private.json`.

Der Quellenpfad dieses Beispiels hat einen Evidence-Anker, Original-SHA256 `8551b7fe1cf40e90641e07f3a841337e750c29de5ce56ee7d0ba5f7d3d59e00c`, Passage-SHA256 `69985a92e3c0d08f59f6a3da97c0d92f653093a96bef6a449fac4b8279b82f3d`, vier Graphknoten und zwei Kanten. Die echte Originalöffnung bestätigte HTTP 200 und CSP-Sandbox. Das belegt Herkunft/Verknüpfung, keine Vollständigkeit, unabhängige Entailmentprüfung oder GraphRAG-Überlegenheit.

Die neun Zustände: GENERAL_ANSWER, GENERAL_ANSWER, PARTIAL, PARTIAL, CLARIFICATION_REQUIRED, INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE, GENERAL_ANSWER. Die absichtlich unbeantwortbaren numerischen/fachlichen Fälle werden nicht in erfolgreiche Faktenantworten umetikettiert. GENERAL, RESEARCH, COMBINED und kontrollierte EXPERIMENT-Konfigurationen bleiben getrennt; eine vollständige unabhängige Intent-/Entitäts-/Follow-up-Qualitätsmessung fehlt.

## Tatsächliche Prüfungen und negative Ergebnisse

| Prüfung | Ergebnis und Reichweite |
|---|---|
| Anfangs-Curl | Sandbox HTTP 000, tatsächlicher Host HTTP 200; Prozesshierarchie gelesen |
| LaunchAgent-Start, Stop/Restart, Doppelstart, unabhängiger GET | Real ausgeführt; nach Beendigung des Startkommandos blieb die von launchd mit PPID 1 geführte Laufzeit erreichbar |
| Übergänge des neuen Controllers | Zwei anfängliche Timingfehler real gefunden und korrigiert: transienter Startzustand und noch nicht entfernte Jobregistrierung nach Portfreigabe; Regressionstests vorhanden |
| Fokussierte Regressionen | 54 Fälle im relevanten Conversation-/Assistant-/Runtime-Umfang bestanden; elf zusätzliche Runtime-/Abbruch-/Readiness-/Metrikfälle zuletzt bestanden |
| Erster größerer Ressourcenlauf | 563 PASS, 99 FAIL, 31 ERROR, 6 SKIP bei zeitgleichem HTTP-507-Reserveblocker; kein Voll-PASS daraus abgeleitet |
| Erholter öffentlicher Replay | **701 PASS, 6 SKIP, 21,90 s**, `generated/runtime-public-final-01.log` |
| Vollständiger Owner-Replay | **749 PASS, 6 SKIP, 25,47 s**, `generated/runtime-owner-final-01/pytest.log`; Originalhash-/Cleanupbeleg separat |
| 4B-Acht-Token-Probe | HTTP 200, 10,48 s; Model-Load 6,51 s; anschließend `/api/ps` leer. Der Rohtext war absichtlich tokenbegrenzt, keine erfolgreiche vollständige Erklärung daraus abgeleitet |
| Parallele reale HTTP-Einzelturns | Beim kontrollierten Überlappungstest 429 für die zweite Modellanfrage, 499 für Abbruch, kein abgebrochener Turn gespeichert; danach echte 4B-Antworten in 11,15/9,85 s und Modellfreigabe. `generated/runtime-cancel-02/receipt.json` |
| Abbruch bei geladenem 4B-Modell | Zusätzliche Proben teils an kaltem Provider-Timeout oder nachfolgendem HTTP 507 gescheitert. Frühere erfolgreiche Zwischenassertionen werden nicht zu einem vollständigen Stabilitäts-PASS hochgestuft |
| Nativefehler-/Deadlinegrenze | Eigene reale Transport-Unterprozesse für Abbruch und Deadline beendet und eingesammelt; Folgeaufruf möglich. Kein fremder Prozess beendet |
| Echter Providerfehler | Isolierter realer Web-/Providerprozess mit injiziertem HTTP 503: Turn ERROR über HTTP 200, nächste Produktanfrage erfolgreich, Health 200, Server überlebt. `generated/runtime-provider-fault-01/receipt.json`; keine echte Modellqualitätsmessung |
| Neunzügiger aktueller 4B-Chrome-Workflow | PASS_DEFINED_TECHNICAL_SCOPE, Originalöffnung, Kontextbezug, Reload, sechs Breiten 320–1920 px. `generated/runtime-assistant-final-01/receipt.json` |
| Neue Chatstruktur | Echte Screenshots 320/375/768/1440 px, kein horizontaler Overflow; mobile Sidebar, Escape und Shift+Enter geprüft. Edit/Retry/Suche wurden im erweiterten Replay erreicht; ein zu breiter verschachtelter Summary-Selektor wurde im QA-Skript korrigiert. Der korrigierte erweiterte Replay besteht: `generated/runtime-ui-final-02/receipt.json` |
| Workbench-Replays | Erster Versuch findet Overlay-Klickblockade. Weiterer generativer Versuch wartet vergeblich auf eine Citation; dieser Lauf ist fehlgeschlagen und wird nicht als Methodenvergleich-PASS ausgegeben. Neue explizite Trennung von Quellenbaseline und generativer Vergleichsbaseline dient der Fehlerlokalisierung |
| Cross-Branch-Implementierung | Exakte gepinnte Quellen gelesen, synthetische Gegenbeispiele reproduziert; keine Originalbenchmark-Qualitätszahlen erzeugt |

Die sechs regulären Skips sind fünf nicht ausdrücklich aktivierte Disposable-Neo4j-Livefälle und ein optionales nicht verteiltes D053-Original. Frühere Harnessfehler (falscher direkter Modulaufruf, falscher Playwright-Argumentort, verschachtelter Summary-Selektor) sind keine Anwendungserfolge. Die späteren korrekten Aufrufe ersetzen ihre fehlgeschlagenen Resultate im jeweils benannten Umfang.

## Funktionsmatrix und offene Gates

PASS bedeutet hier ausschließlich den genannten realen technischen Pfad. „Vorhanden / nicht aktuell vollständig geprüft“ wird nicht zu Ende-zu-Ende-Nutzbarkeit umgedeutet.

| Funktion/Gate | Aktueller Evidenzumfang |
|---|---|
| SERVER_RELIABILITY | Start-/Stop-/Status-/Restartmechanik real geprüft; keine Langzeit- oder Ressourcenmangelgarantie. Abschluss-GET separat |
| REAL_LLM_INFERENCE / GENERAL_CONVERSATION | Begrenzter PASS mit echtem 4B; kalte Starts können kontrolliert fehlschlagen |
| GROUNDED_RESEARCH / CITATION_INTEGRITY | Beispielpfad mit echter 4B-Synthese, Originalöffnung und Hashankern PASS; unabhängige Antwortqualität NOT_EVALUATED |
| MULTI_TURN | Neunzügiger Pfad, gebundener Follow-up-Graph, Rückfrage und Reload PASS; breites Coreferenz-/Entitybenchmark fehlt |
| INTENT_ROUTING | Pflichtfrage im Automatikmodus PASS; synthetische Grenzfälle und aktuelle Conversation-Tests; keine allgemeine Intent-Accuracy behauptet |
| INFERENCE_CANCELLATION | Einzelturn-Mechanik/Startup-Abbruch/Prozessgrenze geprüft; geladene kalte Inferenz und Forschungsjob-Abbruch nicht pauschal freigegeben |
| ERROR_RECOVERY | Realer injizierter Providerfehler überlebt; bestehende Gesprächsdaten erhalten; wechselnder Reserveblocker bleibt offen |
| Neuer Chat, Edit, Retry, Suche, Export | Implementiert; explizite reale Shell-Replayresultate getrennt dokumentiert, keine bloße Sichtbarkeitsprüfung |
| COMBINED | Implementierter getrennter Research-/General-Datenfluss; aktuelle vollständige reale Freigabe noch offen |
| BM25/Dense/Hybrid/Graph/SQL/Graph-RAG | Vorhandene native Adapter mit technischen Tests; aktuelle reale sechsarmige Vergleichsreise nicht durch den 4B-Einzelfall ersetzt |
| GRAPH_DATAFLOW / Graphablation | Hash-/Pfad-/Kontextreceipts vorhanden, gebundener Antwortgraph real gezeigt; keine neue unabhängige Wirkungsablation abgeschlossen |
| METHOD_COMPARISON | Gleiche-Snapshot-/Generatorverträge implementiert/getestet; tatsächlicher neuer Vollreplay muss im eigenen Artefakt erfolgreich sein |
| Corpus Explorer, Datenvisualisierung, Diagnose | Implementiert; eigene tatsächliche Journeys getrennt, keine Coveragebehauptung aus sichtbaren Menüs |
| Evaluation/Metrics | Vorhandene Frameworks plus neue Missingness-/Policy-Metriken getestet; kein belegter vorhandener 45-Fragen-Benchmark |
| Human Review, Referenz-, Claim-, Citation-Pair-, Aspect-Review | Protokolle und technische Tests vorhanden; keine unabhängigen Humanurteile erzeugt. Vollständige aktuelle menschliche Nutzungsabnahme offen |
| Audit Trail / Session Isolation / Security | Umfangreiche Owner-/Public-Verträge bestanden; CSRF-/Ownerbindung für Abbruch, loopback-only. Kein externer Penetrationstest |
| LIGHT_ONLY / STRUCTURAL_CHAT_REDESIGN / COMPOSER | Implementiert und technisch-visuell im benannten Umfang geprüft; kein Excellence- oder menschliches UX-PASS |
| SOURCE_EXPERIENCE / RESPONSIVE / VISUAL_QA | Drawer, reale Originalöffnung und genannte Screens geprüft; Overlayregression wird separat nachgeprüft |
| ACCESSIBILITY | Fokusmarkierung, Sidebar-Tastatur/Escape, Shift+Enter und grundlegende Semantik geprüft; Screenreader-/WCAG-Abnahme NOT_TESTED |
| UX_HUMAN_ACCEPTANCE | PENDING; voriger menschlicher Ablehnungsbefund bleibt bestehen, bis Menschen neue Fassungen beurteilen |
| CROSS_BRANCH_AUDIT | Gepinnter Codeaudit und ausgewiesene synthetische Gegenbeispiele erfolgt |
| POLICY_TEMPORAL_REASONING | Anforderung/Begriffe und Vergleichsrisiken dokumentiert; keine vollständige integrierte Policy-Status-/Supersession-Engine freigegeben |
| BENCHMARK_REPRODUCIBILITY / RETRIEVAL_EVALUATED / ANSWER_QUALITY_EVALUATED | Der behauptete 45-Fragen-Bestand wurde vom Nutzer als Fehlinformation korrigiert; kein gültiger Vergleich auf dieser Basis. Ein neuer unabhängiger Policybenchmark ist erforderlich. 96/28 bleiben unbeschriftete beziehungsweise zu reviewende Materialien; keine Eigenlabels als Gold |
| SCIENTIFIC_REVIEW | REQUIRED; Holdout-Unabhängigkeit und Originalreferenzen offen |

## Visuelle Abnahmevorlage

Vorher: `generated/runtime-assistant-browser-04/conversation-1440.png` zeigt die vorherige breite Forschungsoberfläche mit ständig sichtbarer Werkzeugnavigation und formartigem Composer. Nachher: `generated/runtime-ui-review-03/empty-desktop.png`, `capabilities-desktop.png`, `chat-375.png`; zusätzlich aktuelle reale Gesprächsscreens in `generated/runtime-assistant-final-01/`. Desktop und Mobil wurden tatsächlich vom Agenten angesehen. Die neue Struktur ersetzt die dauerhafte Dashboardnavigation durch Konversation mit ausklappbaren Werkzeugen; Nachrichten und Quellen bleiben prüfbar. Die Bilder sind lokale Abnahmematerialien, keine menschliche UX-Freigabe. Menschen sollen dieselben General-/Research-/Follow-up-/Source-/Stop-/Retry-Aufgaben anhand beider Fassungen beurteilen.

## Ressourcen und Sicherheitsentscheidung

8 GiB RAM ist die feste Maschinenbegrenzung. Beispiele: zunächst 5,34 GiB Swap belegt bei 6 GiB Allokation und 29 % vom System gemeldeter freier Speicher; zwischenzeitlich 6,90 GiB belegt bei 8 GiB Allokation. Diese macOS-Prozentangabe ist keine gemessene zusätzliche physische Modellreserve. Ein späterer Messpunkt vor Neustart: 4806,44 MiB Swap belegt, 6 GiB Allokation, 43 %, 18503221248 freie Plattenbytes. Kalte Modellinitialisierung, Browser und co-residente Anwendungen konkurrieren um Ressourcen. Es wurde kein absichtliches OOM erzeugt und kein globaler Swap-/Cache-Reset durchgeführt.

Für spätere Forschungspartner reichen Loopback- und Single-Inference-Bounds allein nicht als externer Zugang. Noch erforderlich: Rechtefreigaben pro Quellenfamilie, abgesicherter Zugang/Transport, nachgewiesene Sitzungsisolation unter realer Mehrnutzerlast, belastbare Kapazität, verständliche 429/507-States, begrenzte Logs und ein Budget für externe Inferenz nur nach expliziter Konfiguration/Freigabe. Keine API-Schlüssel im Frontend oder neuen Quelltexten. Kein unsicherer Tunnel.

## Nächste menschliche Entscheidungen

1. Der Nutzer hat die 45-Fragen-Angabe als Fehlinformation korrigiert. Keine weitere Anforderung dieser nicht vorhandenen Artefakte. Einen neuen Policybenchmark aus tatsächlich vorhandenen Quellen registrieren und unabhängig referenzieren; die 96 Kandidaten/28 Review-Aufgaben bleiben die nachweislich vorhandene Arbeitsgrundlage.
2. Eine belastbare Kapazitätsentscheidung für wiederholte 4B-Inferenz und Browser-/Mehrnutzerbetrieb treffen. Reserven nicht absenken. Optionaler externer Provider oder andere Hardware ist eine gesonderte Freigabeentscheidung, keine versteckte Ausweichlösung.
3. Unabhängige Reviewer und Verwahrung des neuen Holdouts bestimmen; 96 Kandidaten/28 Reviewaufgaben fachlich bearbeiten.
4. Neue reale Screenshots und Aufgabenläufe menschlich abnehmen. Danach erst menschliches UX-Gate aktualisieren.

Die Gesamt-Definition-of-Done ist damit noch nicht erreicht. Fehlende Benchmarks, Policy-Temporalintegration, vollständige aktuelle Funktionsabnahme und menschliche Freigaben bleiben konkret sichtbar.

## Korrektur der wissenschaftlichen Ausgangsangabe

Der Nutzer hat klargestellt, dass die angefragten 45-Fragen-Datensätze nicht vorliegen und die frühere Angabe Fehlinformation war. Entsprechende Ergebniszahlen werden nicht weiter als vorhandene Benchmarkresultate verwendet. Die tatsächlich im Branchcode stehenden Replaypfade sind ein Codebefund, kein Datensatznachweis. Ein neuer gemeinsamer Policybenchmark benötigt verfügbare Originale, einen vorab registrierten Split und unabhängige Referenzannotation.

## Abschließender technischer Readback

- `generated/runtime-ui-final-02/receipt.json`: PASS_DEFINED_TECHNICAL_SCOPE für Screenshots, Responsive/Keyboard, Edit, Retry, Reload, Suche, Export und tatsächlich gesendeten erfolgreichen Serverabbruch. Menschliche Abnahme weiterhin PENDING.
- Die native Vergleichsreise `runtime-workbench-final-03` führte fünf Retrievalarme aus, aber alle generativen Turns waren ERROR/ProviderUnavailableError; Original-COMPLETED bedeutet dort nur abgeschlossenen Methodenaufruf. Der Baseline-Port 11434 war verschwunden. Daher ausdrücklich **kein METHOD_COMPARISON_PASS** aus diesem Export. Readiness prüft jetzt die exakten Inventare; expliziter Restart startete einen eigenen Baseline-Worker aus den vorhandenen 0,6B-Gewichten. Keine fremde PID beendet.
- Ein anschließender Replay überschritt das alte 30-Sekunden-Browserfenster für den gesamten Vergleich. Das QA-Fenster wurde auf begrenzte 180 Sekunden für bis zu sechs sequenzielle Providerbudgets gesetzt. Der nächste Versuch wurde bereits beim Sitzungsstart vom wieder unterschrittenen Ressourcen-Gate blockiert. Ein erfolgreicher gesamter neuer Vergleichs-/Graph-/Exportlauf bleibt deshalb offen.
- Der neue warmgeladene Abbruch-Replay ist vorbereitet, wurde nach erneutem Reserveverlust **nicht** mit weiterem Modellladen ausgeführt. Kalte Abbruch-/Timeoutversuche und ihre Fehler bleiben dokumentiert; keine allgemeine geladene-Inferenz-Freigabe.
- Letzter vollständiger Public-/Owner-Replay: 701/749 bestanden, jeweils sechs Skips, vor der letzten Inventar-Readiness-Ergänzung. Der abschließende gezielte Umfang mit dieser Ergänzung: **11 PASS**. Ein weiterer vollständiger Lauf am finalen Codezustand wurde bei fehlender Reserve nicht erzwungen; die vorherigen grünen Gesamtläufe werden nicht als finale vollständige Abnahme umetikettiert.
- Ruff über alle geänderten Pythonmodule, JS-Syntax, Compile und Diff-Whitespace geprüft. Der vorbereitete Quell-Diff wurde mit Gitleaks gescannt: keine Funde; der abschließende staged-Diff wird vor Commit erneut geprüft.
- Tatsächlicher Host-Readback am 18.11.2026, 10:12 UTC: LaunchAgent aktiv, Supervisor-PID 4010, **GET /healthz HTTP 200**, **GET /readyz HTTP 507** mit Ressourcenblockierung. Beide Ollama-`/api/ps` lieferten leere Modelllisten. 15454773248 freie Plattenbytes (14,39 GiB), 8192 MiB Swap allokiert / 6579,62 MiB belegt; vom System gemeldeter freier Speicher 25 %. Quelle: `generated/runtime-resources-final.json`, `runtime-final-liveness.json`, `runtime-final-readiness.json`.

Der Webserver ist bei diesem Readback online, der Assistant ist wegen des unveränderten Reservegates **nicht einsatzbereit**. Es läuft keine automatische Restart-/Inferenzschleife. Weitere schwere Replays sind bis zu belastbarer Kapazität gestoppt. Die nächste operative Maßnahme ist eine bewusste Kapazitätsentscheidung; kein Korpus-/Modelllöschen und kein gelockertes Gate.
