# Project status — 3 December 2026

Snapshot `bavaria-workspace-sha256:aa19ea51…` (built 1 Dec 2026). **Measured** figures were re-read from ledgers and indexes on 3 Dec; the topic table and the 752 municipalities with edges are run output of 1 Dec, not recomputed. **Historical** figures come from earlier reports or snapshots and were not recomputed.

## Corpus (measured)

| Stage | Municipalities |
|---|---:|
| Official frame, Bavaria | 2,056 |
| Requested | 2,055 |
| HTTP 200 received | 1,976 |
| With documents | 1,863 |
| With extracted text | 1,853 |
| With ≥ 1 rule-detected climate statement (10 topics) | 1,590 |

466 have no such statement: 193 sources not accessible, 140 text without topic match, 123 mention only, 10 not parsed. Share with a statement by population: < 2k 68 %, 2–5k 77 %, 5–10k 87 %, 10–20k 93 %, 20–50k 92 %, ≥ 50k 100 % (17). Other definitions in older reports (1,275 lexical; 823 heat-planning passages) are not interchangeable. No match is not evidence that nothing exists.

Documents: **18,956 distinct versions** (SHA-256), 17,441 distinct URLs, 18,301 versions with text. **581,063 passages** (1 passage = 1 chunk), 342,306 unique vectors. (587,815 elsewhere is a scan counter including 6,752 cross-ledger repeats.)

| Topic | Statement | Mention only | No match |
|---|---:|---:|---:|
| Efficiency | 880 | 265 | 708 |
| Renewables | 779 | 241 | 833 |
| Heat planning | 768 | 172 | 913 |
| Mitigation | 718 | 156 | 979 |
| Mobility | 615 | 238 | 1,000 |
| Emission indicators | 601 | 158 | 1,094 |
| Implementation/monitoring | 525 | 185 | 1,143 |
| Targets | 457 | 125 | 1,271 |
| Adaptation | 331 | 158 | 1,364 |
| Heat protection | 103 | 97 | 1,653 |

Each topic additionally has 193 inaccessible and 10 unparsed. Precision and recall of these topic rules: **not evaluated**. Domain authority: 163 municipalities above "candidate host" (automatic, not independently verified).

Acquisition waves 1–3: complete, none running. 372 municipalities deferred in one wave (per-ledger storage cap) were processed in two follow-up waves.

## Storage (measured)

| Item | Size |
|---|---:|
| Originals, snapshot (gzip) / uncompressed | 4.32 GB / 7.18 GB |
| Originals on disk, all runs, including duplicates | 5.23 GB |
| SQLite ledgers: snapshot / all | 0.47 / 0.88 GB |
| Retrieval indexes: current / all retained | 1.21 / 3.63 GB |
| Graph | 0.010 GB |
| **Minimal current snapshot** | **6.0 GB** |
| Whole data directory including models | 13.1 GB |

Graph: 3,545 nodes; 6,219 edges, of which 4,067 source-bound (2,694 are co-mentions) and 2,152 structural. 752 municipalities have a source-bound edge. Human-verified edges: 0.

## Models

Embedding: multilingual MiniLM-L12-v2 (ONNX, quantized, 384 d, **first 128 tokens only**). Answers: Qwen3 4B (assistant), Qwen3 0.6B (comparison arms, including GraphRAG), local Ollama. No model was trained or fine-tuned.

## Retrieval measurements on `aa19ea51`

31 development-exposed questions, extractive mode, no LLM, 8 GB M3 laptop, one run, uncontrolled host load, modified working tree; differences are not attributable to architecture. "Evidence returned" is not relevance or correctness.

| Arm | p50 s | p95 s | Evidence returned | Fallbacks |
|---|---:|---:|---:|---:|
| BM25 | 1.86 | 3.31 | 27 | 0 |
| Dense | 0.88 | 3.06 | 23 | 0 |
| Hybrid | 2.82 | 8.90 | 29 | 0 |
| Graph | 2.09 | 8.21 | 26 (9 without fallback) | 19 |
| SQL | 0.06 | 0.90 | 5 | 0 |
| Auto | 1.43 | 4.82 | 28 | 1 |

Reachability controls (unit-ID match; hits for heat planning /12, relations /2, shared-organisation 2-hop /7): BM25 6,1,0; Dense 8,1,0; Hybrid 10,2,0; Graph 11,2,4; GraphRAG 11,1,4; SQL 10,0,0; Auto 9,2,4. Graph, GraphRAG and Auto each used one fallback. The 2-hop controls come from the graph extractor itself (circular; text arms cannot reach them), and the 12 from a rule-based candidate graph that favours graph and SQL. They establish no ranking. Details: [qualification report](docs/research/ARCHITECTURE_QUALIFICATION_20261130.md).

## What evaluation supports

| Evidence | Standing |
|---|---|
| 856 public tests passed, 6 skipped (3 Dec) | Technical |
| Arm latency, reachability | Technical, development-exposed |
| Questions with a Qwen3 4B synthesis passing all validators: 1–4 of 31 across five configurations (previous snapshot `47eddfee`) | Exploratory; most answers are verbatim source composition. Correction: earlier internal figures of 5–8 also counted verbatim and rule-based answers |
| Scripted conversations: 8/15 turn checks, 0/3 scenarios (`47eddfee`) | Technical |
| Topic-state planner 18/20 | Rule check against AI-authored expectations |
| Model qualification 9/10 | Mechanical, synthetic |
| LLM-generation comparison on `aa19ea51` | Aborted after 6 of 62 runs; not usable |
| Correctness, completeness, faithfulness, citation quality, retrieval quality, calibration | **Not evaluated** (no independent labels) |
| ChatGPT / Claude / Gemini baseline | **Not run** |

## Known limitations

- Unknown place not introduced by a locative ("plant die Gemeinde X" instead of "in X"): the app may return passages from other places instead of asking (reproduced 3 Dec with an invented name).
- Live turns with the 4B model took about 40 s on the laptop (two turns, 3 Dec), close to the 45 s deadline; one inference at a time.
- Originals whose paths were in an evicted cloud folder returned HTTP 503; fixed on 3 Dec and re-tested.
- Small municipalities are covered less well; heat protection is sparse.
- The graph arm fell back to hybrid for 19 of 31 questions, Auto for 1.
- Some routing rules were written with development questions that also belong to the pending frontier comparison; those questions are exposed and must be reported as such.
- Community GraphRAG is not implemented. Neo4j and Text2Cypher code exists but is not part of the runtime.
- The public snapshot omits files listed in [PUBLICATION_SCOPE.md](PUBLICATION_SCOPE.md).
