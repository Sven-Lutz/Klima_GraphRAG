#!/usr/bin/env python3
"""One-command, resumable, read-only V7 answer evaluation.

Does not modify the crawler database, lexical index, or the reserved test set.
Only standard-library dependencies; runs the project's existing canonical CLI.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
QUESTION_DIR = ROOT / "evaluation" / "klima_independent_eval_v2" / "questions"
DB = ROOT / "crawler/data/db/FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite"
MANIFEST_DB = Path(str(DB) + ".manifest.json")
LEXICAL = ROOT / "crawler/data/db/FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite"
MODELS = ("llama3.1:8b",)
DATE = "2026-10-15"
RUN_ROOT = ROOT / "evaluation" / "klima_finish_runs"
FIELDS = {"question_id", "split", "municipality_id", "municipality", "language", "category", "reference_date", "question"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_questions(split: str) -> list[dict[str, str]]:
    mf = json.loads((QUESTION_DIR / "manifest.json").read_text(encoding="utf-8"))
    filename = f"unseen_{split}_v2.csv"
    path = QUESTION_DIR / filename
    if digest(path) != mf["sha256"][filename]:
        raise RuntimeError(f"Question integrity check failed: {filename}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not FIELDS.issubset(reader.fieldnames or []):
            raise RuntimeError(f"Missing question columns: {filename}")
        rows = list(reader)
    expected = 54 if split == "dev" else 18
    if len(rows) != expected or len({r["question_id"] for r in rows}) != expected:
        raise RuntimeError(f"Expected {expected} unique {split} questions")
    if any(r["reference_date"] != DATE or r["split"] != split for r in rows):
        raise RuntimeError("Wrong split or reference date in question CSV")
    if any(r["municipality_id"] not in mf["municipalities"] for r in rows):
        raise RuntimeError("Unknown municipality in question CSV")
    return rows


def official_source_count(obj: dict, municipality: str) -> int:
    # Strictly a host-presence heuristic; NOT validation of source relevance or policy.
    from urllib.parse import urlsplit
    labels = {
        "09161000": "ingolstadt", "09162000": "muenchen",
        "09362000": "regensburg", "09462000": "bayreuth",
        "09562000": "erlangen", "09563000": "fuerth",
        "09564000": "nuernberg", "09663000": "wuerzburg",
        "09761000": "augsburg",
    }
    host_suffix = labels.get(municipality, "") + ".de"
    return sum(
        (urlsplit(i.get("document", {}).get("source_url", "")).hostname or "")
        .lower().removeprefix("www.").endswith(host_suffix)
        for i in obj.get("retrieval_result", {}).get("items", [])
    )


def files_check() -> None:
    required = [
        ROOT / "crawler/scripts/query.py", DB, MANIFEST_DB, LEXICAL,
        ROOT / "crawler/core/answer_context.py",
        ROOT / "crawler/core/answer_generation.py",
        QUESTION_DIR / "manifest.json",
        QUESTION_DIR / "independent_gold_review_template_v2.csv",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.is_file()]
    if missing:
        raise RuntimeError("Required existing project files missing:\n  " + "\n  ".join(missing))
    dev, blind = load_questions("dev"), load_questions("blind")
    if len({r["question_id"] for r in dev + blind}) != 72:
        raise RuntimeError("Dev and reserved test must contain 72 distinct IDs")
    city = Counter(r["municipality_id"] for r in dev + blind)
    if len(city) != 9 or set(city.values()) != {8}:
        raise RuntimeError("Nine-city question split integrity failed")
    for path in (ROOT / "crawler/core/answer_context.py", ROOT / "crawler/core/answer_generation.py"):
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    print("PREFLIGHT OK: nine cities, 54 dev, 18 reserved test, immutable V7 files present")


def verify_ollama(model: str) -> None:
    url = os.environ.get("KLIMA_OLLAMA_BASE", "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=6) as response:
            models = json.load(response).get("models", [])
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise RuntimeError(f"Ollama not reachable at {url}: {exc}. Start Ollama and retry.") from exc
    available = {m.get("name", "") for m in models}
    if model not in available and model.removesuffix(":latest") not in available:
        raise RuntimeError(f"Model {model} is missing in Ollama. Installed: {', '.join(sorted(available)) or 'none'}")
    print("OLLAMA PREFLIGHT OK:", model)


def manifest_for(mode: str, model: str, cases: list[dict[str, str]]) -> dict:
    files = {
        "crawler/core/answer_context.py": ROOT / "crawler/core/answer_context.py",
        "crawler/core/answer_generation.py": ROOT / "crawler/core/answer_generation.py",
        "crawler/scripts/query.py": ROOT / "crawler/scripts/query.py",
        "evaluation/klima_finish_project.py": Path(__file__),
        "questions": QUESTION_DIR / ("unseen_blind_v2.csv" if mode == "blind" else "unseen_dev_v2.csv"),
    }
    return {
        "schema": "klima-release-eval-1", "mode": mode, "model": model,
        "date": DATE, "retrieval_mode": "semantic_lexical", "top_k": 20,
        "prompt_version": "grounded-answer-v4",
        "evidence_items": 8, "evidence_characters": 24000,
        "claim_ledger": False,
        "sha256": {name: digest(path) for name, path in files.items()},
        "case_ids": [r["question_id"] for r in cases],
    }


def configuration_folder(mode: str, manifest: dict) -> Path:
    """Keep answer runs from different code/configuration hashes separate."""
    signature = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    return RUN_ROOT / f"{mode}_{signature}"


def ordered_across_cities(cases: list[dict]) -> list[dict]:
    """First pass samples all nine cities before later city-specific cases."""
    cities = sorted({row["municipality_id"] for row in cases})
    buckets = {city: [r for r in cases if r["municipality_id"] == city] for city in cities}
    return [row for ix in range(max(map(len, buckets.values()), default=0))
            for city in cities for row in buckets[city][ix:ix + 1]]


def attempt_counts(path: Path) -> Counter:
    """Count attempts across interrupted invocations; no automatic infinite retry."""
    counts = Counter()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("question_id"):
                counts[rec["question_id"]] += 1
    return counts


def should_run(row: dict, latest: dict, counts: Counter, max_attempts: int) -> bool:
    qid = row["question_id"]
    if counts[qid] >= max_attempts:
        return False
    last = latest.get(qid)
    return last is None or prediction(last) in {"RUN_ERROR", "UNPARSEABLE"}


def load_results(path: Path) -> dict[str, dict]:
    completed = {}
    if not path.exists():
        return completed
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                # A line interrupted mid-write does not invalidate earlier completed cases.
                continue
            completed[rec["question_id"]] = rec
    return completed


def prediction(rec: dict) -> str:
    if rec.get("status") != "completed":
        return "RUN_ERROR"
    output = rec.get("result") or {}
    status = str(output.get("status", "")).lower()
    if status == "insufficient_evidence":
        return "UNKNOWN"
    if status != "answered":
        return "RUN_ERROR" if status in {"generation_failed", "grounding_failed", ""} else "UNPARSEABLE"
    answer = str(output.get("answer_text", "")).lstrip()
    match = re.match(r"^(YES|NO):(?:\s|$)", answer)
    return match.group(1) if match else "UNPARSEABLE"


def verified_gold() -> dict[str, str]:
    path = QUESTION_DIR / "independent_gold_review_template_v2.csv"
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            label = (row.get("gold_label") or "").strip().upper()
            if label == "INSUFFICIENT_EVIDENCE":
                label = "UNKNOWN"
            if label not in {"YES", "NO", "UNKNOWN"}:
                continue
            # A label alone is NOT verified gold for dated local-policy research.
            if not all((row.get(field) or "").strip() for field in
                       ("official_source_url", "quoted_evidence", "as_of_date_supported", "reviewer")):
                continue
            result[row["question_id"]] = label
    return result


def create_report(mode: str, cases: list[dict], folder: Path) -> dict:
    results = load_results(folder / "results.jsonl")
    gold = verified_gold()
    summary_rows = []
    pred_count: Counter = Counter()
    run_status: Counter = Counter()
    per_city: dict[str, Counter] = defaultdict(Counter)
    evaluated = 0
    matched = 0
    for row in cases:
        rec = results.get(row["question_id"], {})
        pred = prediction(rec) if rec else "NOT_RUN"
        obj = rec.get("result") or {}
        runstat = rec.get("status", "not_run")
        run_status[runstat] += 1
        pred_count[pred] += 1
        per_city[row["municipality"]][pred] += 1
        gold_label = gold.get(row["question_id"], "")
        match = ""
        if gold_label and pred in {"YES", "NO", "UNKNOWN"}:
            evaluated += 1
            matched += (gold_label == pred)
            match = "YES" if gold_label == pred else "NO"
        citations = obj.get("citations") or []
        selected = obj.get("evidence_selection") or {}
        urls = sorted(set(c.get("source_url", "") for c in citations if c.get("source_url")))
        summary_rows.append({
            "question_id": row["question_id"],
            "municipality": row["municipality"], "language": row["language"],
            "category": row["category"], "question": row["question"],
            "run_status": runstat, "answer_status": obj.get("status", ""),
            "prediction": pred, "verified_gold": gold_label, "matches_gold": match,
            "citation_count": len(citations), "citation_urls": " | ".join(urls),
            "selected_evidence_count": len(selected.get("selected_evidence_ids", [])),
            "warnings": " | ".join(obj.get("warnings") or []),
            "answer_text": obj.get("answer_text", ""),
            "stderr_tail": rec.get("stderr_tail", "")[-1200:] if rec else "",
        })
    headers = list(summary_rows[0]) if summary_rows else []
    with (folder / "summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(summary_rows)
    unrun = pred_count.get("NOT_RUN", 0)
    errors = pred_count.get("RUN_ERROR", 0) + pred_count.get("UNPARSEABLE", 0)
    covered = len(cases) - unrun
    lines = [
        f"# Klima GraphRAG — {mode} answer-evaluation report",
        "", f"Reference date: **{DATE}**. Frozen V7 database; hybrid semantic+lexical top-20; answer budget eight items/24,000 characters.",
        "", f"- Cases processed: **{covered}/{len(cases)}**", 
        f"- YES: **{pred_count['YES']}**; NO: **{pred_count['NO']}**; UNKNOWN/abstained: **{pred_count['UNKNOWN']}**",
        f"- Failed/unparseable runs: **{errors}**; not run: **{unrun}**",
        f"- Answers with resolved citations: **{sum(bool((results.get(r['question_id'],{}).get('result') or {}).get('citations')) for r in cases)}/{len(cases)}**",
        "",
        "## Accuracy and verification",
        "",
    ]
    if evaluated:
        lines.append(f"Independently reviewed cases with a source, quote, date and reviewer: **{evaluated}**; matched prediction: **{matched}/{evaluated} ({matched/evaluated:.1%})**. This is a reviewed subset only, NOT full-set accuracy.")
    else:
        lines.append("**Accuracy cannot be computed:** the independent gold-review template has no fully reviewed, source-backed labels. YES/NO prediction counts are not accuracy.")
    lines.extend([
        "", "Abstention is not automatically wrong: missing/ambiguous historical evidence may require UNKNOWN. Valid citation identifiers alone do not prove semantic correctness.",
        "", "## Per-city outputs", "",
        "| City | YES | NO | UNKNOWN | Errors | Not run |", "|---|---:|---:|---:|---:|---:|",
    ])
    for city, values in sorted(per_city.items()):
        lines.append(f"| {city} | {values['YES']} | {values['NO']} | {values['UNKNOWN']} | {values['RUN_ERROR'] + values['UNPARSEABLE']} | {values['NOT_RUN']} |")
    lines.extend([
        "", "## Completion gate", "",
        "- [" + ("x" if not unrun and not errors else " ") + "] All selected cases executed without CLI failure",
        "- [ ] Independent human/source-backed labels reviewed for the development set",
        "- [ ] Final source-faithfulness and dated policy claims reviewed",
        "- [ ] Only after development freeze, run the reserved 18-case test once",
        "", "`summary.csv` contains answer text, citation URLs, predicted class and review fields for every case.",
        "`results.jsonl` contains the complete preserved CLI JSON output for audit and resume.",
        "", f"Generated (UTC): {utcnow()}",
    ])
    (folder / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"total":len(cases), "processed":covered, "errors":errors, "unrun":unrun,
            "predictions":dict(pred_count), "verified_gold_count":evaluated}


def run_one(row: dict, model: str, folder: Path, timeout: int) -> dict:
    log_path = folder / "answer_run_log.jsonl"
    cmd = [sys.executable, "-B", "-m", "crawler.scripts.query",
        "--db", str(DB), "--manifest", str(MANIFEST_DB),
        "--lexical-db", str(LEXICAL),
        "--mode", "semantic_lexical", "--top-k", "20",
        "--municipality-id", row["municipality_id"],
        "--reference-date", row["reference_date"],
        "--answer", "--answer-run-log", str(log_path),
        "--prompt-version", "grounded-answer-v4",
        "--generation-model", model, "--generation-temperature", "0",
        "--generation-seed", "42", "--generation-timeout-seconds", "360",
        "--max-output-tokens", "768", "--max-evidence-items", "8",
        "--max-evidence-characters", "24000", "--output", "json", row["question"]]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "KLIMA_POLICY_CLAIMS_V1": "0"}
    started_at = utcnow()
    try:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, encoding="utf-8",
                              errors="replace", capture_output=True, timeout=timeout)
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            result = None
        # A JSON document with generation_failed/grounding_failed is NOT success.
        answer_status = result.get("status") if isinstance(result, dict) else None
        if proc.returncode == 0 and answer_status in ("answered", "insufficient_evidence"):
            status = "completed"
        elif proc.returncode == 0 and isinstance(result, dict):
            status = "answer_failed"
        else:
            status = "cli_failed"
        rec = {"status":status, "exit_code":proc.returncode, "result":result,
               "stderr_tail":proc.stderr[-1500:], "stdout_tail":proc.stdout[-1500:] if result is None else ""}
    except subprocess.TimeoutExpired as exc:
        rec = {"status":"timeout", "exit_code":None, "result":None,
               "stderr_tail":str(exc)[-1500:], "stdout_tail":""}
    except Exception as exc:
        rec = {"status":"process_error", "exit_code":None, "result":None,
               "stderr_tail":f"{type(exc).__name__}: {exc}", "stdout_tail":""}
    return {**rec, "question_id":row["question_id"],
            "question":row["question"], "municipality_id":row["municipality_id"],
            "started_at":started_at, "finished_at":utcnow()}


def main() -> int:
    ap = argparse.ArgumentParser(description="Resume-safe V7 municipal QA completion evaluation")
    ap.add_argument("--mode", choices=("check", "plan", "quick", "dev", "blind", "report"), default="dev")
    ap.add_argument("--model", default="llama3.1:8b")
    ap.add_argument("--max-cases", type=int, default=0, help="Optional dev limit (for interruption-safe batches)")
    ap.add_argument("--max-attempts", type=int, default=2,
                    help="Maximum attempts per failed question in this code-version run")
    ap.add_argument("--stop-after-errors", type=int, default=2,
                    help="Stop after this many consecutive errors (0 disables)")
    ap.add_argument("--timeout", type=int, default=950, help="Whole CLI timeout per question, seconds")
    ap.add_argument("--unlock-blind", action="store_true", help="Explicit permission; requires all dev to be finished")
    ap.add_argument("--skip-ollama-preflight", action="store_true", help="For offline testing only")
    args = ap.parse_args()
    if (args.max_cases < 0 or args.timeout < 1 or args.max_attempts < 1
            or args.stop_after_errors < 0):
        ap.error("Invalid --max-cases, --timeout, --max-attempts or --stop-after-errors")
    files_check()
    if args.mode == "check":
        return 0
    mode = "dev" if args.mode in ("report", "plan") else args.mode
    if mode == "blind":
        if not args.unlock_blind:
            ap.error("Reserved 18-case test is locked. Use --unlock-blind only after development review.")
        dev = load_questions("dev")
        dev_manifest = manifest_for("dev", args.model, dev)
        dev_results = load_results(configuration_folder("dev", dev_manifest) / "results.jsonl")
        if not all(prediction(dev_results.get(q["question_id"], {})) in {"YES", "NO", "UNKNOWN"}
                   for q in dev):
            ap.error("Blind test remains locked: all 54 development answers must complete without errors")
        if len(verified_gold()) != len(dev):
            ap.error("Blind test remains locked: 54 source-backed development gold labels need review")
    cases = load_questions("blind" if mode == "blind" else "dev")
    if mode == "quick":
        chosen = {}
        for item in cases:
            chosen.setdefault(item["municipality_id"], item)
        for item in cases:
            if item["question_id"] == "NEW-039":
                chosen[item["municipality_id"]] = item
        cases = list(chosen.values())
    if args.max_cases and mode == "blind":
        ap.error("Do not partially inspect the blind test")
    desired_manifest = manifest_for(mode, args.model, cases)
    folder = configuration_folder(mode, desired_manifest)
    if args.mode == "report":
        if not folder.is_dir():
            raise RuntimeError(f"No results yet: {folder}")
        stats = create_report(mode, cases, folder)
        print(json.dumps(stats, indent=2))
        print("REPORT:", folder / "report.md")
        return 0
    if args.mode == "plan":
        latest = load_results(folder / "results.jsonl")
        counts = attempt_counts(folder / "results.jsonl")
        pending = [row for row in ordered_across_cities(cases)
                   if should_run(row, latest, counts, args.max_attempts)]
        print(f"DEV PLAN: {len(pending)} eligible questions across 9 cities; no model calls or file changes")
        print("VERSION-ISOLATED OUTPUT:", folder)
        for row in pending[:9]:
            print("  ", row["question_id"], row["municipality"], row["category"])
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    manifest_path = folder / "run_manifest.json"
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if existing != desired_manifest:
            raise RuntimeError(f"Run settings/code changed since this checkpoint. Preserve or move {folder} before starting a new configuration.")
    else:
        manifest_path.write_text(json.dumps(desired_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    results_path = folder / "results.jsonl"
    already = load_results(results_path)
    counts = attempt_counts(results_path)
    pending = [row for row in ordered_across_cities(cases)
               if should_run(row, already, counts, args.max_attempts)]
    if args.max_cases:
        pending = pending[:args.max_cases]
    print(f"RUN {mode.upper()}: {len(cases)} total cases, {len(pending)} to execute this invocation")
    print(f"VERSION-ISOLATED OUTPUT: {folder}", flush=True)
    if pending and not args.skip_ollama_preflight:
        verify_ollama(args.model)
    try:
        consecutive_errors = 0
        for ix, row in enumerate(pending, 1):
            print(f"[{ix}/{len(pending)}] {row['question_id']} {row['municipality']} ({row['category']})", flush=True)
            rec = run_one(row, args.model, folder, args.timeout)
            rec["attempt"] = counts[row["question_id"]] + 1
            with results_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            outcome = prediction(rec)
            print(f"    {rec['status']}: {outcome}", flush=True)
            consecutive_errors = consecutive_errors + 1 if outcome in {"RUN_ERROR", "UNPARSEABLE"} else 0
            if args.stop_after_errors and consecutive_errors >= args.stop_after_errors:
                print("STOP EARLY: repeated errors; saved results remain resumable.", flush=True)
                break
    except KeyboardInterrupt:
        print("Interrupted safely; completed question results were already saved.")
    finally:
        stats = create_report(mode, cases, folder)
        print("OUTPUT:", folder / "report.md")
        print("REVIEW:", folder / "summary.csv")
        print("RESULT:", json.dumps(stats, ensure_ascii=False))
    return 0 if stats["unrun"] == 0 and stats["errors"] == 0 else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, OSError) as exc:
        print("STOP:", exc, file=sys.stderr)
        raise SystemExit(1)
