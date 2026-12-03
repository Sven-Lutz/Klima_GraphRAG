# V3 scientific evaluation intervention

Baseline: `ebf5365e89120f9a67fcacc014c8882016941e6d`, branch `feat/conversational-research-v3`. Historical RQ1–RQ8, H1–H6, T1–T9 and historical runs/references remain unchanged. No push, publication or merge is part of this task.

## Audit of the six native arms

All arms use the same manifested municipal corpus, existing original-version checks, explicit municipality frame, top-k bound of eight, fixed generation controls (Qwen3 0.6B, digest-bound qualification, temperature 0, seed 42, output cap 256), automatic claim gates and UNVALIDATED answer states. Their *effective information and work budgets differ*:

| Arm | Actual selection and information | Important confounder |
|---|---|---|
| BM25 / lexical | Existing FTS lexical candidates with product scope/aspect handling | Query normalization and bounded postqualification differ from a raw BM25 reference |
| Dense / semantic | Existing 384-D multilingual quantized ONNX index | Product role recovery may consult typed relations when ordinary results fail; it is not a guaranteed pure-text dense arm |
| Hybrid | RRF over expanded lexical, dense and curated relation candidates | Extra structured information and extra candidate/search work, not just two text scores |
| Graph Traversal | Existing relation planner, role pass, original-verified complete evidence bundles | Restricted provisional sidecar and heuristic relation selection; source/bundle availability differs from full text |
| SQL | Parameterized read-only selection of planner relation IDs, then the same canonical graph-bundle resolver | This is not arbitrary natural-language Text2SQL or a separate equal-information oracle |
| Local graph-assisted RAG | SQL-selected seeds, bounded two-step relation expansion, canonical bundles and optional provenance-bound graph path in prompt | Additional relations/context, different expansion and prompt input; no community/global GraphRAG |

V3 decomposition keeps the original question and at most two clauses; RRF and top-k are bounded, but per-arm internal candidates/work are not equal. Municipality balancing, lexical expansion, curated-role fallback, original availability, full-bundle admission, scope postfilters and conservative generation-span selection affect the effective evidence. Compact generation retains at most 700 UTF-8 source bytes of whole spans and at most one admitted graph path; the 24000-character retrieval budget is not the actual generator context budget. The receipt records omitted IDs. Byte budgeting is not actual model tokenization. SQL and Graph share relation information/resolution; no causal graph-format advantage is inferred.

Query routing is heuristic. Native comparison is explicitly not a causal ablation of representation, IE quality, query formalization or planner. Shared source versions, municipal associations and document families create dependent questions; repeated runs are not new independent samples. All newly inspected questions are development-exposed. No new held-out claim is made. Warm-up, model load/unload, cache, order, thermal behavior and process contention affect timings. CPU and RAM measurements must state their process scope and cannot be equated with complete M3/Metal system usage.

## Five reported Codex warnings

The owner identified the displayed warnings as a WebSocket→HTTPS fallback / connection reset (`os error 54`) and usage-limit messages. These are environmental notices, not observed application regressions. The exact wording of the remaining limit notices was not supplied. They are not relabeled as five software defects and do not create a SOFTWARE_PASS. Source/test/runtime checks remain separate. One known testclient deprecation warning is independently recorded in the earlier V3 acceptance packet.

## Benchmark and annotation contract

The versioned private artifact `generated/v3-scientific-benchmark-01.json` contains 96 deterministic source-linked candidates: twelve each for facts, actors, numeric data, temporal change, multi-document evidence, cross-municipality comparison, conflict search and causal-evidence/abstention probes. Source seeds come from actual existing text units and source-version associations; they are not invented source text. Selection uses a deterministic snapshot/municipality hash ordering and topic signals instead of graph coverage or method outputs. Neither topic matching nor an association proves authority, municipal claim scope, answerability or question suitability. Multi-document/version/conflict requirements are *questions to screen*, not facts established by generation. No assumption that causal probes are unanswerable is encoded.

All candidates have expected presentation format, evidence requirements, original/source-unit anchors, source-family identifiers, explicit null reference answer/qrels and HUMAN_SCREENING_REQUIRED. Ninety-six candidates do not establish ninety-six suitable benchmark tasks. Humans must screen, revise/exclude, assess original authority/scope and create references independently. This is a development annotation pool, not a retrospective preregistered or independent test set. Candidate quotes and the full manifest remain private/ignored. No existing holdout release or historical labels are modified.

The Workbench Experimente page displays the bound run, typed timings/missing quality, question-type filters, task/source inspection, actual outputs and local append-only screening notes with autosave/export. Anonymous sessions and CSRF/isolation remain enforced. Screening notes are LOCAL_SINGLE_REVIEW_NOT_INDEPENDENT; choosing “suitable” does not create qrels or independent gold. The existing optional ReviewProtocol remains the route for genuinely independent blinded annotation. Import requires explicit independent-review status, exact task/snapshot binding and a review artifact. Answer metrics additionally require the exact output digest; a model cannot grade its own answer by default.

## Harness and controlled experiment protocol

`research/conversation_evaluation` reuses existing graded IR metric definitions. Incomplete/unjudged qrels remain missing, never false zeros; Recall and nDCG need complete relevance universes. Ranked identities are normalized to original source-unit IDs with duplicates removed, and this namespace must be used for references. Evidence coverage is the fraction of independently required alternative evidence groups found within k. MRR is reciprocal rank within the configured cutoff. Precision@k retains k as denominator and is distinct from precision among returned items.

Factual correctness, aspect completeness, faithfulness, citation precision/recall, abstention accuracy and unsupported-claim rate require separate explicit human judgments. A correct quote/citation span does not establish semantic support. Missing references leave all quality values null / NOT_EVALUATED. Failures, clarifications, source absence and actual abstention remain distinct answer states; no quality success is inferred from an HTTP/software completion.

The pilot runs the six native arms plus `graphrag_no_context`, with fixed seeds, bounded sequential concurrency one and randomized arm order within each question/repetition. The paired context arm uses the identical GraphRAG retriever and differs only by supplying the supplemental graph context to synthesis. The report checks whether ranked units match and whether graph context was actually used. If no graph path reached generation, that pair is a no-op and cannot estimate graph-context utility. Full native Graph versus GraphRAG differs in more than prompt context and must not be interpreted as the same ablation.

No-retrieval inference is not mixed into the grounded answer protocol: that protocol requires source anchors. A separate ungrounded baseline would need independently judged outputs and its own failure/abstention contract; no quality conclusion depends on pretending this arm exists.

Latency reports include every attempt and errors, p50/p95 descriptive sample quantiles, direct retrieval-core time, retrieval-plus-presentation service time, provider round-trip time, end-to-end time and process CPU. Resource receipts retain actual generation token counts where available. Provider round-trip includes digest/API/format work, not pure decode time. Process lifetime high-water RSS excludes the separate Ollama/Metal process and is explicitly not total system peak memory. Throughput is completed *attempts* per measured wall time at concurrency one, not production capacity or concurrent scalability. No paid API is called. Confidence intervals for municipal answer quality are not calculated without independent labels; timing quantiles in the small dependent exposed pilot are not inferential CIs or population rankings.

## Reproduction

From the configured repository root with existing local `.venv`, indices and model weights:

```sh
.venv/bin/python -m research.conversation_evaluation.runner --config generated/local-workbench-v3.json --benchmark generated/v3-scientific-benchmark-new.json --build-benchmark
.venv/bin/python -m research.conversation_evaluation.runner --config generated/local-workbench-v3.json --benchmark generated/v3-scientific-benchmark-new.json --answer-config generated/v3-qualification-04/answer-config.json --output generated/v3-scientific-run-new --limit 8 --repeats 2
```

Use new output paths: existing benchmark/run artifacts cannot be overwritten. Qualification code/digest binding and original reserve gates remain active. Reprocessing of original sources or indices is unnecessary. Runs bind the benchmark digest, snapshot, seed, budget, model, baseline Git commit and actual implementation hashes. Temporary per-attempt conversations are deleted only after their full output is appended to this new run; historical/user conversations are never used. Run failures retain partial artifacts. No summary is released if implementation hashes change during execution.

## Human-only gates

1. Screen original authority, municipal scope, source-version/time compatibility and suitability of all candidate tasks; reduce the pool if necessary rather than pad it.
2. Independently annotate qrels with the documented unit namespace and completeness scope; identify connected source/document-family clusters and freeze the dataset/split before confirmatory use.
3. Independently annotate answer claims, aspects, citations and answerability with exact output binding; adjudicate disagreements under the existing protocol. Local notes are not a substitute.
4. Freeze separate native-system and causal ablation designs, budgets and exposure statements. Derive statistical intervals from actual independent clusters, not repeated inference attempts.
5. Real user acceptance, external data rights and any public release remain owner decisions. No external release is performed here.

## Negative regressions and environment findings

The first eight-task pilot completed 112 attempts in 85.2022 seconds, including 28 errors. Fourteen were actual adapter exceptions on the same ambiguous cross-municipality question; fourteen were controlled generation rejections. The direct retrieval seam accepted the explicit AGS filter. The conversation adapter independently resolved free-text names first, raised on ambiguous names and never applied the supplied AGS. A two-case synthetic API regression failed before the fix (422 responses). The fix catches only the known name-ambiguity condition: authoritative explicit IDs disambiguate it; without IDs it becomes a clarification with no claims. Other ValueErrors are not suppressed. The same pilot is rerun to distinguish the fixed adapter error from retained model/verification failures. The failed run remains unchanged.

The first full-suite attempt in this intervention reported 43 failed, 605 passed and six skipped. The failures hit the unchanged reserve-plus-index-output gate (15 GiB + 768 MiB); they are not relabeled as test successes. Only an inactive, agent-created temporary reproduction venv and a duplicate generated browser dependency installation were removed after checking their paths, active imports and duplicate browser-driver digest. The live project venv, model store, corpus, reviews and experiment outputs were preserved. No gate was lowered. Tests are rerun after restoring reserve.

A separate graph-seeded diagnostic queue contains only three distinct commissioned-project source versions in the active sidecar under its selection rule; it is not padded to four. It tests whether graph context reaches the actual model. Its selection is deliberately biased toward graph-covered cases and cannot establish a neutral quality advantage. Do not combine it with the 96 source-sampled candidates as one benchmark or independent sample.

## Measured post-fix pilot and current acceptance status

The exact same first eight candidate tasks and two repetitions were rerun with the scope fix. The second run completed 112 attempts in 78.5041 seconds, with 14 controlled generation/verification errors and no escaped scope exceptions. Its attempt throughput was 1.4267/s (descriptive local concurrency-one observation; failures and absent evidence count as attempts). Repeated real questions and newly inspected originals remain development-exposed. No quality metric was evaluated. Each row below contains 16 attempts, including errors and retrievals with no usable evidence:

| Arm | Controlled errors | p50 seconds | p95 seconds |
|---|---:|---:|---:|
| BM25 product | 4 | 1.112 | 2.869 |
| Dense product | 2 | 1.002 | 2.859 |
| Hybrid product | 8 | 1.798 | 3.480 |
| Graph Traversal | 0 | 0.052 | 0.201 |
| SQL selection | 0 | 0.029 | 0.333 |
| Local graph-assisted RAG | 0 | 0.029 | 0.217 |
| Same GraphRAG without supplemental context | 0 | 0.029 | 0.267 |

The graph/SQL arms often returned INSUFFICIENT_EVIDENCE. Short latency and zero technical errors are therefore not evidence of correct or complete answers. All sixteen paired graph-context runs had matching normalized retrieved unit rankings, but zero admitted graph contexts. The intended ablation was a no-op on this sample; additional graph information had no measurable exposure, so its quality effect is NOT_EVALUATED, not zero.

The separate graph-seeded diagnostic aborted after two of 42 planned attempts because free space fell below the unchanged 15-GiB reserve. The harness retained configuration, session and partial result files and issued no summary. It is not a completed experiment. The next full public-suite attempt had eight resource-gate failures, 642 passes and six skips: the remaining gates require 15 GiB plus a bounded 1-GiB export allowance. A later reference-admission test was added and six pure metric/admission tests passed without invoking corpus/index writes. The two ambiguity regressions passed after failing before the fix. There is no complete current SOFTWARE_PASS claim. Static Ruff, JavaScript syntax, diff checks and all nine original input hashes passed. Current new-dashboard browser execution and visual QA remain NOT_TESTED due to the same free-space gate; earlier V3 screenshots are not recycled as evidence for this UI.

The public aggregate [V3_EVALUATION_RESULTS.json](V3_EVALUATION_RESULTS.json) binds private result hashes, actual implementation hashes, denominators, answer states and missing metrics. It contains no source passages or human identities. For dashboard replay, the ignored `generated/local-workbench-v3-evaluation.json` binds `generated/v3-scientific-run-02/summary.json`; after restoring storage start:

```sh
.venv/bin/python -m crawler.web --local-config generated/local-workbench-v3-evaluation.json --answer-config generated/v3-qualification-04/answer-config.json --directory generated/real-workbench-v3 --port 8828
.venv/bin/python scripts/qa/conversation_evaluation_browser.py --output generated/v3-evaluation-browser-new
```

Open `/experiments`. The browser script deliberately submits only an AUTOMATED_TECHNICAL_TEST pending note, no suitability or human judgment. It checks bound report export, original integrity/sandboxing, six viewport widths, autosave, reload and anonymous-note isolation. Execution and actual screenshot inspection are still required before marking it SOFTWARE_PASS. No new accounts, paid services, model downloads or corpus rebuilds are introduced.

A follow-up resource sampler has been added for future runs: it samples this harness plus the local Ollama process tree every 200 ms, deduplicates overlapping process roots and preserves a partial memory receipt on abort only when the unchanged reserve still permits writing. Summed RSS can double-count shared pages, miss short peaks and does not measure physical Metal memory. No values from this new sampler are retroactively attached to the completed pilots; it still needs live-run qualification after the storage gate is cleared. The pure process-tree aggregation test passes. Current pure metric/admission/resource checks total seven passed; this is not a complete software-suite pass.

The current independent-export bridge admits existing partial qrels and bound claim-review records. Complete-universe qrels and the new answer-level metric vectors still require an agreed, genuinely reviewed annotation export; the reducer interface supports explicit exact-output-bound boolean judgments but no such production references were imported here. Do not infer that merely uploading an existing source-screening export evaluates factual correctness, completeness or citation recall. The recorded `digest(value)` uses SHA256 over canonical JSON; in the pilot implementation bindings and results-text bindings it hashes JSON-encoded text, not raw file bytes. Reproduce with the versioned helper and declared runner hash; the nine original input-integrity checks separately use raw-byte SHA256. Neither binding convention is silently relabeled in historical receipts.

## Follow-up: denominator and report-integrity hardening

On resumption from `2455cfd`, free space had fallen to about 13.5 GiB; no additional suitable data volume was mounted. Corpus/index-dependent execution and real browser acceptance remain blocked. Independent work continued without lowering gates.

The answer reducer now uses `v3-answer-metric-units-v2`: factual correctness, faithfulness and unsupported-claim rate require separate judgments for every exact output claim ID. Citation precision uses every unique `(claim ID, evidence ID)` pair; duplicate pairs are rejected. Citation recall needs an independently specified complete required-citation-unit universe. Completeness needs an independently specified complete aspect universe. Each judgment is keyed by its actual unit identity, not an unbounded list of convenient positive labels. Missing units leave the metric NOT_EVALUATED and retain the total/actually judged denominators. No ratio is computed from an incomplete denominator. Empty denominators are undefined, not perfect scores. Unsupported claims are explicitly judged, not inferred as the complement of a structural citation check.

Abstention accuracy derives from independently annotated answerability and an actual answer/insufficient-evidence decision. CLARIFICATION_REQUIRED, ERROR and empty nondecisions remain unscored. Four new pure regressions initially exposed an incompatible call into the older answerability reducer; V3 now delegates only IR fields to the existing IR implementation and handles its distinct answer-state contract separately. Assertions were preserved; all fifteen selected metric/admission/resource/report-integrity checks then passed. These are synthetic contract tests, not fifteen independent quality labels. No historical run metrics or labels were recalculated.

The dashboard now also requires an owner-configured raw-byte `evaluation_report_sha256` before displaying any report values. A benchmark hash alone does not authenticate modified aggregate metrics. A tampered-summary regression passes; the actual existing 112-attempt report was loaded successfully against its explicit checksum in a read-only check. The ignored local evaluation config was updated with that checksum. Missing/stale checksums fail closed; default configurations without a report remain available without evaluation data.

The RSS sampler also completed a standalone idle smoke with four samples and no sampling error. This did not request model inference, is not a pipeline memory qualification and contributes no new quality/latency result. The sampler explicitly marks incomplete coverage if the local Ollama process tree cannot be found. Full inference/resource and browser qualification still await sufficient free storage. The unchanged original-data, model and index artifacts remain untouched.

A repeat of the RSS smoke under restricted process-inspection permissions returned zero samples and `incomplete=true`, with no fabricated numeric memory peak. This negative path is now a pure regression. The unrestricted idle smoke and the restricted failure are distinct observations; neither is an inference-memory result. The selected independent contract suite now has sixteen passing cases. Nine of nine original corpus/manifest/index raw hashes still match.

## Stabilization follow-up on baseline 3973775

The later [consolidated acceptance](V3_STABILIZATION_ACCEPTANCE.md) and [bound aggregate](V3_STABILIZATION_RESULTS.json) supersede only the current resource/browser status above, not historical failed runs or scientific judgments. Safe regenerable-cache cleanup restored more than four GiB net reserve. The exact eight blocked tests passed; the full owner suite completed 712 passed / six explicit skips. Current dashboard, real six-arm journey and 28-task human-proposal workflow passed browser checks. Original input hashes remain 9/9 unchanged. The 196-attempt pilot includes 37 controlled model/verification errors; its graph context exposure is 0/28. A separate selected diagnostic reaches actual generation in 2/6 context pairs, without establishing quality benefit. All scientific quality metrics remain NOT_EVALUATED. The new reference-first local handoff is ready for two actual independent people; its exports are proposals, never automatic human gold.
