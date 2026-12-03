# V3 local acceptance packet — 2026-11-17

Engineering code: `00144a9c88eceee20876504ee2f8f1c5b274ca5e`. Reproduced public source snapshot: `b164a2940729715cc5d848e7f6c878cd84cb2861`. This packet records technical observations; independent answer quality is NOT_EVALUATED.

| Area | Actual status |
|---|---|
| ENGINEERING | Integrated local pipeline runs; public suite 641 PASS, 6 SKIP |
| ANSWER QUALITY | Local Qwen3 0.6B generates evidence-bound partial answers; known failures retained; independent quality NOT_EVALUATED |
| UX | Real and synthetic Chrome journeys pass; six widths checked; actual Chrome 200% zoom checked; independent user acceptance not established |
| CORPUS INTEGRATION | Existing real private snapshot reused read-only; nine inventoried input hashes unchanged |
| REVIEW WORKFLOW | Local versioned drafts/export; no mandatory login; zero human labels created by browser runs |
| HUMAN GOLD | NOT_ESTABLISHED by this intervention |
| REPRODUCIBILITY | Fresh checkout + fresh Python 3.11 venv reproduced public suite, pinned dependencies, inventory, Ruff, compile and dossier checks |
| EXTERNAL PREVIEW | NOT_DEPLOYED; no new public PR/push performed |
| PAPER READINESS | Technical intervention documented; independent validation/confirmatory study remain open |

## Run and inspect

The application is running locally at http://127.0.0.1:8828. From the configured repository root, its tested start command is:

```sh
.venv/bin/python -m scripts.research.start_v3
```

Use the existing `.venv`, `generated/local-workbench-v3.json`, isolated `generated/v3-models` and `generated/v3-qualification-04/answer-config.json`. No API key or login is needed. These private runtime artifacts are intentionally ignored. Startup checks the unchanged resource reserve, corpus/index identities and model qualification. It never rebuilds, downloads, replaces a database or kills an existing server.

Ask “Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?”, choose local graph-assisted RAG, inspect the inline original, then ask “Welche wurden bereits umgesetzt?”. Evidence gaps must remain gaps. Switch among BM25, Dense, Hybrid, Graph Traversal, SQL and local graph-assisted RAG; Compare runs native systems on the same snapshot and exports actual methods/configuration/timings. An arm may return a controlled ERROR or partial answer. There is no winner/accuracy/confidence ranking.

Open Korpusgraph, search Nennslingen, select depth 2, load, inspect original evidence and export JSON/PNG. The sidecar has 124 entities and 108 provisional relations; the tested neighborhood had seven edges. These are inventory counts, not completeness. On mobile, graph labels require zoom; a horizontally scrollable table supplies the same evidence. The visualization journey found no compatible numeric rows and correctly refused a chart. This is not a successful numeric time-series test. Open Validation after a chat answer to create local single-reviewer notes; these are never independent adjudicated gold.

## Actual QA and limitations

Public suite in the working environment: 641 passed, six skipped in 23.81 seconds. Fresh public checkout `b164a29`: 641 passed, six skipped in 19.09 seconds. Skips: one absent archived D053 body and five Neo4j live cases (service not enabled). Fresh environment emitted one Starlette/httpx deprecation warning. The first argument-file attempt failed collection due to a blank line; the fixed explicit list was replayed successfully. No failing assertions were weakened.

Ruff, compileall, all 532 public payload hashes, aggregate arithmetic and paper provenance checks passed in the fresh environment. V2 claim/artifact rows now resolve their original commit bytes. Historical RQ/H/T contracts and experiments were preserved. The new generation qualification is code/digest-bound and synthetic/mechanical only (nine accepted outputs of ten attempts); it is not a municipal benchmark.

Actual browser outputs remain private under `generated/v3-browser-01`, `generated/v3-browser-02`, `generated/v3-full-journey-01`, `generated/v3-synthetic-workbench-browser` `generated/v3-synthetic-conversation-browser`, `generated/v3-synthetic-v2-browser` and `generated/v3-native-zoom-02`. Screenshots of desktop and mobile corpus graphs were visually inspected; the table-width correction was replayed and inspected. These files must not be uploaded. Automated journeys created no human judgments. The complete real journey tested comparison/export, original inspection, follow-up, graph evidence, no-chart handling, local draft/export and reload. The separate synthetic workbench journey tested automatic expiry recovery at six widths.

The resource incident and actor-confusion regression are documented in [CONVERSATIONAL_V3.md](CONVERSATIONAL_V3.md). The 0.6B model is limited; structural citation/span/number checks and provisional role matching do not establish semantic truth or complete scope coverage. Community/global GraphRAG, independent human quality, actual user acceptance, external deployment and real-data redistribution are not claimed. No real corpus reprocessing/rebuild was executed. A safe versioned incremental synthetic round-trip was tested. No general GraphRAG superiority follows from these observations.

## Owner acceptance

Acceptance requires a real person to try the above journey, assess usefulness and source support, and separately authorize any external preview or redistribution. A scientific quality study additionally requires its own frozen reference/cluster/exposure protocol and genuinely independent annotation. This packet does not manufacture either approval.

Actual Chrome 200% zoom was subsequently checked in a disposable profile on Chat, Korpusgraph and Validation: CSS viewport width 1280→640 and devicePixelRatio 1→2, no horizontal page overflow, 15 keyboard focus steps per view. The Senden button was scrolled into view and asserted fully visible; its screenshot was inspected. This is actual browser zoom, not CSS scaling or viewport equivalence. Reproduce with `.venv/bin/python scripts/qa/conversation_v3_zoom.py --output generated/v3-zoom-new`. Existing V1 and V2 browser suites also passed on isolated synthetic fixtures, including stale-original response protection, deleted-chat graph clearing, chart/export, review isolation, XSS and six viewport widths.
