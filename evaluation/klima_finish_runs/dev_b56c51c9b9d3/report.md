# Klima GraphRAG — dev answer-evaluation report

Reference date: **2026-10-15**. Frozen V7 database; hybrid semantic+lexical top-20; answer budget eight items/24,000 characters.

- Cases processed: **9/54**
- YES: **0**; NO: **0**; UNKNOWN/abstained: **8**
- Failed/unparseable runs: **1**; not run: **45**
- Answers with resolved citations: **0/54**

## Accuracy and verification

**Accuracy cannot be computed:** the independent gold-review template has no fully reviewed, source-backed labels. YES/NO prediction counts are not accuracy.

Abstention is not automatically wrong: missing/ambiguous historical evidence may require UNKNOWN. Valid citation identifiers alone do not prove semantic correctness.

## Per-city outputs

| City | YES | NO | UNKNOWN | Errors | Not run |
|---|---:|---:|---:|---:|---:|
| Augsburg | 0 | 0 | 1 | 0 | 5 |
| Bayreuth | 0 | 0 | 0 | 1 | 5 |
| Erlangen | 0 | 0 | 1 | 0 | 5 |
| Fürth | 0 | 0 | 1 | 0 | 5 |
| Ingolstadt | 0 | 0 | 1 | 0 | 5 |
| München | 0 | 0 | 1 | 0 | 5 |
| Nürnberg | 0 | 0 | 1 | 0 | 5 |
| Regensburg | 0 | 0 | 1 | 0 | 5 |
| Würzburg | 0 | 0 | 1 | 0 | 5 |

## Completion gate

- [ ] All selected cases executed without CLI failure
- [ ] Independent human/source-backed labels reviewed for the development set
- [ ] Final source-faithfulness and dated policy claims reviewed
- [ ] Only after development freeze, run the reserved 18-case test once

`summary.csv` contains answer text, citation URLs, predicted class and review fields for every case.
`results.jsonl` contains the complete preserved CLI JSON output for audit and resume.

Generated (UTC): 2026-12-08T16:58:21.508208+00:00
