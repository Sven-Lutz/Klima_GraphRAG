# Architektur-Testberichte — `DEVELOPMENT_SMOKE_SET_NOT_BENCHMARK_NOT_HOLDOUT`

Quelle: `generated/claude-arch-04`; Kriterien: `docs/research/BASELINE_EVALUATION_CRITERIA.md`.

| Arm | Rolle | n | HTTP-Fehler | mit Belegen | Synthese-Fallbacks | p50 ms | P1 |
|---|---|---|---|---|---|---|---|
| [A_llm_only](A_llm_only.md) | Baseline A (lokal, direkte Frage) | 12 | 0 | 0/12 (0%) | 0 | 5914.3 | NOT_EVALUATED |
| [B_bm25](B_bm25.md) | Baseline E (klassisches RAG) | 12 | 0 | 9/12 (75%) | 7 | 6083.0 | NOT_EVALUATED |
| [C_dense](C_dense.md) | Baseline E (klassisches RAG) | 12 | 0 | 7/12 (58%) | 5 | 6065.9 | NOT_EVALUATED |
| [D_hybrid](D_hybrid.md) | RQ4 / H1 | 12 | 0 | 8/12 (67%) | 7 | 9308.7 | NOT_EVALUATED |
| [E_graph_native](E_graph_native.md) | RQ5 / H5 | 12 | 0 | 8/12 (67%) | 7 | 8453.05 | NOT_EVALUATED |
| [F_graphrag](F_graphrag.md) | RQ5 / H5 | 12 | 0 | 0/12 (0%) | 0 | 851.9 | NOT_EVALUATED |

Frontier-Baselines (A–D der Mission) erscheinen hier erst mit echten Provider-Antworten.
