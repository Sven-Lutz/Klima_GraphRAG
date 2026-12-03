# Prototype status 2026-11-20

**Release status: `PROTOTYPE_TECHNICAL_ACCEPTANCE_READY` with `SCIENTIFIC_VALIDATION_PENDING` and
`HUMAN_ACCEPTANCE_PENDING`.** Technical acceptance does not establish scientific answer quality.
All quality rankings remain `NOT_EVALUATED` (no independent human references).

Local commits since `cf02250` (not pushed): `cc3a80e`, `6914dcd`, `d3eaaa9`, `5bc05d0`, `9740581`,
`05d3f14`, plus this report.

## 1. Real 4B conversation (final run `generated/claude-e2e-4b-11-final`, final code)

* 39/39 scenarios, 67/67 turns. Snapshot `fa318438`, same snapshot across modes. Server p50 6.3 s,
  p95 15.8 s, max 22.1 s. Previous runs: p95 20.7 s, and an intermittent 504 at 45 s in run 4b-07
  that did not reproduce.
* 26 turns used 4B synthesis. 12 were accepted as generated answers; 14 were shown verbatim with a
  classified reason:

| Reason (classified per turn) | Turns | Assessment |
|---|---:|---|
| Status overclaim ("abgeschlossen" without source support) | 5 | correct rejection |
| Claim content not covered by its bound span (new gate) | 4 | correct rejection of unsupported claims |
| Question echo (model repeats the question) | 3 | model limitation |
| No substantive source overlap | 1 | correct rejection |
| Incomplete actor on a who-question | 1 | model limitation |
| Timeout / byte budget / JSON / number / time | 0 | — |

* Trace analysis of the 7 earlier source-check failures (run 4b-07): 3 question echo, 2 incomplete
  actor (role verification), 2 placeholder/unsupported. None involved changed numbers, time or JSON.
* `SUPPLIED_WHOLE_SPAN` review: in run 4b-09 one of 5 such bindings accepted a false claim
  ("…bis spätestens 11 vorlegen", bound to a PDF link line), and exact quotes also let weak claims
  through. New 4B-only gate `claim-span-coverage-v1`: at least 60 % of a claim's content words
  (place names excluded) must occur in its span. It is stricter than before and loosens no gate.
  Entailment is still not established.
* Prompt `assistant-grounded-v3-facts`: deterministic SOURCE_FACTS (actors, dates, numbers,
  modality per source ID) after the unchanged evidence. Study on 24 real turns: 18/24 accepted, p95
  12.9 s. Variant v3.1 (explicit rule on the word "abgeschlossen") was worse (16/24) and is not used.
  Requalification `master-4b-research-qualification-06`: 9/10.
* Rejections are diagnosable: `diagnostics.generation_rejection` (category + rule, no raw text),
  and raw traces only with explicit opt-in (`--diagnostic-capture`).

## 2. Bavaria data and evidence classes

* 2,056/2,056 municipalities addressable (AGS). KWW status is available for all 2,056 as a separate
  `EXTERNAL_STATUS` class with dataset date, definitions caveat and terms
  (`LOCAL_RESEARCH_ONLY`). It is never relabelled as a municipal decision. New scenario S33: a
  municipality without its own documents gets a labelled KWW status plus a transparent gap
  explanation.
* Coverage on snapshot `fa318438`: L5 own topic passages 598, L4 indexed without topic passage
  1,253, L3 archived but not indexed 11 (previously 14), L2 mentions only 127, L1 no document 67.
* Offline re-parse of the 64 archived documents without text: 10 HTML recovered (494 units;
  Freyung, Schwaig, Samerberg). 21 HTML and 33 PDFs remain empty, presumably scans without a text
  layer (no OCR available).
* Energie-Atlas Bayern: the catalogue entry is still unreachable (connection reset), so the source
  stays BLOCKED.

## 3. Native GraphRAG

* Candidate graph `pilot-03` (rules v3, deterministic, all 855 topical documents): 688 source-bound
  relations from 321 sources, 264 municipalities, 44 organisations. All are CANDIDATE or
  AUTOMATICALLY_CHECKED; none are human-verified.
* Deterministic alias linking (legal form, token subset, acronym, with recorded basis). IfE
  appeared under 5 spellings and now resolves to 1 organisation (88 municipalities, 96 sources).
* Product route `graph_native`, answered without a model:
  * organisations serving several municipalities
  * municipalities sharing an organisation
  * changes in documented responsibility over time
  * relations confirmed by several sources
  
  Every edge carries a relation ID, source hash, quote and status. "Decisions for a project" has
  no project entities, so no native answer is improvised.
* Without a native hit the answer is a recorded hybrid fallback, answered **extractively**, so
  the model cannot adopt the question's premise (as happened in S36).
* Research arm E (`graph`, frozen `relations.sqlite`): only 1/12 native hits and 11/12 hybrid
  fallbacks. Runs arch-01..03 reported this as 0 (detector bug, fixed). Arm F: 12/12 without
  evidence.

## 4. Visual analytics (`generated/claude-browser-e2e-05`)

* Desktop 1440 px and mobile 390 px, in real Chrome:
  * 0 page errors, 0 console errors, 0 CSP violations, 0 HTTP ≥ 400, no horizontal overflow.
* Flows covered:
  * five-municipality comparison → "Entwicklung seit 2023" (timeline across all 5)
  * map of the selection → district map → regional aggregation
  * organisation network
  * evidence dialog, feedback saved, coverage page
* Interactions: table view opens; clicking a map point shows AGS, district, KWW status and own
  coverage.
* Fixed:
  * Cytoscape's injected `<style>` (CSP stays `style-src 'self'`)
  * the coverage 404 (missing snapshot artefacts)
  * a named district was rendering the parent comparison
  * network view mixed in AGS structure edges without a passage, and matched names by substring
* Limitation: the map shows points without municipality boundaries. VG250 would need a download
  approval.

## 5. Temporal analysis

* 641 event candidates in 278 municipalities (unreviewed). Timelines for single municipalities
  and selections, with "since", "between" and "as of" date filters. Event time, granularity,
  modality and acquisition time are kept separate. Publication time is not available.

## 6. Validation workbench (`/review`, preview service)

* Guided run with synthetic identities and fixtures in an isolated state directory: 9/9 checks.
  * blind double review, draft and resume
  * locked verdicts, adjudication with rationale
  * IAA, versioned export with `synthetic_fixture` marker
  * 320 px, 200 % zoom, keyboard focus, accessible names
* Fixed: originals could not be opened after the migration (relocation map).
* Review package v2 (88 objects) imports. Codebook and sampling limits are documented
  (`docs/research/REVIEW_CODEBOOK_20261119.md`). The sample is not stratified: it is a pilot
  calibration set. No human judgements exist.

## 7. Architecture comparison (`generated/claude-arch-04`, snapshot d23b38c6, 0.6B, smoke set n = 12)

| Arm | with evidence | verbatim instead of generation | fallback | p50 ms |
|---|---:|---:|---:|---:|
| A llm_only | 0 (by design) | – | – | 5914 |
| B bm25 | 9 | 7 | 0 | 6083 |
| C dense | 7 | 5 | 0 | 6066 |
| D hybrid | 8 | 7 | 0 | 9309 |
| E graph_native | 8 | 7 | **11** | 8453 |
| F graphrag | 0 | 0 | 0 | 852 |

Technical execution only: development smoke set, no holdout, no labels, quality `NOT_EVALUATED`.
The 0.6B generator rarely produces an accepted generation. Leakage risks (KWW, Landtag,
pilot-03, E2E and study sets) are documented in `docs/research/LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md`.

## 8. Refresh, snapshots, rollback

* Pipeline: offline re-parse ledger → `build_snapshot.py` → `publish_derived.py` (coverage and
  temporal) → own state directory → `./klima use`.
* Snapshot `fa318438` (parent `d23b38c6` unchanged). Switching in both directions takes ~10 s and is
  verified at content level: the same question gives evidence on `fa318438` and none on `d23b38c6`.
* Product: `generated/local-workbench-reparse-20261120.json`. Research runs:
  `generated/local-workbench-q4-20261119.json` (d23b38c6).

## 9. Tests

* Owner suite: 868 passed, 6 skipped (Neo4j live and optional archive body).
* Full `pytest` without staged private inputs: 41 failures/errors, all `FileNotFoundError` on
  private frozen inputs (independent review packet, graph-release freeze, minimal-external
  candidates, e0a). These are classified, not code defects. The owner suite stages exactly these
  and passes.
* Mechanical 4B qualification 9/10. Resources during the studies: swap ≤ 4.4 GB, SSD ≥ 22 GB free,
  reserve gate unchanged.

## 10. Open blockers

1. Independent human validation: package and workbench are ready; no reviewers yet.
2. 4B model limits: question echo and incomplete actors in 4/26 synthesis turns; only 12/26
   synthesis turns are accepted as generated answers.
3. Native graph: research arm E/F still almost without native hits (frozen store). pilot-03
   is used in the product only, not yet as a separately registered research arm.
4. 54 archived documents without a text layer (OCR not available or not approved).
5. Energie-Atlas Bayern unreachable; VG250 boundaries not approved.
6. Map without boundary geometry; publication time of documents unknown.
