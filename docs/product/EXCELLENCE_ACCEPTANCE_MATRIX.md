# Excellence Acceptance Matrix (Stand 19.11.2026)

Spalten: **Impl** = Code vorhanden · **Tech** = automatisierte Tests · **Real** = Lauf auf echtem Snapshot · **Human** = menschliche Abnahme.
Werte: PASS (im genannten Umfang) · PARTIAL · OPEN · FAIL. Kein Eintrag ist eine Excellence-Freigabe.

| Req | Impl | Tech | Real | Human | Evidenz / Lücke |
|---|---|---|---|---|---|
| R1 Routing lokaler Fakten | PASS | PASS | PASS (1 Dialog) | OPEN | `5208893`; Nennslingen Turn 1 jetzt mit Quelle |
| R1 Aspekt-Folgefragen | PASS | PASS | PASS (1 Dialog) | OPEN | Turn 2 nennt IfE GmbH/OTH Amberg-Weiden mit Beleg |
| R1 Korrekturen | PARTIAL | PASS | PASS (1 Fall) | OPEN | nur Muster „Nein, ich meinte X, nicht Y“ |
| R1 Antworttypen | PARTIAL | PASS | PASS | OPEN | OUTDATED_EVIDENCE wird nie gesetzt (kein Aktualitätsmodell) |
| R1 Antwortqualität (4B-Synthese) | PARTIAL | – | OPEN | OPEN | diese Runde nur extraktiv geprüft |
| R2 Claim-Provenienz | PASS | PASS | PASS | OPEN | SHA/Offsets/URL pro Anker |
| R2 Entailment-Prüfschritt | OPEN | – | – | OPEN | nur Hinweisfilter, keine Support-Klassen |
| R2 Injection-Testset | PARTIAL | PARTIAL | OPEN | – | Signalfilter vorhanden, kein adversariales Set |
| R3 2 056 Gemeinden im Register | PASS | PASS | PASS | – | Register |
| R3 10-Stufen-Coverage-Dashboard | OPEN | – | – | OPEN | |
| R4 Change Detection / Scheduling | OPEN | – | – | – | |
| R4 Snapshot-Versionierung | PASS | PASS | PASS | – | `64710fca` eingefroren, `ac7c7649` Recovery |
| R5 Ereignisunterscheidung (Suche) | PARTIAL | PASS | PASS (Lücke korrekt erkannt) | OPEN | kein Ereignismodell, keine Stichtagsabfrage |
| R6 Typisierte Spec + Validator | PASS | PASS | PASS | OPEN | `28e121a` |
| R6 Tabelle/Balken im Chat | PASS | – | PASS (Chrome, 1440/375, keine Page-Errors, kein horizontaler Seitenüberlauf, Sortierung) | OPEN | Screenshots `generated/claude-excellence-ui-01/` |
| R6 Zeitleiste, Karte, Netzwerk als Spec | OPEN | – | – | – | |
| R6 „Gemeinde hinzufügen“ zur Visualisierung | OPEN | – | – | – | |
| R7 Sechs-Arm-Vergleich | PARTIAL | PASS | FAIL (letzter Lauf Provider/Gate) | – | |
| R7 Latenz pro Turn | PASS | PASS | PASS | – | `server_timing` |
| R7 unabhängige Ground Truth | OPEN | – | – | OPEN | Gate I |
| R8 Dialog-Suite (≥ 20 Dialoge) | OPEN | – | 1 Dialog | OPEN | |
| R9 Lückenerklärung | PASS | PASS | PASS | OPEN | Turns 3/6, gegen Ledger verifiziert |
| R10 Typisiertes Feedback | PARTIAL | PARTIAL | – | OPEN | |

## Gemessener Dialog (realer Snapshot `64710fca`, extraktiv, 19.11.2026)

| Turn | answer_type | Server-ms | Inhalt |
|---|---|---|---|
| Stand Wärmeplanung Nennslingen | PARTIALLY_ANSWERED | 915 | Wärmeplanungsseite Nennslingen, AGS 09577151 |
| Wer ist dort zuständig? | PARTIALLY_ANSWERED | 407 | (Originalzitat nicht veröffentlicht) |
| Wann beschlossen? | INSUFFICIENT_EVIDENCE | 1207 | Lückenerklärung; Ledger: 56 Units, keine mit Beschluss und Jahr |
| Vergleich mit 3 ähnlichen Gemeinden | PARTIALLY_ANSWERED | 5074 | Raitenbuch, Polsingen, Bergen nach angezeigter Regel |
| Visualisiere die Unterschiede | PARTIALLY_ANSWERED | 47 | Spec aus dem Vergleich, ohne neue Recherche |
| Korrektur Beauftragung ≠ Fertigstellung | INSUFFICIENT_EVIDENCE | 2444 | Korrektur als Event, ehrliche Lücke |

## Bekannte Defekte (offen)

1. Die Evidenzauswahl bevorzugt keine Statussätze. Beispiel: Raitenbuch zeigt generischen Einleitungstext.
2. Im konfigurierten 4B-Modus kann die Synthese den Vergleichsvorspann (Auswahlregel) überschreiben. Ungeprüft.
3. `./klima restart`: Port 8828 war beim Neustart einmal (1 von ~8 Neustarts) noch belegt. Der Start wurde abgelehnt, es wurde nichts beendet. Ein expliziter Neustart lief danach sauber.
4. Playwright-Browser-Bundle passt nicht zur installierten Version. Die UI-Prüfung lief über das System-Chrome, es gab keinen Download.

Gates: A PARTIAL · B PARTIAL · C OPEN · D OPEN · E PARTIAL · F PARTIAL · G PASS (keine automatische Korpusänderung) · H PARTIAL · I OPEN · J OPEN → **QUALITY_REVISION_REQUIRED, SCIENTIFIC_VALIDATION_PENDING, HUMAN_ACCEPTANCE_PENDING**.
