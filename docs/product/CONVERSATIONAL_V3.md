# Conversational Research V3 — intervention plan and audit

Baseline: 2cd6bf30da4ca401fcb407699cdeef6d0a532400, PR19 stacked on PR18. Clean branch feat/conversational-research-v3. RQ1–RQ8/H1–H6/T1–T9 and historical results unchanged. No corpus/index overwrite.

## Audit and dependencies

Existing FastAPI/SQLite conversation store, canonical evidence/citation contracts, read-only manifested Bavaria workspace, FTS BM25, resident 384-D ONNX embeddings, native Hybrid and Graph pipelines, optional local Ollama adapter and conservative claim checks are reused. Qwen 0.6B/1.7B/3B existing model blobs are nonresident placeholders. Eight GB physical RAM, initial memory free percentage 35%, initial free disk ~18 GiB. Reserve gates stay unchanged.

## Ordered vertical plan

1. Actual isolated local inference, content-hashed weights and technical qualification; do not equate it with independent answer validity.
2. Versioned bounded query decomposition/context policy, fusion and graph-aware context construction integrated into the current engine.
3. Existing relation engine SQL/graph adapters, progressive corpus graph navigation and provenance-bound original access.
4. Explicit controls and reproducible native-versus-ablation contracts; read-only/versioned IE lifecycle, no historical rebuild.
5. Seeded generated/metamorphic/adversarial dialogue and provenance tests, live local integration and real browser evidence; fresh public replay and canonical dossier update.

Community/global GraphRAG and independent scientific quality remain unimplemented/unqualified unless actual implementation/evidence exists. No artificial human labels. Private prompts, originals, generated indices, weights and real browser exports remain ignored. Public source publication requires scoped diff/hash/secrets review; no merge/deployment.

## Model selection basis

Qwen3 0.6B Q4_K_M, expected model layer 522640096 bytes and digest 7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa. Official [Ollama model page](https://ollama.com/library/qwen3:0.6b) documents the small variant and Apache 2.0; [upstream license](https://huggingface.co/Qwen/Qwen3-0.6B/blob/main/LICENSE). An isolated local copy may be obtained within the verified reserve; original placeholders are not materialized/modified. No performance/answer-quality claim follows from the card or manifest. Actual inference and qualification receipts follow separately.

## Implemented intervention (working tree, 2026-11-17)

The existing engine is extended, not replaced. The V3 wrapper retains the original query and up to two bounded decompositions, fuses native candidates with reciprocal rank fusion, and preserves canonical evidence IDs. SQL uses parameterized read-only relation-ID lookup with the same relation planner/canonical evidence resolver. Local graph-assisted RAG adds at most two traversal expansions and constructs a bounded, provenance-bound relation context for actual generation. Mandatory seed bundles precede supplemental bundles. Community-based global GraphRAG is not implemented. No graph-format advantage is inferred.

Conversation state v3 recognizes deictic follow-ups. An explicit municipality switch clears evidence and previous time; place-only changes can retain the topic against the authoritative municipality frame. Per-turn controls separate answer mode, retrieval method, evidence budget, output token limit, temperature, seed and explicitly opted-in extractive fallback. A provider failure never silently becomes a generated answer. IE selection does not mutate existing snapshots.

The corpus explorer progressively expands existing entities/relations, with municipality/year filters, provenance-bound originals, an accessible table, and JSON/PNG exports. These relations remain provisional, not human gold. The new incremental pipeline reuses the existing relational builder and original verification. It requires an explicit declarative specification, fresh output and `--confirm-new-snapshot`; parents and indices are immutable. It rejects identity collisions and invented benchmark tasks. Its transformation receipt binds parent/child/specification hashes. New snapshot IDs require new compatible index bindings. Only the synthetic incremental round-trip was executed; no real corpus rebuild was performed.

## Actual model and qualification

Resident Qwen3 0.6B Q4_K_M model layer: 522640096 bytes; tag digest `7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435`. Actual Ollama inference uses local Metal on the M3, one model/parallel request and no paid provider/key. The resident 384-D ONNX retrieval encoder and existing indices are reused. Original dataless model placeholders remain untouched.

`V3_MODEL_QUALIFICATION.json` summarizes an actual seeded ten-case synthetic inference run: nine mechanically accepted outputs and one controlled rejection. This qualifies bounded adapter/schema/citation behavior, not municipal correctness or independent semantic entailment. The private full receipt binds three generation implementation hashes; changing these invalidates the configuration until a new run. Quotes, numeric/unit/modal checks and role checks remain conservative automatic gates. Generated claims remain GENERATED_UNVERIFIED. The small model has limited completeness and can fail.

Negative observations are retained: an early prompt echoed a placeholder; a check was added. A real native six-arm comparison confused an institute company with its university affiliation in Hybrid and graph-assisted outputs. Focused role context and a typed actor/quote consistency gate were added. In the subsequent exposed run, Hybrid returned a controlled ERROR; local GraphRAG returned a partial answer with graph context and a typed role check. One run is neither a ranking nor a quality estimate. The known typed-role check covers requested role intents, not all semantic assertions.

A resource incident occurred during exploration: a shell command continued into a 1.7B download after its preceding free-space assertion failed. It was interrupted and only the newly created partial download was removed. No gate was lowered and no historical model was deleted. The supported composition uses 0.6B. The unchanged reserve is 15 GiB plus the bounded operation budget; no further large model downloads are part of startup.

## Reproduction on this configured owner machine

From the repository root, with the existing `.venv`, local configs/weights and unchanged private manifests:

```sh
.venv/bin/python -m scripts.research.start_v3
```

Open http://127.0.0.1:8828 without login. If the application is already running, use the URL; the launcher does not terminate another process. It starts bounded Ollama only if port 11434 is unused. The application verifies the configured model identity and qualification. Startup never downloads models, crawls, rebuilds or silently substitutes a database. Missing local prerequisites are explicit errors. The private config and weights are deliberately absent from the public repository; a clean public checkout therefore does not reproduce this private corpus composition automatically.

Try “Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?” with local graph-assisted RAG, inspect an inline citation and original, then ask “Welche wurden bereits umgesetzt?”. Abstention/clarification is valid when implementation evidence is absent. Choose methods next to the question; compare the same question under the shared snapshot, answer model, prompt, budgets and verification. Compare exports are native system comparisons: different available structured information is not an isolated graph-format effect. Quality without independent references remains NOT_EVALUATED.

Open Korpusgraph, search Nennslingen, load depth 2, inspect relation originals and export JSON/PNG. Visualizations use existing typed source data and caveats; no invented time series. Local validation stores versioned single-reviewer notes and never creates independent adjudicated gold.

```sh
.venv/bin/python -m pytest @tests/public-tests.txt -ra -o tmp_path_retention_policy=failed -o tmp_path_retention_count=1
.venv/bin/python scripts/qa/conversation_v3_browser.py --output generated/v3-browser-new
.venv/bin/python scripts/qa/real_workbench_browser.py --base http://127.0.0.1:8828 --output generated/v3-full-new
.venv/bin/python -m scripts.research.v3_pipeline --workspace /absolute/path/to/workspace.json
```

Browser output contains real private evidence: do not publish it. The final command is read-only audit. A synthetic delta round-trip, original-hash preservation, idempotent fresh-child derivation, SQL injection rejection, 300 generated decompositions, 100 context switches, 50 citation/numeric variants and future-modal negatives are covered in `tests/test_conversation_v3.py`.

## Current acceptance boundaries

`V3_CHECKS.json` records the actual public test run (641 passed, six explicitly skipped) and owner-local Chrome journey. Browser checks cover six available methods, actual graph-assisted generation, inline original integrity/CSP, follow-up, reload, corpus traversal and exports, and six viewport widths. Screenshots were actually inspected at 320 and 1440 px. The mobile full graph labels remain small; table and pan/zoom remain available. Column widths were improved after visual inspection; this change still needs screenshot replay. WCAG certification and independent user acceptance are not claimed.

The first public test attempt contained a blank argument-file line and incorrectly collected unrelated generated/private tests; it failed during collection. The corrected explicit argument list produced the reported result. Historical failures are not removed. Fresh-environment V3 replay and current GitHub CI are not yet executed. Municipal redistribution rights, independent source/answer validation, broader model qualification, external preview and paper readiness remain separate gates. No private originals, raw inference exports, credentials, model weights or reviewer identities belong in this source change.

The existing full owner-local browser journey also completed against V3: six-arm comparison/export on one snapshot, original inspection, follow-up, reload, graph evidence and local draft export with zero human judgments. Its visualization correctly returned zero compatible numeric rows and `chart_allowed=false`; this is an explained no-chart case, not proof of successful numeric chart generation. Read-only corpus audit found 124 entities and 108 provisional relations in the active sidecar; these counts are not corpus completeness or answer-quality measures.
