# Klima GraphRAG – Conversational Excellence PRD (verbindlicher Implementierungsvertrag)

Stand 19.11.2026 · Branch `feat/conversational-research-v3` · Status: **QUALITY_REVISION_REQUIRED · SCIENTIFIC_VALIDATION_PENDING · HUMAN_ACCEPTANCE_PENDING**

Diese PRD beschreibt Anforderungen. Den tatsächlichen Stand zeigt ausschließlich `EXCELLENCE_ACCEPTANCE_MATRIX.md`. Kein Abschnitt hier belegt, dass etwas fertig ist.

## 0. Baseline (gemessen am 18.11.2026, vor dieser Runde)

Reale Wiedergabe des Missionsdialogs (Nennslingen, 6 Turns) gegen die laufende Runtime auf dem eingefrorenen Snapshot `64710fca…` (`generated/claude-excellence-baseline-01/`):

| Turn | Ergebnis vorher | Ursache |
|---|---|---|
| „Was ist der Stand der Wärmeplanung in Nennslingen?“ | Allgemeines 4B-Modell: „keine Daten“ | `assistant_policy.route` schickte „Was ist …“ vor jeder Registerprüfung in den General-Arm (R2-Verstoß) |
| „Wer ist dort zuständig?“ | Wiederholung von Turn 1 | Folgefrage hängte nur die Vorfrage an; Aspekt „wer“ wurde nicht gesucht |
| „Und wann wurde das beschlossen?“ | FAQ-Überschriften ohne Bezug | kein Aspekt-/Datumsfilter |
| „Vergleiche das mit drei ähnlichen Gemeinden.“ | Rückfrage „Welche beiden …“ | kein Vergleichsgruppen-Verfahren |
| „Visualisiere die Unterschiede.“ | INSUFFICIENT_EVIDENCE | keine Visualisierung im Gesprächsfluss |
| Korrektur „Nein, ich meinte …“ | Satzung einer Genossenschaft | Korrekturen wurden nicht erkannt |

Vorhandene Stärken, die erhalten bleiben: Provenienzanker (Passage-SHA, Dokumentversion), Scope-Admission, Abbruch ohne Persistenz, Ressourcen-Gates, getrennte General-/Research-Arme, Review-Protokolle, 796 bestandene Tests bei Übergabe.

## Gemeinsame Regeln für alle Anforderungen

- Ein Unit-Test allein erfüllt keine Anforderung. Nötig sind Technik + realer Korpuslauf + gegebenenfalls menschliche Abnahme.
- Kommunale Fakten nur aus dem Bestand. Fehlende Evidenz ist kein Nachweis, dass etwas nicht existiert.
- Keine selbst erzeugten Gold-Labels. Automatische Scores sind keine kalibrierten Wahrscheinlichkeiten.

---

## R1 – Conversational AI

- **Problem:** Mehrturn-Recherche scheiterte am ersten Turn (siehe Baseline).
- **Nutzerbedürfnis:** Gemeinde, Thema und Aspekt nennen und natürlich nachfragen, ohne IDs einzugeben.
- **Funktion:** Pipeline Context Resolution → Intent/Entity (Gemeinderegister) → Aspekt → Retrieval je Aspekt → Admission → strukturierte Antwort → optional Visualisierung. Einfache Faktenfragen kommen ohne Modellaufruf aus (extraktiv) oder mit genau einem Syntheseaufruf.
- **Antworttypen:** `answer_type` ∈ {ANSWERED, PARTIALLY_ANSWERED, CLARIFICATION_REQUIRED, INSUFFICIENT_EVIDENCE, CONFLICTING_EVIDENCE, OUTDATED_EVIDENCE, TECHNICAL_FAILURE} sowie GENERAL_EXPLANATION_NOT_MUNICIPAL_FACT. Der Typ wird beim Speichern aus dem Evidenzstatus abgeleitet und nie nur für das Frontend gesetzt.
- **Nichtfunktional:** extraktiver Turn p95 < 5 s, 4B-Turn innerhalb des 45-s-Serverlimits; Kontextbudget ≤ 6000 Zeichen effektive Frage; höchstens eine Recovery-Stufe pro Turn.
- **Komponenten:** `assistant_policy`, `conversation_state`, `conversation_aspects`, `conversation_compare`, `conversation.py` (Engine), `visual_spec`.
- **Fehlerfälle:** mehrdeutiger Ortsname → Rückfrage; unbekannter Ort → keine Ortsannahme; Korrektur → nur die Suchanfrage ändert sich, gespeicherte Turns und Quellen bleiben unverändert.
- **Akzeptanz:** Die 12 Szenarien in §15 der Mission werden auf dem realen Snapshot reproduziert, mit dokumentierter Soll- und Ist-Ausgabe (`docs/product/E2E_ACCEPTANCE_SUITE.md`, offen).
- **Tests:** `test_assistant_modes`, `test_conversation_aspects`, `test_conversation_compare`, Dialogreplay-Skript (zu versionieren).
- **Menschliche Abnahme:** Der Owner führt den Nennslingen-Dialog und zwei eigene Dialoge und bewertet Kontextfortführung und Verständlichkeit.
- **Abhängigkeiten:** Gemeinderegister, Indizes, 4B-Modell.

## R2 – Datenfundierte Bayern-Antworten

- **Problem:** Definitionsförmige Fragen zu Gemeinden landeten beim Modellwissen.
- **Funktion:** Das Routing prüft das Register und lokale Faktenhinweise (Stand, zuständig, beschlossen, Gemeinde …) vor dem General-Arm. Jede Aussage trägt Claim-ID, Evidenz-ID, Dokumentversions-SHA, Passage-SHA, URL, Offsets und Gemeindebezug.
- **Offen:** separater Entailment-Prüfschritt (direkte / teilweise / indirekte Unterstützung, Widerspruch, fehlend). Heute gibt es nur einen technischen Hinweis- und Scopefilter (`support_status=VERBATIM_SOURCE_STATEMENT_NOT_INDEPENDENT_ENTAILMENT`).
- **Prompt Injection:** Das Signal `SOURCE_INJECTION_SIGNAL` existiert. Ein adversariales Testset mit realen Dokumentpassagen fehlt.
- **Akzeptanz:** 0 unbelegte kommunale Fakten in den kritischen Szenarien. Entailment-Stichprobe von unabhängigen Prüfenden bewertet.

## R3 – Geografische Abdeckung

- **Funktion:** Alle 2 056 Gemeinden im Register. Abdeckung in 10 getrennten Stufen (vorhanden … wissenschaftlich prüfbar). Dashboard nach Gemeinde.
- **Stand:** Register und Coverage-Berichte vorhanden (`CORPUS_COVERAGE_20261118.md`). Ein Dashboard mit den 10 Stufen fehlt. Lückenschließung nur über genehmigte, versionierte Snapshots (Präzedenzfall: 37 Startseiten → `ac7c7649…`).
- **Akzeptanz:** Je Gemeinde maschinenlesbare Stufen 1–10. Stufe 8 („fachlich relevant“) nur mit Review-Herkunft.

## R4 – Aktualität

- **Funktion:** Source Registry → Change Detection (ETag/Last-Modified/Hash) → Safe Fetch → neuer Snapshot mit Verweis auf den Vorgänger. Alte Snapshots bleiben reproduzierbar. Intervalle sind konfigurierbar und als Kalibrierungsannahme gekennzeichnet.
- **Stand:** Snapshot-Versionierung und Relokation vorhanden. Geplante Discovery und Change Detection fehlen. „Letzter Abruf“ ≠ „letzte sachliche Aktualisierung“.

## R5 – Temporale Intelligenz

- **Funktion:** Zeitarten getrennt erfassen: Veröffentlichung, Ereignis, Gültigkeit, Erfassung, Änderung. Ereignistypen: Beauftragung, Erstellungsbeschluss, Planungsbeginn, Entwurf, Beteiligung, Planbeschluss, Umsetzung, Abschluss, Frist, Aufhebung.
- **Stand:** Die Aspektschicht unterscheidet Beauftragung, Planbeschluss bzw. Fertigstellung, Beschlussdatum und Frist bei der Suche und verlangt dafür Datums- und Ereignishinweise in der Passage. Ein strukturiertes Ereignismodell und Stichtagsabfragen fehlen.
- **Akzeptanz:** Regressionstests gegen die Vermischung von Publikations- und Ereignisdatum. Reale Zeitleiste für mindestens 3 Gemeinden mit belegten Ereignissen.

## R6 – Visual Analytics

- **Funktion:** Typisiertes Schema `klima-visual-spec-v1`. Die KI erzeugt nur Daten, ein deterministischer Renderer zeichnet. Ein Validator erzwingt bekannte Typen, Rückverfolgbarkeit jeder Zeile, deklarierte Messbedeutung, Hinweise zu Einschränkungen und Markierungen für geteilte Quellen.
- **Stand:** Vergleichstabelle (sortierbar) und Balkenansicht im Chat. Weitere Typen (Zeitleiste, Karte, Netzwerk im Spec-Schema) fehlen. Der bestehende Graph-Explorer ist nicht an das Schema gebunden.
- **Akzeptanz:** Szenario 5 einschließlich „Füge eine weitere Gemeinde hinzu“. Tastatur- und Screenreader-Prüfung. Menschliche UX-Abnahme.

## R7 – Wissenschaftlicher Architekturvergleich

- **Funktion:** Arme A–F auf identischem Snapshot mit identischem Generator und Budget. Wiederholungen, warm/kalt erfasst, getrennte Metriken. Ein Fallback zählt nie als Graph-Erfolg.
- **Stand:** Adapter und Vergleichsverträge vorhanden. Der letzte vollständige Vergleichslauf scheiterte am Provider bzw. am Ressourcen-Gate. Es gibt keine unabhängige Ground Truth (40-Fragen-Paket unannotiert). Serverseitige Latenz wird jetzt pro Turn gespeichert (`server_timing`).
- **Akzeptanz:** Nur mit unabhängig annotiertem Holdout (Gate I).

## R8 – Mehrturn-Qualität

- **Funktion:** Eine Evaluationssuite über ganze Gesprächssequenzen (Anaphern, Korrekturen, Themenwechsel, Rückkehr).
- **Stand:** Ein realer Dialog (Nennslingen) wird reproduzierbar wiedergegeben. Eine repräsentative Suite mit mindestens 20 Dialogen fehlt.

## R9 – Fehlende Evidenz

- **Funktion:** Teilantworten mit Lückenerklärung, Unterscheidung möglicher Gründe, Recovery (lexikalisch nach Dense, Ortsnamenvarianten, Erwähnungsstufen), ausgewiesene Strategie.
- **Stand:** Die Lückenerklärung je Aspekt nennt Anzahl der Themenfundstellen, mögliche Gründe und nächste Schritte. Die lexikalische Recovery ist im Trace sichtbar.

## R10 – Feedback

- **Funktion:** typisiertes Feedback auf Claim- bzw. Visualisierungsebene mit Provenienz. Triage → Reproduktion → Review → Regressionstest. Keine automatische Korpusänderung.
- **Stand:** Feedback-Endpunkt und Review-Protokolle vorhanden. Die Feedbacktypen nach R10 und der Bezug auf einzelne Claims oder Visualisierungen fehlen.

## Architektur (Schichten A–G)

Die bestehende Trennung bleibt erhalten: Acquisition (`crawler/`, `research/bavaria/acquisition`) · Processing/Storage (Ledger, `terms-v1`, `semantic-v1`, Kandidaten-Graph) · Retrieval (`product_retrieval`, `geo_scope`) · Orchestrierung (`conversation*.py`, neue Module `conversation_aspects`, `conversation_compare`, `visual_spec`) · Interface (`static/conversation.js`) · Governance (`scripts/qa`, Review-Pakete, Gates).

**ADR-0002 (diese Runde):** Kein Frameworkwechsel (LangGraph/Haystack/LightRAG). Begründung: Die gemessenen Fehler lagen in Routing-, Aspekt- und Admissionslogik, nicht in der Orchestrierungsinfrastruktur. Ein Wechsel hätte keinen dieser Fehler behoben und Abhängigkeiten auf einem 8-GB-Rechner hinzugefügt. Erneut zu prüfen, sobald Agentenschleifen mit mehr als 2 Werkzeugschritten nötig werden.

## Technologie-Due-Diligence (Stand dieser Runde)

Diese Runde enthielt **keine Online-Prüfung** von Aktivität, Version und Lizenz. Das ist eine eigene Aufgabe. Lokale Bewertung:

| Repo | Erwarteter Nutzen hier | Entscheidung |
|---|---|---|
| langgraph, haystack | Orchestrierung; eigener Code deckt den Bedarf | nicht integrieren (ADR-0002) |
| graphiti | bitemporaler Graph, passt zu R5 | prüfen, braucht einen Graph-Service (Neo4j o. ä.) → RAM-Risiko |
| microsoft/graphrag, LightRAG | LLM-lastige Indexierung, 4B lokal zu teuer | nur als Vergleichsarm, nicht als Produktpfad |
| docling | PDF/DOCX/Tabellen, OCR-Qualität | Kandidat für R3/4.4, Download erst nach Freigabe |
| crawl4ai | Crawler mit Browser | nicht nötig, eigener Crawler mit robots/Ratelimits vorhanden |
| deepeval | Metrik-Harness | optional, nie als Gold-Ersatz |
| echarts / cytoscape / openlayers | Renderer für Spec-Typen bar/timeline / network / map | cytoscape bereits genutzt; echarts und openlayers lokal einbinden, erst bei Timeline bzw. Karte |

Projekt-Skills (`klima-*`) sind noch nicht angelegt.
