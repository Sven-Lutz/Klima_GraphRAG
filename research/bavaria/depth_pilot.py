"""Evaluate a depth-extension acquisition pilot against the original coverage level (RQ1).

Reads the pilot ledger and its sample manifest (read-only). For every sampled municipality
that was L4 (indexed, no heat-planning passage) in the frozen coverage matrix, it reports
whether the deeper, robots-compliant acquisition found units matching the *same* topic
patterns the coverage matrix uses. A pattern hit is topic vocabulary, not a verified answer.

Usage: python -m research.bavaria.depth_pilot --pilot <dir> --out <report.json>
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from crawler.web.coverage_analysis import TOPICS


def draw_sample(matrix: Path, base_ledger: Path, out: Path, seed: int, per_stratum: int = 8,
                level: str = "L4_INDEXED_NO_TOPIC_PASSAGE_FOUND", exclude=()) -> dict:
    """Seeded, size-stratified sample of one coverage level; writes registry + sample.json."""
    import hashlib
    import random

    rows = [r for r in json.loads(matrix.read_text()) if r["level"] == level]
    conn = sqlite3.connect(f"file:{base_ledger}?mode=ro", uri=True)
    records = dict(conn.execute("SELECT ags, record FROM municipalities"))
    strata = {"<2k": (0, 2000), "2-5k": (2000, 5000), "5-20k": (5000, 20000),
              ">=20k": (20000, 10**9)}
    rng = random.Random(seed)
    sample = []
    for name, (lo, hi) in strata.items():
        pool = sorted(
            (r for r in rows if lo <= (r["population"] or 0) < hi and r["ags"] in records
             and r["ags"] not in set(exclude)),
            key=lambda r: r["ags"],
        )
        sample += [(name, r) for r in rng.sample(pool, min(per_stratum, len(pool)))]
    out.mkdir(parents=True, exist_ok=True)
    (out / "registry.jsonl").write_text("\n".join(records[r["ags"]] for _, r in sample) + "\n")
    meta = dict(
        schema="depth-pilot-sample-v1", seed=seed, frame=f"{matrix.name} {level}",
        base_ledger=str(base_ledger), excluded=len(set(exclude)),
        strata={k: sum(1 for s, _ in sample if s == k) for k in strata},
        sample=[dict(stratum=s, ags=r["ags"], name=r["name"], population=r["population"],
                     orig_documents=r["documents"], orig_units=r["text_units"],
                     orig_requests=r["requests"]) for s, r in sample],
        registry_sha256=hashlib.sha256((out / "registry.jsonl").read_bytes()).hexdigest(),
    )
    (out / "sample.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


def evaluate(pilot: Path) -> dict:
    sample = json.loads((pilot / "sample.json").read_text())
    conn = sqlite3.connect(f"file:{pilot / 'acquisition.sqlite'}?mode=ro", uri=True)
    status = dict(conn.execute("SELECT ags, status FROM municipalities"))
    rows = []
    for item in sample["sample"]:
        ags = item["ags"]
        units = [
            t
            for (t,) in conn.execute(
                "SELECT DISTINCT u.text FROM units u JOIN associations a USING(sha256) "
                "WHERE a.ags=?",
                (ags,),
            )
        ]
        docs = conn.execute(
            "SELECT count(DISTINCT sha256) FROM associations WHERE ags=?", (ags,)
        ).fetchone()[0]
        requests = conn.execute("SELECT count(*) FROM requests WHERE ags=?", (ags,)).fetchone()[0]
        robots_blocked = conn.execute(
            "SELECT count(*) FROM requests WHERE ags=? AND error='ROBOTS_DISALLOW'", (ags,)
        ).fetchone()[0]
        hits = {
            key: sum(bool(re.search(pattern, t, re.I)) for t in units)
            for key, (_, pattern) in TOPICS.items()
        }
        stored_requests = conn.execute(
            "SELECT count(*) FROM requests WHERE ags=? AND sha256 IS NOT NULL", (ags,)
        ).fetchone()[0]
        rows.append(
            dict(
                item,
                pilot_status=status.get(ags),
                pilot_requests=requests,
                pilot_document_requests=stored_requests,
                pilot_documents=docs,
                pilot_units=len(units),
                robots_disallowed=robots_blocked,
                topic_unit_hits=hits,
                heat_planning_found=hits["heat_planning"] > 0,
            )
        )
    by_stratum = {}
    for stratum in sample["strata"]:
        rs = [r for r in rows if r["stratum"] == stratum]
        by_stratum[stratum] = dict(
            n=len(rs),
            heat_planning_found=sum(r["heat_planning_found"] for r in rs),
            reached=sum(r["pilot_documents"] > 0 for r in rs),
        )
    return dict(
        schema="depth-pilot-report-v1",
        sample_seed=sample["seed"],
        frame=sample["frame"],
        n=len(rows),
        reached=sum(r["pilot_documents"] > 0 for r in rows),
        heat_planning_found=sum(r["heat_planning_found"] for r in rows),
        any_climate_topic_found=sum(any(r["topic_unit_hits"].values()) for r in rows),
        topics_found={
            key: sum(r["topic_unit_hits"][key] > 0 for r in rows) for key in TOPICS
        },
        requests_total=sum(r["pilot_requests"] for r in rows),
        documents_total=sum(r["pilot_documents"] for r in rows),
        homepage_only=sum(r["pilot_documents"] <= 1 for r in rows),
        status_counts=Counter(r["pilot_status"] for r in rows),
        by_stratum=by_stratum,
        rows=rows,
        interpretation_limits=[
            "Topic-pattern hit is vocabulary, not a verified answer or policy status.",
            "No hit after 20 documents is not evidence that no information exists.",
            "Sample is 32 municipalities; proportions carry wide uncertainty.",
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.pilot)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=False, indent=1))
    for r in report["rows"]:
        print(r["stratum"], r["name"], r["pilot_status"], "docs", r["orig_documents"], "->",
              r["pilot_documents"], "units", r["orig_units"], "->", r["pilot_units"],
              "heat", r["topic_unit_hits"]["heat_planning"])


if __name__ == "__main__":
    main()
