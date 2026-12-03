# Research vision

**Which information-extraction and retrieval architectures give the best results for municipal climate policy, and when does a specialised system add measurable value over using a frontier LLM directly?** GraphRAG is not assumed to be superior. RQ1–RQ8 and H1–H6 are unchanged: [RESEARCH_METHODOLOGY.md](RESEARCH_METHODOLOGY.md).

| Dimension | Needed to measure it | Today |
|---|---|---|
| Correctness, completeness | Independent reference answers, two reviewers, adjudication | Not evaluated |
| Faithfulness, citation quality | Human claim–evidence labels | Structural checks only |
| Retrieval quality | Pooled, method-blind relevance labels | Not evaluated |
| Uncertainty calibration | Answerable and unanswerable cases | Not evaluated |
| Latency | Controlled repeated runs | Exploratory |
| Computational cost | Energy/GPU-time per supported answer | Partial |

External baseline: ChatGPT, Claude and Gemini used directly with web search (A); a variant receiving archived evidence (C) requires a rights decision. Neither has been run. Question sets are withheld from this repository until A has run, because a web-searching model could retrieve them; the holdout stays private. Earlier exposure of development questions is recorded and they cannot serve as confirmatory tests.

Next: two independent reviewers → reference answers → condition A → paired, municipality-clustered analysis ([plan](docs/paper/STATISTICAL_ANALYSIS_PLAN.md)). A null result would be reported as such.
