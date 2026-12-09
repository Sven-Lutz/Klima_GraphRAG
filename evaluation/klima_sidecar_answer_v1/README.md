# Klima GraphRAG — opt-in historical sidecar answer integration (V1)

This is an experimental **answer-generation integration path**, not a change to
V7 production. It imports the frozen V7 `CanonicalAnswerGenerator` to produce
the standard snapshot-bound answer with explicit reference date, then calls
the **same Ollama generation provider** for an extractive quotation audit with
both standard V7 passages (B1...) and additional sidecar passages (S1...).

External historical PDFs **never impersonate V7 evidence** and NEVER change
its YES/NO/UNKNOWN verdict. The supplemental historical evidence is displayed
with PDF page, official URL, source SHA-256, and status UNVERIFIED for 2026.
It is an opt-in pilot only for Ingolstadt solar questions as of 2026-10-15.

## Install

Download the ZIP and extract directly into the Klima_GraphRAG `evaluation`
folder; it creates `evaluation/klima_sidecar_answer_v1/`.

## PowerShell — preflight (no Ollama call, no writes)

```powershell
cd 'C:\Users\Sriveni\Desktop\Klima_GraphRAG'
& '.\.venv312\Scripts\python.exe' -B '.\evaluation\klima_sidecar_answer_v1\run_sidecar_answer.py' --check
```

This validates that the five local V7 source files have the same hashes as
those provided for this implementation, the sidecar index schema and historic
source hashes, and the expected frozen database paths exist. If there is a
mismatch, STOP: do not overwrite any original files. The index must already
exist at `evaluation/coverage_supplements/ingolstadt/derived_indices_v1/index_v1_d6b429cc17d985fc/`.

## PowerShell — first opt-in answer run

```powershell
$env:PYTHONPATH = (Get-Location).Path
$env:PYTHONUTF8 = '1'
$env:KLIMA_POLICY_CLAIMS_V1 = '1'
& '.\.venv312\Scripts\python.exe' -B '.\evaluation\klima_sidecar_answer_v1\run_sidecar_answer.py' --run
```

The pilot defaults to NEW-002 (Ingolstadt rooftop PV subsidy), 2026-10-15,
Semantic RAG top 8, and Ollama `llama3.1:8b`. It creates an isolated folder
under `evaluation/sidecar_answer_runs_v1/` with an append-only canonical answer
lifecycle log and the two-channel `two_channel_answer.json` result.

Run `--run --skip-extraction` to skip the second Ollama call while still
capturing the canonical answer and sidecar provenance.

## What the outputs mean

- `canonical_answer_result`: original V7 answer, citation registry, and
  grounding verification; only its own frozen-snapshot evidence can change
  its verdict.
- `sidecar.historical_evidence`: historical PDF passages with provenance,
  page numbers and separate S1... labels.
- `sidecar.verified_extractive_quotes`: LLM-selected quotations accepted
  **only** if literally present in the cited passage; this is not semantic
  verification or proof of 2026 subsidy eligibility.
- `sidecar.status_as_of_reference_date`: always `UNVERIFIED` in this pilot.

## Limitations

The new evidence is passed to the same Ollama provider in a second,
quotation-only generation pass. It is **not injected into the canonical
answer generator** and cannot change V7 policy classification; doing so
would violate its snapshot binding and provenance contract. Do not describe
this as a validated production accuracy improvement. To enable a 2026
verdict from supplemented evidence, a new formally reviewed evidence
registry and temporal decision rules are needed.

The script does not make web requests other than to the locally configured
Ollama endpoint; reads the frozen SQLite in canonical read-only fashion and
the sidecar SQLite with read-only URI. It never writes to the original V7
files, benchmark, embeddings or sidecar index.
