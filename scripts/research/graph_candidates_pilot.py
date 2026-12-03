"""Run the evidence-bound heat-planning extraction pilot on a stratified document sample.

Read-only on ledgers; writes only the separate candidate store. Incremental per
(source sha256, extractor). Never produces a human review status.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from crawler.web.geo_scope import name_variants
from research.graph_candidates.extract import (
    EXTRACTOR,
    REGIONS,
    STRUCTURE,
    extract_unit,
    structure_relations,
)
from research.graph_candidates.store import CandidateStore


def ro(path):
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--sample-per-region", type=int, default=0, help="0 = all topical documents")
    p.add_argument("--seed", type=int, default=20261118)
    p.add_argument("--batch", type=int, default=25)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--documents-file", type=Path, help="frozen JSON with a 'documents' list")
    args = p.parse_args()
    m = json.loads(args.manifest.read_text())
    ledgers = [m["artifacts"]["ledger"]["path"], *m.get("source_ledger_order", [])]
    store = CandidateStore(args.store)
    munis, frames, topical = {}, defaultdict(set), defaultdict(list)
    for ledger in ledgers:
        with ro(ledger) as c:
            for row in c.execute("SELECT ags, record FROM municipalities"):
                munis.setdefault(row["ags"], json.loads(row["record"]))
            for row in c.execute("SELECT sha256, ags FROM associations"):
                frames[row["sha256"]].add(row["ags"])
            for row in c.execute(
                "SELECT unit_id, sha256, text, heading, page_ref FROM units "
                "WHERE text LIKE '%ärmeplan%' OR text LIKE '%KWP%'"
            ):
                topical[row["sha256"]].append(dict(row))
    with store.conn() as c:
        for subj, pred, obj, quote in structure_relations(munis):
            store.entity(c, subj[1], subj[0], subj[2], "official AGS code structure")
            store.entity(c, obj[1], obj[0], obj[2], "official AGS code structure")
            store.add_relation(
                c,
                dict(
                    subject_id=subj[1],
                    predicate=pred,
                    object_id=obj[1],
                    quote=quote,
                    extraction_method=STRUCTURE,
                    status="AUTOMATICALLY_CHECKED",
                    checks=dict(basis="AGS prefix structure", source="municipality registry"),
                ),
            )
    by_region = defaultdict(list)
    for sha in sorted(topical):
        regions = {a[:3] for a in frames.get(sha, ())}
        by_region[min(regions) if regions else "none"].append(sha)
    # Template detection: same sentence (place names removed) in >= 3 documents.
    from research.graph_candidates.extract import TOPIC, sentences

    def norm(sentence, frame):
        s = sentence
        for a in frame:
            for v in name_variants(munis[a]) if a in munis else []:
                s = re.sub(re.escape(v), "<ORT>", s, flags=re.I)
        return re.sub(r"\W+", " ", s).strip().lower()

    template_docs = defaultdict(set)
    for sha, us in topical.items():
        for u in us:
            for a, b in sentences(u["text"]):
                if TOPIC.search(u["text"][a:b]):
                    template_docs[norm(u["text"][a:b], frames.get(sha, ()))].add(sha)
    rng = random.Random(args.seed)
    selected = []
    if args.documents_file:
        by_region = {}
        selected = list(json.loads(args.documents_file.read_text())["documents"])
    for region in sorted(by_region):
        docs = by_region[region][:]
        rng.shuffle(docs)
        selected += docs[: args.sample_per_region] if args.sample_per_region else docs
    stats = Counter()
    pending = 0
    c = store.conn()
    try:
        for sha in selected:
            if store.done(sha, EXTRACTOR):
                stats["skipped_unchanged"] += 1
                continue
            frame = sorted(frames.get(sha, ()))
            n = 0
            seen_triples = set()
            for unit in topical[sha]:
                for rel in extract_unit(unit, frame, munis):
                    for key in ("subject", "object"):
                        if key in rel:
                            etype, eid, label = rel.pop(key)
                            store.entity(c, eid, etype, label, "verbatim label in quote")
                            rel[key + "_id"] = eid
                    for key in ("subject_id", "object_id"):
                        if rel[key].startswith("ags:"):
                            a = rel[key][4:]
                            store.entity(
                                c, rel[key], "Municipality", munis[a]["name"], "official AGS"
                            )
                    named = [
                        rel[k][4:] for k in ("subject_id", "object_id") if rel[k].startswith("ags:")
                    ]
                    context = rel["quote"] + " " + (rel.get("heading") or "")
                    rel["checks"]["municipality_named_in_quote_or_heading"] = all(
                        re.search(
                            r"(?<!\w)(?:"
                            + "|".join(re.escape(v) for v in name_variants(munis[a]))
                            + r")(?!\w)",
                            context,
                            re.I,
                        )
                        for a in named
                    )
                    if not rel["checks"]["municipality_named_in_quote_or_heading"]:
                        rel["ambiguity"] = rel.get("ambiguity") or "SUBJECT_NOT_NAMED_IN_QUOTE"
                    ok = (
                        rel["checks"]["municipality_named_in_quote_or_heading"]
                        and rel["checks"]["quote_verbatim"]
                        and rel["checks"]["single_source_frame"]
                        and rel["checks"]["object_in_quote"]
                    )
                    triple = (rel["subject_id"], rel["predicate"], rel["object_id"], rel["quote"])
                    if triple in seen_triples:
                        stats["duplicates_suppressed"] += 1
                        continue
                    seen_triples.add(triple)
                    if len(template_docs.get(norm(rel["quote"], frame), ())) >= 3:
                        rel["ambiguity"] = rel.get("ambiguity") or "TEMPLATE_TEXT_SUSPECT"
                        rel["checks"]["template_text_documents"] = len(
                            template_docs[norm(rel["quote"], frame)]
                        )
                    rel["status"] = "AUTOMATICALLY_CHECKED" if ok else "CANDIDATE"
                    store.add_relation(c, rel)
                    n += 1
            store.mark_run(c, sha, EXTRACTOR, n)
            stats["documents_processed"] += 1
            pending += 1
            if pending >= args.batch:
                c.commit()
                pending = 0
        c.commit()
    finally:
        c.close()
    with store.conn() as c:
        q = lambda sql: [dict(r) for r in c.execute(sql)]  # noqa: E731
        report = dict(
            extractor=EXTRACTOR,
            seed=args.seed,
            sample_per_region=args.sample_per_region,
            topical_documents=len(topical),
            selected_documents=len(selected),
            run=dict(stats),
            relations_by_predicate_status=q(
                "SELECT predicate, status, count(*) n FROM relations GROUP BY 1,2 ORDER BY 1,2"
            ),
            modality=q(
                "SELECT modality, count(*) n FROM relations WHERE source_sha256 IS NOT NULL "
                "GROUP BY 1"
            ),
            municipalities_with_document_relations=c.execute(
                "SELECT count(DISTINCT x) FROM (SELECT subject_id x FROM relations WHERE "
                "source_sha256 IS NOT NULL AND subject_id LIKE 'ags:%' UNION SELECT object_id "
                "FROM relations WHERE source_sha256 IS NOT NULL AND object_id LIKE 'ags:%')"
            ).fetchone()[0],
            organizations=c.execute(
                "SELECT count(*) FROM entities WHERE entity_type='Organization'"
            ).fetchone()[0],
            duplicate_triples=c.execute(
                "SELECT count(*) FROM (SELECT subject_id,predicate,object_id FROM relations "
                "WHERE source_sha256 IS NOT NULL GROUP BY 1,2,3 HAVING count(*)>1)"
            ).fetchone()[0],
            status_conflicts=c.execute(
                "SELECT count(*) FROM (SELECT subject_id FROM relations WHERE "
                "predicate='HEAT_PLAN_STATUS' GROUP BY 1 HAVING count(DISTINCT object_id)>1)"
            ).fetchone()[0],
            ambiguity=q(
                "SELECT ambiguity, count(*) n FROM relations WHERE source_sha256 IS NOT NULL "
                "GROUP BY 1"
            ),
            regions=REGIONS,
        )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
