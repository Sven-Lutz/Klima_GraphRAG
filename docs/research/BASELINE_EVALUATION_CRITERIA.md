# Wann schlägt KlimaRAG die Frontier-LLM-Baseline? — Bewertungskriterien (PA-10, vorgeschlagen)

Stand 2026-11-30. **Status: PROPOSED AMENDMENT PA-10, nicht in Kraft, Owner-Entscheidung nötig.**
Ergänzt `docs/paper/STATISTICAL_ANALYSIS_PLAN.md` §4/§8/§11; RQ1–RQ8, H1–H6, T1–T9 und alle
dort definierten Endpunkte bleiben unverändert. Gesehene Outputs zum Zeitpunkt des Entwurfs: alle
`RUN`-Zeilen der `EXPERIMENT_REGISTRY.csv`; keine gelabelten Testoutputs (existieren nicht).

## 1. Bedingungen (Mission-Bezeichnung ↔ SAP-Bezeichnung)

Die Mission-Buchstaben werden **nicht** in Registry-IDs übernommen, um SAP-IDs nicht zu vermischen.

| Mission | Inhalt | SAP/Registry | Ausführung |
|---|---|---|---|
| Baseline A | Frontier-LLM, nur Frage, ohne Websuche | neu: `X-FRONTIER-Q` | Owner (manuell) |
| Baseline B | Frontier-LLM mit nativer Websuche | SAP-Bedingung **A** (`X-FRONTIER-A`) | Owner (manuell) |
| Baseline C | Frontier-LLM + vollständige aufgabenspezifische Quelldokumente | neu: `X-FRONTIER-DOC` (Dokumentauswahl vorab eingefroren, Budget dokumentiert) | Owner; Rechte-Entscheidung (Übermittlung) |
| Baseline D | identische eingefrorene Passagen, lokaler vs. Frontier-Generator | SAP-Bedingung **C** (`X-FRONTIER-C`) + `GENERATOR_ABLATION` | lokal: ja; Frontier: Owner |
| Baseline E | klassisches RAG (BM25 / dense) | Arme `B_bm25`, `C_dense` in `architecture_experiment.py` | lokal |
| Kandidat | bestes vollständiges KlimaRAG-System (auto-Modus) | SAP-Bedingung **B** | lokal |

## 2. Primärer Endpunkt „Baseline geschlagen" (Vorschlag)

Einheit: Frage (Cluster: Gemeinde-/Quellfamilien-Komponente, SAP §2). Pro Frage und Bedingung
urteilen zwei verblindete menschliche Reviewer gegen die Originalquellen.

**P1 — vollständig belegte korrekte Antwort (binär):** Antwortzustand ANSWERED/PARTIAL **und**
alle materiellen Aussagen „supported" **und** keine falsche Gemeinde-/Zeit-/Zahlenangabe **und**
alle Pflichtaspekte der Referenz abgedeckt. Bei unbeantwortbaren Fragen (T8/T9): korrekte
Abstention bzw. Klärung.

**P2 — Unsupported-Assertion-Rate** (H6-Definition, SAP §8) — darf nicht steigen.

Entscheidungsregel (gilt je Baseline separat, keine gepoolte Gesamtnote):

* **Überlegen:** Δ(P1) = Kandidat − Baseline > 0 mit komponentenweisem 95 %-Intervall über 0
  (Sign-Flip, Holm über die geprüften Baselines) **und** Δ(P2) ≤ 0 (Intervall-Obergrenze ≤ δ,
  δ = 0,05 nur bei Owner-Freigabe; sonst nur berichtet).
* **Gleichwertig / Trade-off:** Intervall schließt 0 ein, oder P1 besser bei P2 schlechter.
* **Unterlegen:** Δ(P1) < 0 mit Intervall unter 0.
* Universelle Verweigerung ist nie Erfolg (Retention wird separat berichtet).

## 3. Sekundäre Kriterien (deskriptiv, je Bedingung mit Zähler/Nenner)

| Dimension | Messgröße | Label nötig |
|---|---|---|
| Faktische Korrektheit | Anteil korrekter atomarer Aussagen | Mensch |
| Vollständigkeit | abgedeckte Pflichtaspekte / Referenzaspekte (RQ6 supported-claim completeness) | Mensch + Referenz |
| Belegqualität | Zitat-Validität: zitierte Passage stützt Aussage | Mensch |
| Quellenabdeckung | Anzahl unabhängiger autoritativer Quellen je Antwort | teils automatisch |
| Zeitliche Korrektheit | Datum/Bezugsjahr/Status (geplant vs. umgesetzt) korrekt | Mensch |
| Gemeindevergleich | gleiche Konzepte/Zeiträume gegenübergestellt (T4) | Mensch |
| Quantitative Korrektheit | Wert, Einheit, Bezugsjahr, Gemeinde korrekt (H4-Definition) | Mensch |
| Unsicherheit/Abstention | korrekte/falsche Abstention, Retention (SAP §8) | Mensch |
| Mehrturn-Nutzen | Kontext-, Entitäts-, Scope-Korrektheit je Turn | Mensch + automatische Checks |
| Reproduzierbarkeit | identische Antwort/Belege bei Wiederholung | automatisch |
| Transparenz | jede Aussage mit Quelle, Datum, Gemeinde verlinkt | automatisch |
| Effizienz | Latenz p50/p95, RAM, Kosten je belegter Antwort (RQ8) | automatisch |
| Nutzerzeit | Zeit bis zur belegten Antwort inkl. Quellenprüfung | Usability-Test |

Ohne menschliche Labels: `NOT_EVALUATED`. KI-Lesungen bleiben als `AI_READING_NOT_HUMAN` markiert.

## 4. Fairnessregeln für die Baselines

* Gleiche Frageformulierung, gleiches Datumfenster; Modell, Produktversion, Datum, Einstellungen protokolliert.
* Baseline C erhält die **vollständigen** vorab eingefrorenen Dokumente der Aufgabe, nicht die
  KlimaRAG-Top-k; bei Kontextüberlauf dokumentierte Auswahlprozedur.
* Baseline D erhält exakt dieselben Passagen wie der lokale Generator (eingefrorenes Paket).
* KWW-beantwortete Fragen nicht gegen KWW-abgeleitete Referenzen werten (SAP §11).
* Entwicklungs-exponierte Fragen (`exploratory_v1`, `dev_unseen_v1`, 96er-Pool) liefern nur
  **explorative** Ergebnisse. Eine Überlegenheitsaussage braucht einen unexponierten, eingefrorenen
  Test-Draw (PA-01) und verblindete Reviews.

## 5. Stichprobengröße (Planung)

Für einen paarweisen binären Endpunkt mit erwarteten Diskordanzen ≈ 40 % der Fragen (30 % nur
Kandidat korrekt, 10 % nur Baseline) — also 20 Prozentpunkte Effekt — braucht McNemar
(α = 0,05 zweiseitig, Power 0,8) ≈ 76 Fragen; mit Clusterung über Gemeinden (Designeffekt ≈ 1,3) ≈ 80–100
Fragen in ≥ 30 Komponenten. Diagnosesubset für manuelle Frontier-Läufe: 12–15 Fragen (vorhanden:
`exploratory_v1`). Diese Zahlen sind Planungsszenarien, keine Schätzungen.

## 6. Berichte je Architektur

`scripts/research/architecture_reports.py` erzeugt pro Arm einen Bericht mit denselben Kriterien
(technisch messbare Werte automatisch, Rest `NOT_EVALUATED`), siehe
`docs/research/architecture-reports/`.

## 7. Owner-Entscheidungen

1. PA-10 annehmen/ändern (P1/P2, δ).
2. Baseline C: Übermittlung archivierter Gemeindeauszüge an Frontier-Anbieter erlaubt?
3. Manuelle Frontier-Läufe A/B/C/D auf dem Diagnosesubset (Paket: `python -m research.frontier_comparison.kit packets`).
4. Unexponierter Test-Draw und zwei unabhängige Reviewer.
