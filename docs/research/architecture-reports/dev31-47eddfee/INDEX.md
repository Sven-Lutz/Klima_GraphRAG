# Architektur-Testberichte — `dev31-arch-47eddfee`

Quelle: ['generated/mission-20261130/arch-47eddfee-retrieval', 'generated/mission-20261130/arch-47eddfee-gen']; Kriterien: `docs/research/BASELINE_EVALUATION_CRITERIA.md`.

| Arm | Rolle | n | HTTP-Fehler | mit Belegen (E2E) | strikt ohne Fallback | Fallbacks | Synthese-Fallbacks | p50 ms | P1 |
|---|---|---|---|---|---|---|---|---|---|
| [A_llm_only](A_llm_only.md) | Baseline A (lokal, direkte Frage) | 31 | 0 | 0/31 (0%) | 0/31 (0%) | 0 | 0 | 6656.8 | NOT_EVALUATED |
| [B_bm25](B_bm25.md) | Baseline E (klassisches RAG) | 31 | 0 | 27/31 (87%) | 27/31 (87%) | 0 | 0 | 859.7 | NOT_EVALUATED |
| [C_dense](C_dense.md) | Baseline E (klassisches RAG) | 31 | 0 | 23/31 (74%) | 23/31 (74%) | 0 | 0 | 616.2 | NOT_EVALUATED |
| [D_hybrid](D_hybrid.md) | RQ4 / H1 | 31 | 0 | 29/31 (94%) | 29/31 (94%) | 0 | 0 | 1379.9 | NOT_EVALUATED |
| [E_graph_native](E_graph_native.md) | RQ5 / H5 | 31 | 0 | 26/31 (84%) | 9/31 (29%) | 19 | 0 | 1028.3 | NOT_EVALUATED |
| [F_graphrag](F_graphrag.md) | RQ5 / H5 | 31 | 0 | 9/31 (29%) | 9/31 (29%) | 19 | 5 | 161.7 | NOT_EVALUATED |
| [G_structured_sql](G_structured_sql.md) | RQ3 / H4 | 31 | 0 | 5/31 (16%) | 5/31 (16%) | 0 | 0 | 57.7 | NOT_EVALUATED |
| [K_auto_product](K_auto_product.md) | Kandidat | 31 | 0 | 28/31 (90%) | 27/31 (87%) | 1 | 0 | 800.7 | NOT_EVALUATED |

Frontier-Baselines (A–D der Mission) erscheinen hier erst mit echten Provider-Antworten.
