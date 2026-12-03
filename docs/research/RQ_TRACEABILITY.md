# RQ traceability — RQ1–RQ8 to hypotheses, code, experiments and gaps (2026-11-25)

**Status: traceability register (engineering and methodology). Contains no new results and no labels.**

**Sources.** Original wording comes from `research/sprints/sprint-01/RESEARCH_QUESTIONS.md` ("Task", "Outcome" and "Falsifier" are quoted verbatim from its table) and `research/sprints/sprint-01/STUDY_PROTOCOL.md`. Experiment IDs refer to `docs/paper/EXPERIMENT_REGISTRY.csv`; rows prefixed `EM:` are canonical in `docs/paper/EXPERIMENT_MATRIX.csv`. Statistics follow `docs/paper/STATISTICAL_ANALYSIS_PLAN.md`; proposals are in `docs/research/PROSPECTIVE_AMENDMENTS.md`.

**Evidence classes.**

- **TECH:** technical execution.
- **EXPL:** exploratory engineering judgement, including AI readings.
- **INDEP:** independent human validation. None exists for any RQ.

**Common estimand (protocol, verbatim).** "Δ as the municipality-macro mean of within-task score(A) minus score(B), separately within each task family … For error rates use the same A−B orientation with lower better." Zero is a directional boundary; no margin has been adopted.

**Literature.** Per-RQ "Literature" fields name only the six keys that were committed and metadata-verified on 2026-11-15: `lewis2020rag`, `edge2024graphrag`, `es2024ragas`, `saadfalcon2024ares`, `microsoftLocal` and `microsoftGlobal`.

On 2026-11-25 a concurrent, uncommitted workstream expanded `docs/paper/LITERATURE.bib`. Those entries were **not verified by this author** and are listed only as candidate keys, pending that workstream's verification:

| RQ / plan section | Candidate keys |
|---|---|
| RQ2 | `auer2024docling`, `li2025readoc` |
| RQ3 | `juhasz2024climatetargets`, `stammbach2023envclaims` |
| RQ4 | `robertson2009bm25`, `karpukhin2020dpr`, `cormack2009rrf`, `reimers2020multilingual`, `thakur2021beir` |
| RQ5 | `xiang2025graphragbench`, `han2025ragvsgraphrag`, `guo2024lightrag`, `gutierrez2024hipporag`, `trivedi2023ircot` |
| RQ6 | `gao2023alce`, `min2023factscore`, `rashkin2023ais` |
| RQ7 | `kamath2020selective`, `geifman2017selective`, `elyaniv2010selective`, `feng2024abstain`, `rajpurkar2018squad2` |
| Temporal (RQ3/RQ6) | `abdallah2026tempo`, `chen2021timeqa`, `campos2014temporal` |
| Conversational follow-ups | `rosenthal2026mtragun`, `rosenthal2026mtrageval` |
| Statistics plan | `smucker2007significance`, `field2007clusterboot`, `cameron2015cluster`, `card2020power`, `dror2018hitchhiker`, `voorhees2000variations` |

`research/literature/sprint-01/CRITICAL_REVIEW.md`, which the RQ file cites, is absent in this snapshot.

**Identifier collisions.** Local "RQ1–RQ4" in `RETRIEVAL_EVALUATION_PROTOCOL_20261118.md`, the mission hypotheses "H-A…H-D" and preview "T1–T8" are local labels. Their mapping is in PA-02.

**Snapshots.** `64710fca…` is the V3 frozen workspace. `d23b38c6…` is the parent of `fa318438…`, the current product snapshot (4,845 original versions, 186,503 units, 1,851 municipalities with text). `ac7c7649…` is the recovery snapshot. `a8e5ac8c…` is the REL03 corpus.

---

## RQ1 — acquisition / identity

| Field | Content |
|---|---|
| Task | "Find authoritative documents for a specified municipality and date" |
| Outcome | "audited source coverage and attribution errors, with explicit inventory denominator" |
| Falsifier | "added pages fail to close independently specified evidence gaps or introduce wrong-jurisdiction facts" |
| Motivation | The binding bottleneck observed on 2026-11-25 is acquisition depth: max_docs = 4; München had 4 documents and 0 climate-protection units; only 7/16 unseen question×municipality pairs had any topical sentence (EXPL, `docs/research/ANSWER_QUALITY_20261125.md` §5). Authority is also a risk: 61/2,056 verified official domains. |
| Hypotheses / families | No H. Feeds every H through corpus coverage. T1, T8 and T9 depend on it; the protocol separates genuine absence from unavailable evidence. |
| Literature | none in LITERATURE.bib |
| Implementations | `research/bavaria/acquisition.py` (robots, crawl delay, max_docs); `research/bavaria/adaptive_acquisition.py` (`adaptive-topic-acquisition-v1`: sitemaps, navigation hubs ≤ 2 hops, population budget 15/20/30/50/80 docs, stall after 8 documents without a new topical unit, crawl delay ≤ 60 s); `research/bavaria/coverage_funnel.py`; `research/bavaria/depth_pilot.py` (sample draw and vocabulary evaluation); `research/bavaria/qualification/audit.py` (authority); `research/experiments/ds007/pilot.py` (historical A/B with sitemap enumeration; results not in snapshot); `scripts/research/corpus_inventory.py` |
| Experiments and findings | **X-FUNNEL-BASE** (TECH, RUN): 2,010 requested → 1,919 HTTP 200 → 1,714 with documents → 1,702 with text. **EM:ACQ-DEPTH-20261125** (EXPL, RUN): heat-planning vocabulary 8/32 (≥ 5k inhabitants 7/16; < 5k 1/16); 14/32 homepage-only. **X-EVAVAIL-20261125** (EXPL, RUN): unseen set 7/16 topical pairs. **D-ACQ-ADAPT-DIAG** (EXPL, ledger `adaptive-diag-20261125`, exposed 32 pilot units): evaluation runnable, result not recorded. **D-ACQ-ADAPT-vs-LD20** (DEVELOPMENT, ledgers `adaptive-dev-20261125` / `linkdepth20-dev-20261125`, the same 32 unseen L4 municipalities, seed 20261126): evaluation runnable, result not recorded; analysis prespecified in PA-08. |
| Remaining technical requirements | Gap-inventory scorer (PA-06); authority signal beyond the domain allowlist; publication-date recovery; a fetch-window protocol so arms are acquired concurrently; new snapshot plus indexes from the chosen policy (separate, owner-approved) |
| Intervention / comparator | Adaptive acquisition (frozen after D-ACQ-ADAPT-vs-LD20) versus the frozen max_docs = 4 wave and link-depth-20 |
| Dataset / unit | Fresh seeded, size-stratified sample of unexposed municipalities. Unit: municipality × independently specified gap. |
| Primary / secondary | Share of specified gaps closed by an authoritative original / wrong-jurisdiction fact rate, attribution errors, cost per closed gap, homepage-only rate |
| Required annotations | Gap inventory from manual site search before any arm runs; authority and claim-scope labels on added pages (2 reviewers + adjudication) |
| Estimand | Municipality-macro paired difference in gap-closure share (descriptive/directional, no H) |
| Confounders | Live-page drift between fetches; unequal document budgets; robots/crawl delay; site changes; stall rule tuned on the diag sample |
| Reproduction | `python -m research.bavaria.depth_pilot --pilot "<ledger dir>" --out generated/<new>.json` (proxy only). Confirmatory: MISSING. |
| Interpretation limits | A vocabulary hit is not an answer. No hit after N documents is not absence. Hosting is not jurisdiction. n = 32 cannot detect differences below about 0.2 (SAP §6). |

## RQ2 — conversion

| Field | Content |
|---|---|
| Task | "Preserve numeric tables, headings, dates and source order" |
| Outcome | "gold-span recoverability and semantic field preservation against original bodies/pages" |
| Falsifier | "reproducible conversion still loses or changes required facts" |
| Motivation | 54 archived documents have no text layer; the re-parse recovered 10 HTML documents. Parser changes alter downstream units, so conversion must be fixed before method comparison (H3 limit). |
| Hypotheses / families | **H3** "corrected conversion vs inherited conversion; original-supported field accuracy", Null Δ ≤ 0, Alternative Δ > 0, limit "fix corpus/version before method comparison; no silent source changes". Families: T1, T2 (field level). |
| Literature | none in LITERATURE.bib |
| Implementations | `crawler/core/parsers/html_parser.py`, `crawler/core/segmentation/chunker.py`, `research/experiments/m4a_parsing_admission/diagnose.py`, `research/experiments/parser_repair_20261026/verify_repair.py`, `research/experiments/m4a2_segmentation_admission/experiment.py`, `research/experiments/ds006/continuity.py` |
| Experiments and findings | **EM:DS006-public** (TECH, synthetic oracle): A 7/10 and 0/5; B 10/10 and 4/5. Not municipal recall. **X-REPARSE-EMPTY64** (EXPL): 10 of 64 empty documents recovered (494 units); 21 HTML and 33 PDF still empty. M4a, M4a2 and parser-repair: code present, results private, NOT_KNOWN in this snapshot. |
| Remaining technical requirements | Paired two-parse field scorer over identical original bytes (64710fca versus fa318438); page/offset locators for PDFs; OCR decision (owner) |
| Intervention / comparator | Corrected conversion (current parser) / inherited conversion (64710fca parse) |
| Dataset / unit | Stratified original documents (HTML/PDF; tables, headings, dates). Unit: required field in a document. Cluster: document family. |
| Primary / secondary | Original-supported field accuracy / order, number, unit and date fidelity; unrecoverable rate |
| Required annotations | Gold field values with locators taken from the originals (2 reviewers + adjudication) |
| Estimand | Protocol Δ at field level, macro over municipalities, within family |
| Confounders | Document selection; scans excluded; chunking changes alongside parsing |
| Reproduction | Synthetic: `python -m research.experiments.ds006.continuity --output generated/<new>`. Confirmatory: MISSING. |
| Interpretation limits | Recoverability is not fidelity. A synthetic fixture says nothing about municipal documents. |

## RQ3 — extraction / representation

| Field | Content |
|---|---|
| Task | "Record status, actor, measure, quantity/unit, reference period and jurisdiction" |
| Outcome | "field-level correctness/completeness with provenance" |
| Falsifier | "structured store returns deterministic but missing/wrong records" |
| Motivation | Numbers need unit, role, time and scope. In IE01, rules have high precision and very low recall, while the 1.7B model produced 40 FP. |
| Hypotheses / families | **H4** "structured extraction+SQL vs text baseline; numeric/temporal field accuracy", Null Δ ≤ 0, Alternative Δ > 0, limit "extraction errors remain in denominator; SQL determinism is not completeness". Families: T2, T3 (also T5 relation fields). |
| Literature | none in LITERATURE.bib |
| Implementations | `research/bavaria/continuation/ie_compare.py`; `research/graph_candidates/extract.py` (rules v3, pilot-03: 688 relations, 321 sources, 264 municipalities; all CANDIDATE/AUTOMATICALLY_CHECKED); `research/temporal/heat_planning_events.py` (641 unreviewed event candidates); `research/climate_policy/__main__.py` (`--method sql/bm25/tools`); `research/bavaria/completion/quantities.py` |
| Experiments and findings | **EM:IE01** (EXPL, provisional exposed): TP/FP/FN rules 2/1/25, model 16/40/11, hybrid 5/5/22 over 56 dependent slots. |
| Remaining technical requirements | pilot-03 review sampler (D-RQ3-REL-PRECISION); a field-accuracy scorer that binds value + unit + period + municipality; recall probes that include passages without candidates |
| Intervention / comparator | Structured extraction + SQL / text baseline with the same evidence budget |
| Dataset / unit | T2/T3 tasks with source-verified field references. Unit: field slot within a task. |
| Primary / secondary | Numeric/temporal field accuracy / completeness, correct unknown, extraction-error share |
| Required annotations | Field gold from originals; relation labels per `docs/research/REVIEW_CODEBOOK_20261119.md` |
| Estimand | Protocol Δ within T2 and T3 |
| Confounders | Shared extractor across arms; normalisation rules (to be frozen); exposure of IE01 cases |
| Reproduction | `python -m research.climate_policy --db <explicit db> ask '<q>' --method sql --json`. Confirmatory: MISSING. |
| Interpretation limits | IE01 is no population F1. A correct value with the wrong municipality or time counts as wrong. |

## RQ4 — retrieval

| Field | Content |
|---|---|
| Task | "Retrieve all necessary evidence for lookup and paraphrases" |
| Outcome | "evidence Recall@k and Precision@k by task/source" |
| Falsifier | "a more complex retriever does not improve the paired outcome under common access/budget" |
| Motivation | Dense retrieval ranks headings and contact lines highly and has no relevance threshold. Hybrid showed no gain on proxies (negative finding). The graph arm returned 299/300 empty results. |
| Hypotheses / families | **H1** "semantic or hybrid vs lexical evidence Recall@k on paraphrased lookup" (Null Δ ≤ 0; limit "compare precision and budget too; recall-only gain does not prove answer gain"). **H2** "explicit identity/time constraints vs unconstrained retrieval; wrong-scope error" (Null Δ ≥ 0; limit "report missed valid cross-jurisdiction evidence; constraints can exclude true facts"). Families: T1, T2, T9. |
| Literature | `lewis2020rag` (general RAG framing only) |
| Implementations | `crawler/web/service.py` (`QueryOptions.municipality_ids`, `reference_year`); `scripts/research/product_retrieval_comparison.py` (five arms; logs `source_frame_mismatches`); `research/conversation_evaluation/protocol.py` (graded IR metrics; missing stays null); `scripts/research/blind_annotation_pack.py`; `research/gold_studio/retrieval_benchmark/contract.py` |
| Experiments and findings | **X-PRODRET-300x5** (TECH): empty results lexical 275/300, semantic 124/300, hybrid 123/300, graph 299/300; precision/recall null. **EM:RET-MODE-20261125** (EXPL): no measurable hybrid gain (paired 3:1 and 2:2); median latency 2.5 s versus 6.2 s. **X-DISCOVER-37** (EXPL): off-topic probe returned empty for BM25 37/37 versus dense/hybrid 7/37. **EM:REL03-info** (EXPL): known complete bundles BM25 23, same-information 26, dense 13, RRF 20, SQL/graph 28 of 28. **X-ARCH-04** (TECH). |
| Remaining technical requirements | Unconstrained arm for H2 (PA-07); independent pooled qrels with out-of-pool search; `lexical_expanded` is absent from the product retriever (HTTP 422) |
| Intervention / comparator | H1: semantic and hybrid / BM25. H2: constrained / unconstrained, same retriever. |
| Dataset / unit | T1/T2 paraphrase families (H1); T1/T2/T9 including multi-jurisdiction sources (H2). Unit: task; paraphrase family as a cluster link. |
| Primary / secondary | H1 Recall@8 / Precision@8, MRR, latency. H2 wrong-scope error / missed valid cross-jurisdiction evidence. |
| Required annotations | Complete verified relevant-ID sets per task; claim-scope labels per unit |
| Estimand | Protocol Δ per family; two H1 contrasts in the Holm family (PA-05) |
| Confounders | Tokenisation and normalisation differ by arm; product postqualification; pool incompleteness |
| Reproduction | `python scripts/research/product_retrieval_comparison.py --manifest <m> --catalog <c> --state <s> --output generated/<new>` (technical); pack: `python scripts/research/blind_annotation_pack.py --results <run> --catalog-questions <q> --output generated/<new>` |
| Interpretation limits | Availability and latency are not relevance. Source frame is not claim jurisdiction. Recall gain does not establish answer gain. |

## RQ5 — relation / reasoning

| Field | Content |
|---|---|
| Task | "Connect plan, actor and dated action across source passages" |
| Outcome | "complete supported evidence-bundle recovery and relation correctness" |
| Falsifier | "graph-added relations produce unsupported paths or offer no added valid evidence" |
| Motivation | Graph retrieval may help multi-hop questions only. The REL03 advantage came from relation information, not graph format. |
| Hypotheses / families | **H5** "graph addition vs same-source non-graph multi-step method; complete valid evidence bundles", Null Δ ≤ 0, Alternative Δ > 0, limit "test only genuine multi-source relation tasks; include extraction/build cost". Families: T5, T6. |
| Literature | `edge2024graphrag`, `microsoftLocal`, `microsoftGlobal` (community/global GraphRAG is **not** implemented here) |
| Implementations | `research/bavaria/relational/evaluate.py`, `research/bavaria/relational/build.py`, `research/graph_candidates/query.py`, `research/conversation_evaluation/runner.py` (graphrag and `graphrag_no_context` pair), `scripts/research/architecture_experiment.py` (arms E/F) |
| Experiments and findings | **EM:REL03-format** (EXPL): identical relation sets SQL/graph on 38 tasks. **EM:REL03-info** (see RQ4). **X-ARCH-04** (TECH): arm E fell back 11/12; arm F 0/12 with evidence. **X-GRAPH-V3-DEVVAL** (EXPL): 0 verified relation answers; NO_NATIVE_RELATION 40/71 and 39/74. **EM:V3-stratified-handoff**: graph-context exposure 0/28 pairs. |
| Remaining technical requirements | Register pilot-03 as an equal-information research arm; separate information, format and planner factors (EM:F-information, EM:F-routing); build-cost logging; relation precision review |
| Intervention / comparator | Graph addition over the same sources / BM25 with identical relation information, multi-step |
| Dataset / unit | Genuine T5/T6 multi-source tasks. Unit: task. |
| Primary / secondary | Complete valid evidence bundle / relation correctness, unsupported-path rate, build cost |
| Required annotations | Bundle labels, including alternative sufficient bundles; relation labels |
| Estimand | Protocol Δ within T5 and T6 |
| Confounders | Information versus format versus planner; graph-seeded selection bias; fallback mislabelled as graph success |
| Reproduction | `python -m research.bavaria.relational.evaluate --dataset <private> --output generated/<new>`. Confirmatory: MISSING. |
| Interpretation limits | No GraphRAG advantage is established. A graph path is not causality. H5 is likely underpowered (SAP §6). |

## RQ6 — synthesis

| Field | Content |
|---|---|
| Task | "Compare municipalities and explain historical changes" |
| Outcome | "supported-claim completeness, comparability and unresolved-conflict disclosure" |
| Falsifier | "fluent synthesis mixes dates/definitions or overstates coverage" |
| Motivation | Accepted 4B syntheses were 1/15 and 1/16. On the AI reading, the intermediate commit accepted 2 wrong of 4, including a transferred percentage. Generation is the binding limit on this hardware (EXPL). |
| Hypotheses / families | No H. Families: T3, T4, T7. Corpus-wide synthesis needs an audited coverage frame (protocol). |
| Literature | `edge2024graphrag` (query-focused summarisation; not implemented), `es2024ragas`, `saadfalcon2024ares` (diagnostic, not gold) |
| Implementations | `crawler/web/conversation_generation.py`, `crawler/web/conversation_workspaces.py`, `research/product_evaluation/metrics.py`, `research/frontier_comparison/kit.py`, `research/frontier_comparison/owner_packages.py` |
| Experiments and findings | **EM:FX-B-20261125** (EXPL): accepted ≠ correct. **X-FRONTIER-A** (NEEDS_OWNER) and **X-FRONTIER-C** (NEEDS_RIGHTS): pending. |
| Remaining technical requirements | Frozen-evidence generation runner for a test set; aspect universes; conflict detection |
| Intervention / comparator | 4B synthesis / extractive verbatim presentation of identical evidence (EM:F-generation); practical: frontier A/C |
| Dataset / unit | T3/T4/T7 tasks with matched concepts. Unit: task, with multi-municipality items linked. |
| Primary / secondary | Supported-claim completeness / date-definition mixing, conflict disclosure, coverage overstatement |
| Required annotations | Atomic-claim support, complete aspect universes, conflict labels |
| Estimand | Descriptive per family; paired difference to extractive |
| Confounders | Generator capacity; evidence selection; KWW-derived answers |
| Reproduction | `python -m research.frontier_comparison.kit run-local --selection <set> --output generated/<new>.jsonl` (exploratory) |
| Interpretation limits | No fluent-text score. KWW cannot be its own label. |

## RQ7 — verification / abstention

| Field | Content |
|---|---|
| Task | "Detect absent, contradictory, ambiguous or wrong-municipality evidence" |
| Outcome | "correct abstention/partial-answer behavior with answerable-case retention" |
| Falsifier | "refusal improves by refusing supported cases, or unsupported facts are asserted" |
| Motivation | All 6 inspected verifier rejections on the unseen set were judged justified (AI reading, not labels). Its false-rejection rate is unknown. |
| Hypotheses / families | **H6** "explicit abstention policy vs same retriever/generator without policy; unsupported assertion rate", Null Δ ≥ 0, Alternative Δ < 0, limit "report answerable coverage separately; universal refusal is not success". **H2** (scope). Families: T7, T8, T9, plus answerable T1–T6. |
| Literature | `es2024ragas`, `saadfalcon2024ares` |
| Implementations | `crawler/web/conversation.py` (qualification gates, clarification), `crawler/web/conversation_generation.py` (span, number and qualifier checks), `research/product_evaluation/policy_comparison.py` (false-abstention rate, unsupported-positive rate), `research/experiments/registry/sap.py` (`selective_metrics`) |
| Experiments and findings | **EM:CHAT-tech** (TECH). **X-BUDGET-4B** (EXPL): 18/24 accepted. **X-DISCOVER-37** (no relevance threshold in dense retrieval). **EM:FX-B-20261125** (rejections inspected; AI reading). |
| Remaining technical requirements | Policy-off configuration (PA-07); bounded-search-scope answerability labelling |
| Intervention / comparator | Abstention policy / same pipeline without policy |
| Dataset / unit | Answerable T1–T6 plus T8/T9 unanswerable, false-premise and wrong-municipality tasks. Unit: task. |
| Primary / secondary | Unsupported-assertion rate (all tasks) jointly with answerable retention / selective risk, false and correct abstention, clarification, error |
| Required annotations | Answerability against a documented search scope; claim support |
| Estimand | Protocol Δ (lower better) plus the retention Δ (SAP §8) |
| Confounders | Clarification and error are not abstention; lexical guards produce false rejections |
| Reproduction | MISSING (policy-off arm) |
| Interpretation limits | Universal refusal is not success. Margin PA-04a is not adopted. |

## RQ8 — complexity

| Field | Content |
|---|---|
| Task | "Repeat construction, update and query" |
| Outcome | "cost/latency by stage and supported task outcome" |
| Falsifier | "apparent query saving disappears when build/update or failed runs are counted" |
| Motivation | 8 GB host. Residency saves load time (4–16 s), not prefill or decode. Earlier timeouts were caused by the budget. |
| Hypotheses / families | No H. Applies to the arms of H1 and H5. |
| Literature | none in LITERATURE.bib |
| Implementations | `research/conversation_evaluation/resources.py`, `scripts/qa/model_residency_probe.py`, `research/experiments/e2_v11_reference_20261025/context_costs.py`, `scripts/research/build_snapshot.py` |
| Experiments and findings | **X-RESIDENCY-20261125** (TECH): cold 16.9–29.7 s, resident 12.3–12.5 s, prefix-cached 5.1–5.2 s. **X-PRODRET-300x5** latencies. **EM:V3-stratified-handoff** (185.9 s for 196 attempts). Dense incremental build: 2,433 new embeddings in about 40 s (`docs/research/RECOVERY_AND_GRAPH_VALIDATION_20261118.md`). |
| Remaining technical requirements | Build/update cost ledger, including historical builds (not recorded); failed-run accounting per arm |
| Intervention / comparator | Arms of H1/H5, compared with each other |
| Dataset / unit | Same tasks as the source experiments. Unit: arm. |
| Primary / secondary | Amortised cost per supported outcome / stage p50/p95, RAM, tokens |
| Required annotations | Inherited from the source experiments (supported outcomes) |
| Estimand | Descriptive ratio per arm |
| Confounders | Host contention, swap, caches, thermal state, host sleep |
| Reproduction | `python scripts/qa/model_residency_probe.py --out generated/<new>.json` (resource part). Amortised: MISSING. |
| Interpretation limits | Single host; not production capacity. |

---

## Cross-cutting findings recorded here

- **Holdout exposure (PA-01).** 8 of 12 registered holdout cases are municipality-linked to development questions executed on 2026-11-25.
- **No independent human labels exist.** Every quality statement in the repository is TECH or EXPL.

## Summary

| RQ | Addressable now? | Missing capability | Blocking external dependency |
|---|---|---|---|
| RQ1 | Partly: proxy comparisons D-ACQ-ADAPT-vs-LD20 and DIAG are RUNNABLE_NOW (development) | Gap-inventory scorer; concurrent fetch window | Human gap inventory and authority labels; owner approval for new snapshot/crawl scale |
| RQ2 / H3 | No (synthetic DS006 only) | Two-parse field scorer; PDF locators | Human field gold on originals; owner OCR decision |
| RQ3 / H4 | No (IE01 exposed only) | Field scorer; pilot-03 review sampler | Human field and relation labels |
| RQ4 / H1 | Pool construction RUNNABLE_NOW; outcome no | none for H1 beyond pooling | Independent qrels (two reviewers); owner split freeze |
| RQ4 / H2 | No | Unconstrained retrieval arm | Claim-scope labels |
| RQ5 / H5 | No; likely underpowered | Equal-information pilot-03 research arm; build-cost logging | Relation/bundle labels; enough genuine T5/T6 tasks |
| RQ6 | Exploratory B runs only | Frozen-evidence generation runner | Human claim/aspect labels; owner for frontier A; rights for frontier C |
| RQ7 / H6 | No | Policy-off configuration | Answerability and claim labels |
| RQ8 | Resource side RUNNABLE_NOW; amortised outcome no | Build/update cost ledger | Labels of H1/H5 (denominator); single 8 GB host limits generalisation |
| All confirmatory | — | Split/exposure ledger (D-SPLIT-FREEZE) | Owner approval of endpoints, budgets and freeze (OPEN_GATES: Prospektive Studie); data rights for any distribution |
