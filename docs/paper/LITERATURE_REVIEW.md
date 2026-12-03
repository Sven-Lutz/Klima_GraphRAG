# Critical literature review: evidence-grounded conversational research over municipal climate-policy documents

Date: 2026-11-25. Status: **targeted critical review, not a systematic review.** It supports
`docs/paper/MANUSCRIPT.md` and does not change RQ1–RQ8, H1–H6 or T1–T9
(`research/sprints/sprint-01/RESEARCH_QUESTIONS.md`). Citation keys refer to
`docs/paper/LITERATURE.bib`.

## 0. Method, verification and reading levels

**Verification.** Every work cited here was resolved on 2026-11-25 against a primary record:
arXiv API (metadata and abstract), ACL Anthology (BibTeX and landing-page abstract), Crossref
DOI metadata, or the JMLR paper page. The `note` field of each new BibTeX entry names that
record. Six entries pre-existing in `LITERATURE.bib` (verified 2026-11-15) are reused
unchanged. Venue statements that rest only on an author's arXiv comment are marked as such
in the BibTeX note.

**Reading levels.** Unless stated otherwise, the findings attributed below are taken **from
the abstract only** ([A]). [M] means bibliographic metadata/title only, without abstract
access. [H] means a targeted full-text reading recorded in the historical project register
of 2026-11-02 (Git object `ed8ec91:research/literature/sprint-01/SOURCE_REGISTER.csv` and
`CRITICAL_REVIEW.md`, branch `sven/develop-sprint`; not present in this tree and not re-read
today). No reported effect size is transferred to our setting; abstract-level summaries
cannot capture each paper's limitations.

**Input gap.** The task brief points to `research/literature/` "existing critical reviews".
That directory does not exist on `mission/klimarag-completion`; the historical reviews exist
only in Git history (see [H]). They were read via `git show` and are treated as inherited
project records, not as new verification.

**Setting used for applicability judgements** (measured facts, sources in brackets):
German-language municipal web pages and PDFs; a 2,056-municipality official frame for Bavaria;
product snapshot `fa318438` with 4,845 original versions, 186,503 units and 1,851
municipalities with text (`docs/MISSION_STATE.md` §2); acquisition capped at four documents per
municipality in the base run (`docs/research/ANSWER_QUALITY_20261125.md` §5); a 384-d
multilingual MiniLM ONNX encoder with a 128-token prefix (`withheld comparison report`
table row 1; `ANSWER_QUALITY_20261125.md` §5); local Qwen3 0.6B/4B generators on an 8 GB
machine (`ANSWER_QUALITY_20261125.md` §1). No independent human relevance or answer labels
exist (`docs/paper/OPEN_GATES.md`).

**Statement classes used throughout.** *Established (external)* = reported by the cited
authors under their data and protocol. *Project hypothesis* = H1–H6 or a clearly marked
prospective extension. *Engineering contribution* = implemented and technically tested in this
repository. *Measured project finding* = an exploratory measurement with a named artefact; none
is a validated quality metric.

---

## 1. Lexical, dense and hybrid retrieval; fusion and reranking

**Established.** BM25 is the canonical instance of the probabilistic relevance framework
(`robertson2009bm25` [M]). Dense dual-encoder retrieval learned from question–passage pairs
outperformed a Lucene-BM25 system by 9–19 points absolute in top-20 accuracy on open-domain QA
benchmarks (`karpukhin2020dpr` [A]). Late-interaction models (ColBERT) encode query and
document separately and add a cheap token-level interaction step, trading some cost for
expressiveness (`khattab2020colbert` [A]). Cross-encoder reranking with BERT set the state of
the art on MS MARCO passage ranking at the time (`nogueira2019monobert` [A]). Reciprocal rank
fusion (RRF) was reported to outperform Condorcet fusion and individual learned rankers
(`cormack2009rrf`, title-level [M]). Most relevant for transfer: across 18 heterogeneous
zero-shot datasets, **BM25 is a robust baseline**, re-ranking and late-interaction models
achieve the best average zero-shot effectiveness at high computational cost, while dense
retrievers are efficient but often underperform out of domain (`thakur2021beir` [A]). Sentence
embeddings for similarity search (`reimers2019sbert` [A]) can be extended to new languages by
distillation on translated pairs (`reimers2020multilingual` [A]); MiniLM is a distilled small
Transformer family (`wang2020minilm` [A]). For German, GermanQuAD/GermanDPR show that
hand-annotated in-language data outperforms multilingual and machine-translated substitutes for
extractive QA and enabled a German DPR model (`moeller2021germanquad` [A]).

**Methodological strengths/weaknesses.** BEIR's breadth is its strength; its datasets are
English and mostly not administrative. DPR's gains are in-domain with supervised training data.
RRF is parameter-light but its evidence base is TREC-era ad-hoc ranking. None of these works
reports performance on German municipal websites, on boilerplate-heavy HTML, or with a 128-token
encoder prefix.

**Applicability.** (i) A zero-shot multilingual small encoder on German administrative text is
exactly the out-of-domain regime where BEIR warns that dense retrieval may not beat BM25.
(ii) German compounds (e.g. *Klimaschutzmaßnahmen* vs. *Klimaschutz*) affect lexical matching;
the project already observed false exclusions by an exact-token gate (FRONTIER_EXPLORATORY,
"Relevant passages rejected by exact-token gate"). (iii) Cross-encoder reranking is the most
cost-intensive component in BEIR; on 8 GB with a resident 4B generator it competes for memory.

**Measured project findings (exploratory, no qrels).** Pure dense ranking favoured short
headings and contact lines; semantic vs. hybrid showed no measurable difference in topical
statements retrieved on 31 development questions, with median latency 2.5 → 6.2 s
(`docs/research/ANSWER_QUALITY_20261125.md` §5; `EXPERIMENT_MATRIX.csv` row RET-MODE-20261125).
On 300 development questions, empty results were dominated by the hard municipality frame,
not by index gaps (`docs/research/CORPUS_COVERAGE_20261118.md` §3).

**Implications for hypotheses.** H1 (semantic/hybrid > lexical recall on paraphrases) is
plausible *a priori* only for paraphrase-heavy items; BEIR predicts no general advantage out of
domain. The H1 test must (a) include a tuned German BM25 (stemming/decompounding stated),
(b) report precision and budget alongside recall (as H1's interpretation limit demands),
(c) treat a reranker as a separate factor, and (d) use pooled, method-blind relevance judgements
(see §10), because current "availability" proxies are vocabulary-based.

## 2. Retrieval-augmented generation and long context

**Established.** RAG combines a parametric seq2seq generator with a dense non-parametric index
and was reported to produce more specific and factual output than a parametric-only baseline on
knowledge-intensive tasks (`lewis2020rag` [A]). A survey organises later systems into naive,
advanced and modular RAG (`gao2023ragsurvey` [A]; a survey, not evidence of effectiveness).
On long contexts, models use information at the beginning or end of the input more reliably than
in the middle (`liu2024lostmiddle` [A]). Retrieval with a 4K window matched a 16K
positional-interpolation model on long-context tasks at lower computation, and retrieval helped
regardless of window size (`xu2024retrievallongcontext` [A], 43B/70B models). With sufficient
resources, long-context LLMs outperformed RAG on average while RAG remained much cheaper; a
self-routing hybrid reduced cost (`li2024ragorlc` [A], frontier models).

**Strengths/weaknesses.** These comparisons use large or proprietary models and English
benchmarks; the long-context advantage depends on model capacity. "Lost in the middle" is a
positional diagnostic, not a recipe.

**Applicability.** With a 2,048-token context and ~700-byte evidence caps in the local 4B path
(`docs/research/RESEARCH_TO_ENGINEERING_MATRIX_20261119.md` "Hardware"; `ANSWER_QUALITY_20261125.md` §5),
long-context alternatives are infeasible on the target hardware; the relevant contrast is
*which* small evidence set reaches the generator and in which order. The finding that the local
4B echoes the question and drops quantifier scope (ANSWER_QUALITY §4–§5) is a generation-capacity
limit that the long-context literature does not address.

**Implications.** Hold generator, prompt and context budget constant in retrieval ablations
(STUDY_PROTOCOL "Common method contract"); report evidence position; treat condition C (frontier
model, same frozen evidence) as the instrument to separate generation from evidence limits
(FRONTIER_EXPLORATORY "What C will discriminate"). Long-context generation is out of scope for
H1–H6 on 8 GB and should be named as a limitation, not a comparator.

## 3. GraphRAG and knowledge-graph-augmented retrieval

**Established.** Microsoft's GraphRAG builds an LLM-extracted entity graph, pre-generates
community summaries and map-reduces partial answers; for *global sensemaking* questions over
~1M-token corpora it improved comprehensiveness and diversity over a conventional RAG baseline
(`edge2024graphrag` [A]; [H] §§3, 4.1.2, 6.1 per historical register; evaluation relies on LLM
judgements). The official documentation separates entity-centred *local search* from
community-report *global search* (`microsoftLocal`, `microsoftGlobal`). LightRAG adds graph
structure to indexing with dual-level retrieval and incremental updates (`guo2024lightrag`
[A]). HippoRAG combines an LLM-built KG with Personalized PageRank; single-step HippoRAG was
reported comparable to or better than iterative IRCoT on multi-hop QA while 10–30× cheaper
(`gutierrez2024hipporag` [A]). Two controlled evaluations are decisive for our framing:
`han2025ragvsgraphrag` [A; H §3 tables 1–3] standardise preprocessing, retrieval and generation
and report task-dependent strengths of RAG and GraphRAG; `xiang2025graphragbench` [A; H] start
from the observation that "GraphRAG frequently underperforms vanilla RAG on many real-world
tasks" and build GraphRAG-Bench to identify when graphs help across fact retrieval, complex
reasoning, summarisation and creative generation. Surveys (`peng2024graphragsurvey`,
`pan2024unifying` [A]) define the design space (graph-based indexing, graph-guided retrieval,
graph-enhanced generation) and note that KGs are hard to construct and keep current.

**Strengths/weaknesses.** The positive results are concentrated in multi-hop QA and global
summarisation, often with LLM-as-judge outcome measures (§10) and large extraction models;
controlled comparisons (Han, Xiang) show conditionality rather than dominance. Indexing cost
(LLM calls per chunk) is rarely charged against query savings.

**Applicability.** (i) LLM-based graph indexing over ~186k units with a local 4B model was judged
infeasible on runtime and memory grounds (`RESEARCH_TO_ENGINEERING_MATRIX_20261119.md`
"Hier ungeeignet"); the implemented graph is a rule-based, source-bound candidate graph
(688 relations from 321 sources, none human-verified; `docs/product/PROTOTYPE_STATUS_20261120.md` §3),
which is neither Microsoft GraphRAG nor LightRAG/HippoRAG. (ii) Most municipal questions in the
development pools are single-municipality lookups (T1/T2), where the external evidence predicts
no graph advantage. (iii) Small municipalities have few documents (L4 median 2 documents/52 units;
ANSWER_QUALITY §5); graph coverage is then bounded by extraction recall from very little text.

**Measured project findings (exploratory).** The frozen workspace graph covered 35 sources and
returned no native hit for 298–299 of 300 development questions (`CORPUS_COVERAGE_20261118.md` §3;
`RETRIEVAL_EVALUATION_PROTOCOL_20261118.md` §7). On 38 formalised relation tasks, SQL and graph
returned identical relation sets; on 28 positive exposed tasks, arms with access to the same
curated relation information reached more known complete bundles than text-only arms
(`docs/paper/RESEARCH_DOSSIER.md` §11; `EXPERIMENT_MATRIX.csv` REL03-format/REL03-info), which
the dossier itself classifies as an information effect, not a graph-format effect.

**Implications.** H5 must compare graph addition against a *same-source, same-information*
non-graph multi-step method (H5 text) — in practice: BM25/dense with identical relation cards,
SQL over the same relations, and an iterative text retriever (§4) — and charge extraction/build
cost (RQ8). Native-graph hits and hybrid fallbacks must be counted separately
(`docs/research/LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md` §2). A null or negative H5 result
is a publishable outcome; nothing in the literature licenses a prior expectation of graph
superiority for T1/T2 tasks.

## 4. Adaptive, iterative and hierarchical retrieval

**Established.** IRCoT interleaves retrieval with chain-of-thought steps and improved retrieval and
multi-step QA on four datasets with GPT-3 (`trivedi2023ircot` [A]). FLARE retrieves actively when
anticipated content has low confidence (`jiang2023flare` [A]). Self-RAG trains a model to decide
when to retrieve and to critique passages and its own output with reflection tokens
(`asai2023selfrag` [A]; 7B/13B models, training required). Adaptive-RAG routes queries among
no-retrieval, single-step and iterative strategies via a small complexity classifier
(`jeong2024adaptiverag` [A]). Corrective RAG adds a lightweight retrieval evaluator that triggers
alternative actions including web search (`yan2024crag` [A]). RAPTOR recursively clusters and
summarises chunks into a tree to retrieve at multiple abstraction levels (`sarthi2024raptor` [A]).

**Strengths/weaknesses.** These methods show that multi-step gains do not require graphs; most
depend on capable LLMs (GPT-3/4 class) for planning or self-assessment, and on English
multi-hop benchmarks. Self-assessment signals are not independent ground truth.

**Applicability.** On 8 GB, each extra LLM-driven retrieval step costs seconds (prefill ~4 ms/token,
decode ~21 tokens/s for 4B; ANSWER_QUALITY §1). Rule-based query decomposition with bounded fusion
is already implemented (`docs/product/CONVERSATIONAL_V3.md` "Implemented intervention").
CRAG's web fallback corresponds to acquisition, which the project keeps separate (RQ1).
RAPTOR-style summaries over 186k units would require many local generations; their faithfulness
would itself need verification.

**Implications.** The H5 comparator should include a non-graph iterative method (IRCoT-like
or the existing bounded decomposition) under the same budget, otherwise graph effects are
confounded with multi-step effects (as the historical review already concluded [H]). Adaptive
routing (graph only for relation questions) is an implemented engineering decision
(`RESEARCH_TO_ENGINEERING_MATRIX_20261119.md`, GraphRAG-Bench row), not a tested hypothesis.

## 5. Document conversion and information extraction from administrative/policy documents

**Established.** READoc frames PDF-to-Markdown conversion as a realistic end-to-end task over
3,576 real documents and provides an evaluation suite (`li2025readoc` [A; H §§3–5, limitations:
automatically built reference pairs are noisy]). Docling is an MIT-licensed conversion package with
layout and table-structure models designed for commodity hardware (`auer2024docling` [A];
technical report, no independent fidelity evaluation). In the policy domain, an expert-annotated
dataset and classifier identify Net Zero/Reduction/Other targets in national laws and policies,
with reported bias around years and country names (`juhasz2024climatetargets` [A]).

**Strengths/weaknesses.** Conversion benchmarks use arXiv/GitHub/Zenodo PDFs, not municipal
council minutes, scanned notices or CMS pages. Target extraction is national-level, English-centred
and sentence classification rather than typed field extraction with unit, reference year and
jurisdiction.

**Applicability.** The project's failures are upstream of retrieval: 55 extraction failures
including scan-suspected PDFs without text layer; 54 archived documents without text remain
(`KNOWLEDGE_COMPLETENESS_20261118.md` §3; `MISSION_STATE.md` §5); boilerplate/cookie text
in ~2 % of returned passages (`CORPUS_COVERAGE_20261118.md` §6). Historical IE aggregates
(rules 2/1/25, 1.7B model 16/40/11, hybrid 5/5/22 TP/FP/FN over 56 dependent slots;
`RESEARCH_DOSSIER.md` §11) show that a model with higher recall also produced many false
positives.

**Implications.** H3 (corrected vs. inherited conversion) needs original-anchored field
references and must be run before retrieval comparisons on the same corpus version (H3
interpretation limit). H4 (structured extraction + SQL) must keep extraction errors in the
denominator; the literature supplies no German municipal extraction benchmark, so any claim
requires project-built, independently annotated references.

## 6. Temporal information retrieval and time-sensitive QA

**Established.** A survey defines temporal IR and its applications (`campos2014temporal` [M]).
TimeQA mines time-evolving facts from Wikidata, verified by crowd workers, to test time-sensitive
QA (`chen2021timeqa` [A]). FreshQA tests fast-changing knowledge and false premises with over 50K
human judgements (`vu2023freshllms` [A]). TEMPO combines temporal reasoning with reasoning-intensive
retrieval and introduces Temporal Coverage@k and Temporal Precision@k; the best of 12 systems
reached 32.0 NDCG@10 and 71.4 % Temporal Coverage@10 (`abdallah2026tempo` [A]).

**Applicability.** Municipal documents mix plan dates, decision dates, reporting periods and
target years; publication time is unavailable for most passages
(`PROTOTYPE_STATUS_20261120.md` §5; FRONTIER_EXPLORATORY "Stale evidence"). The KWW status dataset
uses an editing date, not an event date, and imputes missing days/months
(`docs/research/DATA_SOURCES_REGISTER_20261119.md` §1). 641 unreviewed event candidates exist.

**Implications.** T3 (historical change) and the RQ6 synthesis outcome need gold time spans per
claim; Temporal Coverage@k is applicable only once such spans exist (currently NOT_EVALUATED per
the matrix). Acquisition date, statement date and reference period must remain separate fields in
annotation (STUDY_PROTOCOL §Corpus step 3).

## 7. Claim verification, attribution and RAG evaluation frameworks

**Established.** FEVER defines Supported/Refuted/NotEnoughInfo with annotated evidence sentences
(Fleiss κ 0.6841; `thorne2018fever` [A]); CLIMATE-FEVER adapts it to real-world climate claims
and reports subtle modelling complexity (`diggelmann2020climatefever` [A]). AIS defines a
two-stage human annotation of whether output is attributable to identified sources
(`rashkin2023ais` [A]). Attributed QA uses human annotation as gold and finds a correlated
automatic metric suitable for development (`bohnet2022attributedqa` [A]). ALCE separates fluency,
correctness and citation quality with automatic metrics correlated with human judgements
(`gao2023alce` [A; H §§2–4]). AttributionBench finds automatic attribution evaluation hard: a
fine-tuned GPT-3.5 reached about 80 % macro-F1 in a binary formulation (`li2024attributionbench`
[A]). TRUE standardises example-level meta-evaluation of factual-consistency metrics
(`honovich2022true` [A]). FActScore splits long-form output into atomic facts and scores the
supported fraction (`min2023factscore` [A]). RAGAs proposes reference-free component metrics
(`es2024ragas` [A]); ARES fine-tunes small LM judges on synthetic data and uses a few hundred
human annotations via prediction-powered inference (`saadfalcon2024ares` [A]). FRAMES evaluates
factuality, retrieval and reasoning jointly on multi-hop questions (`krishna2025frames` [A]).

**Strengths/weaknesses.** The field converges on *decomposed* evaluation (context relevance,
faithfulness/attribution, answer correctness) and on the need for human calibration of automatic
judges (ARES, Attributed QA, AttributionBench). Attribution (is the claim supported by the cited
text?) is not correctness (is the claim true?) and not jurisdictional applicability (does the text
govern this municipality now?).

**Applicability.** The system's checks — exact quote binding, number/unit/modality/role gates and
a 60 % content-word claim-span coverage gate — are explicitly *not* entailment
(`LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md` §3; `PROTOTYPE_STATUS_20261120.md` §1).
Inspected verifier rejections were judged justified by the AI author, which is not a validated
precision estimate (ANSWER_QUALITY §5).

**Implications.** RQ6/RQ7 outcomes should be scored at atomic-claim level (FActScore/AIS style)
with three distinct labels: attributable to cited span; correct for the municipality and date;
answer-bearing for the question. Automatic metrics (RAGAs/ARES-type, NLI) may be reported only as
separately labelled, human-calibrated secondary measures. Citation-ID resolution ≠ support.

## 8. Abstention, selective prediction and unanswerability

**Established.** Selective classification formalises the risk–coverage trade-off of a reject
option (`elyaniv2010selective` [M+page]; `geifman2017selective` [A]: guaranteed risk at a chosen
coverage). SQuAD 2.0 adds adversarially written unanswerable questions; a system with 86 % F1 on
SQuAD reached 66 % F1 (`rajpurkar2018squad2` [A]). Under domain shift, softmax-based abstention
is overconfident and a trained calibrator helps (`kamath2020selective` [A]). Multi-LLM probing
improves abstention over self-reflection (`feng2024abstain` [A]). A survey organises abstention by
query, model and human-value perspectives (`wen2024abstentionsurvey` [A]). UAEval4RAG defines six
unanswerable categories relative to a knowledge base, synthesises such queries and finds that no
single RAG configuration is best for both answerable and unanswerable requests
(`peng2025uaeval4rag` [A; H §3]).

**Applicability.** "Unanswerable" here is relative to a bounded, incomplete corpus: acquisition
depth is the dominant bottleneck (only 7/16 unseen question–municipality pairs had any topical full
sentence; ANSWER_QUALITY §5), so most abstentions may be *corpus* gaps, not real-world absence.
Synthetic unanswerable queries (UAEval4RAG) are useful stress tests but not municipal gold.

**Implications.** H6 must report coverage (answered/admissible), selective risk (errors among
answered) and false abstention on answerable items together (H6 limit; dossier §12). Absence
labels require a documented search scope over the frozen corpus (STUDY_PROTOCOL "Annotation");
"no hit" must never be scored as a correct real-world "no".

## 9. Conversational search and multi-turn RAG

**Established.** Conversational information seeking is surveyed in `zamani2023cis` [A]. TREC CAsT
2019 created a reusable conversational passage collection; BERT-based reranking dominated runs
(`dalton2020cast` [A]). QReCC links question rewriting, passage retrieval and reading
comprehension; its baseline F1 of 19.10 vs. a 75.45 human upper bound shows task difficulty
(`anantha2021qrecc` [A]). Clarifying questions are formulated and evaluated offline in
`aliannejadi2019clarifying` [A]. MTRAG provides 842 human-generated multi-turn tasks
(`katsis2025mtrag` [A]); MTRAG-UN shows that retrieval and generation struggle on UNanswerable,
UNderspecified, NONstandalone questions and UNclear responses (`rosenthal2026mtragun` [A]);
SemEval-2026 Task 8 evaluates retrieval, generation with reference passages and full RAG
separately and reports compounding costs of retrieval errors (`rosenthal2026mtrageval` [A]).

**Applicability.** The product implements topic inheritance, explicit municipality-switch
handling and clarification for unknown places (`CONVERSATIONAL_V3.md`;
`RESEARCH_TO_ENGINEERING_MATRIX_20261119.md` MTRAG-UN row). An unnecessary clarification and two
place-resolution failures were observed and fixed (ANSWER_QUALITY §2, §5) — engineering evidence,
not a conversational benchmark result.

**Implications.** Report retrieval, generation-with-fixed-evidence and end-to-end separately
(MTRAGEval A/B/C); the "generation with reference passages" condition requires human-confirmed
passages. Multi-turn items must be grouped by conversation for dependence (§10).

## 10. Evaluation methodology: pooling, significance, clustering, LLM-as-judge

**Established.** Assessor disagreement affects relevance judgements and must be considered in
effectiveness measurement (`voorhees2000variations` [M]). Significance tests for IR evaluation
are compared in `smucker2007significance` [M]. NLP papers often ignore or misuse significance
testing (`dror2018hitchhiker` [A]) and are frequently underpowered, including typical human-rating
designs (`card2020power` [A]). Resampling with clustered data is treated in
`field2007clusterboot` [M]; cluster-robust inference and its few-cluster problems in
`cameron2015cluster` [M]. LLM judges show position, verbosity and self-enhancement biases yet
reach >80 % agreement with human preferences in chat evaluation (`zheng2023judging` [A]); ranking
can be manipulated by response order (`wang2024fairevaluators` [A]); across 20 NLP tasks LLM-human
agreement varies substantially by property and data, so LLM judges must be validated per task
(`bavaresco2025judgebench` [A]). For IR relevance, LLM judgements are positioned on a human–machine
collaboration spectrum (`faggioli2023perspectives` [A]) and, critically, can be gamed and create
circularity when the judge also serves as a ranker (`clarke2024llmrelevance` [A]).

**Applicability.** Four municipalities (historical pilot) or ~30 development questions cannot
support powered confirmatory claims; the relevant dependence units are municipality, document
family and conversation (STUDY_PROTOCOL "Scope, units"). The project already forbids LLM outputs as
gold (`RETRIEVAL_EVALUATION_PROTOCOL_20261118.md` §5).

**Implications.** Use paired, within-task differences with municipality-macro aggregation
(STUDY_PROTOCOL estimand); report cluster counts, not row counts; prefer descriptive intervals or
cluster bootstrap with stated few-cluster caveats; pre-register the test and margin before
inspecting outputs; pool top-k from all arms for blind relevance judgements; never use an LLM judge
that shares a model family with a compared generator without human calibration.

## 11. Climate-policy NLP and domain context

**Established.** ClimateBERT continues pre-training on >2M climate-related paragraphs and reduces
error on several climate downstream tasks (`webersinke2021climatebert` [A]). ClimaText finds keyword
models inadequate for sentence-level climate-topic detection and BERT-type models better
(`varini2020climatext` [A]). Environmental claim detection releases an expert-annotated dataset
(`stammbach2023envclaims` [A]). ClimRetrieve evaluates retrieval over 30 corporate sustainability
reports with 16 expert questions and >8.5K graded question–source pairs, outlining limitations of
embeddings in knowledge-intensive domains (`schimanski2024climretrieve` [A; H §3]). ChatClimate
grounds GPT-4 in IPCC AR6 and reports expert-judged accuracy gains for a hybrid setup
(`vaghefi2023chatclimate` [A]). For Germany, LOCC-GER covers 26,142 funded measures in 5,033
municipalities (2008–2023) with context variables (`abel2026loccger` [A]). A study of 194 German
cities with interviews in ten finds smaller cities increasingly address mitigation and adaptation
institutionally, but warns that knowledge based on climate-planning documents may be distorted
because municipalities are incentivised to produce ambitious plans, often drafted by external
experts (`eckersley2025climatecapacity` [A]). An NLP study of German regional-government websites
exists (`schuetz2026regional` [M]; abstract and full text not accessed, so no finding is used).

**Strengths/weaknesses.** Climate NLP resources are English, corporate or national; ChatClimate's
corpus is a single authoritative report, unlike heterogeneous municipal sites. LOCC-GER is funding-
programme data, not a complete inventory of municipal action (historical COMPARISON note [H]).

**Applicability and implications.** (i) Eckersley et al. directly support the protocol's
plan/adoption/implementation/effect distinction and caution against treating published plans as
implementation (RQ3 fields; T5). (ii) LOCC-GER is a candidate external structured comparator for
T4/T6 tasks and an exposure risk if used both as a source and as a reference (cf. the KWW rule in
`LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md` §1). (iii) Domain-adapted encoders (ClimateBERT)
are English; any German domain adaptation would be a new, separately evaluated factor.

---

## 12. Positioning and potential contribution

### 12.1 Established findings in the literature (external; not transferred)
1. BM25 is a robust zero-shot baseline; dense/sparse retrievers often underperform out of domain;
   reranking helps at high cost (`thakur2021beir`).
2. Graph-based RAG helps in some task classes (global sensemaking, some multi-hop QA) and is
   equal or worse in others; controlled comparisons show task dependence (`edge2024graphrag`,
   `han2025ragvsgraphrag`, `xiang2025graphragbench`).
3. Multi-step retrieval gains are achievable without graphs (`trivedi2023ircot`,
   `jeong2024adaptiverag`; HippoRAG compares itself with IRCoT).
4. RAG evaluation must be decomposed, and automatic judges require human calibration
   (`saadfalcon2024ares`, `gao2023alce`, `li2024attributionbench`, `bavaresco2025judgebench`).
5. Abstention must be evaluated as a risk–coverage trade-off (`geifman2017selective`,
   `peng2025uaeval4rag`).
6. Published municipal plans are an imperfect proxy for implementation (`eckersley2025climatecapacity`).

### 12.2 Project hypotheses (unchanged; quoted IDs only)
H1–H6 as frozen in `research/sprints/sprint-01/RESEARCH_QUESTIONS.md`. Hypotheses recorded in the
mission state as H-A to H-D (`docs/MISSION_STATE.md` §3) are later working hypotheses with their own
IDs; they are not H1–H6 and are not renumbered here.

### 12.3 Engineering contributions (implemented, technically tested; not quality evidence)
Provenance-bound evidence chain from original bytes to cited passage; explicit evidence classes
(PRIMARY, EXTERNAL_STATUS, COMPUTED, CANDIDATE, MENTION); conservative verification gates and
explicit partial/abstention states; native BM25/dense/hybrid/graph/SQL arms on one snapshot;
rule-based source-bound candidate graph; a leakage register; a blind review workflow without human
judgements yet (`DATA_SOURCES_REGISTER_20261119.md`; `PROTOTYPE_STATUS_20261120.md`;
`LEAKAGE_AND_EVALUATION_BOUNDARIES_20261120.md`).

### 12.4 Empirical findings actually measured (all exploratory, development-exposed, no human labels)
Acquisition depth dominates evidence availability (7/16 unseen pairs with topical sentences; depth
pilot heat-planning vocabulary 8/32, 14/32 homepage-only); hybrid showed no measurable gain over
semantic on 31 questions; native graph coverage is near zero on the development catalogue; the local
4B generator rarely yields accepted syntheses (1/15, 1/16) and accepted ≠ correct
(`ANSWER_QUALITY_20261125.md` §§3–6; `CORPUS_COVERAGE_20261118.md` §3). None is a validated
retrieval or answer-quality metric.

### 12.5 Potential novelty (to be confirmed by independent review; no priority claim)
A source-grounded, resource-constrained (8 GB, local models) comparison of lexical, dense, hybrid,
structured and graph access on **German municipal** climate-policy evidence with an **official
municipal denominator** (2,056), separating acquisition, conversion, extraction, retrieval and
answer support, and treating small municipalities explicitly. The targeted search found no German
municipal RAG/GraphRAG benchmark, but this review is not exhaustive; absence of evidence is not
evidence of absence.

### 12.6 Open questions
1. How much of answer failure is corpus coverage vs. retrieval vs. generation? (needs condition C
   and independent qrels).
2. Does any graph addition increase complete valid evidence bundles on genuine T5/T6 tasks under
   equal information and budget (H5)?
3. What German lexical configuration (decompounding, stemming) is a fair BM25 baseline?
4. Can a small local generator be made faithful enough, or should the verbatim structured view be
   the primary answer?
5. How can source authority (only 61/2,056 verified official domains) be established
   reproducibly?
6. Which automatic attribution metric, if any, agrees with human judgement on German municipal
   claims?

## Appendix: verification record

* New BibTeX entries appended: **75** (27 ACL Anthology, 32 arXiv, 15 Crossref DOI, 1 JMLR), each
  with `note = {verified: <URL>, 2026-11-25}`. Pre-existing six entries unchanged.
* Venue claims not independently verified (cited as arXiv with note): Self-RAG, RAPTOR, Corrective
  RAG, AttributionBench, RAG vs. GraphRAG, MTRAG journal version; GraphRAG-Bench ICLR 2026 is taken
  from the historical register.
* Considered but **not cited** (no primary record accessed today): the Umweltbundesamt
  *Kommunalbefragung Klimaanpassung 2023*; RAGBench (arXiv 2407.11005); CRAG benchmark (arXiv
  2406.04744); query-expansion and clarification works listed in the historical scoping matrix
  (Query2doc, CAmbigNQ, Tree of Clarifications); Hsu et al. 2020 and Callaghan et al. 2020 (verified
  metadata exists for Hsu via Crossref but no content claim is needed). They can be added after
  verification.
