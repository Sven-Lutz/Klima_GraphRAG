# Architecture qualification — 2026-11-30 (snapshot fa318438, technical receipts)

Command: `./klima qualify generated/mission-20261130/qualification-fa318438`
(`scripts/research/architecture_qualification.py`, commit `9dee4dd`). Isolated conversations,
extractive mode, top-k 8. Positive controls: 2 from the graph arm's own relation store
(`relations02`) + 12 from the rule-based heat-planning candidate graph (`pilot-03`); each
names a passage that provably exists in the corpus. Negative controls: unknown place,
out-of-scope question. A hit means the expected unit appears in the returned trace/claims; it is
a reachability check, not a relevance or correctness label.

| Arm (requested) | Verdict | Positive hits | Fallbacks | Notes |
|---|---|---|---|---|
| BM25 (`lexical`) | QUALIFIED | 7/14 | 0 | |
| Dense (`semantic`) | QUALIFIED | 9/14 | 0 | |
| Hybrid (`hybrid`) | QUALIFIED | 12/14 | 0 | |
| Native graph (`graph`) | FALLS_BACK | 12/14 end to end; **2/2 strict** on its own store, 0/12 on pilot-03 controls without fallback | 12/16 | Hits on pilot-03 controls come from the hybrid fallback |
| GraphRAG (`graphrag`) | NO_EVIDENCE | 0/14 | — | HTTP 422 on all 16: disabled when service-level answer generation is off ("keine qualifizierte Gesamtpipeline") |
| Structured SQL (`sql`) | NO_EVIDENCE | 0/14 (0/2 on its own store) | 0 | runs, returns nothing |
| Auto product (`chat_mode=auto`) | FALLS_BACK (1) | 11/14 | 1 | effective methods graph, semantic |

No arm returned evidence for the unknown-place control.

## Diagnosis

`graph`, `graphrag` and `sql` all select from `relations02` (35 sources, 124 entities, 108
relations, built 2026-11-08 for the 28-task relational pilot) through
`Workspace.relation_retrieval`, a question-pattern planner whose predicate families were written
for that pilot. Against a corpus of 186,503 units (4,845 versions) this representation is
empty for almost every question, so:

* the native graph arm is, end to end, the hybrid arm;
* `sql` is not a SQL query over structured municipal data but the same pilot relation selection;
  the only structured municipal dataset in production is the KWW status table (secondary source),
  reached through the auto router's area analytics, not through `mode=sql`;
* GraphRAG cannot be executed through the chat API at all.

**Consequence:** the historical arch-01…04 graph results and H5 context rows measure fallback
behaviour, not graph reasoning. They must not be reported as graph results (unchanged historical
files; this note supersedes their interpretation).

## Decision (development)

1. Build a corpus-scale, evidence-bound candidate graph on the new snapshot with the existing
   deterministic extractor generalised from heat planning to the ten coverage topics (reusing
   `research/bavaria/topic_coverage.TOPICS`, no new vocabulary), nodes Municipality / Organisation
   / Topic / Document, every edge quoting one verbatim sentence with unit provenance.
2. Native graph retrieval = entity-anchored traversal (municipality → organisation →
   other municipalities, ≤ 2 hops) returning the edges' evidence units; fallback stays explicit.
3. GraphRAG = the same traversal evidence given to the chat generator; qualified only after (2).
4. `sql` = deterministic queries over structured tables (KWW status, extracted status edges);
   questions it cannot express return an explicit unsupported state, never another method.
5. Re-run this qualification on the new snapshot; only qualified arms enter the paired
   architecture comparison (`./klima arch`), with strict (no-fallback) and end-to-end figures
   reported separately.

## Update — snapshot 47eddfee with the corpus-scale topic graph (same day)

Graph store `topic-graph-47eddfee` (`topic-graph-rules-v1`, 371,850 units scanned in 34 s, 74 MB RSS):
3,196 edges (COMMISSIONED 166, PREPARES_OR_PARTNERS 264, HEAT_PLAN_STATUS 659, MENTIONED_WITH 2,107),
1,069 organisations, 571 municipalities; 194 edges flagged as template text. Config keys
`graph_store`/`graph_store_sha256`/`graph_backend=native`.

Qualification (`generated/mission-20261130/qualification-47eddfee-graph-r2`, auto re-run `-auto-r3`):

| Arm | heat-planning controls (pilot-03) | relations02 | shared-organisation 2-hop controls |
|---|---|---|---|
| BM25 | 4/8 | 1/2 | 0/7 |
| Dense | 6/8 | 1/2 | 0/7 |
| Hybrid | 6/8 | 2/2 | 0/7 |
| Native graph | 7/8, no fallback | 2/2 (1 fallback) | 4/7, no fallback |
| GraphRAG (with generator) | 7/8 | 1/2 | 4/7 |
| SQL | 7/8 | 0/2 | 0/7 |
| Auto (router v2.3) | 6/8 | 2/2 (1 fallback) | 4/7 (was 0/7 with v2.2) |

**Circularity caveat:** the shared-organisation controls are derived from the same topic graph the
graph arms traverse. They show that the 2-hop capability executes and that non-graph retrieval does
not structurally return the other municipalities' evidence; they are NOT evidence for H5. H5 needs
independently labelled relation tasks (Review Studio, relation review mode).

Fixes made: GraphRAG is run with the generator (it is graph retrieval + generation by definition);
relational questions that name an anchor place no longer trigger a place clarification;
intent router v2.3 routes shared-entity relations to the graph.

Per-architecture reports on current data (dev31, 8 arms, strict and end-to-end):
`docs/research/architecture-reports/dev31-47eddfee/INDEX.md`. Native graph: 26/31 with evidence end to
end but only 9/31 strictly without fallback — most dev31 questions are not relational.

## Update — snapshot aa19ea51 (wave 3 integrated, 2026-12-01)

Snapshot `wave3-20261201` (`bavaria-workspace-sha256:aa19ea51…`, 581,063 units; child of 47eddfee +
merged wave-3 ledger), topic graph `topic-graph-aa19ea51`. Command:
`./klima qualify generated/mission-20261130/qualification-aa19ea51 --topic-graph <topic-graph-47eddfee.sqlite>`
(relational controls drawn from the 47eddfee graph so the control set stays comparable; the
runtime traverses the new graph). 12 pilot-03 controls now resolve in the corpus (8 on 47eddfee),
so the per-family figures below are not paired with the earlier table.

| Arm | pilot-03 heat planning | relations02 | shared-organisation 2-hop | single verdict (mixed families) |
|---|---|---|---|---|
| BM25 | 6/12 | 1/2 | 0/7 | NOT_QUALIFIED (7/21) |
| Dense | 8/12 | 1/2 | 0/7 | NOT_QUALIFIED (9/21) |
| Hybrid | 10/12 | 2/2 | 0/7 | QUALIFIED (12/21) |
| Native graph | 11/12, no fallback | 2/2 (1 fallback) | 4/7, no fallback | FALLS_BACK (1) |
| GraphRAG (generator) | 11/12 | 1/2 (1 fallback) | 4/7 | FALLS_BACK (1) |
| SQL | 10/12 | 0/2 | 0/7 | NOT_QUALIFIED (10/21) |
| Auto (router v2.3) | 9/12 | 2/2 (1 fallback) | 4/7 | FALLS_BACK (1) |

No arm returned evidence for the unknown-place control; 0 HTTP errors.

**Reading.** The single verdict uses one hit-rate threshold over control families that BM25,
dense and SQL cannot structurally reach (2-hop shared-organisation relations); their NOT_QUALIFIED
here is a denominator effect of adding those controls, not a regression — on the retrieval
families they reach the passage as often as or more often than before. Per owner correction (no
hard thresholds) the per-family figures (`hits_by_origin` in `VERDICTS.json`, added to the script)
are the reported result; the single verdict is kept unchanged as a receipt. The only fallbacks are
on one relations02 control (graph → hybrid), reported as fallback, never as graph success.
The circularity caveat for the shared-organisation controls applies unchanged.
