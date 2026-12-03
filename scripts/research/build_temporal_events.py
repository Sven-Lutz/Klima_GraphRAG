"""Build the temporal event-candidate store for one snapshot (read-only on ledgers).

Output: a NEW sqlite file bound to the snapshot ID; refuses to overwrite. Each event keeps
unit_id, document sha256, sentence offsets, municipality frames, acquisition time (first ledger
request that stored the document) and the snapshot as system-knowledge time. Candidates only.
"""

from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import time
from pathlib import Path

from research.temporal.heat_planning_events import VERSION, extract

DDL = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY, unit_id TEXT, sha256 TEXT, ags TEXT,
  event_type TEXT, event_time TEXT, granularity TEXT, surface TEXT, ambiguous_dates INTEGER,
  modality TEXT, sentence TEXT, start_char INTEGER, end_char INTEGER, source_url TEXT,
  acquisition_time TEXT, document_publication_time TEXT, review_status TEXT);
CREATE INDEX events_ags ON events(ags, event_time);
CREATE INDEX events_type ON events(event_type, event_time);
"""
TOPIC = ("wärme", "waerme", "heiz", "energie", "klima", "netz")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Event store exists; refusing to overwrite")
    m = json.loads(a.manifest.read_text())
    ledgers = [
        v["path"] for k, v in m["artifacts"].items() if k == "ledger" or k.startswith("source_")
    ]
    a.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.output.with_suffix(".building")
    out = sqlite3.connect(tmp)
    out.executescript(DDL)
    started = time.time()
    seen, counts = set(), collections.Counter()
    for path in ledgers:
        src = sqlite3.connect(f"file:{path}?immutable=1", uri=True)
        acquired = dict(
            src.execute(
                "SELECT sha256, min(at) FROM requests WHERE sha256 IS NOT NULL GROUP BY sha256"
            )
        )
        frames = collections.defaultdict(set)
        urls = {}
        for sha, ags, url in src.execute("SELECT sha256, ags, url FROM associations"):
            frames[sha].add(ags)
            urls.setdefault(sha, url)
        for unit_id, sha, text, heading in src.execute(
            "SELECT unit_id, sha256, text, heading FROM units"
        ):
            if unit_id in seen or not frames.get(sha):
                continue
            seen.add(unit_id)
            body = ((heading or "") + "\n" + text) if heading else text
            if not any(t in body.casefold() for t in TOPIC):
                continue
            for e in extract(body):
                for ags in sorted(frames[sha]):
                    out.execute(
                        "INSERT INTO events(unit_id,sha256,ags,event_type,event_time,granularity,"
                        "surface,ambiguous_dates,modality,sentence,start_char,end_char,source_url,"
                        "acquisition_time,document_publication_time,review_status) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            unit_id,
                            sha,
                            ags,
                            e["event_type"],
                            e["event_time"],
                            e["event_time_granularity"],
                            e["event_time_surface"],
                            int(e["ambiguous_dates"]),
                            e["modality"],
                            e["sentence"],
                            e["start_char"],
                            e["end_char"],
                            urls.get(sha),
                            acquired.get(sha),
                            None,
                            e["review_status"],
                        ),
                    )
                counts[e["event_type"]] += 1
        src.close()
    meta = dict(
        schema="klima-temporal-events-v1",
        snapshot_id=m["snapshot_id"],
        extractor=VERSION,
        built_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        units_scanned=len(seen),
        events_by_type=json.dumps(counts),
        seconds=round(time.time() - started, 1),
        semantics="CANDIDATES_UNREVIEWED; event_time from sentence; publication time unknown",
    )
    out.executemany("INSERT INTO metadata VALUES (?,?)", [(k, str(v)) for k, v in meta.items()])
    out.commit()
    out.close()
    tmp.rename(a.output)
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
