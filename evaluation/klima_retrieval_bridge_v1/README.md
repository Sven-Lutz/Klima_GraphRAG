# Klima GraphRAG: Read-only Retrieval Bridge V1

## Purpose

Compare existing independently saved semantic-retrieval results against the historical Ingolstadt solar-policy FTS5 sidecar **without modifying V7**. The first demonstration concerns `NEW-002` (rooftop-PV subsidy on 2026-10-15). The bridge preserves two separate evidence channels, rather than inventing citation registry IDs or combining scores across incompatible scoring systems.

This is a research comparison tool, **not an answer generator or a production GraphRAG adapter**. The retrieved 2023 PDFs establish historical program evidence, but do **not** by themselves establish whether a municipal subsidy was active on 2026-10-15. The answer remains `UNVERIFIED` until later authoritative decisions are reviewed. It is also not a complete accuracy evaluation, because no independent gold labels have been assigned.

## Install on Windows

Extract `klima_retrieval_bridge_v1.zip` into your project's `evaluation/` directory, yielding `evaluation/klima_retrieval_bridge_v1/bridge.py`.

The bridge requires only the Python standard library (with SQLite FTS5), the earlier captured-and-indexed PDFs, and the saved `raw_results.jsonl`. It performs **no network calls** and does not import crawler modules.

## Commands from Klima_GraphRAG project root

Read-only preflight:

```powershell
$baseline = '.\evaluation\unseen_runs_v1\dev_retrieval_20261130T135245Z_18124\raw_results.jsonl'
$index = '.\evaluation\coverage_supplements\ingolstadt\derived_indices_v1\index_v1_d6b429cc17d985fc'
& '.\.venv312\Scripts\python.exe' -B '.\evaluation\klima_retrieval_bridge_v1\bridge.py' --check --baseline $baseline --index-dir $index --question-id NEW-002
```

Generate an independent NEW-002 comparison:

```powershell
& '.\.venv312\Scripts\python.exe' -B '.\evaluation\klima_retrieval_bridge_v1\bridge.py' --compare --baseline $baseline --index-dir $index --question-id NEW-002
```

Optional: audit the nine previously executed development questions with `--all` instead of `--question-id NEW-002`. Only solar queries for municipality `09161000` can invoke this narrow Ingolstadt sidecar; other categories are clearly recorded `not_in_sidecar_scope`. The output is stored in a new timestamped folder under `evaluation/bridge_audits_v1/` with `two_channel_retrieval.json` and `comparison_summary.csv`. No benchmark runner or model generation is triggered.

## Reading results

- `baseline_evidence`: 8 original frozen-snapshot retrieval candidates with original registered citation statuses.
- `historical_sidecar_evidence`: official PDF excerpts with source ID, exact URL, page, SHA256, and provenance; their IDs are namespaced `sidecar:*` and explicitly marked **incompatible with V7 citation registry** until a proper integration is implemented.
- `new_official_document_urls_not_in_baseline`: document URLs found in the sidecar but absent from the baseline top-eight evidence. This measures **document discovery**, not answer correctness or overall retrieval precision.
- The relevance numbers from cosine search and SQLite FTS5 BM25 use different scales and are **never** combined, compared directly, or presented as probability.

## Guardrails

The bridge never changes V7 DB, V7 checkpoints, embeddings, old source files, or previous run results. The historical sidecar is read-only and its manifest/source hashes and per-chunk hashes are verified. No answer label YES/NO, no policy-validity decision, and no fabricated citation registry IDs. To make the supplement available in production GraphRAG, next implement proper versioned provenance mapping and independently verify policy dates before integrating with the answer verifier.
