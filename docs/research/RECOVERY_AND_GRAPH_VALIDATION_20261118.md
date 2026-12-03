# Crawl-Recovery, Graph-Validierung und Forschungsreife (18.11.2026, Abend)

**Status: technische Ergebnisse. Keine Relation ist menschlich verifiziert. `ANSWER_CORRECTNESS`, `CITATION_FAITHFULNESS`, `RETRIEVAL_QUALITY`, Extraktionspräzision = NOT_EVALUATED.**

## 1. P0 — Recovery der 37 Startseiten

**Generischer Fix** (`research/bavaria/acquisition.py`, `effective_media`): Fehlt der Content-Type-Header, wird der Body nur akzeptiert, wenn er nach BOM und Leerraum mit `<!doctype html` oder `<html` beginnt. Gespeichert wird dann `text/html; sniffed=no-content-type`. Ein ausdrücklich deklarierter anderer Typ (z. B. `text/plain`) wird nie überschrieben; DOCX, XML, robots.txt und leere Bodies bleiben abgelehnt (`tests/test_acquisition_media_sniff.py`, 8 Fälle).

**URL-Liste:** deterministisch aus dem eingefrorenen Basis-Ledger abgeleitet (SQL im Plan), vor jedem Netzzugriff eingefroren: `~/Library/Application Support/KlimaGraphRAG/originals/recovery-20261118-homepages/RECOVERY_URLS.json`. Inhalt: 37 Einträge mit AGS, Name, URL, Basis-Request-ID, Zeitpunkt und Basis-Ledger-SHA-256. Alle 37 URLs sind exakt die registrierten Startseiten-Kandidaten.

**Abruf:** unveränderte Crawl-Policy (`acquisition.crawl_one`: robots.txt, Crawl-Delay, Host-Pacing, Redirect- und Host-Grenzen, 6 MB pro Body, 1 GB Bestandsgrenze, 15-GiB-Reserve), sequenziell mit 1 Worker, höchstens 4 Dokumente je Gemeinde.

| Ergebnis | Wert |
|---|---|
| neue Dokumente | **105** (40,6 MB), 102 per HTML-Sniff, 3 PDFs |
| Text extrahiert | 103 (2 leer) |
| neue Text-Units | 3 903 |
| Gemeinden mit Dokumenten (vorher 0) | **37 / 37** |
| Gemeindestatus | 28 relevante Kandidaten, 6 ohne relevanten Fund, 3 technisch unerreichbar (nach der Startseite) |
| fehlgeschlagene Requests | 2 × Body-Limit, 1 × Verbindungsfehler |

**Neuer Snapshot** `bavaria-workspace-sha256:ac7c7649…` (`config/workspace-recovery-20261118.json`, Provenienz in `…PROVENANCE.json`, Elternsnapshot `64710fca…`): alle bisherigen Ledger plus Recovery-Ledger (`data/ledgers/recovery-20261118-homepages/`, WAL geschlossen, `integrity_check` = ok). **Der eingefrorene Snapshot und seine Indizes sind unverändert.**

Indizes des neuen Snapshots (`data/indexes-recovery-20261118/`): BM25-Neubau, notwendig wegen der Snapshot-Bindung (180 079 Units = 176 176 + 3 903). Dense über `seed_from`: 124 565 Vektoren übernommen, 2 433 neu eingebettet, `COMPLETE`, rund 40 s.

Abdeckung neu: 1 745 + 37 = **1 782 Gemeinden mit Dokumenten**, 4 612 Dokumente mit Text.

**Auffindbarkeit** (Produktpfad, neuer Snapshot, je 37 Gemeinden):

| Modus | Positiv „Klimaschutz und Energie in X“: Treffer aus Recovery-Dokumenten | Negativ „Quantenchromodynamik … in X“: leer |
|---|---|---|
| BM25 | 15 (+5 aus anderen Quellen) | **37 / 37** |
| Dense | 34 | 7 / 37 |
| Hybrid | 34 | 7 / 37 |

Befund: Dense und Hybrid haben **keine Relevanzschwelle** und liefern auch für fachfremde Fragen die nächstgelegenen Abschnitte. „Keine Evidenz“ muss deshalb das Antwort-Gate leisten (`INSUFFICIENT_EVIDENCE`). Am Gate wurde das hier nicht gemessen.

Die eingefrorenen 300 Entwicklungsfragen sind an den alten Snapshot gebunden. Das Vergleichsskript verweigert korrekt den neuen Snapshot, und sie wurden nicht umetikettiert.

## 2. P1 — Graph: Fehlerklassen, eingefrorene Validierung, v3

**Entwickler-Fehleranalyse** des v2-Pilots (keine fachliche Bewertung):

| Klasse | Ursache | Korrektur v3 |
|---|---|---|
| E1 | Titel oder Link „Abschlussbericht …“ als Abschluss gewertet | eigene Modalität `REPORT_TITLE_OR_LINK` (kurz, ohne Verb) |
| E2 | „zusammen/gemeinsam mit <Organisation>“ in Beschlusssätzen übersehen | `PREPARES_HEAT_PLAN_FOR`-Kandidat |
| E3 | Organisationsnamen mit Klammerzusatz („INEV (…) GmbH“) | eigenes Muster |
| E4 | identische Textbausteine über Gemeinden hinweg | `TEMPLATE_TEXT_SUSPECT` bei ≥ 3 Dokumenten (ohne Ortsnamen) |
| E5 | Gemeinde nicht im Zitat | bereits gesperrt (`CANDIDATE`) |
| E6 | Duplikate je Dokument | unterdrückt |
| E7 | mehrere Ersteller unvollständig | teilweise über E3 |

**Validierungsstichprobe vor v3 eingefroren und committet** (`docs/research/graph_validation/VALIDATION_SAMPLE_20261119.json`, Commit `d1ef36f`): 63 Dokumente, disjunkt zum Pilot, 7 Regierungsbezirke × (6 HTML + 3 PDF), Seed 20261119.

| v3 | Dokumente | automatisch geprüft | Kandidaten | Vorlagenverdacht | Gemeinden | Organisationen |
|---|---|---|---|---|---|---|
| Entwicklung (Pilot-Dokumente) | 70 | 28 | 16 | 7 | 21 | 6 |
| Validierung (eingefroren) | 63 | 34 | 20 | 16 | 24 | 5 |

Je Relationstyp (Validierung): `HEAT_PLAN_STATUS` 23 geprüft / 17 Kandidaten, `PREPARES_HEAT_PLAN_FOR` 9 / 2, `COMMISSIONED_HEAT_PLANNING` 2 / 1. Ressourcen: rund 70 MB RAM, Sekunden pro Lauf.

**Extraktionsqualität je Relationstyp ist nicht belegt.** Sie erfordert die Bewertung der Validierungspakete. Die Gesamtextraktion über alle rund 735 Wärmeplanungsdokumente wird erst danach erwogen.

## 3. Review-Pakete (für Menschen und eine unabhängige Modellprüfung)

`generated/claude-graph-review-v3-val/` (54 Einträge, Validierung) und `…-v3-dev/` (44): `REVIEW_ITEMS.jsonl`, `REVIEW_PACKAGE.md`, `REVIEW_PART_01…06.md` (je 10 Einträge, höchstens 57 KB, mit Anleitung), `INSTRUCTIONS.md`. Je Eintrag: Relation mit Entitäts-IDs, AGS, Landkreis, Quell-URL, Dokument- und Unit-SHA-256, Abschnitt, Seite, Überschrift, wörtliches Zitat, **vollständiger Abschnittstext**, je zwei Abschnitte Kontext davor und danach, Zeit, Modalität, Regel, Prüfprotokoll, Mehrdeutigkeit, maschinelle Begründung, alternative Lesarten, leere Entscheidungsfelder (`decision`, `corrected_relation`, `reviewer`, `reviewer_kind`). **Kandidaten sind enthalten**, damit Fehlerraten nicht nur auf der vorgefilterten Menge gemessen werden.

Eine Prüfung durch ChatGPT gilt als `independent_model:<name>`, wird getrennt berichtet und kann **keinen** Status `HUMAN_VERIFIED` erzeugen. Bekannte Datengrenze: Einige Ledger-Abschnitte sind abgeschnittene Teaser (z. B. R001 endet mitten im Wort).

## 4. Native Graph-Diagnose (kein Fallback)

`research/graph_candidates/query.py:native_answer`: Frage → Gemeinde (bestehende AGS-Auflösung; mehrdeutige Namen werden nicht geraten) → Absicht (Rolle/Status) → belegte Relationen.

| | Entwicklung | Validierung |
|---|---|---|
| Positiv Rolle gefunden | 11 / 12 (1 mehrdeutiger Name) | 11 / 11 |
| Positiv Status gefunden | 19 / 19 | 22 / 23 (1 mehrdeutig) |
| Negativ korrekt leer | 40 / 40 | 39 / 40 (1 mehrdeutig, nicht geraten) |
| **native Graph-Treffer mit verifizierter Relation** | **0** | **0** |
| Kandidaten-Treffer (unverifiziert) | 30 | 33 |
| Hybrid-Fallback | nicht beteiligt | nicht beteiligt |
| Mehrschritt-Pfade Gemeinde → Organisation → Gemeinde | 42 | 52 |

Einschränkung: Die Positivfälle sind aus der Extraktion selbst abgeleitet und prüfen nur die technische Erreichbarkeit, nicht die Korrektheit. Die vielen Mehrschritt-Pfade laufen vermutlich überwiegend über eine Organisation (Institut für Energietechnik) mit Vorlagentext-Verdacht. Das ist ein Mehrschritt-Signal, dessen Aussagekraft erst nach dem Review beurteilt werden kann. Eingefrorene Graph-Arme: weiterhin 0 native Treffer auf den 300 Entwicklungsfragen; alle nicht leeren Graph-Ergebnisse dort stammen aus dem Fallback.

## 5. P2 — Weitere Datenlücken

**HTML-Parser:** Ursache bei den meisten Fehlern: Seiteninhalt liegt innerhalb eines `<nav>`- oder `role=navigation`-Elements (CMS-Vorlagen oder nicht geschlossenes `<nav>`). Bei 10 Seiten ist die Linkdichte des Navigationselements hoch (0,85–1,0); deren Ursache ist ungeklärt.
Zwei globale Heuristiken wurden **verworfen**: Sie veränderten 4 von 286 bzw. 7 von 957 bisher korrekt geparsten Dokumenten (Navigationsrauschen). Umgesetzt ist eine **Rückfallstufe nur bei null Segmenten**: Navigationselemente mit `main`/`article`/`h1` gelten als Inhalts-Wrapper, markiert als `meta.parse_fallback = nav_content_wrapper`. Wirkung: **10 von 28** HTML-Fehlerdokumenten liefern Inhalt (494 Segmente), **0 von 957** bisher geparsten Dokumenten ändern sich. Die Basis-Ledger sind nicht neu geparst; eine Übernahme wäre eine neue Extraktionsversion in einem neuen Snapshot.

**DOCX (Untrasried, Machbarkeitsstudie Wärmenetz):** Es gibt keinen DOCX-Parser, und der Abruf wurde verworfen. Plan: Abruf in einen neuen Ledger plus Textextraktion mit der Standardbibliothek (`zipfile` + `word/document.xml`), ohne neue Abhängigkeit.

**OCR-Plan (26 PDFs ohne Font-Objekte, rund 74 Seiten laut Zählung):** Lokal gibt es kein Tesseract oder OCRmyPDF; `pdftoppm` ist vorhanden, und die macOS-Vision-Texterkennung wäre ohne Download nutzbar. Priorisierung in `generated/claude-ocr-priority.json` (Themensignale in der URL, Seiten, Anzahl weiterer Dokumente der Gemeinde). **Stufe 1:** 6 PDFs mit starkem Wärmeplanungsbezug, rund 10 Seiten (u. a. Bekanntmachung Wärmeplan Hofstetten-Hagenheim, Fragebogen Ensdorf, Einladung Irlbach). Ablauf: sequenziell, eine Seite nach der anderen (`pdftoppm` 200 dpi → Vision), Ergebnis als eigene Extraktionsversion mit `ocr=true`, Stichproben-Sichtprüfung vor Stufe 2. Noch nicht ausgeführt.

**Ortsteile, Institutionen und Projekte:** Es gibt noch keine belegten Zuordnungsquellen. Voraussetzung ist ein amtliches Ortsteilverzeichnis oder Ortsteilnennungen mit Quellbeleg; ohne diese keine Zuordnung (Stufe D bleibt korrekt leer).

## 6. P2 — Annotation

`generated/claude-blind-annotation-02/`: `ANNOTATOR_A.jsonl` und `ANNOTATOR_B.jsonl` (identische Aufgaben, getrennt ausgeben), `SEALED_UNBLINDING_KEY.jsonl` (getrennt aufbewahren), `MANIFEST.json` mit Hashes, Feldern und Regeln. Status `PREPARED_NOT_ANNOTATED`. Keine künstlichen Labels, kein Methodenranking.

## 7. Tests und Ressourcen

Owner-Replay: **796 bestanden, 6 übersprungen**, Originale unverändert, 263 Staging-Kopien entfernt. Neue Tests: Media-Sniff (8), Parser-Rückfallstufe (3), Graph v3 (16 inklusive Modalitäten, Partner, Klammer-Organisation, Review-Lebenszyklus, Traversal, Konflikte). Recovery-Abruf: 37 Gemeinden sequenziell. Freier Platz nach der Recovery rund 29 GB (Gate 16,17 GB unverändert).

## 8. Owner-Entscheidungen und nächste Schritte

1. Bewertung der Validierungspakete (Mensch; optional zusätzlich eine unabhängige Modellprüfung, getrennt berichtet). Erst danach Extraktionspräzision je Relationstyp und Entscheidung über die Gesamtextraktion.
2. Freigabe des neuen Snapshots `ac7c7649…` als Laufzeitstand (bisher läuft die Laufzeit auf dem eingefrorenen Snapshot) und Übernahme der Parser-Rückfallstufe als neue Extraktionsversion.
3. OCR-Stufe 1 (6 PDFs) und DOCX-Abruf.
4. Bewertende für das 40-Fragen-Paket.
