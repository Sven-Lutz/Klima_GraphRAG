# Passage Verifier Experiment Decision

## Decision
Do not integrate the passage-level verifier into the main RAG pipeline. Retain it only as an experimental branch for reproducibility.

## Results
- Proven answer-generation baseline: grounded-answer-v4 + llama3.1:8b = 23/45 correct (51.1%).
- Passage verifier v4 full benchmark = 20/45 correct (44.4%).
- Passage verifier confusion: No 1/10 correct, Unknown 8/15 correct, Yes 11/20 correct.
- Later deterministic/LLM hybrid experiments did not establish a stable improvement and were stopped to avoid benchmark-driven overfitting.

## Active system
Use the existing semantic+lexical retrieval baseline with grounded-answer-v4 and llama3.1:8b. The verifier, measure matcher, and support/status matcher remain experimental and are not part of the active answer pipeline.

## Scientific interpretation
Verifier errors came from multiple sources: false-positive passage classification, overly conservative support classification, retrieval/corpus coverage gaps, and temporal-status errors. Because the verifier did not outperform the simpler v4 baseline, integration is not justified by the current benchmark.
