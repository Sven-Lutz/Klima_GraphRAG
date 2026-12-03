# Consolidation report: R (release/operational-preview-20261115) vs V (mission/klimarag-completion)

Read-only analysis. Method: blob-hash comparison (`git ls-tree`) of every path R changed vs merge-base 249277b against V HEAD (`1edbaf8`), then manual diff of all diverged code files. R tip `213ece3`; the R commit objects are readable in the V clone but are not ancestors of V HEAD (merge-base 249277b, V has 84 own commits).

## Headline finding

**V already contains R's code.** Of 1,696 paths R changed since 249277b: 369 are byte-identical in V, 44 diverge, 1,283 exist only in R. Every path under `crawler/`, `tests/`, `scripts/` that R touched exists in V; the only exceptions are `crawler/web/static/methodology.js`, `crawler/data/seeds/municipalities.csv`, `crawler/data/db/municipalities.sqlite`, `tests/integration/README.md` (R-only). All 1,283 R-only paths are research evidence, docs, sprint artefacts, gold-studio assets or pilot templates (largest: research/sprints 371, research/bavaria 292, research/experiments 216, research/gold_studio 81, docs/pilot 80, docs/product 60; some R-only docs/product files are R paths that V does not carry).

Specifically verified byte-identical in V HEAD (the answer-quality logic named in the task): `crawler/web/evidence_synthesis.py` (answer-aspect gate, extractive sentence gating, count-answer rejection), `crawler/web/query_planning.py` (heat-plan normalization, typed concept roles), `crawler/web/source_structure.py`, `tests/test_answer_relevance.py`, `tests/test_product_research.py`, `tests/test_scope_conditions.py`, `tests/test_source_structure.py`. Author/date title-page recovery (a16d9f6) touched only files that are identical in V.

Diverged code files are all V-superset of R (diff shows only V additions/changes, no R-only logic lost): `crawler/core/answer_generation.py` (V adds `output_schema`/`format` for Ollama), `crawler/core/retrieval.py` (V adds SQL/GRAPH_RAG modes), `crawler/core/parsers/html_parser.py` (V adds nav-wrapper empty-page fallback), `crawler/web/product_retrieval.py` (V adds geo-mention tier and graph->hybrid fallback), `crawler/web/review_protocol.py` (V: reviewer queue projection, relocated originals), `crawler/web/__main__.py` (V: conversational app entry), `crawler/web/bavaria.py`, `research/bavaria/workspace/core.py`, `research/bavaria/acquisition.py` (V: official-domain redirects, relocation, district-name disambiguation), `crawler/web/service.py`, `local_index.py`, `product_research.py`, `fixture.py`, `tests/conftest.py`, `requirements-dev.txt`.

## Counts per class (88 commits)

- ALREADY_IN_V: 29
- SUPERSEDED_BY_V: 31
- VALUABLE_NOT_IN_V: 6
- DOCS_OR_EVIDENCE_ONLY: 17
- CONFLICTING: 5

Classification rule (mechanical, per commit, based on final R-tip blobs of the files the commit touched): all touched code files identical in V = ALREADY_IN_V; any touched code file differing where V = R plus changes = SUPERSEDED_BY_V; touched `demo/` or `hpc/` files that V still has in base form = VALUABLE_NOT_IN_V; no code = DOCS_OR_EVIDENCE_ONLY; code identical but R-only `research/gold_studio/static/*` that V lists in EXCLUDED_FILES.tsv = CONFLICTING (publication policy, not architecture). A commit's intermediate states were not individually replayed (UNVERIFIED for intermediate behaviour; final state is what matters).

## Prioritized porting list

There is **no answer-quality, retrieval, evidence or product logic in R that is missing from V** (verified by blob identity or V-superset diff). The remaining VALUABLE_NOT_IN_V items are hygiene, not quality:

1. `demo/extract_graph_spacy.py`, `demo/inspect_graph.py`, `demo/query_demo.py`, `demo/visualize_graph.py` (R commits 2b5a311, e103aa7, 54be7f9). R: demo writer restricted to `demo_graph_triplets`, read-only DB open via `connect_existing_read_only`, provenance-aware, formatted. V: untouched base version (V == 249277b for demo/). Method: **cherry-pick the file-level versions** (`git checkout release/... -- demo/`) on a branch in V; these are not imported by V crawler code (grep: only `crawler/requirements.txt`, `scripts/qa/refresh_v2_registers.py` mention demo/hpc, UNVERIFIED whether they execute them). Value: low (honesty of demo vs canonical pipeline).
2. `hpc/02_chunk_embed.sbatch`, `hpc/04_neo4j_export.sbatch`, `hpc/05_community_detect.sbatch`, `hpc/README.md` (e4f6fd7, c1e8e11, 9ba956c). R corrects stale stage claims (Neo4j vector projection not implemented, minimal resources for export/community stages). Per AGENTS.md rule, stale commands must be fixed. Method: cherry-pick files; check against V's actual pipeline stages first (UNVERIFIED that R's resource numbers are right for V's data).
3. `tests/integration/README.md` (R-only, c8695cd / e4f6fd7). Trivial doc copy.
4. Optional/UX: `crawler/web/static/methodology.js` plus its `<script defer>` tag in `methodology.html` (theme preference from localStorage). V's methodology.html deliberately lacks the tag; only matters for legacy workbench (`--legacy`). Skip unless the legacy UI is kept.
5. Do NOT port: `research/gold_studio/static/*`, `crawler/data/seeds/municipalities.csv`, `deployment/pilot/prepare_context.py`, `docs/pilot/*` (V EXCLUDED_FILES.tsv marks them privacy/scope-not-cleared). R-only research evidence (research/sprints, research/bavaria artefacts, research/experiments, docs/product R files) is history/evidence; reachable via the R branch, port only on explicit need.

## Risks

- demo/ and hpc/ ports: V HEAD has no tests referencing demo/ (no `tests/*demo*`); risk is low, but `demo/query_demo.py` R version requires `crawler.core.database.connect_existing_read_only` - confirm it exists in V (it is in R; crawler/core files are identical, so very likely, UNVERIFIED). hpc files must match V's stage numbering/README.
- Do not take R's versions of any diverged file (listed above): would silently drop V features (conversational entry point, SQL/GRAPH_RAG modes, geo-mention tier, graph fallback, nav-wrapper parse fallback, Ollama output_schema, relocation). Tests touching those: V `tests/test_answer_generation.py`, product retrieval/scope tests, review-protocol tests, workspace tests under research/bavaria.
- Whole-branch merge of R into V is not advisable: 1,283 R-only evidence paths plus diverged AGENTS.md/README/CI/.gitignore (V has public-snapshot variants: `generated/`, `*.sqlite` ignored; CI limited to V branches).
- V gold_studio python (`app.py`, `portable.py`) references `static/`, which is excluded in V; Gold Studio cannot serve its UI in a V checkout (observation, UNVERIFIED by running).
- NOT executed: no tests were run in either repo (read-only task, no env setup); equality claims rest on git blob hashes and diffs.
- Diverged docs (AGENTS.md, README.md, CONTRIBUTING.md, GLOSSARY.md, RESEARCH_*.md, `.agents/skills/preview-release/SKILL.md`) were not content-reviewed; R's operational-release wording (owner gates, 4-step evidence) may be of interest for docs only (UNVERIFIED).

## Commit table (chronological)

| Commit | Date | Class | Subject | Justification |
|---|---|---|---|---|
| 4a9a90a | 2026-07-20 | DOCS_OR_EVIDENCE_ONLY | docs: add repository-specific GraphRAG policy | no code files; docs/research evidence only (2 files) |
| 54068a6 | 2026-07-20 | DOCS_OR_EVIDENCE_ONLY | docs: add technical baseline audit | no code files; docs/research evidence only (1 files) |
| c2d7fcc | 2026-07-20 | ALREADY_IN_V | fix: unify worker database configuration | all 5 touched code files byte-identical in V HEAD |
| b6edb26 | 2026-07-20 | ALREADY_IN_V | security: contain Text2Cypher execution | all 4 touched code files byte-identical in V HEAD |
| 6d6a383 | 2026-07-20 | ALREADY_IN_V | feat: add pipeline preflight validation | all 6 touched code files byte-identical in V HEAD |
| 46c76cc | 2026-07-20 | ALREADY_IN_V | fix: avoid SQLite WAL artifacts during preflight | all 2 touched code files byte-identical in V HEAD |
| 2b4174d | 2026-07-20 | ALREADY_IN_V | feat: add explicit graph provenance schema | all 2 touched code files byte-identical in V HEAD |
| 7e0ac2e | 2026-07-20 | ALREADY_IN_V | fix: preserve provenance during graph extraction | all 2 touched code files byte-identical in V HEAD |
| 2b5a311 | 2026-08-02 | VALUABLE_NOT_IN_V | fix: centralize graph provenance schema ownership | demo/hpc files absent in V (V still has base version): demo/extract_graph_spacy.py |
| 8162918 | 2026-08-13 | ALREADY_IN_V | feat: add provenance schema v2 foundation | all 2 touched code files byte-identical in V HEAD |
| 05ae042 | 2026-08-13 | SUPERSEDED_BY_V | test: make Python 3.11 validation reproducible | touched code final-state differs but V version is R plus additions/changes: tests/conftest.py |
| cbe0a79 | 2026-08-13 | ALREADY_IN_V | fix: harden provenance schema enforcement | all 2 touched code files byte-identical in V HEAD |
| 874ca00 | 2026-08-13 | ALREADY_IN_V | feat: establish runtime database snapshot identity | all 28 touched code files byte-identical in V HEAD |
| e103aa7 | 2026-08-13 | VALUABLE_NOT_IN_V | fix: integrate provenance and snapshot contracts | demo/hpc files absent in V (V still has base version): demo/extract_graph_spacy.py, demo/inspect_graph.py, demo/query_demo.py, demo/visualize_graph.py |
| 54be7f9 | 2026-08-13 | VALUABLE_NOT_IN_V | feat: add canonical graph extraction lifecycle | demo/hpc files absent in V (V still has base version): demo/extract_graph_spacy.py, demo/inspect_graph.py, demo/visualize_graph.py |
| e858fa5 | 2026-08-13 | ALREADY_IN_V | fix: close extraction lifecycle integration gaps | all 2 touched code files byte-identical in V HEAD |
| e4f6fd7 | 2026-08-13 | VALUABLE_NOT_IN_V | feat: add canonical Neo4j projection lifecycle | demo/hpc files absent in V (V still has base version): hpc/02_chunk_embed.sbatch, hpc/04_neo4j_export.sbatch, hpc/README.md |
| c1e8e11 | 2026-08-13 | VALUABLE_NOT_IN_V | fix: close Neo4j projection integration gaps | demo/hpc files absent in V (V still has base version): hpc/05_community_detect.sbatch |
| 8e06934 | 2026-08-13 | ALREADY_IN_V | fix: apply Neo4j transaction timeouts correctly | all 2 touched code files byte-identical in V HEAD |
| 9ba956c | 2026-08-13 | VALUABLE_NOT_IN_V | feat: add canonical retrieval and deterministic citations | demo/hpc files absent in V (V still has base version): hpc/README.md |
| 10a67e6 | 2026-08-13 | SUPERSEDED_BY_V | fix: close retrieval lineage integration gaps | touched code final-state differs but V version is R plus additions/changes: crawler/core/retrieval.py |
| 5841809 | 2026-08-13 | SUPERSEDED_BY_V | feat: add canonical grounded answer generation | touched code final-state differs but V version is R plus additions/changes: crawler/core/answer_generation.py |
| e7a4e67 | 2026-08-13 | SUPERSEDED_BY_V | fix: harden grounded answer integration contracts | touched code final-state differs but V version is R plus additions/changes: crawler/core/answer_generation.py |
| d844bed | 2026-08-13 | SUPERSEDED_BY_V | feat: add interactive GraphRAG web application | touched code final-state differs but V version is R plus additions/changes: crawler/core/retrieval.py, crawler/web/__main__.py, crawler/web/fixture.py, crawler/web/service.py |
| 1e8c354 | 2026-08-13 | SUPERSEDED_BY_V | fix: finalize interactive GraphRAG baseline | touched code final-state differs but V version is R plus additions/changes: crawler/web/fixture.py, crawler/web/service.py |
| c8695cd | 2026-08-13 | DOCS_OR_EVIDENCE_ONLY | docs: update GraphRAG research platform documentation | only tests/integration/README.md (R-only) plus docs |
| c6009a9 | 2026-11-02 | SUPERSEDED_BY_V | research: preserve local research foundation and parser continuity work | touched code final-state differs but V version is R plus additions/changes: crawler/core/parsers/html_parser.py, research/experiments/e1_selector/test_vendor_contracts.py, research/offline_evaluation/evaluate.py |
| ed8ec91 | 2026-11-02 | ALREADY_IN_V | research: deliver sprint-one evidence audits and human review preparation | all 6 touched code files byte-identical in V HEAD |
| b79f4b3 | 2026-11-02 | DOCS_OR_EVIDENCE_ONLY | research: record sprint closure with pending human gold acceptance | no code files; docs/research evidence only (2 files) |
| eea0b7d | 2026-11-02 | ALREADY_IN_V | research: import human review decisions idempotently and verify M3 gates | all 6 touched code files byte-identical in V HEAD |
| d7a25d4 | 2026-11-02 | DOCS_OR_EVIDENCE_ONLY | research: bind M3 import receipts to verified implementation commit | no code files; docs/research evidence only (5 files) |
| c50e4f8 | 2026-11-02 | ALREADY_IN_V | research: freeze owner-approved pilot gold v1 and close sprint one | all 5 touched code files byte-identical in V HEAD |
| bce61f5 | 2026-11-02 | DOCS_OR_EVIDENCE_ONLY | research: record pilot gold release and sprint closure provenance | no code files; docs/research evidence only (5 files) |
| 0b99ae2 | 2026-11-03 | DOCS_OR_EVIDENCE_ONLY | research: finalize sprint one audit and bound sprint two research plan | no code files; docs/research evidence only (14 files) |
| 696303a | 2026-11-03 | ALREADY_IN_V | research: diagnose offline parsing and admission losses in M4-A | all 3 touched code files byte-identical in V HEAD |
| 1e4fee1 | 2026-11-03 | ALREADY_IN_V | research: evaluate controlled segmentation and admission repair in M4-A2 | all 5 touched code files byte-identical in V HEAD |
| a6fd350 | 2026-11-05 | ALREADY_IN_V | research: audit M4-A2 evidence quality and original provenance in M4-A3 | all 5 touched code files byte-identical in V HEAD |
| 8039272 | 2026-11-05 | DOCS_OR_EVIDENCE_ONLY | research: deliver offline climate policy demonstrator and typed SQLite evidence store | generated demonstrator HTML under research/sprints; rest identical |
| 50ef060 | 2026-11-05 | DOCS_OR_EVIDENCE_ONLY | research: complete exploratory M4 comparisons and provisional M5 synthesis | generated demonstrator HTML under research/sprints; rest identical |
| e74e05e | 2026-11-05 | SUPERSEDED_BY_V | feat(research): add Bavaria acquisition and controlled retrieval study | touched code final-state differs but V version is R plus additions/changes: research/bavaria/acquisition.py, research/bavaria/test_acquisition.py |
| 1ee84c6 | 2026-11-08 | SUPERSEDED_BY_V | Bound local answer inference and reject citation-only outputs | touched code final-state differs but V version is R plus additions/changes: crawler/core/answer_generation.py |
| 39be9fe | 2026-11-08 | SUPERSEDED_BY_V | Complete Bavaria delta and publish reproducible exploratory research results | touched code final-state differs but V version is R plus additions/changes: research/bavaria/workspace/core.py |
| a4d6264 | 2026-11-08 | SUPERSEDED_BY_V | Keep company names intact in source-bound research answers | touched code final-state differs but V version is R plus additions/changes: research/bavaria/workspace/core.py |
| d59eae8 | 2026-11-09 | SUPERSEDED_BY_V | Complete bounded Bavaria research studies, evidence federation and scientific handover | touched code final-state differs but V version is R plus additions/changes: crawler/core/answer_generation.py, research/bavaria/workspace/core.py |
| 64ca4d1 | 2026-11-09 | CONFLICTING | Add original-first Research Gold Studio and German research knowledge base | code identical in V, but gold_studio/static/* is R-only and listed in V EXCLUDED_FILES.tsv (privacy not cleared): research/gold_studio/static/index.html, research/gold_studio/static/studio.js |
| 4177f10 | 2026-11-09 | CONFLICTING | Add portable human-review transport and full research PDF build | code identical in V, but gold_studio/static/* is R-only and listed in V EXCLUDED_FILES.tsv (privacy not cleared): research/gold_studio/static/index.html, research/gold_studio/static/portable.js, research/gold_studio/static/studio.js |
| 5aa09ca | 2026-11-09 | ALREADY_IN_V | Keep portable start-page navigation inside each reviewer package | all 1 touched code files byte-identical in V HEAD |
| b5c1ce6 | 2026-11-10 | CONFLICTING | Prepare Bavaria-wide human annotation study and adaptive Gold Studio | code identical in V, but gold_studio/static/* is R-only and listed in V EXCLUDED_FILES.tsv (privacy not cleared): research/gold_studio/static/index.html, research/gold_studio/static/portable.js, research/gold_studio/static/studio.js |
| 6b6b643 | 2026-11-10 | CONFLICTING | Complete Phase C audit and source-bound offline calibration release | code identical in V, but gold_studio/static/* is R-only and listed in V EXCLUDED_FILES.tsv (privacy not cleared): research/gold_studio/static/portable.js, research/gold_studio/static/studio.js |
| b84db20 | 2026-11-10 | CONFLICTING | Engineer provenance-bound retrieval pools and opt-in Human Qrel workflow | code identical in V, but gold_studio/static/* is R-only and listed in V EXCLUDED_FILES.tsv (privacy not cleared): research/gold_studio/static/portable.js, research/gold_studio/static/studio.js |
| 106ddb2 | 2026-11-10 | SUPERSEDED_BY_V | Build snapshot-bound Klima Research Preview | touched code final-state differs but V version is R plus additions/changes: crawler/core/retrieval.py, crawler/web/bavaria.py, crawler/web/service.py, crawler/web/static/index.html |
| c9854e3 | 2026-11-10 | ALREADY_IN_V | Freeze neutral retrieval questions and development pool evidence | all 1 touched code files byte-identical in V HEAD |
| 0168809 | 2026-11-11 | SUPERSEDED_BY_V | Qualify development retrieval and validate local research release candidate | touched code final-state differs but V version is R plus additions/changes: crawler/web/static/index.html |
| 7b6b546 | 2026-11-11 | SUPERSEDED_BY_V | Add evidence-bound graph explorer and reproducible 600-question diagnostics | touched code final-state differs but V version is R plus additions/changes: crawler/core/retrieval.py, crawler/web/bavaria.py, crawler/web/service.py, crawler/web/static/index.html |
| 1af712f | 2026-11-11 | SUPERSEDED_BY_V | Prepare fail-closed external pilot, privacy controls and review workflow | touched code final-state differs but V version is R plus additions/changes: crawler/web/bavaria.py, crawler/web/service.py, crawler/web/static/index.html, crawler/web/static/methodology.html |
| edd08da | 2026-11-11 | DOCS_OR_EVIDENCE_ONLY | Normalize pilot observation template line endings | no code files; docs/research evidence only (2 files) |
| 8c5752a | 2026-11-11 | ALREADY_IN_V | Harden pilot evidence transitions and qualify external release gates | all shared code blobs identical in V; R-only extras are templates/data excluded by V publication scope: deployment/pilot/README.md |
| a447043 | 2026-11-11 | SUPERSEDED_BY_V | Prepare controlled pilot go-live checklist and minimize exported data | touched code final-state differs but V version is R plus additions/changes: crawler/web/bavaria.py, deployment/pilot/README.md, deployment/pilot/rights.template.json |
| 8509452 | 2026-11-11 | SUPERSEDED_BY_V | Enable provisional research preview with linked originals and separate release gates | touched code final-state differs but V version is R plus additions/changes: crawler/web/bavaria.py, crawler/web/static/methodology.html, deployment/pilot/README.md, deployment/pilot/rights.linked-originals.template.json |
| 7aa6075 | 2026-11-11 | DOCS_OR_EVIDENCE_ONLY | Record three-person private pilot preflight and verified launch blockers | no code files; docs/research evidence only (4 files) |
| 4f10a4d | 2026-11-11 | ALREADY_IN_V | Audit source-specific exposure and prototype a quote-free minimal data contract | all 3 touched code files byte-identical in V HEAD |
| ffbd68a | 2026-11-12 | ALREADY_IN_V | Integrate scoped research facts preview and document individual operator basis | all shared code blobs identical in V; R-only extras are templates/data excluded by V publication scope: deployment/pilot/README.md |
| a038459 | 2026-11-12 | SUPERSEDED_BY_V | Complete local Bavaria research and exploratory evidence validation workflows | touched code final-state differs but V version is R plus additions/changes: crawler/web/bavaria.py, crawler/web/local_index.py, crawler/web/static/index.html, research/bavaria/workspace/core.py |
| c2525c4 | 2026-11-12 | SUPERSEDED_BY_V | Improve scoped retrieval and deliver light-only research and validation workflows | touched code final-state differs but V version is R plus additions/changes: crawler/core/retrieval.py, crawler/web/bavaria.py, crawler/web/local_index.py, crawler/web/static/index.html |
| b271918 | 2026-11-12 | DOCS_OR_EVIDENCE_ONLY | Record quality-release delivery evidence and remaining release gates | no code files; docs/research evidence only (3 files) |
| d8ea895 | 2026-11-12 | ALREADY_IN_V | Close local research regression and record bounded retrieval relevance audit | all 2 touched code files byte-identical in V HEAD |
| 57f58e0 | 2026-11-13 | SUPERSEDED_BY_V | Integrate local research retrieval, independent review and versioned evaluation foundations | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_research.py, crawler/web/product_retrieval.py, crawler/web/review_protocol.py, crawler/web/service.py |
| 57bf0b8 | 2026-11-13 | SUPERSEDED_BY_V | Add explicit experimental grounded synthesis and snapshot-bound retrieval comparison | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_research.py, crawler/web/service.py, scripts/research/product_retrieval_comparison.py |
| 5074339 | 2026-11-14 | SUPERSEDED_BY_V | Repair subject-scoped evidence selection and integrate consolidated review feedback | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_research.py, crawler/web/product_retrieval.py, crawler/web/review_protocol.py, crawler/web/static/index.html |
| ff82b9b | 2026-11-14 | SUPERSEDED_BY_V | Bind independent claim metrics to exact reviewed answers and adjudicate dimension conflicts | touched code final-state differs but V version is R plus additions/changes: crawler/web/review_protocol.py, crawler/web/static/review_protocol.html, crawler/web/static/review_protocol.js |
| 3337425 | 2026-11-14 | ALREADY_IN_V | Recover derived review feedback after interrupted materialization and record rejected synthesis experiment | all 2 touched code files byte-identical in V HEAD |
| 6dfa746 | 2026-11-14 | DOCS_OR_EVIDENCE_ONLY | Record bounded local model qualification failure and synchronize product traceability | no code files; docs/research evidence only (4 files) |
| 6313314 | 2026-11-14 | SUPERSEDED_BY_V | Integrate private exact-answer review evaluation for free research observations | touched code final-state differs but V version is R plus additions/changes: crawler/web/review_protocol.py |
| 6e55eb5 | 2026-11-14 | ALREADY_IN_V | Distinguish shared municipal scope from comparison intent and audit source-bound graph chains | all 4 touched code files byte-identical in V HEAD |
| 2912581 | 2026-11-14 | SUPERSEDED_BY_V | Preserve source-bound answer aspects and export complete research assessments | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_research.py |
| a16d9f6 | 2026-11-14 | ALREADY_IN_V | Recover source-bound author and date fields from title pages without contact boilerplate | all 3 touched code files byte-identical in V HEAD |
| 75ad9ea | 2026-11-14 | SUPERSEDED_BY_V | Normalize product heat-plan queries and retain source-bound funding periods | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_retrieval.py |
| f504e6b | 2026-11-14 | SUPERSEDED_BY_V | Recover typed concept roles and required graph context without navigation answers | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_retrieval.py, scripts/research/product_retrieval_comparison.py |
| 53205c7 | 2026-11-14 | ALREADY_IN_V | Track delayed evaluation jobs without redispatching inference | all 4 touched code files byte-identical in V HEAD |
| 359f6fd | 2026-11-14 | ALREADY_IN_V | Protect reviewed evaluation reports and record current retrieval qualification | all 3 touched code files byte-identical in V HEAD |
| c8b73be | 2026-11-14 | SUPERSEDED_BY_V | Preserve required graph context through claim review and exact Gold bindings | touched code final-state differs but V version is R plus additions/changes: crawler/web/review_protocol.py, crawler/web/static/review_protocol.js |
| 9e21d31 | 2026-11-14 | SUPERSEDED_BY_V | Preserve source structure gates and reject unrelated count answers | touched code final-state differs but V version is R plus additions/changes: crawler/web/product_research.py |
| 968aab3 | 2026-11-14 | DOCS_OR_EVIDENCE_ONLY | Prepare bounded preview release gate, contributor workflows and no-go evidence | no code files; docs/research evidence only (12 files) |
| e9630d9 | 2026-11-14 | ALREADY_IN_V | Gate extractive sentences on answer aspects before semantic ranking | all 3 touched code files byte-identical in V HEAD |
| 9f44130 | 2026-11-14 | DOCS_OR_EVIDENCE_ONLY | Separate browser, contributor and scientific release decisions with remediation evidence | no code files; docs/research evidence only (5 files) |
| 2ec75b8 | 2026-11-15 | DOCS_OR_EVIDENCE_ONLY | Consolidate research evidence, correct question traceability and document preview gates | no code files; docs/research evidence only (15 files) |
| 8b82140 | 2026-11-15 | SUPERSEDED_BY_V | Prepare operational preview candidate, TLS preflight and publishing review | touched code final-state differs but V version is R plus additions/changes: crawler/core/parsers/html_parser.py |
| 213ece3 | 2026-11-15 | DOCS_OR_EVIDENCE_ONLY | Document four-step operational release evidence and owner gates | no code files; docs/research evidence only (6 files) |
