# Prototyp-Status 19.11.2026: Bayern-Abdeckung, 4B-Konversation, Zeit, Visualisierung

**Gesamtstatus:**

- `QUALITY_REVISION_REQUIRED` (bekannte Restfehler: siehe §9)
- `SCIENTIFIC_VALIDATION_PENDING` (keine unabhängigen Labels)
- `HUMAN_ACCEPTANCE_PENDING`

`PROTOTYPE_TECHNICAL_ACCEPTANCE_READY` ist **nicht** erreicht. Gründe: siehe §9.

Branch `feat/conversational-research-v3`, nur lokal. Laufzeit-Snapshot `d23b38c6` (Eltern `ac7c7649` und `64710fca` unverändert). Rückwechsel: `./klima use default && ./klima restart`.

## 1. Gemeindeabdeckung (Coverage-Matrix, alle 2 056 Gemeinden)

Reproduzierbar: `scripts/coverage/coverage_matrix.py`. Dashboard: `/coverage`. API: `/api/coverage/*`.

| Stufe | 64710fca (eingefroren) | d23b38c6 (Laufzeit) |
|---|---|---|
| Amtliche Identität (Anschriftenliste der Gemeindeverwaltungen, statistikportal.de, Stand 31.01.2026) | 2 056 | 2 056 |
| L5: eigene Quellen mit Wärmeplanungsstellen | 555 | **597** |
| L4: eigene Quellen indexiert, kein Wärmeplanungstreffer | 1 178 | 1 251 |
| L3: archiviert, nicht indexiert | 12 | 14 |
| L2: nur in fremden Quellen erwähnt (Erwähnungsstufe C) | 195 | 127 |
| L1: Abruf versucht, kein Dokument | 116 | 67 |
| Gemeinden mit Dokumenten | 1 745* | **1 862** |
| Gesperrt durch robots.txt oder Zugriffsregeln (nicht erneut abgerufen) | 51 | 52 |
| Weiterleitung auf nicht amtlich bestätigte Domain | 186 | 97 |

\* Die Matrix zählt nur die Ledger des Snapshots 64710fca. Die früher berichtete Zahl 1 782 enthält bereits den Recovery-Ledger ac7c7649.

**Ursache der 274 Gemeinden ohne Dokumente** (`scripts/coverage/zero_document_diagnosis.py`): 178 waren als `UNVERIFIED_REDIRECT_DOMAIN` blockiert. Die Startseite (Wikidata-Kandidat) leitete auf eine andere Domain weiter, meist die einer Verwaltungsgemeinschaft. Generische Korrektur: Ein Weiterleitungsziel gilt als bestätigt, wenn es zur E-Mail-Domain einer **amtlich gelisteten Verwaltung** dieser Gemeinde gehört. Dokumente von dort tragen die Kennzeichnung `OFFICIAL_ADMINISTRATION_DOMAIN`, gelten also als gemeindeübergreifende Quelle. Gezielter Neuabruf über einen eingefrorenen Plan (205 Gemeinden; robots- und zugriffsgesperrte ausgenommen), Crawl-Policy unverändert, sequenziell. Ergebnis: **+80 Gemeinden, 177 Dokumente, 5 932 Textabschnitte**.

**Restlücke:**

- 194 Gemeinden ohne eigene Dokumente: 52 gesperrt, 97 mit nicht bestätigter Weiterleitung, Rest erfolglose Abrufe.
- 127 davon sind über Erwähnungen in anderen Quellen auffindbar (gekennzeichnet als Erwähnung, nicht als Geltung).
- **Fachliche Lücke:** Nur 597 Gemeinden haben Wärmeplanungsstellen in eigenen Quellen.

**Landesweite amtliche Quellen** (geprüft, nicht eingebunden):

- Energie-Atlas Bayern, „Planungsgrundlagen Wärme“: im Katalog nur als WMS (Kartenbilder) gelistet, kein Status je Gemeinde, Lizenz ungeklärt.
- Landtagsanfrage Drs. 19/9659 (Dezember 2025) zum Vorlagestand der Wärmepläne: Kandidat, noch nicht abgerufen.

## 2. Erschlossene Quellenarten

- Kommunale Webseiten (HTML) und verlinkte PDFs, auch über Verwaltungsgemeinschafts-Domains
- Amtliches Gemeindeverzeichnis (Identität, Kontakte)
- Erwähnungen in fremden Quellen (Stufe C)

**Nicht erschlossen:** OCR-Scans, DOCX, Ratsinformationssysteme, GENESIS, strukturierte Energie-Atlas-Daten.

## 3. und 4. Conversational AI und echte 4B-Mehrturntests

Reale E2E-Suite über die API: `tests/e2e/conversation_scenarios_real.json`, `scripts/qa/conversation_e2e_suite.py`. Sie umfasst 25 Szenarien plus 4 Forschungsmodi und deckt alle 7 Regierungsbezirke ab: große und kleine Gemeinden, mehrdeutige Namen, Tippfehler, unbekannte Orte, Gemeinden ohne Dokumente, Zeitfragen, Vergleiche, Visualisierung, Korrekturen, Feedback, Injection-Versuch und ein langes Gespräch mit 8 Turns.

Die Prüfungen sind technisch, keine Qualitätslabels:

- richtiger Gemeindebezug
- Belegstellen müssen zum Geltungsbereich gehören
- Passage-Hash per API zurückholbar
- kein Datum in der Antwort, das nicht in einer zitierten Passage steht
- Visualisierungsspezifikation gültig
- Feedback gebunden

| Lauf | Szenarien | Turns | Hinweis |
|---|---|---|---|
| Extraktiv, nach Korrekturen (`generated/claude-e2e-05`) | 25/25 | 49/49 | Vor den Korrekturen 22/23 bestanden. Gefunden wurde dabei eine gemeindeübergreifende Fehlantwort (Nennslingen-Beleg für Nittenau) |
| 4B, erster Lauf (`generated/claude-e2e-4b-01`) | 12/25 | 31/49 | **18 Turns TECHNICAL_FAILURE**. Ursache: Belegkontext überschritt die feste 2048-Byte-Modellgrenze, der Fehler kam anonym aus dem isolierten Prozess |
| 4B, Zwischenlauf (`generated/claude-e2e-4b-02`) | 18/28 | 40/53 | Zeitbudget-Abbrüche und Budget-Ablehnungen noch als technischer Fehler; Absturz im „seit Jahr“-Zeitpfad |
| 4B, Zwischenlauf (`generated/claude-e2e-4b-03`) | 21/28 | 45/53 | Transport-`TimeoutError` noch nicht abgefangen |
| **4B, final (`generated/claude-e2e-4b-04`)** | **27/28** | **52/53** | **0 × TECHNICAL_FAILURE.** Server-Latenz p50 4,5 s, p95 18,1 s, max 19,8 s. **In 18 von 53 Turns keine 4B-Zusammenfassung:** 10 wegen nicht bestandener Quellenprüfung oder Budget, 7 wegen Zeitbudget, 1 wegen unbelegtem Status; jeweils wörtliche Belege mit Grund. Restfehler S24: Die Datumsprüfung markiert das Erfassungsjahr aus Systemmetadaten (keine Quellenaussage). Das ist ein bekanntes Fehlpositiv der Prüfung |

Gefundene und generisch behobene Fehler im realen Betrieb:

1. Definitionsförmige Gemeindefragen landeten im allgemeinen Modell.
2. Folgefragen suchten die Vorfrage statt ihres eigenen Aspekts.
3. Korrekturen wurden nicht erkannt.
4. „für Photovoltaik“ wurde als Ortsname gelesen; danach kam eine ungescopte Suche mit Beleg einer fremden Gemeinde.
5. Fragezeilen aus Überschriften galten als Belege.
6. Die 4B-Antwort behauptete „Entwurf … abgeschlossen“, die Quelle sagt „vorläufig“. Jetzt wird die Antwort verworfen und die wörtlichen Belege werden angezeigt.
7. Die 4B-Kontextgrenze führte zu technischem Fehlschlag. Jetzt werden ganze Passagen innerhalb der Grenze ausgewählt; die qualifizierte Datei ist unverändert.
8. Neustart-Race bei TIME_WAIT.

## 5. Zeitliche Analysen

Ereigniskandidaten: `research/temporal/heat_planning_events.py`, Store `data/temporal/events-d23b38c6.sqlite`. 532 kommunale Kandidaten in 253 Gemeinden.

**Ereignistypen:** Erstellungsbeschluss, Beauftragung, Planungsbeginn, Entwurf, Beteiligung, Planbeschluss, Umsetzung, Abschluss, Änderung, Aufhebung, Frist. Gesetzliche Fristen und Zielwerte werden getrennt geführt und in kommunalen Zeitleisten ausgeblendet.

**Zeitdimensionen:**

- Ereigniszeit aus dem Satz, mit Granularität
- Erfassungszeit aus dem Ledger
- Veröffentlichungszeit: `null`
- Systemkenntnis: Snapshot

**Weitere Regeln:**

- Modalität „geplant/vorgeschrieben“ wird getrennt von „als erfolgt berichtet“.
- Es gilt das Datum, das dem Ereignishinweis im Satz am nächsten steht.
- Keine Interpolation.

**Im Gespräch:** Zeitleiste, „seit Jahr“, „zwischen“, Stichtag (nach Ereigniszeit, mit Hinweis zum Kenntnisstand).

**Präzision:** Unbekannt. Drei Regeliterationen beruhten nur auf eigener Stichprobenprüfung. Review-Paket: 338 geschichtete Objekte für `/review`.

## 6. Visualisierungen

Typisiertes Schema `klima-visual-spec-v1` mit Validator; deterministischer Renderer, kein generierter Code.

**Vorhanden:**

- Vergleichstabelle (sortierbar)
- Balken der Fundstellenzahl, gekennzeichnet als Datenabdeckung, nicht als Fortschritt
- Zeitleiste
- Markierung geteilter Quellen
- Lücken als Lücken
- „Füge X hinzu“ erweitert Vergleich und Visualisierung

**Nicht vorhanden:** Karte, Netzwerk im Spec-Schema (der bestehende Graph-Explorer ist getrennt), Liniendiagramm oder Zeitreihe über Mengenwerte, Darstellung auf Landkreisebene. ECharts und OpenLayers wurden nicht eingebunden.

## 7. Aktualisierung

`research/bavaria/refresh.py`:

- robots-Prüfung
- bedingter Abruf (ETag, If-Modified-Since)
- Hash-Vergleich
- Versionsverkettung
- GONE und ERROR behalten die Evidenz
- begrenzter Backoff
- konfigurierbare Intervalle als Kalibrierungsannahme

Getestet gegen eine kontrollierte Quelle im Speicher. Veröffentlichung: `scripts/research/build_snapshot.py` (neuer Snapshot, atomarer Indexwechsel). Umschalten: `./klima use`.

**Nicht ausgeführt:** kein produktiver Refresh-Lauf gegen echte Quellen, kein Scheduler-Dienst (ein dauerhafter Hintergrunddienst passt nicht zur 8-GB-Vorgabe).

## 8. Methodenvergleich

`scripts/research/architecture_experiment.py`: Arme A–F, eingefrorenes Manifest, Reihenfolge mit festem Seed gemischt. Technischer Lauf auf einem 12-Fragen-**Entwicklungsset** (kein Benchmark, kein Holdout): Lauf `generated/claude-arch-03` (Commit 007ac6ac, sauberer Arbeitsbaum, Snapshot d23b38c6), 72 Aufrufe, 0 HTTP-Fehler.

| Arm | Antworttypen | mit Belegankern | wörtlich statt Generierung | p50 / p95 ms |
|---|---|---|---|---|
| A LLM-only | 12 × allgemeine Erklärung (keine Gemeindefakten) | 0 | 0 | 8 954 / 11 013 |
| B BM25 | 9 Teilantwort, 3 keine Evidenz | 9 | 7 | 4 678 / 6 410 |
| C Dense | 7 / 5 | 7 | 5 | 4 356 / 7 878 |
| D Hybrid | 8 / 4 | 8 | 7 | 6 017 / 10 038 |
| E Graph nativ | 8 / 4 | 8 | 7 | 5 412 / 8 175 |
| F GraphRAG | 12 × keine Evidenz | 0 | 0 | 289 / 908 |

Grenzen:

- F liefert auf dem aktuellen Kandidatengraphen keine Antworten (Graphabdeckung gering, bekannt).
- Die Generierung in den Forschungsarmen B–E nutzt den eingefrorenen 0,6B-Forschungsgenerator mit 700-Byte-Spannbudget und wird oft durch wörtliche Belege ersetzt. Diese Ersetzung ist pro Arm ausgewiesen; ein Generierungsvergleich ist damit **nicht** aussagekräftig.
- Eine einzige Wiederholung, Entwicklungsfragen. **Keine Methodenrangfolge ableitbar.**. Fachliche Qualität `NOT_EVALUATED`.

## 9. Offene Punkte (verhindern technische Prototypabnahme)

1. **4B-Synthese:** In 18 von 53 realen Turns wurde die Modellantwort durch wörtliche Belege ersetzt. Die Konversation funktioniert, die Modellzusammenfassung aber nur teilweise. Grund: das qualifizierte 15-s-Zeitbudget und die 2048-Byte-Grenze auf 8 GB RAM. Eine Änderung braucht eine neue Qualifikation und eine Ressourcenentscheidung des Owners.
2. **Fachliche Abdeckung:** Nur 597 von 2 056 Gemeinden haben eigene Wärmeplanungsstellen. Landesweite strukturierte Statusdaten sind nicht verfügbar oder nicht geprüft.
3. **Zeitereignisse:** Präzision unbekannt. „Abschluss“ wird teils aus einem Berichtsdatum abgeleitet. Ein menschliches Review steht aus.
4. **Visualisierung:** Karte, Netzwerk-Spec, Liniendiagramm und Landkreisebene fehlen.
5. **Vergleichszeilen:** Teils werden einleitende statt Status-Sätze gezeigt; einzelne Gemeinden ohne Zeile trotz Belegen.
6. **Refresh:** Kein produktiver Lauf gegen echte Quellen, kein Zeitplan-Dienst.
7. **Methodenvergleich:** Generierung in den Forschungsarmen ist durch das 0,6B-Budget nicht vergleichbar; der GraphRAG-Arm ist leer.
8. **CSP-Konsolenfehler:** eine Inline-Style-Verletzung und ein 404 (vermutlich Favicon), Ursache nicht geklärt.
9. **Vorbestehende Tests:** Zwei vorbestehende Fehlschläge in `research/bavaria/test_acquisition.py`, nicht Teil der Owner-Suite und bereits vor dieser Runde vorhanden.

## 10. Feedback und Validation Workbench

**Feedback v2:**

- 11 Kategorien
- Bezug auf Antwort, Aussage, Quelle oder Visualisierung
- Provenienz: Snapshot, Methode, Modell, Prompt
- Triage-Ursachen: CODE, DATA, RETRIEVAL, MODEL, UX
- `corpus_effect=NONE`
- Nicht-technischer Dialog im Chat

**Bestehende unabhängige Review-Workbench `/review`:**

- 2 verblindete Prüfende, Adjudikation, Kappa, Audit-Trail, Originalzugriff
- neu: Ein-Tasten-Urteile 1–6
- Importpfad für Ereignis-Pakete

**Keine menschlichen Urteile erzeugt.**

## 11. Browser-E2E (gerendert, echte 4B-Inferenz)

`generated/claude-browser-e2e-03/receipt.json`, System-Chrome, echte 4B-Inferenz:

- **Desktop 1440 × 1000:** 6/6 Schritte gerendert – Status, Zuständigkeit, Zeitleiste (Mainaschaff: Vergabe 10.12.2024, Bürgerinformation 18.10.2025, Abschlussbericht März 2026), Vergleich, Visualisierung, „Füge Nürnberg hinzu“. Belegdialog geöffnet, Feedback gesendet (Server 200), Coverage-Seite mit 3 Tabellen.
- **Mobil 390 × 844:** 2/2.
- 0 Seitenfehler, kein horizontaler Überlauf.
- Antwortzeiten: 4B-Turns 13–20 s, Zeitleiste und Visualisierung unter 1 s.
- Gefundene und behobene UI-Fehler: gequetschte Tabellenspalten, doppelter Hinweistext, englische Granularitätsangabe, widersprüchlicher Coverage-Text.
- Eine UX-Abnahme ist das nicht.

## 12. Ressourcen

8-GB-Mac, während des finalen 4B-Laufs (Abtastung alle 3 s):

- Swap max. 3,9 GB
- freier Speicher min. 17 % (laut System)
- Platte min. 22 GB frei (Grenze 15,06 GiB nie berührt)
- Snapshot-Bau: 58 s, maximal 0,7 GB RSS
- Ereignisbau: 4,7 s
- Recovery-Crawl: sequenziell, 21 MB Originale

Gefunden und behoben: Neustart-Race, Wrapper-Argumente. Grenzen und Reserven: unverändert.
