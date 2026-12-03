"""Read-only per-document corpus inventory and coverage matrix; never opens original bytes.

Statuses per source document (sha256), all evaluated independently:
CRAWLED, ARCHIVED, TEXT_EXTRACTED, INDEXED_BM25, INDEXED_DENSE, GRAPH_LINKED, RETRIEVABLE,
EXTRACTION_FAILED, NOT_AVAILABLE. ARCHIVED distinguishes local bytes from iCloud placeholders
(``st_flags`` SF_DATALESS) without reading or materializing the file.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

SF_DATALESS = 0x40000000
REGIONS = {
    "091": "Oberbayern",
    "092": "Niederbayern",
    "093": "Oberpfalz",
    "094": "Oberfranken",
    "095": "Mittelfranken",
    "096": "Unterfranken",
    "097": "Schwaben",
}


def ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def archived(raw_path):
    try:
        st = os.stat(raw_path)
    except OSError:
        return "MISSING"
    return "ICLOUD_PLACEHOLDER" if st.st_flags & SF_DATALESS else "LOCAL"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--indexes", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    m = json.loads(args.manifest.read_text())
    ledgers = [m["artifacts"]["ledger"]["path"], *m.get("source_ledger_order", [])]
    docs, requests, munis = {}, defaultdict(list), {}
    for ledger in ledgers:
        with ro(ledger) as c:
            for ags, record in c.execute("SELECT ags, record FROM municipalities"):
                munis.setdefault(ags, json.loads(record))
            units = dict(c.execute("SELECT sha256, count(*) FROM units GROUP BY sha256"))
            chars = dict(c.execute("SELECT sha256, sum(length(text)) FROM units GROUP BY sha256"))
            assoc = defaultdict(set)
            urls = {}
            for sha, ags, url in c.execute("SELECT sha256, ags, url FROM associations"):
                assoc[sha].add(ags)
                urls.setdefault(sha, url)
            for row in c.execute(
                "SELECT url, final_url, status, error, sha256, media_type, at, ags FROM requests"
            ):
                requests[row[4]].append(row)
            for sha, raw_path, raw_bytes, parse in c.execute(
                "SELECT sha256, raw_path, raw_bytes, parse_status FROM documents"
            ):
                d = docs.setdefault(
                    sha,
                    dict(sha256=sha, ledgers=[], ags=set(), units=0, text_chars=0),
                )
                d["ledgers"].append(Path(ledger).parent.name or "root")
                d.update(raw_path=raw_path, raw_bytes=raw_bytes, parse_status=parse)
                d["ags"] |= assoc.get(sha, set())
                d["units"] = max(d["units"], units.get(sha, 0))
                d["text_chars"] = max(d["text_chars"], chars.get(sha, 0) or 0)
                d.setdefault("url", urls.get(sha))
    with ro(args.indexes / "terms-v1.sqlite") as c:
        bm25 = dict(c.execute("SELECT sha256, count(*) FROM units GROUP BY sha256"))
    with ro(args.indexes / "semantic-v1/index.sqlite") as c:
        dense = dict(c.execute("SELECT sha256, count(*) FROM units GROUP BY sha256"))
    graph = set()
    if m["artifacts"].get("relations"):
        with ro(m["artifacts"]["relations"]["path"]) as c:
            graph = {
                s
                for (s,) in c.execute(
                    "SELECT DISTINCT e.source_sha256 FROM relations r "
                    "JOIN evidence e USING(evidence_id)"
                )
            }
    failed_requests = [
        r for rows in requests.values() for r in rows if r[4] is None or (r[2] or 0) != 200
    ]
    out = []
    for sha, d in docs.items():
        req = requests.get(sha, [])
        media = Counter((r[5] or "").split(";")[0].strip() for r in req).most_common(1)
        first = min((r[6] for r in req if r[6]), default=None)
        status = dict(
            CRAWLED=bool(req) or d["parse_status"] == "INHERITED_E2_SOURCE_ORDER",
            ARCHIVED=archived(d["raw_path"]),
            TEXT_EXTRACTED=d["parse_status"] in ("TEXT_EXTRACTED", "INHERITED_E2_SOURCE_ORDER")
            and d["units"] > 0,
            EXTRACTION_FAILED=d["parse_status"] == "EMPTY_OR_PARSE_FAILED" or d["units"] == 0,
            INDEXED_BM25=bm25.get(sha, 0) > 0,
            INDEXED_DENSE=dense.get(sha, 0) > 0,
            GRAPH_LINKED=sha in graph,
        )
        status["RETRIEVABLE"] = (status["INDEXED_BM25"] or status["INDEXED_DENSE"]) and bool(
            d["ags"]
        )
        regions = sorted({REGIONS.get(a[:3], "unknown") for a in d["ags"]})
        out.append(
            dict(
                sha256=sha,
                url=d.get("url"),
                collected_at=first,
                media_type=(media[0][0] if media else "unknown") or "unknown",
                raw_bytes=d["raw_bytes"],
                units=d["units"],
                text_chars=d["text_chars"],
                parse_status=d["parse_status"],
                municipalities=len(d["ags"]),
                regions="|".join(regions),
                ledgers="|".join(d["ledgers"]),
                **{k: v for k, v in status.items()},
            )
        )
    with (args.output / "documents.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    n = len(out)
    flags = [
        "CRAWLED",
        "TEXT_EXTRACTED",
        "EXTRACTION_FAILED",
        "INDEXED_BM25",
        "INDEXED_DENSE",
        "GRAPH_LINKED",
        "RETRIEVABLE",
    ]
    by_media = defaultdict(Counter)
    for r in out:
        kind = (
            "pdf"
            if "pdf" in r["media_type"]
            else "html"
            if "html" in r["media_type"]
            else r["media_type"]
        )
        by_media[kind]["documents"] += 1
        for f in flags:
            by_media[kind][f] += bool(r[f])
    regions = defaultdict(lambda: dict(municipalities=0, with_documents=0))
    covered = {a for d in docs.values() for a in d["ags"]}
    for ags in munis:
        reg = REGIONS.get(ags[:3], "unknown")
        regions[reg]["municipalities"] += 1
        regions[reg]["with_documents"] += ags in covered
    summary = dict(
        schema="corpus-inventory-v1",
        documents=n,
        status_counts={f: sum(bool(r[f]) for r in out) for f in flags},
        archived=dict(Counter(r["ARCHIVED"] for r in out)),
        not_available_requests=len(failed_requests),
        not_available_errors=dict(
            Counter((r[3] or f"HTTP {r[2]}")[:60] for r in failed_requests).most_common(12)
        ),
        units_total=sum(r["units"] for r in out),
        by_media={k: dict(v) for k, v in by_media.items()},
        municipalities_total=len(munis),
        municipalities_with_documents=len(covered & set(munis)),
        regions=dict(regions),
        documents_without_municipality=sum(1 for r in out if not r["municipalities"]),
        text_extracted_not_indexed_bm25=sum(
            1 for r in out if r["TEXT_EXTRACTED"] and not r["INDEXED_BM25"]
        ),
        text_extracted_not_indexed_dense=sum(
            1 for r in out if r["TEXT_EXTRACTED"] and not r["INDEXED_DENSE"]
        ),
    )
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
