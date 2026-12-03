# Conversational product intervention: architecture and UX audit

Baseline: `706dad6d8695e4475e6eabe40d01e303b09cd6f5`, existing V3 branch. This intervention combines the in-progress UI transformation with the subsequent chat-first correction. It preserves historical research, all six native methods, original/index identities, evaluation contracts and local model qualification. No migration, new model, crawl, paid service, publication or independent quality labeling.

## Actual architecture

| Boundary | Existing implementation and limits |
|---|---|
| Browser | Plain HTML/CSS/JS; markdown-it with HTML/images disabled; Cytoscape. No frontend framework or remote font needed. UI sends explicit turns, parent IDs and controls; it does not perform retrieval or model inference itself. |
| Anonymous persistence | SQLite `ChatStore`: random owner/session/CSRF, stable chat/turn IDs, immutable turn versions and explicit parent IDs. Same-owner history survives reload. The existing 24-hour expiry deletes expired chat state by policy; this is not indefinite browser-independent personal storage. Export is available. No login or invented reviewer identity. |
| Conversation | `ConversationEngine.answer` loads only same-owner/same-chat history. `conversation_state.resolve` bounds prior topic, municipality, year and reference events. Existing municipality registry resolves names; changes clear inherited time/evidence. Heuristic reference handling is not general natural-language understanding. |
| Query | Versioned heuristic planner, explicit override and supported-capability fallback. Default uses graph for selected relation cues, otherwise semantic when available. Existing fallback policy handles unavailable capabilities; it is not learned or quality-optimal routing. Query decomposition retains original plus at most two bounded clauses. |
| Retrieval | Existing immutable BM25/FTS, dense ONNX, RRF hybrid, provisional relations, parameterized read-only SQL and bounded graph expansion. Municipality/time filters and complete source bundles constrain admission. Native arms have different information/candidate budgets: they are end-to-end systems, not an isolated retrieval-algorithm experiment. |
| Answer | Qualified local Qwen3 0.6B adapter consumes bounded whole source spans, at most 700 UTF-8 source bytes, optional one provenance-bound graph path, 4096 model context, default 256 output tokens. Historical generation implementation/digest qualification remains unchanged. The language model generates claims; deterministic planning, state, original checks and rendering do not require it. |
| Graph to generator | `GRAPH_RAG` selection → relation seeds/expansion → canonical bundles → graph/role verification → optional `graph_context` → compact prompt → generation receipt. Receipt records paths actually admitted, omissions, input bound/tokens and output tokens. A visual graph alone proves no prompt exposure. |
| Verification | Span/citation/number/scope/role gates; no complete semantic truth oracle. Claim, citation-pair and independent aspect universes remain separate. Missing references leave quality NOT_EVALUATED. |
| Evaluation | Frozen report hash validation, source inspection, anonymous local notes and 28-task first-reference-before-output proposal workflow. Real independence/adjudication/gold admission remains the existing separate ReviewProtocol gate. |

Stateless HTTP requests are backed by explicit server session/chat state; method selection and unsent text remain browser state. Reload restores persisted turns, not an unsent question. Cancellation aborts the browser wait; the synchronous server/provider can finish a bounded request. It is explicitly not server-side token cancellation. No fake streaming. The provider interface already exists and is independent from retrieval/frontend; no replacement architecture was introduced.

## Reproduced access defect

Exact seam: `tests/test_local_navigation.py`, plus actual intercepted external-origin link navigation in `scripts/qa/ux_acceptance_browser.py`. Before: four HTML entry cases failed with 403 `local_same_origin_only`; direct HTML succeeded. Hypotheses were separately identified as Fetch Metadata blanket blocking, foreign Origin rejection and URL/query routing. The blanket `Sec-Fetch-Site: cross-site` rule was confirmed. `utm_source` itself was not the cause.

Fix: a GET/HEAD navigation with `mode=navigate`, `dest=document`, HTML Accept and a known HTML workspace path may enter from an external link. Foreign Hosts, explicit foreign Origins, API/original/subresource requests and mutations remain blocked. Session, owner isolation, body/reserve limits and CSRF are unchanged. Browser-denied HTML navigation gets a standalone safe explanation; APIs retain machine-readable errors. No arbitrary reflected header/URL enters that error page. Application still binds loopback. No public exposure is authorized.

## Inventory and prioritized problems

Before captures: private `generated/ux-before/`, ten routes, real Chrome. Existing citation modal, comparison cards, graph filters, review forms and settings were inspected alongside the routes below. Screenshots may contain municipal source text and are not public fixtures.

| Severity | Observed issue / evidence | Cause and implemented response |
|---|---|---|
| P0 | External link entry returns JSON instead of application | Blanket Fetch Metadata rule; narrowly distinguish safe HTML navigation, retain write/API boundaries. |
| P1 | Ten equally weighted header links, different navigation on separate workspaces | Shared four-area header plus secondary menu; desktop chat moves Research Tools/settings into sidebar. All original routes retained. |
| P1 | Chat looked like a research form; composer occupied roughly the lower 400 px, answers had technical metadata first | Compact composer, clear user bubble and assistant flow, expert disclosure, contextual source drawer; no technical dashboard in empty chat. |
| P1 | “Diese Organisation” only appended prior topic | New v3.1 state resolves one typed, evidence-linked Organization from the exact parent graph. Multiple/missing actors and municipality changes clarify. No model-based actor guess. |
| P1 | Real follow-up generated a fragment implying completion from commissioning | New conservative source qualification requires a completion cue for performed/completed-project questions. Before/after regression retained; real follow-up now declines insufficient evidence. This lexical safeguard is not semantic entailment. |
| P1 | Human reference textareas visually merged into background | Explicit control boundaries/surface, grouped reference and output stages, readable labels; original scientific fields and immutable submissions retained. |
| P2 | Dense/raw comparison configuration dominated result cards | Answers, status, citations and actual time remain primary; model/resources are disclosed in per-arm details. Unequal budgets stay explicit; no rankings. |
| P2 | Blank graph space and tiny labels | Bounded same graph, larger labels/spacing, dot-grid work surface, explicit zoom/fit, table alternative and node-to-question prefill. No edge redefinition or invented relations. |
| P2 | Mobile graph toolbar widened page after adding zoom | Unchanged overflow assertion caught it; toolbar now wraps. |
| P2 | Legacy optional review original hash widened page | Existing V2 browser caught it; restore long-token wrapping, including history/preformatted diagnostics. No test weakened. |
| P2 | Generic JSON parser failure could show a raw technical error | Friendly malformed-response fallback retains existing history; backend payload is not rendered. |

## Execution plan and dependency order

1. Reproduce access in a red-capable test, narrow boundary fix and retain negative security cases.
2. Capture existing routes/components; define shared tokens and hierarchy without changing data services.
3. Build chat-first sidebar/dialogue/composer and contextual evidence drawer; reuse original controls and export contracts.
4. Fix observed reference/modality gaps with negative regression tests; run actual municipal dialogue and isolation/reload/failure path.
5. Apply the same component system to comparison, graph and human evaluation; retain source/status distinctions.
6. Iterate screenshots, responsive/zoom/keyboard checks, inherited browsers and full owner tests; bind receipts and leave independent human gates open.

These steps were executed in that order with subsequent responsive fixes. No new foundational research or retrieval rewrite was started.

## Model and scientific constraints

The Qwen3 0.6B baseline is small and often produces partial/rejected outputs. Historical 28-task pilot: 37 controlled errors/196 attempts; no independent answer-quality result. New UI journeys are technical development-exposed probes, not a new benchmark. Actual per-arm generation token counts and provider round-trip are retained in turn exports. First-token latency and pure decode tokens/s are NOT_MEASURED in the current nonstreaming adapter; dividing total output tokens by full request latency would not be decode throughput. No fabricated measurement is substituted. Context capacity is configured 4096, not a demonstrated long-dialogue quality guarantee. Whole-span prompt budget is deliberately much smaller than retrieval budget. No model/prompt/qualification files were changed.

Current real comparison includes a graph-assisted receipt with actual graph context, while other rows lack it. That establishes a running path for that case, not an advantage. The earlier neutral pilot with 0/28 active context pairs remains unchanged and its graph benefit NOT_EVALUATED. Grounded citations still require independent source/claim review. Mathematical TeX is readable text; no new specialized TeX engine is claimed. Markdown headings/tables/lists/code remain supported without source HTML execution.
