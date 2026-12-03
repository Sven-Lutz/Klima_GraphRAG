# V3 stabilization and independent-evaluation handoff

Owner-local technical acceptance, 17 November 2026. Baseline `3973775b0e782d758506daa0e7ec52bfa5655c41`, branch `feat/conversational-research-v3`. This is a new intervention; earlier failed runs and historical RQ1–RQ8, H1–H6, T1–T9 remain unchanged. Public aggregates and exact private-artifact byte hashes: [V3_STABILIZATION_RESULTS.json](V3_STABILIZATION_RESULTS.json). Source is bound by the Git tree containing this document; each experiment additionally retains its actual implementation hashes. No push, merge, deployment or municipal-source redistribution occurred.

## Acceptance gates

| Gate | Current status | Scope |
|---|---|---|
| SOFTWARE_PASS | PASS, defined owner-local scope | 712 tests passed; six explicit skips; real browser journeys, dashboard and handoff; known controlled model failures retained |
| RETRIEVAL_EVALUATED | NOT_EVALUATED | No independently admitted complete qrels |
| ANSWER_QUALITY_EVALUATED | NOT_EVALUATED | No independent claim/citation/aspect/answerability judgments |
| SCIENTIFIC_REVIEW_REQUIRED | YES | Original suitability, references, two people, adjudication and prospective study freeze |

SOFTWARE_PASS is an execution/security/provenance contract result, not an assertion that every question is answered correctly. Live Neo4j, the missing optional D053 original, fresh dependency installation, external CI, assistive-technology evaluation and actual independent user acceptance are outside the completed scope. No WCAG certification or general hardware-performance claim is made.

## Storage: measured causes and safe action

Before the first deletion, APFS Data reported **15,455,203,328 available bytes (14.394 GiB)**. The final report observation is **20,316,160,000 bytes (18.921 GiB)**, a net observed gain of **4,860,956,672 bytes (4.527 GiB)**. Free space is shared and changes with other applications and kernel swap. Individual immediate before/after deletion deltas sum to 6,361,096,192 bytes (5.924 GiB); that sum is not the final net free-space change.

The earlier reported 14.76→12.51-GiB loss cannot be uniquely reconstructed: no contemporaneous directory/APFS-volume baseline was retained. It would be incorrect to assert one proven 2.25-GiB cause. Measured project files in the earlier run window total only approximately 57 KiB; experiment reports are approximately 3.5 MiB, so those do not explain the loss. Important observations:

- APFS VM initially occupied 6,443,405,312 bytes, swap reserved 6 GiB and used 5,430.88 MiB. Three initial swap files were created before the earlier comparison window; they cannot be attributed to that window. During this acceptance, two additional 1-GiB swap files appeared, partly offsetting cleanup. At the later process inspection, reserved swap had fallen to 7 GiB, used 5,837.19 MiB and APFS VM consumed 7,517,188,096 bytes. Swap is disk-backed virtual memory, distinct from application RSS and physical RAM; none was deleted or disabled.
- Element's updater created approximately 0.77 GiB of staging in the earlier interval and was active. This is a plausible contributor, not proven physical APFS growth; inherited timestamps and clone sharing prevent exact attribution. Active Claude temporary outputs and browser/music caches also changed. All were preserved.
- About 0.7 GiB of distinct deleted executable inodes remained open in active applications; duplicated process references were not counted repeatedly. They were preserved.
- No Time Machine local snapshots were found. System sealed snapshots and user browser code-sign clones were preserved. No broad system cleanup was run.

Pre-deletion inventories recorded exact paths, sizes, hashes, current-release references and open-file checks. Only the following inactive regenerable candidates were removed:

| Batch | Exact category / bounds | Immediate net gain |
|---|---|---:|
| 1 | 17 old verified public npm Claude-code ARM tar-cache contents; inactive Codex runtime installer `codex-runtime-install-1JuZzc` | 4,345,819,136 B |
| 2 | Unused Playwright `chromium-1248`, `chromium_headless_shell-1248`, `webkit-2370`; actual QA uses installed Chrome | 913,887,232 B |
| 3 | Inactive Codex 0.168.0 app-server / 0.167.2 standalone releases; old `klima-sven-develop-clean-20261115/.venv`; 4,893 enumerated Python cache bytecode files whose sources still exist | 1,101,389,824 B |

The active 0.169.0 Codex releases, project environment, installed Chrome, all model weights, source archives, nine protected input/index artifacts, unique runs and annotations remain intact. No model downloads were performed. Cache/installer regeneration uses the owning package manager; no original or unique result needs restoration. The old checkout remains; its disposable venv is reproducible from its requirements. Private plans/receipts are hash-bound in the aggregate, including failed attempts. No unknown user file was removed.

Sustainable policy: sequential inference, one provider/model, bounded outputs; reuse existing weights/indices. New successful in-process harness session stores are removed only after every full output and its bound summary are persisted, using a fresh exact-directory capability. Errors retain partial state. Experiment results, historical runs and human proposal files are never subject to automatic age deletion. No global cleanup job is installed. The real retention smoke retained all seven result rows and removed only its new session store. All original 15-GiB reserve-plus-output gates remain unchanged.

## Tests and regressions actually executed

Private logs and receipts are preserved under `generated/`, with hashes in the aggregate. They are not public source documents.

| Check | Actual result |
|---|---|
| Exact eight previously storage-blocked node IDs | 8 passed, 0.73 s |
| Public suite before handoff additions | 660 passed, 6 skipped, 20.72 s |
| Public suite with four new handoff/retention contracts | 664 passed, 6 skipped, 20.43 s; final exact-node replay also passed |
| Full `pytest tests` without owner inputs | 671 passed, 29 failed, 12 setup errors, 6 skipped; missing private historical prerequisites |
| Full owner closure, first attempt | 702 passed, 10 failed, 6 skipped; original/archive prerequisites still missing |
| Full owner closure, second attempt | 711 passed, 1 failed, 6 skipped; legacy original-viewer assets missing |
| Full owner closure, final | **712 passed, 6 skipped, 21.28 s** |
| Six skips | One undistributed optional D053 body; five opt-in disposable Neo4j tests, service not enabled |
| Dashboard real browser | Bound report, originals/hash/sandbox, autosave technical note, export, reload, isolation; all six widths passed |
| Current real research journey | Question, citation/original, follow-up, all six methods, same-snapshot comparison/export, graph/evidence, chart eligibility, local draft, reload passed |
| V3 real generation/graph browser | Actual local PARTIAL answer, provenance, seven graph edges, JSON/PNG export, six widths passed |
| Existing V1/V2/workbench browsers | Passed after fixing the V2 mobile regression below |
| Native Chrome 200% zoom | Chat, corpus graph, validation; DPR 1→2 and CSS width 1280→640; 15 focus steps per route passed |
| New human handoff real browser | 28 tasks; reference-before-output gate; original access; isolated A/B; claim/citation/aspect controls; draft/final/export/import/reload; six widths passed |

The owner-suite helper stages 263 exact existing private inputs (240,455,904 bytes) read-only into ignored paths, after copy-budget and reserve checks. All original hashes matched afterwards; all 263 new copies were removed. The historical Git object dependency is read through an explicit owner alternate-object directory, never imported into public history. No synthetic substitute, weakened assertion or new human label was used. Full historical replay on a public-only checkout still requires these intentionally withheld inputs.

Negative regressions: a new global navigation link pushed the composer button below the 320×568 viewport. The unchanged V2 assertion caught it; the link was removed from global navigation and moved into the conditional Evaluation controls. The same browser passed on rerun. The new human form initially overflowed at 320 px and lacked exact judgment control labels; scoped width constraints and explicit aria-labels fixed both. Repeated screenshot resizing caused paint artifacts despite one DOM form; fresh isolated viewport contexts now produce the final screenshots. Reference-first, immutable submissions, owner isolation, exact unit contracts and conservative retention are covered by four new backend tests. An attempted shell expansion of parameterized test IDs failed collection; the final replay passes each full node ID as one subprocess argument. Failed logs are retained.

Actual screenshots were inspected for dashboard, chat/graph and handoff, including fresh handoff 320/768/1440 views. Mechanical automation submits only `AUTOMATED_TECHNICAL_TEST` records with unknown judgments. It is not independent user acceptance. No production password, reviewer account or login step was introduced.

## Real generation and comparison evidence

All six native arms remain available: lexical, semantic, hybrid, Graph Traversal, SQL relation selection and local graph-assisted RAG. The seventh experimental configuration is the same graph-assisted retriever without supplemental graph context. See [the existing comparison audit](V3_SCIENTIFIC_EVALUATION.md) for unequal information/candidate budgets, structured-role fallback and source-bundle restrictions. Native system rankings and causal algorithm comparisons must not be mixed.

Existing Qwen3:0.6b Q4_K_M executes locally via Ollama 0.13.5. Tag digest `7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435`; temperature 0, seed 42, output cap 256. The existing qualified generation code/manifest remains unchanged; its mechanical qualification is not independent semantic evaluation. Existing ONNX dense index/model are reused without rebuild.

The new stratified pilot ran **28 tasks × seven configurations × one repetition = 196 attempts**, 185.860 s wall time, **37 controlled generation/verification errors**, no escaped adapter exceptions. States: 132 INSUFFICIENT_EVIDENCE, 27 PARTIAL, 37 ERROR. A missing answer is not known correct abstention. Sampled sum-RSS peak across harness/Ollama process trees was 1,129,021,440 bytes over 823 samples; shared pages can double count, short peaks can be missed and Metal physical usage is excluded. This is not complete system peak RAM.

All 28 context pairs had identical normalized ranked units but **zero graph contexts reached the generator**. Supplemental graph utility on this pilot is **NOT_EVALUATED**, not zero benefit. Separately, the graph-seeded diagnostic completed 42 attempts, four controlled errors, with actual graph-context exposure in **2/6 pairs**. It proves a working graph-to-generator path under selected conditions, not graph benefit: its graph-covered selection is deliberately biased. No graph superiority, population timing rank or confidence interval is asserted. The native systems differ in effective information, source admission and work/context budget. No independent qrels or claim labels were imported.

## Human handoff

The pilot is selected deterministically from the existing 96 source-linked candidates with seed 42018: four each fact/actor/numeric/temporal, three each multi-document/comparison/conflict-search/insufficient-evidence probe. All 28 selected candidates passed technical original-version/passage binding; zero technical exclusions. They span 64 original versions. Suitability, authority, temporal compatibility, genuine conflict and unanswerability still require people. The inherited `requested=96` metadata describes the parent request; the pilot task list and explicit quotas contain 28. No frozen artifact was rewritten to change it.

Exact duplicate system outputs are deduplicated for review, producing 98 review outputs across 28 tasks, including errors/absence states and 24 claim instances. No human review-time estimate or completed-annotation count is fabricated. Claim, citation-pair and aspect denominators remain distinct. The anonymous proposal view extends the existing append-only local adapter; independent identity/adjudication remains the existing ReviewProtocol gate, not a newly invented gold mechanism.

Use [the human protocol](../paper/HUMAN_REVIEW_PROTOCOL.md#v3-stratified-pilot-local-handoff) for personal original inspection, independent reference writing before revealing methods' outputs, exact evidence selection, claim/citation/aspect judgments and separate second annotation. A/B slots are UI separation only: two browser profiles are not proof of two independent people. Exports remain `human_gold=false`, `SCIENTIFIC_REVIEW_REQUIRED`; import cannot promote them to ground truth.

## Run and reproduce locally

The owner configuration and original data remain private and already configured. Start from this checkout:

```sh
.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json
```

Open **http://127.0.0.1:8828**. No login or API key. `Experimente` opens the hash-bound earlier 96-candidate report; `Human-Pilot öffnen` opens the bound 28-task packet. The configured pilot report and dashboard report each need their explicit raw-byte SHA256. Missing/stale bindings fail closed. The server is left running locally for inspection.

Try “Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?”, inspect its original, ask “Welche wurden bereits umgesetzt?”, compare methods, then open Graph and its evidence. Inspect Visualizations: the tested real source set has no admitted numeric chart rows, so no invented chart is drawn. Reviewers use separate profiles at `/human-review?slot=A` and `?slot=B`; write their own references before outputs. Export regularly; anonymous sessions expire after 24 hours. Resume by importing one's own export in a new isolated session; imports remain unverified proposals.

Reproduction commands (fresh output paths required):

```sh
# Exact public node IDs, including spaces in parametrizations:
.venv/bin/python -c 'import pathlib,subprocess; raise SystemExit(subprocess.call([".venv/bin/python","-m","pytest",*pathlib.Path("tests/public-tests.txt").read_text().splitlines(),"-ra"]))'
# Full historical tests: explicit private owner input root; no private outputs in Git:
.venv/bin/python -m scripts.qa.run_owner_suite --input-root ../Klima_GraphRAG --output generated/owner-suite-new
.venv/bin/python -m research.conversation_evaluation.handoff --config generated/local-workbench-v3.json --benchmark generated/v3-scientific-benchmark-01.json --output generated/human-pilot-new.json
.venv/bin/python -m research.conversation_evaluation.runner --config generated/local-workbench-v3.json --benchmark generated/human-pilot-new.json --answer-config generated/v3-qualification-04/answer-config.json --output generated/pilot-run-new --limit 28 --repeats 1
.venv/bin/python scripts/qa/conversation_evaluation_browser.py --output generated/dashboard-check-new
.venv/bin/python scripts/qa/human_handoff_browser.py --output generated/human-browser-new
.venv/bin/python scripts/qa/real_workbench_browser.py --base http://127.0.0.1:8828 --output generated/journey-check-new
.venv/bin/python scripts/qa/conversation_v3_zoom.py --output generated/zoom-check-new
```

The full owner wrapper requires a 256-MiB input ceiling plus bounded staging allowance and the unchanged reserve. Its output contains private historical input manifests; never publish it. Check available storage before each experiment. The browser/handoff configuration must bind the selected report; selecting a new file on disk does not silently change the live report.

## Remaining human-only decisions

Two genuinely independent people must inspect originals, screen suitability/authority/scope, write reference answers, define evidence/aspect/citation universes and record explicit uncertainty. Then adjudicate disagreement and bind a versioned export through the established independent ReviewProtocol before admitting quality references. Freeze connected source-family/municipality clusters, exposed dataset status and separate native/causal study budgets prospectively. No current task is an independent held-out benchmark. Actual user acceptance and any external data/release permission remain owner gates. The current technical result is ready for that handoff; the municipal answer-quality release is not approved.
