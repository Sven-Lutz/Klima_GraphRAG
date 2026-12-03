# Testbericht — Dense / semantisch (`C_dense`)

Rolle: Baseline E (klassisches RAG). Run: `DEVELOPMENT_SMOKE_SET_NOT_BENCHMARK_NOT_HOLDOUT`, Commit `6914dcdf3d`, Snapshot `bavaria-workspace-sha256:d23b38c6ffee0222f51acc545832696ae42bc4d2581c8fafa187d1c926651077`, Generator `qwen3:4b`, Parameter `{"top_k": 8, "evidence_characters": 24000, "max_tokens": 256, "temperature": 0, "seed": 42, "answer_mode": "configured"}`, Splits ['development'], gestartet 2026-11-19T22:48:39+0100.

**Status:** technisch ausgeführt. Qualitätsaussagen nur, wo unten Labels genannt sind; KI-Lesungen sind keine menschliche Validierung. Exponierte Entwicklungsfragen → explorativ.

## Technische Messung (automatisch, alle Versuche im Nenner)

| Kennzahl | Wert |
|---|---|
| Versuche | 12 |
| HTTP-Fehler | 0 |
| Antworten mit Belegankern | 7/12 (58%) |
| Median Belegankern je Antwort | 1.0 |
| Antworttypen | {'PARTIALLY_ANSWERED': 7, 'INSUFFICIENT_EVIDENCE': 5} |
| Generierungs-Fallbacks (Zitat statt Synthese) | {'INTEGRITY_REJECTED_VERBATIM_SHOWN': 3, 'MODEL_ANSWER_REJECTED_STATUS_NOT_IN_SOURCE_VERBATIM_SHOWN': 2} |
| Graph→Hybrid-Fallback markiert | 0 |
| Effektive Methoden | {'semantic': 12} |
| Server-Latenz p50 / p95 (ms) | 6065.9 / 10749.7 |

## Qualitätskriterien (PA-10 §2–3)

| Kriterium | Ergebnis |
|---|---|
| P1 vollständig belegte korrekte Antwort | NOT_EVALUATED |
| P2 Unsupported-Assertion | NOT_EVALUATED |
| Faktische Korrektheit | NOT_EVALUATED |
| Vollständigkeit | NOT_EVALUATED |
| Zitat-Validität | NOT_EVALUATED |
| Zeitliche Korrektheit | NOT_EVALUATED |
| Quantitative Korrektheit | NOT_EVALUATED |
| Gemeindevergleich | NOT_EVALUATED |
| Korrekte Abstention | NOT_EVALUATED |

## Grenzen

* Paarweiser Vergleich mit anderen Armen nur über `INDEX.md` (gleiche Fragen, gleiche Parameter).
* Fragen teilen Gemeinden/Quellfamilien; Anteile sind keine unabhängigen Beobachtungen.
* Latenz hängt vom Host-Zustand ab (8 GB RAM, Swap); Kaltstart enthalten.
