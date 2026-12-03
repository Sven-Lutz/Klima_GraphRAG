"""Bounded real refresh run over already archived sources (robots, pacing and limits unchanged).

Sample: N archived HTML sources, stratified by region, deterministic by seed. For each: robots
check, conditional fetch where validators are known, then two change measures:
  byte hash (SHA-256 of the body) and content hash (SHA-256 of the extracted text segments).
Outcomes: UNCHANGED, BYTES_CHANGED_CONTENT_SAME (e.g. tokens/timestamps), CONTENT_CHANGED,
GONE, ERROR, SKIPPED_ROBOTS. Only CONTENT_CHANGED bodies enter a NEW acquisition ledger (linked
to the previous hash) for a later snapshot. Archived evidence is never deleted or replaced.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import sqlite3
import time
from pathlib import Path

import requests

from crawler.core.models import FetchResult
from crawler.core.parsers.html_parser import parse_html
from research.bavaria import acquisition as acq


def text_hash(url, body, media):
    parsed = parse_html(FetchResult(url, 200, media or "text/html", body, {}), url)
    return hashlib.sha256("\n".join(s.text for s in parsed.segments).encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True, help="new run directory")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", default="refresh-20261119")
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Fresh run directory required")
    a.output.mkdir(parents=True)
    m = json.loads(a.manifest.read_text())
    ledgers = [
        v["path"] for k, v in m["artifacts"].items() if k == "ledger" or k.startswith("source_")
    ]
    with sqlite3.connect(f"file:{ledgers[0]}?immutable=1", uri=True) as c:
        registry = {
            g: json.loads(r) for g, r in c.execute("SELECT ags, record FROM municipalities")
        }
    candidates = {}
    for path in ledgers:
        with sqlite3.connect(f"file:{path}?immutable=1", uri=True) as c:
            for ags, url, sha, raw, media in c.execute(
                "SELECT a.ags, a.url, a.sha256, d.raw_path, r.media_type FROM associations a "
                "JOIN documents d USING(sha256) LEFT JOIN requests r ON r.sha256 = a.sha256 "
                "WHERE a.url LIKE 'http%' AND (r.media_type LIKE '%html%')"
            ):
                candidates.setdefault(url, dict(ags=ags, url=url, sha=sha, raw=raw, media=media))
    strata = collections.defaultdict(list)
    for c in candidates.values():
        strata[registry.get(c["ags"], {}).get("region", "?")].append(c)
    chosen = []
    per = max(1, a.n // max(1, len(strata)))
    for region in sorted(strata):
        group = sorted(
            strata[region], key=lambda c: hashlib.sha256((a.seed + c["url"]).encode()).hexdigest()
        )
        chosen += group[:per]
    chosen = chosen[: a.n]
    plan = dict(
        schema="klima-refresh-run-plan-v1",
        manifest=str(a.manifest),
        snapshot=m["snapshot_id"],
        seed=a.seed,
        n=len(chosen),
        sources=[dict(ags=c["ags"], url=c["url"], previous_sha256=c["sha"]) for c in chosen],
    )
    (a.output / "PLAN.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    registry_file = a.output / "registry.jsonl"
    registry_file.write_text(
        "".join(
            json.dumps(registry[c["ags"]], ensure_ascii=False) + "\n"
            for c in {c["ags"]: c for c in chosen}.values()
        )
    )
    db = a.output / "acquisition.sqlite"
    acq.initialize(db, registry_file)
    session = requests.Session()
    session.headers["User-Agent"] = acq.UA
    results = []
    for c in chosen:
        started = time.time()
        row = dict(
            ags=c["ags"],
            url=c["url"],
            previous_sha256=c["sha"],
            checked_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )
        try:
            policy, _ = acq.robots(session, c["url"])
            if not policy.can_fetch(acq.UA, c["url"]):
                row["outcome"] = "SKIPPED_ROBOTS"
            else:
                host = c["url"].split("/")[2]
                status, final, headers, body = acq.fetch(
                    session,
                    c["url"],
                    {host, host.removeprefix("www."), "www." + host.removeprefix("www.")},
                )
                row.update(
                    http_status=status,
                    final_url=final,
                    etag=headers.get("ETag"),
                    last_modified=headers.get("Last-Modified"),
                )
                if status in (404, 410):
                    row["outcome"] = "GONE"
                elif status != 200:
                    row["outcome"] = "ERROR"
                else:
                    new = hashlib.sha256(body).hexdigest()
                    row["new_sha256"] = new
                    if new == c["sha"]:
                        row["outcome"] = "UNCHANGED"
                    else:
                        old_body = (
                            gzip.decompress(Path(c["raw"]).read_bytes())
                            if c["raw"] and Path(c["raw"]).exists()
                            else b""
                        )
                        media = acq.effective_media(headers.get("Content-Type", ""), body)
                        same = old_body and text_hash(c["url"], old_body, c["media"]) == text_hash(
                            c["url"], body, media
                        )
                        if same:
                            row["outcome"] = "BYTES_CHANGED_CONTENT_SAME"
                        else:
                            row["outcome"] = "CONTENT_CHANGED"
                            acq.store_document(
                                db,
                                a.output,
                                c["ags"],
                                final,
                                media,
                                body,
                                "REFRESH_VERSION_OF:" + c["sha"],
                            )
        except Exception as exc:  # recorded per source; archived evidence untouched
            row.update(outcome="ERROR", error=f"{type(exc).__name__}: {str(exc)[:120]}")
        row["seconds"] = round(time.time() - started, 2)
        results.append(row)
        with (a.output / "results.jsonl").open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(
            json.dumps({k: row.get(k) for k in ("ags", "outcome", "http_status", "seconds")}),
            flush=True,
        )
    with acq.connect(db) as conn:
        conn.execute("INSERT INTO metadata VALUES ('refresh_of_snapshot', ?)", (m["snapshot_id"],))

    summary = dict(
        plan=plan["n"],
        outcomes=collections.Counter(r["outcome"] for r in results),
        with_etag=sum(1 for r in results if r.get("etag")),
        with_last_modified=sum(1 for r in results if r.get("last_modified")),
    )
    (a.output / "SUMMARY.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
