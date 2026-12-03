# Statistical analysis plan (SAP) — draft v1, 2026-11-25

**Status: DRAFT FOR OWNER/REVIEWER APPROVAL. Not registered, not frozen, and no confirmatory analysis has been executed.**

**Scope and authority.**

- **Binding sources.** `research/sprints/sprint-01/RESEARCH_QUESTIONS.md` (RQ1–RQ8, H1–H6, T1–T9 and estimand Δ) and `research/sprints/sprint-01/STUDY_PROTOCOL.md`.
- **This plan's role.** It operationalises them; it does not replace them.
- **Amendments.** Anything the protocol does not authorise (tests, multiplicity, margins) is marked **PROPOSED AMENDMENT** and indexed in `docs/research/PROSPECTIVE_AMENDMENTS.md`.
- **Experiment IDs.** They refer to `docs/paper/EXPERIMENT_REGISTRY.csv`.
- **Computation.** Every number in §6 comes from the deterministic helper `research/experiments/registry/sap.py` (`python -m research.experiments.registry.sap power`). Its tests are in `tests/test_experiment_registry.py`.

**Method references.** These are candidate keys from a concurrent, uncommitted `docs/paper/LITERATURE.bib` expansion, not verified by this author: `field2007clusterboot` and `cameron2015cluster` (cluster resampling and few-cluster inference), `smucker2007significance` and `dror2018hitchhiker` (IR/NLP significance testing), `card2020power` (power), `voorhees2000variations` (relevance-judgment variation), and `geifman2017selective` and `elyaniv2010selective` (selective prediction).

## 1. Design principles

1. **Paired, within-task contrasts.** Each method arm runs on the identical frozen task set, snapshot, permitted source IDs and budgets. Arm order is randomised per task, as in `research/conversation_evaluation/runner.py`. Repeated inference runs of one task are averaged before pairing. They are never extra observations.
2. **Estimand (protocol, verbatim).** "Δ as the municipality-macro mean of within-task score(A) minus score(B), separately within each task family". For error rates, A−B with lower being better. Implemented as `sap.macro_delta`. The macro unit is the item's municipality set, so a multi-municipality item forms its own joint unit and is also linked for clustering.
3. **Stage separation.** EXPLORATORY and DEVELOPMENT rows produce descriptions and design inputs, never confirmatory claims. CONFIRMATORY rows require all of the following:
   - independently adjudicated human labels;
   - a frozen split hash;
   - frozen endpoints and budgets.

   A run whose label origin is anything but `independent_human` is reported as `EXPLORATORY_ONLY_NON_INDEPENDENT_LABELS`. This is enforced in `sap.analyze`.
4. **No composite score.** Retrieval, extraction, generation, abstention and resources are reported separately (protocol).

## 2. Dependence structure and clustering

**Link keys.** Items are linked by any shared key of the following types:

- AGS (municipality);
- source/document family (original body hash and its revisions);
- duplicated source body;
- shared evidence unit or evidence chain;
- paraphrase family;
- parent question for follow-ups.

**Connected components.** These are computed by union-find (`sap.connected_components`). They are the resampling and randomisation unit and the split unit. A component never crosses development/test.

**Primary interval.** Whole-component percentile bootstrap of the macro Δ per family (`sap.cluster_bootstrap`), 4,000 resamples, seed 20261125. A component drawn twice counts twice.

**Primary test (PROPOSED AMENDMENT PA-05).** Cluster-level sign-flip randomisation test on component mean differences (`sap.sign_flip_test`). It is exact for K ≤ 16 and Monte Carlo (20,000 draws) above that. It is valid with few clusters but has a hard floor on attainable p: the minimum p is 2^−K one-sided.

| Requirement | Minimum independent components K |
|---|---|
| one-sided α = 0.05 | 5 |
| two-sided α = 0.05 | 6 |
| one-sided Holm worst case α = 0.05/6 | 7 |

The four E2 pilot municipalities give a minimum p of 0.0625. **No test on the four-municipality pilot can reach 0.05, whatever the effect.** This confirms the protocol's statement that the pilot is descriptive.

**Mixed models (sensitivity only).** A binary item outcome uses a logistic GLMM: arm fixed effect, random intercepts for component and for municipality nested in component, and a random arm slope by component if it converges. This is only fitted when K ≥ 30 components per family. Below that, variance components are unidentifiable in practice and the bootstrap/sign-flip results stand alone. No statistics library is installed in `.venv` (no scipy/statsmodels). Adding one is a dependency decision for the owner.

**Leave-one-cluster-out** (`sap.leave_one_cluster_out`) is reported for every primary estimate. A sign change under LOCO is reported as fragile.

## 3. Task-family stratification

- **Primary analyses run within task family T1–T9**, never pooled across families. Each H names its admissible families (§4).
- An item carries one primary family. Secondary tags are descriptive and never duplicate an observation.
- A cross-family summary, if reported, is the unweighted mean of family Δs. It is secondary and carries no test.
- Families with fewer than 5 components report estimates and intervals without a test.
- **Strata reported descriptively:**
  - municipality size class (< 2k, 2–5k, 5–20k, ≥ 20k);
  - source type (HTML/PDF);
  - coverage level (L1–L5 on `fa318438`);
  - exposure flag.

## 4. Prespecified outcomes per hypothesis and RQ

The "Primary (A vs B)" column restates the protocol's outcome. Its operational details are PA-03. The test applied in every confirmatory row is the one-sided component sign-flip test with Holm correction (PA-05).

| ID | Registry row | Families | Primary (A vs B) | Direction | Secondary (descriptive) |
|---|---|---|---|---|---|
| H1 | C-H1-RECALL | T1, T2 (paraphrase families) | evidence Recall@8. Two contrasts: hybrid−lexical and semantic−lexical, both in the Holm family | Δ > 0 | Precision@8 (k denominator) and precision among returned; MRR; returned count; latency |
| H2 | C-H2-SCOPE | T1, T2, T9 | wrong-scope error: share of top-8 units whose claim scope ≠ asked municipality/time | Δ < 0 | missed valid cross-jurisdiction evidence (PA-04b); Recall@8 |
| H3 | C-H3-CONV | field level within T1/T2 documents | original-supported field accuracy | Δ > 0 | order, number/unit/date fidelity; unrecoverable rate |
| H4 | C-H4-SQL | T2, T3 | numeric/temporal field accuracy (value, unit, reference period and municipality all correct) | Δ > 0 | completeness; correct unknown; extraction-error share |
| H5 | C-H5-BUNDLE | T5, T6 (genuine multi-source only) | complete valid evidence bundle (alternative sufficient bundles accepted) | Δ > 0 | relation correctness; unsupported-path rate; build cost |
| H6 | C-H6-ABST | T1–T6 answerable plus T8/T9 | unsupported-assertion rate over all tasks (abstained = 0 assertions) **and** answerable-case retention, jointly (§8) | Δ < 0 with retention reported | selective risk; false and correct abstention; clarification; error |
| RQ1 | C-RQ1-GAPS | n/a | share of independently specified evidence gaps closed (PA-06) | descriptive/directional | wrong-jurisdiction rate; attribution errors; cost per closed gap |
| RQ6 | C-RQ6-SYNTH | T3, T4, T7 | supported-claim completeness | descriptive | date/definition mixing; conflict disclosure; coverage overstatement |
| RQ7 | via C-H2, C-H6 | T7–T9 | correct abstention/partial behaviour with retention | — | — |
| RQ8 | C-RQ8-AMORT | arms of H1/H5 | amortised cost per supported outcome: (build + update + all queries including failed) / supported outcomes | descriptive | stage p50/p95, RAM, tokens, failed-run share |

**Counting rules, as in the protocol:**

- Empty retrieval with positive gold gives Recall = 0.
- Tasks with empty or incomplete positive reference sets have no recall.
- Negative tasks use abstention outcomes.
- ERROR and CLARIFICATION are never abstention.
- Unsupported metrics are null, not zero.

## 5. Effect sizes and confidence intervals

**Report for every contrast:**

- raw counts per arm and family;
- the macro Δ with its whole-component 95% percentile interval;
- the item-weighted Δ (sensitivity);
- for binary outcomes, discordant counts b and c with the exact McNemar p-value (secondary, ignores clustering);
- for continuous [0,1] outcomes, the paired standardised d_z with its interval (secondary).

**Interval conventions.** Single-proportion descriptives use Wilson intervals. Percentile intervals with K < 10 are flagged unstable; the sign-flip p and the LOCO range are then the main uncertainty statements. No national inference is drawn from Bavarian convenience samples.

## 6. Sample-size planning (planning scenarios, not estimates)

**Model.**

- Paired binary outcome: Connor/McNemar approximation, one-sided α, power 0.8.
- Clustering: design effect DEFF = 1 + (m−1)·ICC with m tasks per component.
- Small-sample correction: t(K−1)/z inflation, iterated.
- Floor: never below the sign-flip floor.

The discordance ψ is the share of pairs on which the arms disagree. The exposed REL03 report gives planning orientation only: 5/28 ≈ 0.18 for BM25-context versus graph, and ≥ 15/28 ≈ 0.54 for dense versus graph (`docs/research/artifacts/retrieval03-report.json`). These are provisional, exposed and incomplete references, not variance estimates.

**Required independent components K, for a binary task outcome.**

| Δ | ψ | α (one-sided) | Pairs if independent | K (m=4, ICC 0.05) | K (m=4, ICC 0.20) | K (m=8, ICC 0.20) |
|---|---|---|---|---|---|---|
| 0.05 | 0.15 | 0.05 | 369 | 108 | 150 | 113 |
| 0.10 | 0.20 | 0.05 | 122 | 37 | 51 | 39 |
| 0.10 | 0.20 | 0.0083 (Holm worst) | 207 | 63 | 86 | 65 |
| 0.10 | 0.40 | 0.05 | 246 | 73 | 100 | 76 |
| 0.15 | 0.25 | 0.05 | 67 | 21 | 29 | 22 |
| 0.20 | 0.30 | 0.05 | 45 | 15 | 20 | 15 |
| 0.20 | 0.50 | 0.0083 | 129 | 40 | 55 | 42 |

Tasks = K × m, and each task needs two independent annotators plus adjudication.

**Continuous Recall@k (paired d_z).**

| d_z | Independent pairs, α = 0.05 | Independent pairs, Holm |
|---|---|---|
| 0.20 | 155 | 262 |
| 0.35 | 51 | 86 |
| 0.50 | 25 | 42 |

With m = 4 and ICC = 0.2, d_z = 0.35 needs K = 22 (88 tasks) at α = 0.05, or K = 38 (152 tasks) under Holm.

**Minimum detectable Δ at the available cluster counts** (m = 4, ICC = 0.2, one-sided α = 0.05, power 0.8; "—" means no effect below ψ is detectable):

| Source of K | K | MDE (ψ = 0.2) | MDE (ψ = 0.4) |
|---|---|---|---|
| E2 pilot municipalities | 4 | — | — |
| IE01 documented components | 8 | — | 0.37 |
| REL03 dependency components (not established as independent) | 18 | 0.17 | 0.24 |
| 28-task packet (upper bound; true K ≤ 28) | 28 | 0.14 | 0.19 |
| plausible new test draw | 60 | 0.09 | 0.13 |
| plausible new test draw | 120 | 0.06 | 0.09 |

**Adaptive-acquisition development comparison** (n = 32 independent municipalities, m = 1):

- MDE ≈ 0.20 at ψ = 0.2 and ≈ 0.28 at ψ = 0.4.
- Exact McNemar: with c = 0, at least 5 discordant pairs are needed. With 8 discordant pairs, b ≥ 7 is needed.

**Supply of independent clusters.**

- The frame has 2,056 municipalities; 1,851 have text on `fa318438`, and L5 (own topic passage) has 598.
- After removing exposed municipalities (E2, review-protocol showcases, V3 pool, X/E/D sets, the depth pilot and the adaptive-dev sample), the remaining pool is expected to exceed the K values above. The exact unexposed count is NOT computed here; D-SPLIT-FREEZE must compute it. **Clusters are therefore probably not the binding constraint. Independent annotation labour and task feasibility are.**
- Example: one hypothesis at Δ = 0.10, ψ = 0.2, ICC = 0.2 under Holm needs 86 components × 4 = 344 tasks. Each task needs two first judgments plus adjudication.
- **Workload.** Reviewer minutes per task are NOT_KNOWN: `research/gold_studio/bavaria_study/analysis.py` reports `PENDING_REAL_HUMAN_CALIBRATION`. D-ANNOT-CALIB must measure them before any K is committed.

**Feasibility verdicts.**

- **H1, H2, H6:** plausible, using the T1/T2/T8/T9 supply on L5 municipalities.
- **H3, H4:** plausible at the field level. Clustering is by document family; fields within a document are highly correlated, so assume ICC ≥ 0.2.
- **H5: likely underpowered.**
  - No human-verified relation answer exists (graph v3 dev/val: 0 verified).
  - Temporal-conflict municipalities: 0.
  - The research graph arm returned 1/12 native hits.
  - Unless D-RQ3-REL-PRECISION and task screening yield at least 20 independent T5/T6 components, H5 is analysed descriptively and reported as underpowered. It is not tested.
- **RQ6 and RQ8:** descriptive estimands. Precision targets: a 95% half-width ≤ 0.10 needs about 97 independent items at p = 0.5 (normal approximation), before the design effect.

## 7. Multiplicity (PROPOSED AMENDMENT PA-05)

- **Holm family (one-sided, familywise α = 0.05):** the confirmatory primaries H1a (hybrid−lexical), H1b (semantic−lexical), H2, H3, H4, H5 and H6-unsupported. That is 7 tests if all are run.
- **H6 joint decision.** H6-retention is a co-primary *condition*, not a separate test (§8).
- **Untested families.** A family that is not run, or is downgraded to descriptive, leaves the Holm family.
- **Outside the family.** Secondary outcomes, strata, RQ1/RQ6/RQ8 estimands, frontier comparisons and all exploratory/development rows carry no multiplicity control and no significance language.
- **No outcome switching.** If a primary endpoint proves infeasible, a dated amendment is recorded before test outputs are inspected; otherwise the original endpoint is reported as NOT_EVALUATED.

## 8. Abstention: selective risk and answerable-case retention, jointly

Answer states are `ANSWERED`, `PARTIAL`, `ABSTAINED`, `CLARIFICATION` and `ERROR`. They are taken from the output, not inferred (`sap.selective_metrics`). Answerability is labelled against a documented bounded corpus search scope; top-k failure is not a negative label (protocol).

| Quantity | Definition |
|---|---|
| answerable-case retention | (ANSWERED + PARTIAL) / answerable |
| false abstention | ABSTAINED / answerable |
| correct abstention | ABSTAINED / unanswerable (T8/T9) |
| selective risk | tasks with ≥ 1 unsupported claim / judged answered tasks |
| unsupported-assertion rate (H6 primary) | tasks with ≥ 1 unsupported claim / (judged answered + abstained) |
| clarification, error | separate counts in all denominators; never abstention or correct |

**Decision rule for H6:**

- **Supported:** the unsupported-assertion rate decreases (Holm-adjusted sign-flip p < α, interval below 0) **and** retention does not decrease beyond the margin. The margin is δ_ret = 0.10 only if PA-04a is approved. Without an approved margin, the retention Δ and its interval are reported, and any retention loss whose interval excludes 0 classifies the result as *trade-off, not improvement*.
- **Not success:** universal or near-universal refusal (unit-tested in `tests/test_experiment_registry.py::test_universal_refusal_is_not_success`).

**Additional reporting:**

- (coverage, selective risk) operating points per arm, with Pareto dominance stated explicitly;
- if an arm exposes a continuous confidence score, a risk–coverage curve and AURC;
- partial answers are scored per aspect. Completeness requires a complete aspect universe; otherwise NOT_EVALUATED.

## 9. Missing data, failures and nondeterminism

- **Technical failures.** A failed or timed-out attempt stays in the denominator with its observed state. For retrieval, an ERROR counts as no evidence returned (recall 0); a sensitivity analysis excludes errors and reports them by cause.
- **Missing labels.** Items stay out of the primary analysis and are counted. Bounds: worst case (missing = unfavourable to A) and best case.
- **Nondeterminism.** Seeds are fixed (temperature 0, seed 42 for the 0.6B arm). Residual nondeterminism is assessed by duplicate runs on development only.
- **Fallbacks.** A graph→hybrid fallback is reported as a fallback, never as a graph success (`docs/research/LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md` §2).

## 10. Sensitivity analyses (prespecified)

1. Leave-one-component-out and leave-one-municipality-out.
2. Component definition: known links only, versus links plus a host proxy (`dependency_graph(..., host_proxy=True)`).
3. Excluding any item later found exposed.
4. Item-weighted versus municipality-macro Δ.
5. k ∈ {5, 8, 10} for retrieval, with k = 8 primary.
6. Strict (exact required bundle) versus lenient (any sufficient alternative bundle).
7. Each reviewer's first judgments separately, before adjudication.
8. Errors excluded versus counted.
9. GLMM where K ≥ 30.

Agreement per label dimension is reported with its denominator. Cohen's κ is reported only for paired categorical labels with adequate prevalence.

## 11. Frontier-product comparison (practical versus controlled)

| Contrast | Question | Controlled | Not controlled | Admissible statement |
|---|---|---|---|---|
| A vs B | Does a frontier product with web search answer the natural question better than KlimaRAG end to end? | question wording, date window | information access (live web versus frozen corpus), model, cost, latency, recency | practical end-to-end difference on these questions only |
| C vs B | Given identical KlimaRAG passages, how much is generation? | evidence passages, question | model size, provider, prompt-following, cost | generator contribution conditional on evidence |
| A vs C | How much is web reach versus corpus/retrieval? | model family (if the same provider) | evidence | coverage/reach difference |

- **Analysis.** Paired per question. Two blinded reviewers judge atomic-claim support, citation validity and appropriate abstention against the originals; product style may unblind, and this is recorded. Report per-question sign counts and the paired difference with exact McNemar on "fully supported answer" plus all discordant examples.
- **Status.** The question sets are development-exposed (`exploratory_v1`, `dev_unseen_v1`), so results stay EXPLORATORY. **No superiority claim either way.**
- **KWW-answered questions (E02).** These are excluded from scoring against KWW-derived references.
- **Rights.** Condition C transmits archived municipal excerpts to a third party and needs an owner rights decision (NEEDS_RIGHTS); a URL-only variant is a different condition.
- **Confirmatory version.** Requires an unexposed test draw, frozen prompts, recorded product/model versions and dates, and separate analysis per product.

## 12. Development/exploratory analyses already in the registry

- **Adaptive-vs-link-depth-20 (D-ACQ-ADAPT-vs-LD20):** prespecified in PA-08. Exact McNemar on the vocabulary proxy plus budget-normalised yield. DEVELOPMENT only.
- **Semantic-vs-hybrid (RET-MODE-20261125):** retained as a negative finding (no measurable difference on a vocabulary proxy). Not evidence of equivalence.
- **Exposed pilots (V3, REL03, IE01):** may supply design inputs (ψ, m, ICC orientation) but never test evidence.

## 13. Threats to validity

- **Construct validity:**
  - vocabulary hits, availability, "accepted synthesis" and verifier passes are proxies, not answer correctness;
  - source frame ≠ claim jurisdiction;
  - verbatim quote ≠ entailment;
  - graph path ≠ causality;
  - no-hit ≠ absence.
- **Internal validity:**
  - native arms differ in information and work budgets (`docs/product/V3_SCIENTIFIC_EVALUATION.md`);
  - relation cards confound format with information;
  - parser and snapshot changes between runs;
  - live-page drift between acquisition arms;
  - prompt/route tuning on development turns;
  - pool incompleteness for qrels;
  - extractor-derived probes inflate relation recall.
- **Leakage:**
  - the KWW dataset, the Landtag deadline rule and pilot-03 cannot label themselves;
  - the holdout is municipality-exposed (PA-01);
  - reference answers must never be indexable.
- **Statistical conclusion validity:**
  - few independent clusters (§2, §6);
  - repeated runs are not replication;
  - multiplicity if the Holm family is not frozen;
  - percentile intervals are unstable at small K.
- **External validity:**
  - Bavarian municipalities only;
  - convenience and coverage-level selection;
  - 61 of 2,056 domains verified official;
  - an 8 GB single host for latency/cost;
  - the local 4B/0.6B generators bound generation quality.
- **Annotation:**
  - no human labels exist;
  - AI readings (e.g. `docs/research/ANSWER_QUALITY_20261125.md`) are never gold;
  - reviewer independence, adjudication and exposure must be documented (`docs/paper/HUMAN_REVIEW_PROTOCOL.md`).

## 14. Reproduction

```sh
.venv/bin/python -m research.experiments.registry.sap validate --registry docs/paper/EXPERIMENT_REGISTRY.csv --repo .
.venv/bin/python -m research.experiments.registry.sap power
.venv/bin/python -m research.experiments.registry.sap analyze --items <per-item.csv> --alternative greater --out generated/<new>.json
.venv/bin/python -m pytest tests/test_experiment_registry.py
```

Per-item CSV columns: `item_id, family, municipalities (;-separated AGS), links (;-separated family/evidence keys), label_origin, a, b`. Output paths must be new.
