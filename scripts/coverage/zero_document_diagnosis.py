"""Per-municipality diagnosis of municipalities without archived documents (read-only).

Unions associations over every ledger of a workspace manifest, then classifies each
zero-document municipality by its recorded acquisition history. Also counts passages in the
term index that name the municipality from OTHER frames (cross-boundary candidates). Output is
a JSON/TSV report; nothing is fetched and no ledger is written.
"""

import argparse
import collections
import csv
import json
import sqlite3
from pathlib import Path

from research.bavaria.workspace.core import roots


def ro(path):
    return sqlite3.connect(f"file:{path}?immutable=1", uri=True)


def classify(status, error, reqs):
    codes = collections.Counter()
    for r in reqs:
        st, err, mt = r
        if err and "robots" in err.lower():
            codes["ROBOTS_DISALLOWED"] += 1
        elif st is None:
            codes["NETWORK_ERROR"] += 1
        elif st >= 400:
            codes[f"HTTP_{st // 100}XX"] += 1
        elif st == 200 and not mt:
            codes["HTTP200_NO_MEDIA_TYPE"] += 1
        elif st == 200:
            codes["HTTP200_NOT_ARCHIVED"] += 1
        else:
            codes[f"HTTP_{st}"] += 1
    if not reqs:
        primary = "NO_REQUEST_RECORDED"
    else:
        primary = codes.most_common(1)[0][0]
    return primary, dict(codes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--index", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    m = json.loads(Path(a.manifest).read_text())
    ledgers = [
        v["path"] for k, v in m["artifacts"].items() if k == "ledger" or k.startswith("source_")
    ]
    main_ledger = m["artifacts"]["ledger"]["path"]
    with ro(main_ledger) as c:
        muni = {
            ags: (json.loads(rec), st, err)
            for ags, rec, st, err in c.execute("SELECT ags,record,status,error FROM municipalities")
        }
    with_docs, reqs, latest_status = set(), collections.defaultdict(list), {}
    for path in ledgers:
        with ro(path) as c:
            with_docs |= {r[0] for r in c.execute("SELECT DISTINCT ags FROM associations")}
            for ags, st, err, mt in c.execute("SELECT ags,status,error,media_type FROM requests"):
                reqs[ags].append((st, err, mt))
            for ags, st in c.execute("SELECT ags,status FROM municipalities"):
                if st != "NOT_CHECKED" or ags not in latest_status:
                    latest_status[ags] = st  # a recorded check wins over the default
    zero = sorted(set(muni) - with_docs)
    idx = ro(a.index)
    rows = []
    for ags in zero:
        rec, st, err = muni[ags]
        primary, codes = classify(st, err, reqs.get(ags, []))
        name = rec["name"]
        terms = [t for t in roots(name) if len(t) > 2]  # index stores normalized roots
        mentions = 0
        if terms:
            expr = " AND ".join('"' + t + '"' for t in terms)
            try:
                mentions = idx.execute(
                    "SELECT count(*) FROM terms WHERE terms MATCH ?", (expr,)
                ).fetchone()[0]
            except sqlite3.OperationalError:
                mentions = -1
        rows.append(
            dict(
                ags=ags,
                name=name,
                district=rec.get("district"),
                region=rec.get("region"),
                type=rec.get("municipality_type"),
                population=rec.get("population"),
                identity_source=rec.get("source_url"),
                registry_date=rec.get("registry_date"),
                homepage_candidate=rec.get("homepage_candidate"),
                domain_status=rec.get("domain_status"),
                crawl_status=latest_status.get(ags, st),
                crawl_error=(err or "")[:160],
                requests=len(reqs.get(ags, [])),
                primary_cause=primary,
                request_outcomes=codes,
                index_name_mentions_any_frame=mentions,
            )
        )
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    summary = dict(
        municipalities=len(muni),
        with_documents=len(with_docs & set(muni)),
        zero=len(zero),
        by_crawl_status=collections.Counter(r["crawl_status"] for r in rows),
        by_primary_cause=collections.Counter(r["primary_cause"] for r in rows),
        by_region=collections.Counter(r["region"] for r in rows),
        zero_with_name_mentions_elsewhere=sum(
            1 for r in rows if r["index_name_mentions_any_frame"] > 0
        ),
        identity_source_present=sum(1 for r in rows if r["identity_source"]),
        ledgers=ledgers,
        semantics="DIAGNOSIS_FROM_RECORDED_HISTORY_NO_NEW_FETCH",
    )
    (out / "summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, default=dict)
    )
    (out / "zero_document_municipalities.json").write_text(
        json.dumps(rows, indent=1, ensure_ascii=False)
    )
    with open(out / "zero_document_municipalities.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "request_outcomes": json.dumps(r["request_outcomes"])})
    print(json.dumps(summary, indent=1, ensure_ascii=False, default=dict))


if __name__ == "__main__":
    main()
