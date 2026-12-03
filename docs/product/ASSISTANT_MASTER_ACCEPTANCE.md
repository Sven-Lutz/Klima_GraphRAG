# Conversational Assistant: recovery, model roles and current acceptance

Baseline: `4489d0f`, branch `feat/conversational-research-v3`. Work continued across 17–18 November 2026. This report supersedes only current product/runtime status; prior failed runs, scientific studies and their source bindings remain unchanged. Machine-readable receipts: [ASSISTANT_MASTER_RESULTS.json](ASSISTANT_MASTER_RESULTS.json).

**No unconditional release or Excellence acceptance.** The real assistant journey and defined contracts work, and final complete suites passed after resource recovery. Storage capacity remains tight under the unchanged reserve. Independent UX and scientific acceptance remain open. No push, merge, deployment, model download or external API call occurred.

## Root causes, reproduced before changes

The original three owner cases were replayed against the actual running application and preserved privately in `generated/master-before/turns.json`:

| Case | Actual old processing | Cause |
|---|---|---|
| “Was kannst du mir denn sagen?” | FACT_LOOKUP → semantic retrieval → two municipal hits including an unrelated greeting → INSUFFICIENT_EVIDENCE | No general/product intent boundary; capabilities needed a municipal quote |
| E-Ladesäulen Günzburg | Numeric query → semantic candidate → cookie/analytics table → rejected | Bad candidate is not a counted charging-station fact; no source carrying the requested count was found |
| Photovoltaikförderung München | Semantic retrieval → sun/heat-protection passages → rejected | Place association alone does not establish the requested photovoltaic topic |

Subsequent real probes exposed further faults rather than magically producing validated answers:

- General-mode context initially inherited every prior general/product answer, contaminating unrelated definitions. Now only an actual general follow-up may inherit one bounded general parent; standalone definitions and product meta clear municipal scope.
- Qwen3 0.6B generated incorrect expansions of RAG and poor German explanations. It remains a reproducing baseline, not a claimed adequate general expert.
- Direct transfer of the frozen V3 research prompt to existing Qwen3 4B produced only **4/10** accepted mechanical cases, with six abstentions. This negative run is retained.
- A separate, explicit `assistant-grounded-v1` prompt clarifies that source facts/numbers may be restated, while unsupported additions are forbidden. With the same ten seeded synthetic inputs and same 4B configuration it produced **10/10** accepted mechanical cases. This qualifies a technical source/format path, not factual completeness or independent answer quality. It is not a model-only ablation against historical 0.6B runs.
- A real 4B PV output falsely inferred that PV was not explicitly funded from an unrelated heat passage. This is a retained failed development observation, not a success. Place words are now removed from topical admission; PV/charging cues, topic-ranked whole-span assembly and conservative negative-claim checks reject that pattern. The final actual PV case returns an evidence gap, without the false negative municipal assertion.
- An institution address was accepted as a partial answer about additional activities. A new regression rejects address-only spans for activity questions. Previously used evidence IDs remain bound across the clarification turn, and merely repeating an old project cannot establish additional projects. The final “Nur dort” case returns insufficient evidence.

A bounded, read-only diagnostic SQL search over the existing manifested units found zero matches for the stated charging-topic patterns in Günzburg and zero PV/solar/funding-pattern matches in the Munich frame. This is a **pattern-search observation**, not proof that no suitable original exists, no measures exist, or the corpus is complete. No recrawl/rebuild was performed.

## Consolidated architecture and mode boundaries

`User → assistant-policy-v1 → bounded conversation-state-v3.2 → mode-specific execution → evidence qualification → topic-ranked whole spans → selected generator → claim/span/number/role/topic checks → presentation → owner-scoped persisted turn`.

| Mode | Real behavior |
|---|---|
| Product capabilities | Deliberately deterministic product information; no LLM or municipal retrieval claim. It states existing tools/limits and clears irrelevant old place context. This is not a substitute FAQ for arbitrary explanations. |
| General | Actual local Qwen3 4B generation, separate JSON response schema; no municipal claims/citations are fabricated. At most one relevant general parent, bounded input/output, explicit model/digest and usage. General model knowledge is visibly different from corpus evidence. |
| Normal research | Existing planner/retrievers; one bounded lexical recovery if default dense retrieval admits no evidence. Explicit actor/scope/topic qualification; whole relevant spans, not automatically the first sentence; separately qualified 4B synthesis. No claim of learned/intelligent or quality-optimal routing. |
| Combined | General background and corpus answer have separate fields, provenance labels and states. Source/generation factors are not conflated. It is opt-in and remains bounded by the outer request deadline; long combined requests may fail transparently. No unqualified combined-quality claim. |
| Experiment / comparison | Forced research path with the unchanged configured 0.6B generator and original research prompt. No general routing, assistant-model substitution or automatic lexical recovery. All six native methods remain. A new synthetic regression checks generator isolation. |
| Bound graph view | “Zeige … Organisationen” presents only typed entities from the same evidence-linked parent graph, with original anchors. It performs no new discovery or model generation, and explicitly records graph reuse. |

The default policy is versioned heuristics, not a general intent-understanding benchmark. Manual mode choice remains available. Unknown/incomplete inputs can clarify or abstain; language-model omniscience is not asserted. Municipal associations are not automatic claim scope. No new IE runs, graph rebuilds or experimental gold labels.

## Conversation state and recovery

Stable owner/chat/turn IDs, immutable edit/retry versions, history search/delete/export and existing 24-hour session policy remain. The latest actor patterns include “dieses Institut”. One evidence-linked typed organization can be resolved; multiple/missing actors clarify. “Sonst/weitere” without a geographic scope asks whether to search the previous place or the whole corpus. A versioned clarification event handles “Nur dort” or “Im gesamten Bestand”, preserving actor anchors while explicitly changing the search frame. Single-project references and “im selben Zeitraum” are bounded; missing periods are clarified, not guessed.

Errors are not evidence gaps: provider failure, response/verification rejection, missing topical generation span, context-budget rejection and source-candidate rejection have separate diagnostics. A storage preflight occurs before inference; HTTP 507 identifies the unchanged reserve rather than reporting missing evidence. Previous persisted turns survive failed requests. Browser cancellation stops waiting/display; the synchronous server/provider can still complete its bounded call. Native server-side token cancellation is not claimed. Requests have explicit timeouts; no delayed animation is called streaming.

## Model registry and resources

| Role | Actual configuration |
|---|---|
| Reproducing research baseline | Existing Ollama 0.13.5, Qwen3 0.6B Q4_K_M, digest `7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435`; three qualification-bound generation files unchanged |
| General / normal assistant research | Existing resident Qwen3 4B GGUF weights, 2,497,280,480 bytes, hash-checked local Apache license; isolated loopback worker :11435, 2048 context, two CPU threads, Metal runtime, one loaded model/parallel request, keep_alive 0 |
| Existing alternatives | Local Phi4-mini 3.8B and Qwen2.5 7B manifests/resident files observed; not activated or qualified. Two Qwen3 4B tags reference the same model layer, so they are not independent model candidates. |
| MLX | Not installed; no MLX weights/runtime downloaded, benchmarked or recommended as proven faster |
| Remote providers | Disabled. Existing `GenerationProvider` protocol and typed request/response remain the adapter boundary. Only local Ollama adapters are implemented/active; no new OpenAI-compatible remote adapter, credentials, budget or cloud fallback is claimed. |

The 4B experimental role has its own ≤3-GiB weight profile and code/digest/receipt binding; the existing ≤1.5-GB baseline loader and all disk-reserve gates are unchanged. Weight files were reused through exact read-only symlink targets in a new ignored store; there was no weight copy, overwrite or download. Baseline model/provider/prompt source remains byte-identical. The assistant prompt and context assembly are separate interventions. Native system comparisons and isolated retrieval experiments must not mix them silently.

One sequential native transport profile measured **7.573 s** total, **3.203 s** to the first nonempty native output chunk and **29.70 decode tokens/s** from Ollama eval_count/eval_duration. This is one exposed local probe, not a throughput/capacity or statistical quality result. UI research answers still wait for validation, so this is not time to a verified displayed answer. Sampled summed RSS of harness plus both local model-worker process trees peaked at 2,891,710,464 B (34 samples, 200 ms); this can double-count shared pages, miss peaks and excludes physical Metal accounting. Ollama separately reported approximately 3.0 GiB runtime allocation for this candidate; these are distinct measurements.

Swap was already high: 8 GiB reserved; used 6903.12→7237.31 MiB in that probe. The 8-GB machine can execute this local configuration, but spare memory/disk is constrained. No claim of ChatGPT/Claude-equivalent model quality. General answers can remain imprecise or linguistically weak (including an awkward BM25 term in an observed answer); independent factual review is not replaced by the successful JSON/transport checks.

## Trace contract and privacy

Each research turn records route/reason, municipality/entity/state decisions, actual retrieval attempts/result IDs, returned candidate count, per-ID exclusions, assembly selection, generator/prompt/model/usage and verification outcome. Candidate counts are not independently judged relevance counts. `relevant_candidates` remains NOT_EVALUATED without labels. The default stores hashes/counts/error classes, not new global raw logs. Explicit “Lokale Detaildiagnose” may include bounded model input/context and raw response in that owner's local export; it is off by default. Existing canonical evidence/trace exports retain original anchors. No API keys enter UI, logs or repository.

The actual generator prompt hash/version is corrected in new assistant receipts; the frozen verifier-input prompt identity is retained separately. Historical receipts are never rewritten. Source hash, unit, offset, municipal frame, original access and scope survive passage selection. Quote offsets refer to the extracted unit, not an invented PDF page. Source opening and hash matching do not prove semantic support.

## Light-only product and visual acceptance

Dark tokens, toggle, preference reads/writes and the obsolete legacy methodology theme script were removed. The active product does not follow OS dark preference; a negative browser check covers that condition. Historical dark screenshots/receipts stay historical and are not relabeled. General design/accessibility tokens remain.

The composer now grows from a compact starting height; method/model controls are inside explicit advanced disclosure. Normal messages emphasize copy, sources, retry and “Mehr”; graph/data actions appear only where the stored data permits. Real municipal names replace primary AGS display. Separate model roles are visible in expert settings. Inline source inspection, actual document titles, original access, drawer focus, mobile overlay and source-bound graph controls remain.

Actual final screenshots, kept private/ignored:

- Desktop conversation (local only), mobile conversation (local only), source drawer (local only).
- Light empty state (local only), mobile (local only), evaluation (local only), graph workspace (local only).
- Before: prior chat (local only) and prior review (local only). These are local technical artifacts, not distributable municipal evidence.

The screenshots were actually inspected. Native resize captures can show compositor duplicate strips despite one DOM header; the fresh-context 60-route/width sweep supplies layout evidence. No page overflow at 320/375/768/1024/1440/1920. Existing inherited tests also cover 360 px. Native Chrome 200% zoom and keyboard checks passed; complete screenreader speech or WCAG certification is not claimed. Browser-script method selection was updated to explicitly open the new advanced disclosure; assertions were not weakened.

## Actual representative outcomes

| User request | Final real observation |
|---|---|
| Hallo / Erkläre RAG | Actual general-model response, no municipal citations; model/digest/usage recorded |
| Was kannst du mir denn sagen? | Product capabilities/limits, no irrelevant inherited municipality |
| Wärmeplanung Nennslingen: Auftragnehmer | Direct source-bound IfE answer and valid archived original |
| Zeige beteiligte Organisationen | Same parent graph/anchors, no invented new relation |
| Was macht dieses Institut sonst noch? | Actor resolved; asks local versus corpus-wide scope |
| Nur dort | Proper local clarification resolution; no new activity proven → insufficient evidence |
| E-Ladesäulen Günzburg | Actual scoped search; no supported count → helpful abstention |
| PV-Förderung München | Actual scoped/lexical-recovery search; no admissible PV span → helpful abstention; prior false negative claim rejected |
| Compare two municipalities without names | Targeted municipality/theme clarification, not an invented comparison |
| Six native methods | Same snapshot and 0.6B comparison generator; Hybrid had a controlled ERROR, others partial in the real comparison; no ranking |

The final actual nine-turn browser sequence was GENERAL_ANSWER, GENERAL_ANSWER, PARTIAL, PARTIAL, CLARIFICATION_REQUIRED, INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE, GENERAL_ANSWER. This is a technical state sequence, not nine correctness labels.

## Tests, failures and bounded resource recovery

An earlier complete run during this intervention passed **738 owner tests / six skips in 24.01 s** and **690 public tests / six skips in 22.78 s**. Three final cases and explicit storage classification were added later; that run is not relabeled as the final complete suite.

Latest selected contracts: **88 passed in 6.31 s**. Model-role isolation, raw-diagnostic opt-in, topical/negative citation rejection, address-versus-activity, scope clarification, bound graph view and 507 preflight are covered. Full current public replay actually reported **575 passed, 87 failed, 31 setup errors, six skips in 9.02 s**. The failure log shows unchanged reserve gates; some expected-error assertions were preempted by the earlier resource failure. The latest full owner wrapper refused before staging private inputs at its copy/reserve preflight. No assertions were relaxed and no failed run was deleted.

Current free space at the aggregate observation was 16,138,240,000 B (about 15.03 GiB), below even the chat 15-GiB-plus-64-MiB threshold. Different checks need up to the existing 15-GiB-plus-1-GiB output allowance, with additional bounded staging for owner inputs. An asynchronous owner request asks for at least 2 GiB extra stable space or a suitable local test volume. That attempt was NOT_PASSED; later replay results below do not erase it.

Exact safe cleanup already performed and receipt-bound: unused Playwright distributions plus a verified public npm installer cache (+1,073,799,168 B immediate observed net); two verified inactive Brave code-sign clones (active clone/profile preserved; APFS physical release measured separately); two inactive public Playwright wheel caches (+91,922,432 B observed net). The active runtime/config source, original/model archives, human data and unique results were preserved. APFS free space continued changing with swap and other writers; summed deletion deltas are not a final net-free-space guarantee. No swap file was deleted or setting changed. Further arbitrary system/user deletion is outside this task.

Real assistant, sequential six-arm research journey, source/export/reload, 60 route/width light-only checks, 28-task human handoff, dashboard hashes and native zoom passed before the final environment reserve regression. One concurrently launched research browser hit the one-worker busy condition and timed out; its failed artifact remains, and the strictly sequential replay passed. Parallel model traffic is not accepted performance. Six skips are the existing optional D053 body and five disabled disposable Neo4j live cases. No new external CI/push, live Neo4j or fresh dependency install is claimed.

The final current public suite, with bounded pytest temporary retention (`tmp_path_retention_policy=failed`, `tmp_path_retention_count=1`), passed **693 tests / six skips in 20.03 s**. The full current Owner run using independent read-only APFS copy-on-write staging passed **733 tests**, with **eight export-reserve failures and six skips in 22.74 s**. The exact eight failed node IDs subsequently passed **8/8 in 0.60 s**, without changing code, assertions or reserve thresholds. Thus all **741 Owner cases** passed across the full attempt and explicit resource replay; this is **not a single green Owner-suite process**. Its receipt confirms all 263 staged inputs (240,455,904 nominal bytes) were removed and original input hashes remained unchanged. Copy-on-write retains the original worst-case preflight budget; it does not lower reserve gates. The app was restarted on the final code on loopback port 8828.

A final complete Owner replay on the same final source then passed **741 tests / six skips in 23.83 s**, in one process (`master-owner-acceptance-replay`). All 263 temporary inputs were removed and original hashes remained unchanged. This closes the defined full-suite technical gate; it does not establish stable storage/load capacity or independent answer quality. The earlier failed attempts above remain part of the record.

## Quality gate matrix

| Gate group | Current result |
|---|---|
| APPLICATION_ACCESS_PASS | Defined local navigation passed; new sessions/writes remain conditional on unchanged resource reserve |
| GENERAL_CONVERSATION_PASS | Defined real model execution/routing passed; independent factual/general-language quality NOT_EVALUATED |
| RESEARCH_RESPONSE_PASS | Positive Nennslingen source case plus meaningful gaps passed; not corpus-wide answer-quality acceptance |
| INTENT_ROUTING_PASS | Defined regression boundaries passed; unseen routing accuracy NOT_EVALUATED |
| MULTI_TURN_CONTEXT_PASS | Tested actor/project/scope contracts and actual clarification/reload passed; not general NLU certification |
| SESSION_PERSISTENCE_PASS | Stable local owner/turn IDs and reload/error isolation; existing 24-hour expiry unchanged |
| ERROR_RECOVERY_PASS | Distinct provider/verification/context/storage states and history preservation; server-side token cancellation remains unimplemented |
| RETRIEVAL_INTEGRATION_PASS | Six native arms and bounded normal recovery execute; retrieval relevance metrics NOT_EVALUATED |
| GRAPH_DATAFLOW_PASS | Actual GraphRAG comparison receipt includes graph context; visual parent-graph reuse is separately labeled. No benefit claim |
| CITATION_INTEGRITY_PASS / ORIGINAL_SOURCE_ACCESS_PASS | Defined ID/hash/span/topic checks and real original sandbox passed; independent semantic entailment remains open |
| METHOD_COMPARISON_PASS | Same snapshot/0.6B generator in actual native comparison; information/work budgets still unequal |
| LIGHT_DESIGN_ONLY_PASS / CONVERSATIONAL_UI_PASS | Active theme logic removed, compact chat/progressive tools implemented and exercised |
| VISUAL_QA_PASS / RESPONSIVE_PASS | Actual inspected captures and six-width checks; no independent design-quality award |
| ACCESSIBILITY_PASS | Defined labels/focus/keyboard/native-zoom/contrast checks; complete screenreader/WCAG audit NOT_TESTED |
| FULL_TEST_SUITE_PASS | **PASS — final single-process Owner 741 / public 693, six documented skips each** |
| PERFORMANCE_PASS | **PARTIAL — single local transport profile; high swap and no controlled load/capacity acceptance** |
| SECURITY_REVIEW_PASS | Defined loopback/Host/Origin/CSRF/session/rendering checks preserved; no partner-facing security approval |
| DATA_INTEGRITY_PASS | Nine protected raw hashes matched; three qualification-bound baseline generation files unchanged |
| RETRIEVAL_EVALUATED / ANSWER_QUALITY_EVALUATED | **NOT_EVALUATED** without independent qrels/references/claims/aspects |
| UX_HUMAN_ACCEPTANCE_PENDING / SCIENTIFIC_REVIEW_REQUIRED | **OPEN / REQUIRED** |

## Run, inspect and roll back

After restoring sufficient stable space, start the existing configured composition:

```sh
.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json
```

Open **http://127.0.0.1:8828**. No login/key. The helper can start the explicit isolated general worker when absent, without downloading. Private configs `generated/master-general-model.json` and the existing local workbench config bind exact model/qualification receipts. Workbench “Experiment” and comparison retain the old research generator. The normal assistant uses the new model/profile and labels it. An exact baseline runtime-config rollback is prepared at `generated/master-workbench-rollback.json`; its raw SHA256 matches the pre-intervention config. That restores model-role configuration, not an implicit Git rollback or deletion of conversations.

```sh
.venv/bin/python -m pytest tests/test_assistant_modes.py -ra
.venv/bin/python scripts/qa/assistant_product_browser.py --output generated/assistant-check-new
.venv/bin/python scripts/qa/real_workbench_browser.py --base http://127.0.0.1:8828 --output generated/research-check-new
.venv/bin/python scripts/qa/ux_acceptance_browser.py --output generated/light-check-new
.venv/bin/python scripts/qa/human_handoff_browser.py --output generated/review-check-new
.venv/bin/python -m scripts.qa.profile_local_general --output generated/profile-new.json
.venv/bin/python -m scripts.qa.run_owner_suite --input-root ../Klima_GraphRAG --output generated/owner-check-new --apfs-clone
```

Use fresh paths and sequential model tests. For the complete public list, pass each line of `tests/public-tests.txt` as one subprocess argument (spaces inside parametrized IDs are significant; see REPRODUCING). Private probes/exports/screenshots must not be uploaded. The latest harness and qualification files preserve inputs, actual model/configuration, statuses, usage and artifact hashes; no self-generated reference answers enter gold.

Remaining human decisions: provide stable test/storage capacity; independently assess usability and general/municipal answer support/completeness; screen/adjudicate the existing 96/28 candidates through the established review protocol; authorize any external provider, source redistribution or partner preview separately. No automatic Excellence, independent gold, GraphRAG superiority or external release is granted.
