# Klima GraphRAG — Historical Evidence Supplement Index V1

## Purpose

Build a **separate, immutable-by-default SQLite FTS5 index** from the two locally captured Ingolstadt documents already reviewed in the conversation:

- `IN-SOLAR-003.pdf`: seven-page 2023 solar subsidy directive, SHA-256 `0a44389530f25765c038587bc71d83565f26cc62512a28bd2f9f822ab5489aee`.
- `IN-SOLAR-004-financing-decision.pdf`: five-page council financing **proposal**, SHA-256 `6c363d95bfcd828f53e2a694e38a09069a10270465c75cb3507f576ff0b9abb1`.

The first document states the scheme took effect 1 July 2023. The second explicitly describes the original scheme as valid until 31 December 2024 **or until funds were exhausted**, but does not establish whether the proposal was adopted or what happened after 2024. The answer to whether a program existed on **15 October 2026 is UNVERIFIED**. Neither source should be used by itself to claim YES or NO as of that reference date.

The HTML captures `IN-CLIMATE-001.html` and `IN-SOLAR-002.html` are intentionally **not indexed** in V1 because their full content, page metadata, and historical validity have not been independently reviewed.

## Install

Extract `klima_supplement_index_v1.zip` into the project `evaluation/` directory, yielding:

`Klima_GraphRAG/evaluation/klima_supplement_index_v1/build_index.py`

This component requires `pypdf` (already used successfully for your documents), and Python 3.10+ with `sqlite3` supporting FTS5. It imports no crawler modules.

## PowerShell commands (from project root)

```powershell
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_supplement_index_v1\build_index.py" --check
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_supplement_index_v1\build_index.py" --build
& ".\.venv312\Scripts\python.exe" -B ".\evaluation\klima_supplement_index_v1\build_index.py" --search "Förderte die Stadt Ingolstadt zum 15. Oktober 2026 die Installation von Dach-Photovoltaik finanziell?"
```

To use a different captured directory, supply `--source-dir "..."`. The script discovers the latest folder containing both expected captured PDFs if none is supplied. The index is created in `evaluation/coverage_supplements/ingolstadt/derived_indices_v1/index_v1_<source-hash>/` and includes `supplement.sqlite` and `manifest.json`. If the index already exists, the build does not overwrite it. It refuses to index changed files unless a new reviewed version of the script is made.

## Design safeguards

- Frozen V7 database, embeddings, benchmark and checkpoint are **not accessed or changed**.
- Each indexed excerpt carries a provenance link to the original official PDF, source ID, document kind and **page number**.
- SQL FTS search is **lexical**; it is an isolated proof-of-coverage, not a fully integrated Hybrid RAG retrieval improvement.
- The 2023 financing submission is clearly marked as a **proposal**, not assumed to be a final council decision.
- Historical date and validity caveats are recorded in the manifest, not used to auto-label 2026 questions.
- No web requests or recrawling occur.

## Next validation

Compare the NEW-002 old retrieval evidence (0 relevant top-eight snippets) against the new index search. If relevant historical policy passages are now available, the collection-coverage problem has an independent reproducible remedy. **Do not call this an improvement in the production GraphRAG system** until the sidecar index is integrated through a general retrieval adapter and tested on other unseen questions. Verify subsequent official decisions to establish the 2026 gold label independently.
