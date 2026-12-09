# Klima GraphRAG — independent question evaluation v1

This **add-on package** is separate from the existing frozen HOB / MPB benchmarks and never edits the current V7 implementation.

## What is included

- `questions/unseen_dev_v1.csv`: 54 new user-style climate/energy-policy questions covering nine municipalities and eight issue categories; 26 in English and 28 in German.
- `questions/unseen_blind_v1.csv`: 18 reserved questions (10 in English and 8 in German), not for development or iterative tuning.
- `questions/independent_gold_review_template_v1.csv`: 72 blank review rows for a human source-based annotation. **No answer labels or sources have been invented.**
- `questions/manifest.json`: expected counts, reference date, and immutable CSV SHA256 values.
- `run_unseen.py`: a safe check + optional *one-question* smoke test through the existing canonical CLI. Defaults to read-only checks. It does not overwrite existing code, snapshots, benchmarks or checkpoint logs.

## First use (Windows PowerShell)

1. Extract the package folder into your existing `Klima_GraphRAG\evaluation\` directory. Do not copy it over `crawler` or any existing benchmark.
2. Open a PowerShell terminal in `C:\Users\Sriveni\Desktop\Klima_GraphRAG` and run:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$env:PYTHONUTF8 = "1"
& ".\.venv312\Scripts\python.exe" -B "evaluation\klima_independent_eval_v1\run_unseen.py" --check
```

3. If checks pass, run only one **retrieval-only** development question:

```powershell
& ".\.venv312\Scripts\python.exe" -B "evaluation\klima_independent_eval_v1\run_unseen.py" --run --stage retrieval --max-cases 1
```

4. Share the terminal output and its `evaluation\unseen_runs_v1\...\raw_results.jsonl` result. Validate that the selected municipality and source citations are correct before trying `--stage answer`.

**Optional one-question answer smoke**, only after retrieval is verified and your local Ollama is running:

```powershell
& ".\.venv312\Scripts\python.exe" -B "evaluation\klima_independent_eval_v1\run_unseen.py" --run --stage answer --max-cases 1
```

## Important scientific cautions

- The questions are **candidates**, not truth-verified benchmark questions. The annotation sheet intentionally leaves `gold_label`, official source, evidence quotation and supporting dates blank. For `NO`, require affirmative official evidence of a negative determination; do not infer `NO` from a failed search. Use `UNKNOWN` if available evidence is inadequate.
- Freeze the labels with independent official-source review **before** testing results are inspected; do not assign labels based on the model prediction.
- The 18-question blind set must remain unused for debugging or prompt/retrieval tuning. Use it only after the method, labels and scoring plan have been finalized.
- The canonical `crawler.scripts.query` CLI (as seen in prior supplied logs) does not document a `--reference-date` option, although `AnswerRequest` supports an explicit `reference_date`. The date **appears in each user question**, but this alone does not guarantee that the internal verifier is fixed to 2026-10-15. Current `run_unseen.py` is an exploratory smoke harness, **not yet a fully comparable frozen-date benchmark**. Verify/extend reference-date binding in the existing interface before final scored evaluation.
- The first smoke supports **Semantic RAG only**, using the existing canonical CLI. We should reuse the established V7 runner configuration for a fair comparison with GraphRAG/Hybrid after verifying the local `evaluation/run_answer_benchmark_v4_replay.py` and `crawler/scripts/query.py` interfaces. It would be misleading to compare the CLI Graph backend with V7's structural graph baseline without that check.
- These questions may overlap semantically with historical benchmarks; the runner checks for **exact normalized text** collisions with the two current frozen CSVs. It cannot certify semantic independence.

## What to do next

After the first successful smoke, validate `crawler/scripts/query.py` and `evaluation/run_answer_benchmark_v4_replay.py` so we can build a source-locked evaluation runner for all four methods with explicit `reference_date`, immutable source/dataset signatures, and human-verified gold labels. This avoids extra code rework or new databases.
