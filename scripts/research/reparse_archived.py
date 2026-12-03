"""Re-parse archived documents whose original ingest produced no text, into a NEW ledger.

No network access: bodies are read from the archived originals (sha256-verified). Source
ledgers are opened read-only. Only documents for which the CURRENT parser yields segments enter
the new ledger; the plan records every candidate with its outcome and the parser's sha256.
Publication is a separate step (build_snapshot.py -> new snapshot, `./klima use`, rollback by
switching back). Nothing archived is replaced or deleted.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sqlite3
from pathlib import Path

from crawler.core.models import FetchResult
from crawler.core.parsers import html_parser
from crawler.core.parsers.html_parser import parse_html
from crawler.core.parsers.pdf_parser import parse_pdf
from research.bavaria import acquisition as acq


def body_of(raw_path):
    data = Path(raw_path).read_bytes()
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--db", type=Path, required=True, help="new ledger (must not exist)")
    p.add_argument("--root", type=Path, required=True, help="new original root")
    p.add_argument("--plan-only", action="store_true")
    a = p.parse_args()
    if a.db.exists():
        raise SystemExit("New ledger already exists; refusing to overwrite")
    m = json.loads(a.manifest.read_text())
    ledgers = [m["artifacts"]["ledger"]["path"], *m.get("source_ledger_order", [])]
    parser_sha = hashlib.sha256(Path(html_parser.__file__).read_bytes()).hexdigest()
    plan, records = [], {}
    for ledger in ledgers:
        with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as c:
            c.row_factory = sqlite3.Row
            for row in c.execute("SELECT ags, record FROM municipalities"):
                records.setdefault(row["ags"], row["record"])
            for row in c.execute(
                "SELECT d.sha256, d.raw_path, a.ags, a.url, a.authority FROM documents d "
                "JOIN associations a USING(sha256) WHERE d.parse_status='EMPTY_OR_PARSE_FAILED' "
                "ORDER BY d.sha256, a.ags"
            ):
                entry = dict(row, ledger=ledger)
                try:
                    body = body_of(row["raw_path"])
                    if hashlib.sha256(body).hexdigest() != row["sha256"]:
                        entry["outcome"] = "ORIGINAL_HASH_MISMATCH"
                    else:
                        fr = FetchResult(row["url"], 200, "text/html", body, {})
                        parsed = (
                            parse_pdf(fr, row["url"])
                            if body.startswith(b"%PDF")
                            else parse_html(fr, row["url"])
                        )
                        entry["media"] = "pdf" if body.startswith(b"%PDF") else "html"
                        entry["segments"] = len(parsed.segments)
                        entry["outcome"] = "TEXT_RECOVERED" if parsed.segments else "STILL_EMPTY"
                        entry["_body"] = body
                except OSError as exc:
                    entry["outcome"] = "ORIGINAL_UNREADABLE:" + type(exc).__name__
                plan.append(entry)
    a.root.mkdir(parents=True, exist_ok=True)
    summary = {}
    for e in plan:
        summary[e["outcome"]] = summary.get(e["outcome"], 0) + 1
    (a.root / "REPARSE_PLAN.json").write_text(
        json.dumps(
            dict(
                schema="klima-reparse-plan-v1",
                parent_manifest=str(a.manifest),
                parser_sha256=parser_sha,
                network_access=False,
                summary=summary,
                documents=[{k: v for k, v in e.items() if k != "_body"} for e in plan],
            ),
            ensure_ascii=False,
            indent=1,
        )
    )
    print(json.dumps(summary))
    if a.plan_only:
        return
    recovered = [e for e in plan if e["outcome"] == "TEXT_RECOVERED"]
    registry = a.root / "registry.jsonl"
    registry.write_text(
        "".join(records[ags] + "\n" for ags in sorted({e["ags"] for e in recovered}))
    )
    acq.initialize(a.db, registry)
    for e in recovered:
        acq.store_document(
            a.db,
            a.root,
            e["ags"],
            e["url"],
            "application/pdf" if e.get("media") == "pdf" else "text/html; reparse",
            e["_body"],
            e["authority"],
        )
    with sqlite3.connect(a.db) as c:
        units = c.execute("SELECT count(*) FROM units").fetchone()[0]
        docs = c.execute(
            "SELECT count(*) FROM documents WHERE parse_status='TEXT_EXTRACTED'"
        ).fetchone()[0]
    print(
        json.dumps(
            dict(documents=docs, units=units, municipalities=len(set(e["ags"] for e in recovered)))
        )
    )


if __name__ == "__main__":
    main()
