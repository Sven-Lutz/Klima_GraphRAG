# Bayern-Korpus: Inventar, Retrieval-Abdeckung und Ursachen leerer Ergebnisse (18.11.2026)

**Status: technische Abdeckungsanalyse. `ANSWER_CORRECTNESS`, `CITATION_FAITHFULNESS` und `RETRIEVAL_QUALITY` = NOT_EVALUATED.**
Snapshot `bavaria-workspace-sha256:64710fca…`. Reproduzierbar mit `scripts/research/corpus_inventory.py` und `scripts/research/product_retrieval_comparison.py [--product-coverage]`. Rohdaten unter `generated/` (privat, ignoriert): `claude-corpus-inventory-01/documents.csv` (eine Zeile je Dokument), `claude-retrieval-technical-01` (isoliert), `claude-retrieval-coverage-03` (Produktpfad).

## 1. Crawl-Inventar

Es ist **kein** vollständiger Crawl ganz Bayerns. Geprüft wurden alle 2 056 Gemeinden; zu 1 745 gibt es archivierte Dokumente.

| Ebene | Anzahl |
|---|---|
| Gemeinden im Register / mit Dokumenten | 2 056 / 1 745 (84,9 %) |
| Quelldokumente (eindeutige SHA-256, 4 Ledger) | 4 564 |
| davon HTML / PDF / unbekannt bzw. geerbte E2-Quellen / octet-stream | 4 286 / 219 / 57 / 2 |
| Text-Units (Abschnitte mit Überschrift, Ordnungszahl, Seitenreferenz) | 176 175 |
| Requests ohne archiviertes Dokument (`NOT_AVAILABLE`) | 3 158 |

Gründe für `NOT_AVAILABLE`: HTTP 200 ohne gespeicherten Body (2 204; Grund im Ledger nicht vermerkt), 404 (607), nicht verifizierte Redirect-Domain (196), Body-Limit zurückgestellt (60), robots.txt (25 + 18 nicht abrufbar), 403 (8), sonstige (rund 40).

| Regierungsbezirk | Gemeinden | mit Dokumenten |
|---|---|---|
| Oberbayern | 500 | 428 |
| Niederbayern | 258 | 212 |
| Oberpfalz | 226 | 181 |
| Oberfranken | 214 | 182 |
| Mittelfranken | 210 | 185 |
| Unterfranken | 308 | 274 |
| Schwaben | 340 | 283 |

Hinweis: Die Spalte „mit Dokumenten“ zählt Ledger-Zuordnungen und enthält deshalb rund 30 Gemeinden mehr als der BM25-Index (1 733 Rahmen-AGS). Das ist eine offene Abweichung.

## 2. Coverage-Matrix

| Status | Dokumente | Anteil |
|---|---|---|
| CRAWLED | 4 564 | 100 % |
| ARCHIVED lokal / nur iCloud-Platzhalter (vor Migration) | 171 / 4 393 | |
| TEXT_EXTRACTED | 4 509 | 98,8 % |
| EXTRACTION_FAILED | 55 (28 HTML, 27 PDF) | 1,2 % |
| INDEXED_BM25 | 4 509 | 100 % der extrahierten |
| INDEXED_DENSE | 4 509 (124 565 eindeutige Textvektoren für 176 176 Units) | 100 % der extrahierten |
| GRAPH_LINKED (Quelle mit belegter Relation) | 29 | 0,6 % |
| RETRIEVABLE (indexiert und einer Gemeinde zugeordnet) | 4 509 | 100 % der extrahierten |

**Kein extrahierter Text fehlt im BM25- oder Dense-Index.** Die Ledger enthalten 25 Units mehr als der Index (176 201 gegenüber 176 176); die Ursache ist nicht untersucht.

## 3. Ursachen leerer Ergebnisse (300 Entwicklungsfragen, isolierte Arme)

| Arm | leer | Ursache (gemessen über die Retrieval-Traces) |
|---|---|---|
| BM25 | 275 | **Alle** am harten Gemeinde-Quellrahmen: Kandidaten vor dem Filter > 0, danach 0. Davon: 108 Gemeinden ohne indexierte Quelle; 149 mit mehr als 10 Units, aber ohne Themenbegriff im Rahmen; 17 mit höchstens 10 Units; 1 ohne Kandidaten; 1 bewusst abgelehnt (Ort außerhalb Bayerns) |
| Dense | 124 | ebenfalls Rahmenfilter (108 Gemeinden ohne Quelle plus rund 16 Ablehnungen in Nachfiltern) |
| Hybrid | 124 | wie Dense |
| Graph | 299 + 1 Fehler | **struktureller Befund:** Der Graph deckt 35 Quellen ab (0,77 %), 124 Knoten, 108 Kanten, 45 Prädikate, 25 Komponenten (größte 29), 0 isolierte Knoten, alle Kanten mit Textbeleg, nur 7 Gemeinde-Entitäten. `selected_before = 0` in 298 Fällen: Für die Zielgemeinde existiert keine Relation |

Nicht die Ursache waren: Indexierung, Snapshot-IDs (alle Bindungen identisch), Schwellenwerte (`minimum_score = null`) oder die Ergebnisweitergabe.

Der eine technische Fehler (`PQ1-a87ea8d5…`, Hybrid und Graph): `RetrievalError: original_not_available`. Die Graph-Relation prüft vor der Ausgabe die Originalbytes ihres Belegs. Das Original war im Vergleichskontext nicht unter den erlaubten Wurzeln. Das ist korrektes fail-closed-Verhalten.

**Nicht erreichbare Information:** Bei 154 der 274 leeren BM25-Fälle steht der Gemeindename (Teilstring) in Dokumenten anderer Gemeinden oder Landkreise. Der harte Filter machte diese unerreichbar. Ein Teilstring-Treffer ist allerdings noch keine Zuordnung, siehe Abschnitt 4.

## 4. Korrektur im Produktionspfad

`crawler/web/geo_scope.py` und `ProductRetriever(geo_mention=True, graph_fallback=True)` in `workbench_runtime.py` und `product_research.py`:

- **Stufe `frame`** (unverändert): Quelle ist der Gemeinde zugeordnet.
- **Stufe `mention`** (nur wenn `frame` leer ist): Abschnitte anderer Quellen, in denen der BM25-Index Ortsnamen **und** Themenbegriffe im selben Abschnitt findet. Pflicht ist ein Ganzwort-Treffer des Namens. Bei gleichen oder mit Zusatz erweiterten Namen (zum Beispiel „Egling“ und „Egling a.d.Paar“, „Kirchberg“) muss die Quelle im selben Landkreis liegen, sonst wird der Treffer als mehrdeutig verworfen. Jeder Treffer trägt `scope_tier=mention` und den Hinweis „Geltung für den Ort ungeprüft“.
- **Graph → Hybrid-Fallback** nur bei leerem Graph-Ergebnis. Ausgewiesen als `fallback.graph_hit=false`, und er wird **nie** als Graph-Treffer gezählt.
- Standardmäßig **aus**: Der isolierte Methodenvergleich behält seine eingefrorene Semantik. Im Produktpfad blieben Ergebnisse der Stufe `frame` gegenüber dem isolierten Lauf zu 100 % identisch.

Wirkung (dieselben 300 Fragen, gleicher Snapshot):

| Arm | leer isoliert → Produktpfad | gefüllt über `mention` | Median / p95 / Max ms |
|---|---|---|---|
| BM25 | 275 → 251 | 24 | 11 / 44 / 204 |
| BM25 erweitert | 275 → 251 | 24 | 13 / 46 / 75 |
| Dense | 124 → 106 | 18 | 56 / 62 / 538 |
| Hybrid | 124 → 107 | 17 | 85 / 115 / 156 |
| Graph | 300 → 107 | 17 (nach Fallback) | 106 / 137 / 209; **0 native Graph-Treffer**, 299 Fallbacks |

Prüfung: Alle 208 Erwähnungstreffer des ersten Laufs enthalten den Ortsnamen nachweislich als ganzes Wort (gegen den Ledger-Text geprüft). Die Mehrdeutigkeitsregel wurde nach einem gefundenen Fehlgriff verschärft: „Egling“ hatte eine Quelle von „Egling a.d.Paar“ getroffen. Danach wurden 105 mehrdeutige Kandidaten abgelehnt.

Positive und negative Tests (`tests/test_geo_scope.py`, `tests/test_workspace_relocation.py`): Fund außerhalb des eigenen Rahmens, Komposita („Mehringer Straße“) zählen nicht, Mehrdeutigkeit, fehlende Themenbegriffe, kein Treffer bei fachfremdem Thema, Original-Relokation mit Hashprüfung und abgelehnte Manipulation.

Die verbleibenden 251 leeren BM25-Ergebnisse sind keine technischen Ausfälle. Weder im Gemeinderahmen noch in verifizierten Erwähnungen gibt es einen Abschnitt mit den Themenbegriffen. Ob das fachlich korrekt ist (Information fehlt im Korpus) oder auf Vokabularlücken beruht, ist ohne Referenzen nicht entscheidbar.

## 5. Graph

Der Graph wurde nicht künstlich erweitert. Mehr Relationen erfordern eine Extraktion mit Belegpflicht und eine menschliche Prüfung; ungeprüfte LLM-Relationen werden nicht als Fakten gespeichert. Bis dahin liefert der Graph-Arm nur für die 29 verknüpften Quellen native Treffer. Im Produktpfad liefert der ausgewiesene Fallback die übrigen Ergebnisse.

## 6. Bekannte Datenlücken

- 311 Gemeinden ohne archivierte Dokumente; 55 Dokumente ohne extrahierbaren Text (27 PDFs).
- 2 204 Requests mit HTTP 200 ohne gespeicherten Body; der Grund ist im Ledger nicht vermerkt.
- Rund 2 % der zurückgegebenen Passagen sind Cookie- oder Einwilligungstexte. `navigation_boilerplate` erkennt sie nicht. Der Filter wurde nicht geändert, weil er auch im eingefrorenen Vergleichspfad wirkt.
- Landkreis- und Regierungsbezirksebene existieren nur über AGS-Präfixe. Es gibt keine Rahmen für Institutionen oder Projekte.
- Gemeindenamen mit Schreibvarianten (Abkürzungen wie „a.d.“, „i.OB“) werden nur in der registrierten Schreibweise erkannt.

## 7. Verblindete Annotation (vorbereitet, nicht durchgeführt)

`scripts/research/blind_annotation_pack.py` erzeugte `generated/claude-blind-annotation-01/`: 40 Entwicklungsfragen (nach Fragetyp geschichtet, Seed 20261118), 159 gepoolte Passagen ohne Methode, Rang, Score oder Stufe. Der Entblindungsschlüssel liegt getrennt. Alle Bewertungsfelder sind leer (`PREPARED_NOT_ANNOTATED`). Es wurden keine menschlichen Urteile erzeugt oder simuliert. Entwicklungsfragen ersetzen keine Holdout-Evaluation.

## 8. Originale lokal (Stand 17:05)

Angefordert per `brctl download`. iCloud lieferte in 40 Minuten **keine** weitere Datei; die Downloads standen bei 0,0 %. Die Ursache ist nicht belegt. Migriert wurden deshalb nur die lokal vorhandenen Originale: **887 verifiziert** (SHA-256 und Bytegröße aus dem Ledger, 0 Fehler), per APFS-Klon nach `~/Library/Application Support/KlimaGraphRAG/originals/bavaria`. **3 620 bleiben iCloud-Platzhalter**, 57 geerbte E2-Quellen liegen außerhalb dieser Wurzel. Protokoll: `ORIGINALS_MIGRATION.json`.

Das Manifest trägt `relocated_original_roots` (außerhalb der Snapshot-Identität, ID unverändert). `relocated_record` arbeitet lokal zuerst: Ein noch nicht migriertes Original behält seinen Ledger-Pfad, und die Bytes werden immer per SHA-256 geprüft. Damit ist der frühere Fehler `original_not_available` (Ziemetshausen) behoben. Der Graph liefert dort jetzt 2 native Treffer mit 2 belegten Relationen. End-to-End über HTTP endeten beide Testfragen mit 200 und `INSUFFICIENT_EVIDENCE` (Antwort-Gate konservativ, keine Qualitätsaussage). Bei Ziemetshausen erreichten Erwähnungstreffer das Retrieval mit Ortsbezug-Warnung.
