# FINAL V3 Retrieval Evaluation — 2026-10-15

## Evaluation corpus

Frozen 9-municipality A+B evaluation corpus:
- 11,689 documents
- 273,055 segments
- 128,456 embedded chunks
- Municipality-scoped retrieval
- Frozen Balkonkraftwerk subsidy benchmark with Yes / No / Unknown ground truth

## Semantic RAG baseline

Retrieval mode: semantic
Top-k: 8
Embedding model: paraphrase-multilingual-MiniLM-L12-v2
Evaluation unit: municipality-specific Balkonkraftwerk question

Results:
- SUCCESS: 1/9 (11.1%)
- PARTIAL: 3/9 (33.3%)
- FAILURE: 5/9 (55.6%)

SUCCESS:
- München

PARTIAL:
- Augsburg
- Nürnberg
- Fürth

FAILURE:
- Regensburg
- Erlangen
- Würzburg
- Bayreuth
- Ingolstadt

The main failure pattern is not simple topical irrelevance. Dense retrieval frequently returns documents about solar energy, photovoltaics, subsidies, utilities, or municipal climate policy, but misses the decisive evidence required to distinguish:
- active vs expired programmes,
- general PV funding vs Balkonkraftwerk-specific funding,
- municipality vs municipal utility as funding principal,
- current programme status vs historical information,
- absence of confirmation vs evidence of a No decision.

Therefore the semantic baseline is retained as-is and is not tuned against the benchmark.

## Assertion-based GraphRAG

A full benchmark is not reported at this stage.

Local graph-extraction pilots using llama3.1:8b, llama3.2:3b and qwen2.5:3b showed structural and semantic reliability problems. Strict validation successfully rejected ungrounded evidence and missing relationship endpoints, but structurally valid artifacts could still contain incorrect entity types or unsupported relationship semantics.

A multi-artifact Neo4j projection was also rejected because the same entity name appeared with conflicting type/category assignments.

These findings indicate that entity resolution cannot repair the upstream semantic extraction errors. A scientifically defensible assertion-based GraphRAG benchmark therefore requires a stronger extraction model or stronger compute environment before scaling extraction to the full corpus.

## Entity-Mention Graph Retrieval

A separate MENTION retrieval mode was implemented as an experimental ablation.

It retrieves evidence through graph entity mentions without depending on extracted semantic relationships:

query -> Entity / EntityMention -> SUPPORTED_BY -> Evidence

A real Neo4j smoke test succeeded using:
- projection_id: neo4j-projection-sha256:eaaf848caf5e7b71380f35d8d7fa346ad49027bbaa0a043ae646edfff9565a1b
- extraction_run_id: f84b66ad-4d3b-4187-872e-3150366c2a56
- municipality: Erlangen (09562000)
- query: N-Ergie AG

The result preserved snapshot, document, chunk, municipality, graph-artifact and extraction-run provenance while returning no assertion relationships.

This demonstrates that the MENTION retrieval path works technically end-to-end. It is not presented as a full GraphRAG benchmark result because only a small pilot graph has been projected.

## Current research conclusion

The frozen Semantic RAG benchmark provides the completed baseline.

The experiment shows that policy retrieval is especially difficult when correctness depends on temporal status, administrative principal and programme specificity rather than topic similarity alone.

Entity-aware graph retrieval is technically feasible and provides a promising ablation, but full assertion-based GraphRAG evaluation should be deferred until graph extraction reaches acceptable semantic reliability.

No further crawler or Semantic-RAG tuning is required for this project phase.
