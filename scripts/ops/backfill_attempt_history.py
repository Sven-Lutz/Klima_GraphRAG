"""Reconstruct archived attempt outcomes from an append-only crawl.log (one-off repair, idempotent).

Rows get provenance 'reconstructed_from_crawl_log'; existing history rows are never changed.
  .venv/bin/python -m scripts.ops.backfill_attempt_history <ledger-dir> --statuses RESOURCE_DEFERRED
"""

import argparse
import json
import sqlite3
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("ledger", type=Path)
ap.add_argument("--statuses", nargs="+", default=["RESOURCE_DEFERRED", "NETWORK_DEFERRED"])
a = ap.parse_args()
rows = []
for line in (a.ledger / "crawl.log").read_text().splitlines():
    try:
        d = json.loads(line)
    except ValueError:
        continue
    if d.get("status") in a.statuses and "ags" in d:
        rows.append((d["ags"], d["status"], json.dumps({k: d.get(k) for k in
                     ("budget", "stored", "topical_units", "sitemap_urls", "stop_reason")})))
with sqlite3.connect(a.ledger / "acquisition.sqlite") as c:
    c.execute("CREATE TABLE IF NOT EXISTS municipality_attempts(ags TEXT NOT NULL, status TEXT NOT"
              " NULL, error TEXT, checked_at TEXT, archived_at TEXT NOT NULL, reason TEXT NOT NULL,"
              " provenance TEXT NOT NULL DEFAULT 'ledger_row')")
    known = set(c.execute("SELECT ags,status,error FROM municipality_attempts"
                          " WHERE provenance='reconstructed_from_crawl_log'"))
    new = [r for r in rows if r not in known]
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    c.executemany("INSERT INTO municipality_attempts VALUES (?,?,?,NULL,?,"
                  "'manual_reset_20261130','reconstructed_from_crawl_log')",
                  [(g, s, e, now) for g, s, e in new])
print(json.dumps(dict(ledger=a.ledger.name, found=len(rows), inserted=len(new))))
