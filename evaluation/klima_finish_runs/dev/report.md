# Klima GraphRAG — dev answer-evaluation report

Reference date: **2026-10-15**. Frozen V7 database; hybrid semantic+lexical top-20; answer budget eight items/24,000 characters.

- Cases processed: **14/54**
- YES: **0**; NO: **0**; UNKNOWN/abstained: **9**
- Failed/unparseable runs: **5**; not run: **40**
- Answers with resolved citations: **0/54**

## Accuracy and verification

**Accuracy cannot be computed:** the independent gold-review template has no fully reviewed, source-backed labels. YES/NO prediction counts are not accuracy.

Abstention is not automatically wrong: missing/ambiguous historical evidence may require UNKNOWN. Valid citation identifiers alone do not prove semantic correctness.

## Per-city outputs

| City | YES | NO | UNKNOWN | Errors | Not run |
|---|---:|---:|---:|---:|---:|
| Augsburg | 0 | 0 | 0 | 0 | 6 |
| Bayreuth | 0 | 0 | 0 | 0 | 6 |
| Erlangen | 0 | 0 | 0 | 0 | 6 |
| Fürth | 0 | 0 | 0 | 0 | 6 |
| Ingolstadt | 0 | 0 | 3 | 3 | 0 |
| München | 0 | 0 | 4 | 2 | 0 |
| Nürnberg | 0 | 0 | 0 | 0 | 6 |
| Regensburg | 0 | 0 | 2 | 0 | 4 |
| Würzburg | 0 | 0 | 0 | 0 | 6 |

## Completion gate

- [ ] All selected cases executed without CLI failure
- [ ] Independent human/source-backed labels reviewed for the development set
- [ ] Final source-faithfulness and dated policy claims reviewed
- [ ] Only after development freeze, run the reserved 18-case test once

`summary.csv` contains answer text, citation URLs, predicted class and review fields for every case.
`results.jsonl` contains the complete preserved CLI JSON output for audit and resume.

Generated (UTC): 2026-12-04T11:43:50.885624+00:00
