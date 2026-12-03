"""Targeted recovery of homepages dropped for a missing Content-Type, into a NEW ledger.

The frozen base ledger is opened read-only and never written. The URL list (with request
provenance) is derived deterministically from it and frozen to disk before any network
access. Crawling reuses ``acquisition.crawl_one`` unchanged in policy: robots.txt, crawl
delay, per-host pacing, redirect/host limits, body and storage limits, sequential (1 worker).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from research.bavaria import acquisition as crawl

SELECT = (
    "SELECT r.id, r.ags, r.url, r.final_url, r.status, r.bytes, r.at, m.record "
    "FROM requests r JOIN municipalities m USING(ags) "
    "WHERE r.status=200 AND r.sha256 IS NULL AND (r.media_type IS NULL OR r.media_type='') "
    "AND r.url NOT LIKE '%/robots.txt' ORDER BY r.ags"
)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-db", type=Path, required=True)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--max-docs", type=int, default=4)
    p.add_argument("--plan-only", action="store_true")
    args = p.parse_args()
    base = args.base_db.resolve(strict=True)
    if base == args.db.resolve():
        raise SystemExit("Recovery ledger must differ from the frozen base")
    args.root.mkdir(parents=True, exist_ok=True)
    plan_path = args.root / "RECOVERY_URLS.json"
    with sqlite3.connect(base.as_uri() + "?mode=ro", uri=True) as c:
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute(SELECT)]
    plan = dict(
        schema="homepage-recovery-plan-v1",
        reason="HTTP 200 without Content-Type; dropped by the pre-fix media filter",
        base_db=str(base),
        base_db_sha256=hashlib.sha256(base.read_bytes()).hexdigest(),
        selection_sql=SELECT,
        entries=[
            dict(
                ags=r["ags"],
                name=json.loads(r["record"])["name"],
                url=r["url"],
                base_request_id=r["id"],
                base_final_url=r["final_url"],
                base_bytes=r["bytes"],
                base_requested_at=r["at"],
            )
            for r in rows
        ],
    )
    if plan_path.exists():
        frozen = json.loads(plan_path.read_text())
        if frozen["entries"] != plan["entries"]:
            raise SystemExit("Frozen URL list differs from base selection; refusing to continue")
    else:
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    print(f"plan: {len(rows)} homepages, frozen at {plan_path}")
    if args.plan_only:
        return
    if not args.db.exists():
        registry = args.root / "registry.jsonl"
        registry.write_text("".join(r["record"] + "\n" for r in rows))
        crawl.initialize(args.db, registry)
        with crawl.connect(args.db) as conn:
            for key, value in (
                ("base_database_sha256", plan["base_db_sha256"]),
                ("base_database_path", str(base)),
                ("recovery_plan_sha256", hashlib.sha256(plan_path.read_bytes()).hexdigest()),
                ("media_filter", "effective_media-v1 (HTML sniff only without Content-Type)"),
            ):
                conn.execute("INSERT INTO metadata VALUES (?,?)", (key, value))
    with crawl.connect(args.db) as conn:
        pending = conn.execute(
            "SELECT * FROM municipalities WHERE status='NOT_CHECKED' ORDER BY ags"
        ).fetchall()
    for row in pending:
        print(
            json.dumps(dict(result=crawl.crawl_one(args.db, args.root, row, args.max_docs))),
            flush=True,
        )


if __name__ == "__main__":
    main()
