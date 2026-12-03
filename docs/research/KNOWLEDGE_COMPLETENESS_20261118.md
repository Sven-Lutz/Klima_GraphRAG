# Wissensvollständigkeit und belegpflichtiger Graph (18.11.2026, Abend)

**Status: technischer Befund und Pilot. `ANSWER_CORRECTNESS`, `CITATION_FAITHFULNESS`, `RETRIEVAL_QUALITY` = NOT_EVALUATED. Keine Relation ist menschlich verifiziert.**

## 1. Vollständigkeitsmatrix (8 Ebenen)

| Ebene | Anzahl | Befund |
|---|---|---|
| 1 Gemeinde im Crawlplan | 2 056 | alle bayerischen Gemeinden |
| 2 Website besucht (mindestens ein Request, alle Ledger) | 2 052 | 4 Gemeinden ohne Request |
| 3 Inhaltsabruf erfolgreich (HTTP 200, kein robots.txt) | 1 778 Gemeinden | 38 erfolgreiche Inhaltsabrufe ohne Archiv (Abschnitt 2) |
| 4 Dokument gespeichert | 4 564 Dokumente, 1 745 Gemeinden | 1 Dokument = 1 SHA-256 = 1 Originaldatei (siehe Abschnitt 4) |
| 5 Text extrahiert | 4 509 | 55 Fehler (Abschnitt 3) |
| 6 Text vollständig im Index | 176 176 / 176 176 Units | **keine Lücke**; die frühere Differenz von 25 war ein Zählartefakt (Units in mehreren Ledgern doppelt gezählt) |
| 7 über Retrieval abrufbar | 4 509 Dokumente in BM25 und Dense | im Gemeinderahmen; außerhalb über die Stufen B/C (Abschnitt 5) |
| 8 Originalbeleg prüfbar | siehe Abschnitt 4 | SHA-256-Prüfung bei jedem Zugriff |

Crawl-Status der Gemeinden im Haupt-Ledger: 1 172 relevante Kandidaten gefunden, 456 geprüft ohne relevanten Fund, 332 technisch nicht erreichbar, 43 aus Ressourcengründen zurückgestellt, 33 durch Zugriffsregeln blockiert, 17 robots.txt nicht abrufbar, 3 nicht eindeutig zugeordnet.

## 2. Die 2 204 HTTP-200-Abrufe ohne Archiv

| Klasse | Anzahl | Bedeutung |
|---|---|---|
| robots.txt-Abfrage mit Body | 2 002 | Policy-Prüfung, **kein Inhalt** |
| robots.txt-Abfrage, leerer Body | 164 | Policy-Prüfung, kein Inhalt |
| Startseite ohne Content-Type-Header | 37 | **Filterentscheidung** (`research/bavaria/acquisition.py:331`: gespeichert wird nur bei „html“/„pdf“ im Content-Type oder `%PDF`-Body). Gleichzeitig wurde keinen Links gefolgt |
| DOCX (Machbarkeitsstudie Wärmenetz Untrasried) | 1 | Filterentscheidung: Format nicht unterstützt |

Kein Speicherfehler und kein Datenverlust nachgewiesen. Die 37 Startseiten gehören zu **37 Gemeinden ohne ein einziges archiviertes Dokument**; keine dieser Seiten ist über einen anderen Request archiviert. Das ist die größte einzeln behebbare Lücke.

## 3. Extraktionsfehler (55)

| Typ | Anzahl | Lokal prüfbar | Befund an lokalen Dateien |
|---|---|---|---|
| PDF ≥ 50 KB | 27 | 3 | 3 × keine Font-Objekte → Scan-Verdacht (OCR nötig) |
| HTML | 28 | 5 | 3 × enthält Text (Parserfehler, nachprüfbar), 1 × JavaScript-Hülle, 1 × kaum Text |

Die übrigen 47 waren beim ersten Audit noch iCloud-Platzhalter; vollständige Klassifikation im Abschlussnachtrag.

## 4. Identitäten und Quellenmigration

| Ebene | Anzahl |
|---|---|
| Dokumente (eindeutige SHA-256 über 4 Ledger) | 4 564 |
| davon Original unter `Klima_GraphRAG/generated/bavaria/raw/` | 4 437 (jede Datei genau einem Dokument zugeordnet, 0 verwaist) |
| davon unter anderen `bavaria`-Unterordnern (continuation 65, completion 3, followup 2) | 70 |
| davon geerbte E2-Quellen in `research/experiments/e2_v11_acquisition_20261024/export` | 57 |

Die früheren Zahlen 887 migriert + 3 620 ausstehend = 4 507 beziehen sich auf die Dateien unter `bavaria` (4 437 + 70). Die 57 E2-Quellen liegen außerhalb dieser Wurzel.

iCloud-Diagnose: Die 16-fach parallelen Leseanforderungen blieben bei 0,0 % stehen; die Ursache ist nicht belegt. Einzelne serielle Anforderungen (`brctl download` und Lesen, 30-s-Limit, Abbruch nach 20 Zeitüberschreitungen in Folge) laufen fehlerfrei. Stand siehe Abschlussnachtrag.

Manueller Owner-Schritt, falls iCloud erneut stockt: im Finder `<local-path>/generated/bavaria/raw` → Rechtsklick → **„Jetzt laden“**, dann warten, bis keine Wolkensymbole mehr angezeigt werden. Danach migriert `scripts/ops`/Abschnitt 4 hashgeprüft.

## 5. Geografische Evidenzstufen

| Stufe | Kriterium | Kennzeichnung |
|---|---|---|
| A direkte Quelle | Quelle ist der Gemeinde zugeordnet (Crawl-Rahmen) | `A_direct_source` |
| B externe Quelle mit Ortsbezug | andere Quelle, Ortsname (inkl. Varianten) in der **Abschnittsüberschrift**, eindeutig oder im selben Landkreis | `B_external_place_focus` |
| C bloße Erwähnung | Ortsname nur im Text; Geltung ungeprüft | `C_mention_only` |
| D keine geeignete Evidenz | weder A noch B/C mit Themenbezug | `D_no_suitable_evidence` |

B und C greifen nur, wenn A leer ist; sie werden nie mit A zusammengeführt. Namensvarianten: amtlicher Name ohne Statuszusatz („Altötting, St“ → „Altötting“), „a.d.“ ↔ „an der“, „b.“/„i.“/„a.“. Mehrdeutigkeit: gleicher oder durch Zusatz erweiterter Name („Egling“/„Egling a.d.Paar“) nur im selben Landkreis. Ortsteile, Institutionen und Projekte haben noch keine eigenen Zuordnungsquellen. Der eingefrorene Forschungspfad bleibt mit `ProductRetriever()` ohne Optionen unverändert.

## 6. Graph-Schema und belegpflichtige Pilot-Extraktion

Separater Kandidatenspeicher `~/Library/Application Support/KlimaGraphRAG/data/graph-candidates/pilot-02.sqlite`; der eingefrorene Graph (`relations02`) ist unverändert.

Entitäten: `Municipality` (`ags:<AGS>`), `District` (`kreis:<5>`), `AdministrativeRegion` (`rb:<3>`), `Organization` (`org:<hash(normalisiertes Label)>`), `PlanStatus`.
Prädikate: `PART_OF` (aus AGS-Struktur, 2 152), `COMMISSIONED_HEAT_PLANNING` (Gemeinde → Organisation), `PREPARES_HEAT_PLAN_FOR` (Organisation → Gemeinde), `HEAT_PLAN_STATUS` (Gemeinde → `DECIDED_TO_PREPARE` | `PLAN_ADOPTED` | `COMPLETED_REPORTED` | `DEADLINE_OR_INTENDED`).
Provenienz je Relation: `source_sha256`, `unit_id`, wörtliches Satzzitat, Überschrift, Seitenreferenz, `valid_time`, Modalität, Extraktorversion, Prüfprotokoll (`checks`), Mehrdeutigkeit, Status, Prüfer.
Status: `CANDIDATE` → `AUTOMATICALLY_CHECKED` → `HUMAN_REVIEW_PENDING` → `HUMAN_VERIFIED` | `REJECTED`. Code kann keinen menschlichen Status setzen; `apply_review` verlangt Prüfer-ID und überschreibt bei Re-Extraktion keine menschliche Entscheidung.
Automatische Prüfungen: Zitat wörtlich im Unit-Text, Unit-Text-Hash, genau ein Quellrahmen, Objekt im Zitat, **Gemeinde im Zitat oder in der Überschrift genannt**.
Inkrementell über (Dokument-SHA, Extraktorversion), Batches à 25, deterministisch (kein LLM), stabile IDs, Duplikat- und Statuskonflikterkennung.

Pilot (10 Dokumente je Regierungsbezirk, Seed 20261118, 70 Dokumente):

| Version | dokumentgebundene Relationen | davon automatisch geprüft | Gemeinden |
|---|---|---|---|
| v1 | 44 | 44 | 21 |
| v2 | 35 | 20 (15 Kandidaten: Gemeinde nicht im Zitat genannt) | 21 |

v1 → v2 korrigierte Regelfehler, die bei der Entwicklerdurchsicht auffielen: „Institut“ allein als Organisation; „beschlossen, eine Wärmeplanung durchzuführen“ als Beschluss des Plans; Fristen („muss bis Ende Oktober abgeschlossen sein“) und Umfragen als Abschluss; Zweckangaben („soll aufzeigen“) als Planungsstatus; Zuordnung zu Rödelmaier für einen Satz über „Brend und Strahlungen“. Das zeigt, dass die Extraktionsqualität **nicht** belegt ist; die Durchsicht war keine menschliche Verifikation.

Review-Queue: `generated/claude-graph-pilot-02/REVIEW_QUEUE.jsonl` (20 Relationen, Status jetzt `HUMAN_REVIEW_PENDING`, Entscheidungsfelder leer).

**Native Graph-Abdeckung ohne Fallback** auf den 300 Entwicklungsfragen: eingefrorener Graph 0 Treffer (299 leer, 1 Fehler, inzwischen 2 Treffer für Ziemetshausen); Kandidatengraph-Pilot **0 von 300** (0 von 31 Wärmeplanungsfragen), weil keine Pilotgemeinde Ziel einer Entwicklungsfrage ist. Die vollständige Extraktion aller 735 Wärmeplanungsdokumente erfolgt erst nach belegter Qualität (Review der Queue).

Gezielte Testfälle (`tests/test_graph_candidates.py`): Modalitäten (Beschluss zur Erstellung ≠ Planbeschluss ≠ Frist ≠ Umfrage), Organisationserkennung, Gemeinde–Organisation mit wörtlichem Zitat, keine Zuordnung bei mehreren Rahmen, Zwei-Hop-Pfad Gemeinde → Organisation → andere Gemeinde, `verified_only` liefert ohne Review nichts, zeitliche Statusregression als Konflikt, Review-Lebenszyklus.

## 7. Priorisierter Recovery-Plan (nichts davon ist ausgeführt)

1. **P0 — 37 Gemeinden ohne Dokumente:** gezielter Neuabruf genau dieser 37 Startseiten mit bestehender robots.txt- und Crawl-Delay-Policy. Speichern bei fehlendem Content-Type, wenn der Body HTML ist (Sniffing), plus begrenzte Link-Folge. Ergebnis in einen **neuen** Ledger (neue Snapshot-ID, alter Snapshot unverändert). Owner-Freigabe nötig, weil das externe Zugriffe und einen neuen Snapshot bedeutet.
2. **P1 — 27 PDFs ohne Text:** OCR-Verfahren wählen (lokal verfügbar?), Ergebnis als eigene Extraktionsversion.
3. **P1 — 3 HTML-Parserfehler:** Parser an den lokalen Originalen nachprüfen.
4. **P2 — DOCX-Unterstützung** (1 bekannter Fall).
5. **P2 — Boilerplate** (rund 2 % Cookie-Texte) als neue, versionierte Filterstufe nur im Produktpfad.

## Abschlussnachtrag (18:15)

**Quellenmigration abgeschlossen.** Serieller Download: 3 373 Dateien im ersten Durchgang (51 Zeitüberschreitungen), danach alle 241 noch ausgelagerten, von Ledgern referenzierten Originale ohne Fehler. Migration: **4 564 / 4 564 Dokumente lokal, SHA-256 und Bytegröße verifiziert, 0 Hashfehler**. Ziele: `~/Library/Application Support/KlimaGraphRAG/originals/bavaria` und `…/originals/e2_v11_export` (APFS-Klone), beide als `relocated_original_roots` im Manifest; Snapshot-ID unverändert; iCloud-Originale unverändert und nicht gelöscht. Die Laufzeit verwendet beide neuen Wurzeln; nach dem Restart `healthz` und `readyz` 200.

**Extraktionsfehler vollständig klassifiziert (55):** 26 PDFs ohne Font-Objekte (Scan-Verdacht → OCR), 1 PDF mit Fonts (Parserproblem), 21 HTML mit Text (Parserproblem, nachprüfbar), 5 Meta-Refresh-Weiterleitungen (Ziel nicht verfolgt), 2 JavaScript-Hüllen. Heuristik: Font-Objekte und Tag-Entfernung, nicht manuell bestätigt.

**Retrieval mit Stufen A–D** (`generated/claude-retrieval-coverage-04`, 300 Entwicklungsfragen):

| Arm | A | B (+C) | C | D | Fehler |
|---|---|---|---|---|---|
| BM25 | 25 | 1 | 24 | 250 | 0 |
| Dense | 176 | 1 | 17 | 106 | 0 |
| Hybrid | 176 | 1 | 16 | 106 | 1 |
| Graph nativ | **0** | – | – | – | 1 |
| Graph + Hybrid-Fallback | 193 nicht leer, alle aus dem Fallback | | | | |

Die Spalte A beim Graph-Fallback stammt aus dem Hybrid-Arm und ist kein Graph-Treffer.
