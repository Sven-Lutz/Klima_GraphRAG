# Protokoll: Retrieval- und Antwortevaluation (Entwurf, 18.11.2026)

**Status: PROTOKOLL REGISTRIERT, REFERENZEN FEHLEN. Qualitätsdimensionen NOT_EVALUATED.**
Der frühere 45-Fragen-Benchmark ist ungültig und wird nicht verwendet.

## 1. Forschungsfragen

- RQ1 (Retrieval): Unterscheiden sich BM25 (`lexical`), Dense (`semantic`), Hybrid und Graph-Traversal (`graph`) auf identischem Snapshot in Relevanz, Abdeckung und Ranking belegender Passagen?
- RQ2 (Generierung): Ändert die Retrievalmethode bei festem Generator, Prompt und Kontextbudget Korrektheit, Vollständigkeit und Unsicherheitsangaben der Antwort?
- RQ3 (Quellen): Ändert sie die Unterstützung einzelner Claims durch die zitierten Passagen?
- RQ4 (Effizienz): Latenz, Ressourcenbedarf und Stabilität je Methode.

## 2. Eingefrorene Grundlagen

| Element | Wert |
|---|---|
| Datensnapshot | `bavaria-workspace-sha256:64710fca…` (Ledger-SHA-256-Pins im Manifest; Relokation siehe `docs/product/LOCAL_RUNTIME_ARCHITECTURE.md`) |
| Indizes | `terms-v1.sqlite`, `semantic-v1` (an obigen Snapshot gebunden) |
| Generator | `qwen3:4b`, Digest `359d7dd4…`, `num_ctx` 2048, festes Kontextbudget, identischer Prompt für alle Arme |
| Entwicklungsfragen | `product-evaluation-v4`, Split `regression` — **ohne Gold**, nur für technische Messung und Fehlersuche |
| Holdout | `docs/research/HOLDOUT_REGISTRATION_20261118.json`, eingefroren vor jedem Experiment; `reference_labels: null`, `source_snapshot: null` |

Alle Arme lesen denselben Snapshot über dieselben Ledger. Unterschiede in der Methodik (Tokenizer, Embedding-Modell, Graphkanten, Fusionsregel) werden je Lauf im Receipt protokolliert.

## 3. Ground Truth (noch zu erstellen)

1. Holdout-Fragen einer unabhängigen Verwahrung übergeben; Überschneidung mit Entwicklungsfragen und Quellen prüfen.
2. Snapshot an jede Holdout-Frage binden.
3. Je Frage durch mindestens zwei unabhängige Annotierende: Referenzaussagen, je Aussage eindeutige Belegstelle (Original-SHA-256 + Passage-SHA-256), Stichtag, Unbeantwortbarkeit als eigene Kategorie.
4. Adjudikation bei Abweichung; Übereinstimmung (z. B. Cohen's κ) berichten.
5. Gepoolte Relevanzurteile über die Top-k aller Arme, verblindet nach Methode.
6. Versionierung des gesamten Testsets mit Hash; jede Änderung = neue Version.

Ausgeschlossen als Referenz: Ausgaben des zu bewertenden Generators oder Retrievers, auch nicht als Vorschlag ohne unabhängige Prüfung.

## 4. Metriken (erst mit Referenzen)

| Dimension | Metriken |
|---|---|
| Retrieval | Precision@k, Recall@k (gegen gepoolte Urteile), nDCG@10, MRR; Belegabdeckung pro Referenzaussage |
| Generierung | Korrektheit/Vollständigkeit je Referenzaussage, korrekte Unsicherheit bei unbeantwortbaren Fragen, Kontexttreue |
| Quellen | Claim-Support-Rate, falsche/irreführende Belegverweise, Zitatgenauigkeit |
| Effizienz | Retrieval- und Gesamtlatenz (Median, p95, Max), Peak-RSS, Swap, Fehlerrate |

Fehlende Referenzen werden als `null` mit expliziter Nennerangabe berichtet, nie als 0 oder 1.

## 5. Unabhängigkeit und Leakage

- Keine Prompt- oder Parameteranpassung auf Holdout-Fragen.
- Annotierende sehen keine Methodennamen und keine Systemantworten bei der Erstellung der Referenzen.
- Bewertung von Antworten nicht durch dieselbe Engine; ein LLM-Richter höchstens als zusätzliche, separat ausgewiesene Messung nach Kalibrierung gegen Menschen.
- Kein Ranking der Methoden ohne ausreichende Referenzen.

## 6. Was jetzt zulässig ist

Nur technische Messungen auf Entwicklungsfragen: Latenz, Ressourcen, Ergebnisüberlappung der Arme, Fehlerraten. Diese erlauben **keine** Aussage über Qualität oder Überlegenheit.

## 7. Technischer Lauf vom 18.11.2026 (ohne Qualitätsbewertung)

`scripts/research/product_retrieval_comparison.py`, Split `regression` aus `product-evaluation-v4` (Katalog-SHA `75eabf3a…`), 300 Fragen × 5 Arme, Top-k 8, gleicher Snapshot, `human_gold=false`, `holdout_accessed=false`. Rohdaten: `generated/claude-retrieval-technical-01/` (Ergebnis-SHA `48523797…`).

| Arm | Fehler | leere Ergebnisse | Median ms | p95 ms | Max ms |
|---|---|---|---|---|---|
| lexical (BM25) | 0 | 275/300 | 8,5 | 38,6 | 221 |
| lexical_expanded | 0 | 275/300 | 11,3 | 37,7 | 80 |
| semantic (Dense) | 0 | 124/300 | 57,7 | 79,3 | 1 104 |
| hybrid | 1 | 123/300 | 85,6 | 126,6 | 370 |
| graph | 1 | **299/300** | 23,0 | 26,7 | 310 |

Precision und Recall: `null` (`NO_INDEPENDENT_RELEVANCE_LABELS`). Ob ein leeres Ergebnis korrekt ist (unbeantwortbare Frage) oder ein Fehlschlag, ist ohne Referenzen nicht entscheidbar. **Technischer Befund:** Der Graph-Arm liefert auf diesem Katalog praktisch keine Treffer. Ursache noch nicht untersucht (Kandidaten: Entitätsauflösung der Fragen oder Graphabdeckung). Beide Fehlerfälle betreffen dieselbe Frage (`PQ1-a87ea8d5…`, `RetrievalError`). Daraus folgt **kein** Methodenranking.
