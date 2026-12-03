# Leakage risks and evaluation boundaries (2026-11-20)

Status: methodological register. Quality rankings remain `NOT_EVALUATED` until independent
human references exist (`docs/research/REVIEW_CODEBOOK_20261119.md`).

## 1. Sources that must not become ground truth for themselves

| Source / artefact | In product path | Leakage risk | Rule |
|---|---|---|---|
| KWW status dataset (Oct 2026) | yes, `EXTERNAL_STATUS` block, area analytics, network edges | Status questions answered from KWW would be "confirmed" by KWW-derived labels | KWW never serves as a label for status or deadline questions. A reviewer must judge against primary municipal sources. External-status turns are excluded from status-accuracy metrics |
| Landtag Drs. 19/9659 | yes, `OFFICIAL_LEGAL_CONTEXT` (deadline computation) | Computed deadlines would match a key derived from the same rule | Deadlines are `COMPUTED`. They test arithmetic and routing only, never municipal compliance |
| Candidate graph pilot-03 (rules v3) | yes, `graph_native` route | Relation-recall probes built from the same extractor would overestimate recall | Recall probes include passages **without** candidates (package v2). Missing relations are entered by reviewers, not derived from the extractor |
| Review package v2 answer cases | from E2E turns of snapshot d23b38c6 | Prompt or route tuning on these turns contaminates them | Package v2 is a calibration pilot. Final metrics need a fresh stratified sample with holdout (registered in `HOLDOUT_REGISTRATION_20261118.json` style) drawn **after** tuning stops |
| E2E scenario set (36 scenarios) | development and regression | Tuned against, so not an evaluation set | Technical regression only, never a quality metric |
| Budget/prompt studies (24 real turns, ext-08) | prompt selection v2 → v3-facts | Selection on these turns | Acceptance numbers are development measurements, not generalisation estimates |

## 2. Arm separation in the architecture comparison

* Arms B–F run with `chat_mode=research` and the frozen **0.6B** research generator
  (`conversation_generation.py`, hash-bound to its own qualification). The 4B product prompt
  `assistant-grounded-v3-facts` and the `graph_native` product route apply only to
  `chat_mode=auto`. They do not change any arm.
* Arm E (`graph`) uses the frozen workspace relation store (`relations.sqlite` of the snapshot),
  not the product candidate graph pilot-03. With `graph_fallback=True` it falls back to hybrid when
  no relation matches. Runs `claude-arch-01..03` under-reported this fallback: the detector did
  not recognise `{"fallback": {"from_method": "graph"}}`. Fixed 2026-11-20. Re-run
  results supersede the E/F fallback counts of arch-01..03.
* A native graph result and a hybrid fallback are reported separately. A fallback answer must never be
  counted as a GraphRAG retrieval success.
* Verbatim fallbacks (`INTEGRITY_REJECTED_VERBATIM_SHOWN`, `MODEL_ANSWER_REJECTED_*`,
  `MODEL_TIMEOUT_*`) are counted per arm as non-generative outcomes and never as generated answers.

## 3. What the automatic checks do and do not establish

| Dimension | Automatic evidence | Not established |
|---|---|---|
| Technical execution | HTTP status, latency, resource receipts | — |
| Retrieval | anchors, snapshot, hash round-trip | relevance and completeness |
| Generation | parse, span binding, number/unit/modality/role checks | entailment |
| Source support | exact quote or supplied whole sentence (`quote_bindings`) | that the sentence logically supports the claim |
| Time interpretation | dates in answers exist in sources or provenance blocks | correct temporal reasoning |
| Scientific quality | none | everything: `NOT_EVALUATED` |
