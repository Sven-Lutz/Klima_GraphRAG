# Klima GraphRAG — targeted coverage supplement (stage 1)

This is a **candidate source capture and provenance package**, not an update to V7 and not an answer-accuracy improvement claim.

## Why

The frozen 2026-10-15 snapshot has 41 Ingolstadt chunks / 15 documents versus 14,418 Munich chunks / 1,045 documents. Six unrelated new policy queries returned mostly the same Ingolstadt administrative pages. Before tuning ranking or generation, stage authoritative sources from the under-covered municipality.

## Install

Extract the `klima_targeted_coverage_v1` folder inside `C:\Users\Sriveni\Desktop\Klima_GraphRAG\evaluation`.

From the project directory in PowerShell:

```powershell
$env:PYTHONUTF8 = "1"
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_targeted_coverage_v1\stage_official_sources.py" --check
```

This validates the manifest **without writing anything or using the network**.

To stage at most two sources as a controlled pilot:

```powershell
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_targeted_coverage_v1\stage_official_sources.py" --fetch --limit 2
```

To stage all eight exact official URLs after the pilot:

```powershell
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_targeted_coverage_v1\stage_official_sources.py" --fetch
```

Outputs are isolated beneath `evaluation/coverage_supplements/ingolstadt/<UTC-run-id>/`. Each downloaded page or PDF is saved byte-for-byte; HTML is additionally converted into simple reviewable text. The capture manifest records SHA-256, retrieval time, source URL, redirect URL and HTTP metadata. A failed URL is reported and does not change any other files.

## Scientific safeguards

1. The frozen V7 SQLite, embeddings, benchmark, and source modules are never opened for writing or modified.
2. Live websites may be revised **after the evaluation reference date (2026-10-15)**; `Last-Modified` is not proof of when a policy was legally in force. Thus every staged item is explicitly `approved_for_model_evidence: false`.
3. City council **proposals** are not enacted policies. Funding for preparation of a climate strategy is not a subsidy to households. A program's historical existence does not prove its validity in October 2026.
4. No automatic broad crawling, no embedding, no data ingestion, no answer generation. Source review and integration are separate next phases.
5. Never use newly staged sources to retroactively replace the frozen heldout benchmark. Evaluate a new version on independently labeled development questions and preserve untouched final tests.

## Next after capture

Review and date-qualify primary source documents; inspect existing crawler import schema and indexing; use a **new versioned, separate** supplement database/index to compare baseline retrieval against extended retrieval on the same held-out question set. Do not copy documents into V7's frozen snapshot. Record document-level provenance and approved effective-date ranges before evidence becomes answerable.
