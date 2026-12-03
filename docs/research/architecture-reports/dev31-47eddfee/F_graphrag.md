# Testbericht — GraphRAG (graphgestützte Generierung) (`F_graphrag`)

Rolle: RQ5 / H5. Run: `dev31-arch-47eddfee`, Commit `8c34ed2aa7` (dirty), Snapshot `bavaria-workspace-sha256:47eddfee55c42822b5d3a37b6e6f0ca60f24f4c882f0bfaff679a05096ed1a3a`, Generator `qwen3:4b`, Parameter `{"dev31-arch-47eddfee": {"top_k": 8, "evidence_characters": 24000, "max_tokens": 256, "temperature": 0, "seed": 42, "answer_mode": "extractive"}, "dev31-arch-47eddfee-gen": {"top_k": 8, "evidence_characters": 24000, "max_tokens": 256, "temperature": 0, "seed": 42, "answer_mode": "configured"}}`, Splits ['development'], gestartet 2026-11-30T13:33:41+0100.

**Status:** technisch ausgeführt. Qualitätsaussagen nur, wo unten Labels genannt sind; KI-Lesungen sind keine menschliche Validierung. Exponierte Entwicklungsfragen → explorativ.

## Technische Messung (automatisch, alle Versuche im Nenner)

| Kennzahl | Wert |
|---|---|
| Versuche | 31 |
| HTTP-Fehler | 0 |
| Antworten mit Belegankern (Ende-zu-Ende) | 9/31 (29%) |
| davon strikt ohne Fallback | 9/31 (29%) |
| Median Belegankern je Antwort | 0 |
| Antworttypen | {'PARTIALLY_ANSWERED': 9, 'INSUFFICIENT_EVIDENCE': 22} |
| Generierungs-Fallbacks (Zitat statt Synthese) | {'MODEL_ANSWER_REJECTED_STATUS_NOT_IN_SOURCE_VERBATIM_SHOWN': 1, 'INTEGRITY_REJECTED_VERBATIM_SHOWN': 4} |
| Graph→Hybrid-Fallback markiert | 19 |
| Effektive Methoden | {'graphrag': 31} |
| Server-Latenz p50 / p95 (ms) | 161.7 / 8655.1 |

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
