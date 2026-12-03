# Review codebook and sampling protocol (v1, 2026-11-19)

Status: **PREPARED, NOT EXECUTED.** No human labels exist. Nothing in this repository may be
represented as reviewed until two independent reviewers have submitted judgements via `/review`.

## 1. Roles and independence

| Role | Can see | Can do |
|---|---|---|
| `reviewer` (2 per object) | object, original source, own history only | save a draft (Ctrl+S, resumable), submit once (Ctrl+Enter), decide with keys 1–6, move with Alt+N/Alt+P |
| `adjudicator` | both submitted judgements, only for objects in `CONFLICT` | adjudicate with a written rationale |
| `admin` | assignments, queue state | import packages, assign, export. Cannot judge |

Both reviewers are blind to each other until both have submitted. A submitted judgement is
immutable (event log with hashes). Model judgements (automatic checks, generation receipts) appear
as *system information* and are never pre-filled as decisions.

## 2. Decision codes (one per object)

| Code | Key | Use when |
|---|---|---|
| `SUPPORTED` | 1 | The quoted source passage fully supports the claim or relation as stated (subject, predicate, object, time, modality). |
| `PARTIALLY_SUPPORTED` | 2 | The core is supported, but one element (e.g. date precision, actor) is not stated or is stated more weakly. Name the element in *corrections*. |
| `UNSUPPORTED` | 3 | The passage does not say this. Includes paraphrases that change modality (*planned* → *completed*). |
| `CONTRADICTED` | 4 | The passage, or another passage of the same source, states the opposite. |
| `AMBIGUOUS` | 5 | The passage allows several readings; record them in the comment. |
| `INSUFFICIENT_EVIDENCE` | 6 | The excerpt is too short or damaged to decide. The original document must be opened first. |
| `WRONG_MUNICIPALITY` | – | Correct statement, but about another municipality or the district. |
| `WRONG_TEMPORAL_SCOPE` | – | Correct statement, but the time reference is wrong or outdated (e.g. a 2023 plan answered as the current status). |
| `EXTRACTION_ERROR` | – | Text corruption, wrong passage boundaries, OCR or parsing defects. |
| `NEEDS_FURTHER_REVIEW` | – | Domain or legal question beyond the reviewer's competence. Goes to adjudication. |

Modality ladder (do not collapse levels): *erwähnt* < *geplant/beabsichtigt* < *beschlossen
(zu erstellen)* < *beauftragt* < *begonnen* < *Entwurf veröffentlicht* < *beschlossen (Plan)*
< *abgeschlossen/umgesetzt*. KWW status categories are external aggregates. They are never
evidence of a municipal decision.

## 3. Claim metrics (answer claims only, true/false/empty)

`supported`, `citation_correct` (the cited passage is the one that supports it), `scope_correct`
(municipality and topic), `temporal_valid`, `hallucinated` (content not in any supplied
evidence). An empty value means "not judged" and never counts as false.

A generated claim bound by `SUPPLIED_WHOLE_SPAN` only means that the cited sentence was the
evidence supplied for this claim. The reviewer must judge separately whether the sentence
logically supports the claim (`supported`). Automatic binding is no evidence of entailment.

## 4. Missing relations (recall probes)

Objects whose key starts with `relation-recall:` show a passage and the candidate relations
extracted from it. Judge each candidate. Then enter **every relation stated in the passage
but missing from the candidates** as a correction with key `missing_relations` and value
`subject | predicate | object | time` (one per line). Only the listed predicates are allowed.
An empty `missing_relations` field together with a submitted decision means "none missing".

## 5. Sampling (package v2, `generated/claude-review-package-v2`)

* Snapshot `d23b38c6`, seed `klima-review-v2` (deterministic; regeneration with
  `scripts/research/review_packages_v2.py` gives identical keys).
* 28 answer-evidence cases from real E2E turns, and 60 relation cases (46 of them recall probes on
  passages with and without extracted candidates). Selection is by seeded SHA-256 order. It is
  **not stratified** by Regierungsbezirk or source type: it is a pilot sample for workflow and
  codebook calibration, not a representative estimate. All objects have the split
  `human_annotation_candidate`. A stratified evaluation sample with holdouts is a separate step
  after the pilot and before any published metric.
* Test fixtures for UI and workflow trials (Section 6) are created only in a separate state
  directory. Their keys start with `TEST-FIXTURE-`, and they can never be exported as gold.

## 6. Agreement and export

Cohen's κ on paired decisions overall and per object kind (`/api/review-protocol/agreement`).
κ is reported with n, and no threshold claims are made below n = 30 pairs. Gold export only contains
objects with consensus or a reasoned adjudication. It binds the snapshot, the object hashes and the review
event hashes, and it is versioned (never overwritten).
