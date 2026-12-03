"""Per-municipality coverage matrix for ALL registry municipalities (read-only, no fetch).

Levels are reported separately, never collapsed into one success number:
identity (official address list) · request recorded · document archived · text extracted ·
indexed · topic passages (heat planning) in own frame · name mentions in other frames ·
documented blocking cause. "No topic passage" means not found in this snapshot, not absence.
"""

import argparse
import collections
import csv
import json
import sqlite3
from pathlib import Path

from research.bavaria.workspace.core import roots

TOPIC = "warmeplanung OR warmeplan OR warmeplans OR warmenetz OR warmeversorgung"


def ro(p):
    return sqlite3.connect(f"file:{p}?immutable=1", uri=True)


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
    with ro(ledgers[0]) as c:
        reg = {ags: json.loads(r) for ags, r in c.execute("SELECT ags, record FROM municipalities")}
    docs, units, requests, status, error, last, authority = (
        collections.defaultdict(set),
        collections.Counter(),
        collections.Counter(),
        {},
        {},
        {},
        collections.defaultdict(collections.Counter),
    )
    for p in ledgers:
        with ro(p) as c:
            for ags, sha, auth in c.execute("SELECT ags, sha256, authority FROM associations"):
                docs[ags].add(sha)
                authority[ags][auth] += 1
            for ags, n in c.execute(
                "SELECT a.ags, count(DISTINCT u.unit_id) FROM units u "
                "JOIN associations a USING(sha256) GROUP BY a.ags"
            ):
                units[ags] += n
            for ags, n, at in c.execute("SELECT ags, count(*), max(at) FROM requests GROUP BY ags"):
                requests[ags] += n
                last[ags] = max(last.get(ags) or "", at or "")
            for ags, st, err in c.execute("SELECT ags, status, error FROM municipalities"):
                if st != "NOT_CHECKED" or ags not in status:
                    status[ags], error[ags] = st, err
    idx = ro(a.index)
    indexed = dict(idx.execute("SELECT ags, count(*) FROM frames GROUP BY ags").fetchall())
    topic = dict(
        idx.execute(
            "SELECT f.ags, count(*) FROM terms JOIN frames f ON f.id = terms.rowid "
            "WHERE terms MATCH ? GROUP BY f.ags",
            (TOPIC,),
        ).fetchall()
    )
    rows = []
    for ags, r in sorted(reg.items()):
        terms = [t for t in roots(r["name"]) if len(t) > 2]
        mentions = 0
        if terms:
            expr = " AND ".join('"' + t + '"' for t in terms)
            mentions = idx.execute(
                "SELECT count(*) FROM terms WHERE terms MATCH ? "
                "AND rowid NOT IN (SELECT id FROM frames WHERE ags=?)",
                (expr, ags),
            ).fetchone()[0]
        n_docs = len(docs.get(ags, ()))
        if topic.get(ags):
            level = "L5_TOPIC_PASSAGES_IN_OWN_FRAME"
        elif indexed.get(ags):
            level = "L4_INDEXED_NO_TOPIC_PASSAGE_FOUND"
        elif n_docs:
            level = "L3_ARCHIVED_NOT_INDEXED"
        elif mentions:
            level = "L2_ONLY_MENTIONED_IN_OTHER_SOURCES"
        elif requests.get(ags):
            level = "L1_ATTEMPTED_NO_DOCUMENT"
        else:
            level = "L0_IDENTITY_ONLY"
        err = error.get(ags) or ""
        blocked = (
            "ROBOTS_OR_ACCESS_RULES"
            if status.get(ags) in ("ROBOTS_UNAVAILABLE", "ACCESS_RULES_BLOCKED") or "ROBOTS" in err
            else (
                "UNVERIFIED_DOMAIN"
                if err.startswith("UNVERIFIED_REDIRECT_DOMAIN") and not n_docs
                else ""
            )
        )
        rows.append(
            dict(
                ags=ags,
                name=r["name"],
                district=r.get("district"),
                region=r.get("region"),
                municipality_type=r.get("municipality_type"),
                population=r.get("population"),
                identity_source=r.get("source_url"),
                identity_date=r.get("registry_date"),
                requests=requests.get(ags, 0),
                last_request_at=last.get(ags),
                crawl_status=status.get(ags),
                crawl_error=err[:120],
                documents=n_docs,
                document_authorities=dict(authority.get(ags, {})),
                text_units=units.get(ags, 0),
                indexed_units=indexed.get(ags, 0),
                topic_passages=topic.get(ags, 0),
                mentions_in_other_frames=mentions,
                level=level,
                blocking=blocked,
                freshness="LAST_REQUEST_IS_NOT_LAST_FACTUAL_UPDATE",
            )
        )
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    summary = dict(
        schema="klima-coverage-matrix-v1",
        snapshot_id=m["snapshot_id"],
        municipalities=len(rows),
        identity_from_official_list=sum(1 for r in rows if r["identity_source"]),
        by_level=collections.Counter(r["level"] for r in rows),
        with_documents=sum(1 for r in rows if r["documents"]),
        with_topic_passages=sum(1 for r in rows if r["topic_passages"]),
        blocked=collections.Counter(r["blocking"] for r in rows if r["blocking"]),
        by_region_level={
            reg_: dict(collections.Counter(r["level"] for r in rows if r["region"] == reg_))
            for reg_ in sorted({r["region"] for r in rows})
        },
        semantics="LEVELS_ARE_SEPARATE; NO_TOPIC_PASSAGE_IS_NOT_PROOF_OF_ABSENCE",
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (out / "coverage_matrix.json").write_text(json.dumps(rows, ensure_ascii=False))
    with open(out / "coverage_matrix.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "document_authorities": json.dumps(r["document_authorities"])})
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k != "by_region_level"},
            indent=1,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
