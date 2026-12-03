# Conversational AI product acceptance — local intervention

Baseline `706dad6`, V3 feature branch. This is a technical and agent-inspected visual result, not an independent Excellence award, WCAG certification or municipal answer-quality release. See [architecture/UX audit](CONVERSATIONAL_PRODUCT_AUDIT.md), [design system](CONVERSATIONAL_DESIGN_SYSTEM.md) and [hash-bound results](CONVERSATIONAL_UX_RESULTS.json). Historical acceptance/research documents remain unchanged except explicit follow-up links.

## What changed

The default workspace is a conversation with a stable history/sidebar, a focused empty state, compact multiline composer, explicit user messages, readable assistant prose and inline evidence actions. Desktop Research Tools/settings live in the sidebar; secondary workspaces remain accessible on mobile through native disclosure. Research configuration remains optional. The existing six-method selector, comparison and evaluation are preserved. No retrieval architecture migration or new model was introduced.

Evidence opens in a contextual right drawer (mobile bottom sheet) with the actual document label when available, passage and prominent archived-original access. Hashes/technical provenance are disclosed separately. Markdown remains HTML-disabled. Source text is not treated as executable HTML. Light/dark preference stores only a theme value locally.

Conversation state v3.1 additionally resolves “diese Organisation” from exactly one typed, evidence-linked parent-graph organization, within the same place context. It asks for clarification with no/multiple organizations or a place change. A real Nennslingen→IfE follow-up verified the actual rewritten query, AGS, parent ID, preserved turns after reload and separate-new-chat clarification. The new source gate prevents commissioning-only evidence from satisfying performed/completed-project questions. It is conservative lexical qualification, not general semantic truth or general coreference resolution.

The existing local Qwen3 0.6B qualified implementation remains byte-identical in its three bound files. No prompt/model substitution, fake streaming, new weights, remote API or costs. Frontend transport failures show useful text and retain the existing dialogue. Cancellation still cancels display/waiting; the bounded synchronous provider may finish on the server. Anonymous history still expires at 24 hours under the existing policy; it is not indefinite cross-browser personal memory. Export before expiry.

## Gate matrix and exact scope

| Gate | Result | Evidence / limits |
|---|---|---|
| ACCESS_PASS | PASS, local paths | Four previously failing HTML navigation cases now pass; actual external-origin link, UTM parameter, new tab, deep links and reload; nonnavigation API/subresource and foreign host/origin still denied |
| CONVERSATION_FUNCTIONAL_PASS | PASS, exercised journeys | Real question, inline original, follow-up, six-method compare, graph, review/export/reload and controlled transport failure; 723 owner tests |
| CONTEXT_RETENTION_PASS | PASS, bounded tested contract | Exact organization/AGS/parent binding and reload/new-chat isolation; ambiguity and place-switch negatives; not unrestricted natural-language intelligence |
| RETRIEVAL_INTEGRATION_PASS | PASS, technical integration | Six existing native arms use unchanged real snapshot; no claim of equal information or superior method |
| CITATION_INTEGRITY_PASS | PASS, structural/original binding | Actual original/hash/sandbox, evidence ID and source linkage; independent factual support remains NOT_EVALUATED |
| GRAPH_EXPLORATION_PASS | PASS, bounded views | Real graph neighborhood/evidence, existing filters, zoom/pan/fit, table and PNG/JSON exports; new node prefill never auto-submits; no global/community GraphRAG claim |
| VISUAL_QA_PASS | PASS, inspected local views | Before/after screenshots and repeated inspection below; mobile overflow fixes; no independent design-quality award |
| ACCESSIBILITY_PASS | PASS, defined engineering checks | Field labels, main landmark, named controls, focus outline, actual 200% Chrome zoom, dialog 16-Tab loop and Escape, no page overflow, measured token contrasts; screenreader speech/complete WCAG audit NOT_TESTED |
| PERFORMANCE_PASS | PASS, local UI budget | 60 observations: p50 0.347 s, descriptive p95 0.388 s, max 0.733 s; scope includes navigation/inspection wait/screenshot, not inference. Post-audit engineering budget p95≤2 s/max≤10 s, not preregistered experiment. No new dependencies |
| SECURITY_REVIEW_PASS | PASS, defined loopback boundary | Narrow navigation exemption; CSRF/session/owner checks retained; HTML-disabled Markdown; blocked cross-site API/mutations; source sandbox; no external security audit or internet deployment |
| UX_HUMAN_ACCEPTANCE_PENDING | OPEN | Actual independent users must assess comprehension, source inspection and usefulness |
| SCIENTIFIC_REVIEW_REQUIRED | OPEN | Independent suitability/qrels/references/claim/citation/aspect judgments and adjudication still required |

These PASS values name bounded engineering checks, not universal product/research success. First-token latency and decode tokens/s are NOT_MEASURED in the nonstreaming provider; no output-tokens/full-roundtrip approximation is presented as decode performance. Known model failures remain visible. Original corpus/index hashes: **9/9 unchanged**; three qualified generation files unchanged. Staged historical owner test inputs: 263 unchanged originals, 263 temporary copies removed. Reserves remain unchanged.

## Actual tests and negative paths

- Full owner suite final: **723 passed, six skipped, 23.41 s**, `generated/ux-owner-suite-final/pytest.log`. The preceding full run had 722 passes before the completion-evidence test was added; a later full run had 723/6 in 25.77 s. No assertions were weakened.
- Public selected suite: **675 passed, six skipped, 21.84 s**, `generated/ux-public-final.log`. Eleven new navigation/context/modality regressions are included. A final 21-case context/navigation/V3 subset passed after preserving the resolved actor as the next topic.
- Six skips: optional undistributed archived D053 body and five opt-in disposable Neo4j live tests. No production database was used to force a pass. Fresh dependency installation and external CI were not repeated in this intervention; no push occurred.
- New access tests initially failed four external HTML cases. Typed-actor and commissioning-versus-completion tests each failed before their fix. Failed logs remain bound in the aggregate.
- New responsive sweep initially failed corpus graph at 320 px after adding zoom tools. Wrapping fixed it. Existing V2 browser then caught a long original hash widening optional legacy review; restored wrapping fixed the same assertion. V2 rerun passed, including short mobile composer. Its native-zoom/human test flag remains NOT_TESTED; separate native Chrome zoom below supplies the zoom evidence.
- The new 16-Tab dialog loop initially failed at the native focus wrap. Explicit visible-control wrapping fixes it; unchanged rerun passed and Escape still closes. Source link/original sandbox remains exercised.
- Real research journey passed all six arms and same-snapshot export, actual original, follow-up, graph, no-chart eligibility and local technical draft. One native Hybrid result in the final real comparison was a controlled generation error; UI preserves the other results and does not call that a correct answer.
- Existing actual V3 generation/graph browser passed, including graph-to-generator receipt and six widths. New real context browser passed with `INSUFFICIENT_EVIDENCE` for the further-completed-project follow-up; initial unsafe fragment is retained only as a failed development observation, not a validated answer.
- A final targeted real browser additionally passed selecting exactly two methods, safely handling a malformed HTML API response, graph zoom/fit and selected-node question prefill without auto-execution.
- Dashboard and 28-task human workflow browsers passed report hashes, original access, autosave, export/import, immutable reference-first stages and isolation. Automation creates only AUTOMATED_TECHNICAL_TEST proposals with unknown judgments, never human labels.
- Native Chrome 200% zoom passed chat, corpus graph and local validation with DPR 1→2, CSS width 1280→640 and 15 focus steps per route. The new responsive sweep passed ten routes × 320/375/768/1024/1440/1920 =60 checks, with control labels, single main landmark, send-button visibility, external link/new-tab/reload and session-API failure. Eight additional dark-theme route/width checks passed. Existing browsers additionally cover 360 px.

Measured token contrasts (WCAG relative luminance): light ink/white 14.38:1, muted/canvas 5.45:1, accent/accent wash 7.28:1, form boundary/white 3.03:1; dark muted/surface 7.72:1 and accent/wash 7.32:1. Dark form boundaries were increased to `#7890a3`. These checks are not a claim that every plot pixel or all assistive technologies have been certified. No essential action is icon-only; status labels supplement colors. Reduced-motion preference disables transitions.

## Visual review: before and after

Private screenshots remain ignored because they may contain actual municipal passages. This document links them for local owner review; none are copied to public source/history.

| View | Before | After / inspected detail |
|---|---|---|
| Main chat | Original (local only) | Current light desktop (local only), dark desktop (local only), mobile (local only) |
| Real conversation | Existing baseline source views | Current real dialogue (local only): actor-aware follow-up and explicit evidence gap |
| Method comparison | Original empty view (local only) | Real six-arm cards (local only): actual partial/error states; details disclosed |
| Graph | Original (local only) | Current graph workspace (local only), real answer graph (local only); structural caveats/table preserved |
| Human evaluation | Original (local only) | Current fields (local only), actual technical claim controls (local only), dark mobile (local only) |
| Evaluation dashboard | Original (local only) | Current (local only): NOT_EVALUATED values preserved |

Inspection considered hierarchy, readability, consistency, keyboard cues, uncertainty and operation access. Duplicate paint strips in some resize-captured legacy screenshots had one DOM header; fresh viewport-context sweeps supply the current nonduplicated screenshots. Scroll regions in comparison and long tables are intentional, not full-page overflow. Source/graph captions are not aesthetic quality scores. Long labels and dense graphs still require zoom/table inspection; no unbounded full graph is drawn. The 0.6B model can remain terse or fail, independent of visual quality. TeX is readable text rather than a claimed full mathematical renderer. Independent UX acceptance remains required.

## Run and repeat

The existing owner-local config binds the real immutable corpus, existing indices/model and evaluation/human pilot reports. No login or manual browser-data deletion is required.

```sh
.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json
# Open http://127.0.0.1:8828
.venv/bin/python scripts/qa/ux_acceptance_browser.py --output generated/ux-check-new
.venv/bin/python scripts/qa/conversational_context_browser.py --output generated/context-check-new
.venv/bin/python scripts/qa/real_workbench_browser.py --base http://127.0.0.1:8828 --output generated/journey-check-new
.venv/bin/python scripts/qa/human_handoff_browser.py --output generated/review-check-new
.venv/bin/python scripts/qa/conversation_v3_zoom.py --output generated/zoom-check-new
.venv/bin/python -m scripts.qa.run_owner_suite --input-root ../Klima_GraphRAG --output generated/owner-check-new
```

Use fresh outputs, unchanged reserve-plus-output budgets, one model worker; screenshots/exports stay private. Public exact-node command remains in [REPRODUCING](../../REPRODUCING.md). The full owner suite intentionally requires private historical inputs; do not distribute them to make public CI green.

## Independent human acceptance template

Two different decisions remain separate: usability acceptance and scientific truth/reference admission. A person should record date, device/browser/zoom, prior familiarity, task, observed result, original inspected, uncertainty understood, navigation failures, assistance needed and severity. Try: start without instructions; ask the Nennslingen commissioning question; inspect the original; ask the further-project follow-up; change method; compare two then six arms; inspect graph relation/original; reload/export; review one pilot question independently before system outputs. Record success/failure/unclear and a concrete observed reason, not a global aesthetic score. Repeat on a phone and at 200% zoom. Do not submit invented human labels during a demonstration. Actual acceptance, independent references and adjudication require people; no local software gate grants them automatically.

### Final drawer refinement after the main acceptance capture

Actual final source inspection found an overly dense mini-graph and raw evidence hash label in the drawer. Relationships now use a separate native disclosure; document/quote/original remain first. Passages have readable labels, long displayed titles are explicitly truncated in the graph only, and resize/fit handles the mobile sheet. A first collapsed-details focus run failed; the final focus controller excludes closed descendants and explicitly cycles visible controls. The unchanged containment assertions pass for 16 Tab steps collapsed plus 16 expanded, with Escape still closing. Real follow-up/reload/isolation/failure retention also pass. Final desktop drawer (local only) and expanded mobile relationships (local only) were actually inspected. This frontend-only refinement does not relabel the earlier screenshots or model results. Exact new receipt/image hashes are appended in the aggregate.
