# Architecture

```
municipal websites → acquisition ledger (SQLite, originals by SHA-256)
   → HTML/PDF parsing → passages (source, hash, municipality, locator)
   → BM25 index | dense vectors | rule-extracted graph | status tables
   → router / selected method → evidence → verbatim composition or validated local LLM
   → cited answer, or explicit "insufficient evidence"
```

| Method | Implementation |
|---|---|
| BM25 | SQLite FTS5 (`crawler/web/local_index.py`) |
| Dense | 384-d MiniLM ONNX, flat float32 file (`crawler/web/semantic_index.py`); no vector database |
| Hybrid | Reciprocal rank fusion, k = 60 (`crawler/web/product_retrieval.py`) |
| Graph | SQLite store; municipality–organisation–municipality, ≤ 2 hops (`crawler/web/native_graph.py`, `research/graph_candidates/`). Rule-extracted and unverified; a path is not causality |
| GraphRAG | The same traversal evidence passed to a local generator. **Not** community-summary GraphRAG |
| SQL | Fixed parameterised queries over the heat-planning status table and status edges; no text-to-SQL |
| Auto | Rule router over semantic, lexical, graph, temporal and area queries |

Generation is optional and local. Model claims must pass span, number, status, place and topic checks; otherwise verbatim source sentences are shown. These checks are structural, not semantic proof.

Snapshots are immutable and manifest-bound; a missing database fails rather than creating one. The FastAPI/vanilla-JS application (`crawler/web/conversation.py`) is loopback-only with same-origin, CSRF and rate limits. Workspaces: chat, comparison, graph, charts, coverage, validation, review studio. Rationale for separate storage, retrieval and inference: [ADR 0001](docs/adr/0001-keep-storage-retrieval-and-inference-separate.md). Runtime: [LOCAL_RUNTIME_ARCHITECTURE](docs/product/LOCAL_RUNTIME_ARCHITECTURE.md). `hpc/` contains older batch templates, not qualified on this snapshot.
