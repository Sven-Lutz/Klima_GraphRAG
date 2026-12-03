"""Corpus-scale, incremental, resumable build of the evidence-bound candidate graph.

Streams ledger units (bounded memory: the unit text of one document at a time), skips documents
already done for the extractor version (``CandidateStore.done``) and commits in batches, so an
interrupted run resumes without rework. Read-only on ledgers; writes only the explicit store.
Extraction code never sets a human review status.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

from crawler.web.geo_scope import name_variants
from research.graph_candidates.extract import (
    STRUCTURE,
    TOPIC_EXTRACTOR,
    extract_unit_topics,
    structure_relations,
)
from research.graph_candidates.store import CandidateStore

DEFAULT_DIRECTORY = (
    Path.home() / "Library" / "Application Support" / "KlimaGraphRAG" / "data" / "graph-candidates"
)


def default_store_path(name):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name or ""):
        raise ValueError("Store name must be a plain file stem")
    return DEFAULT_DIRECTORY / f"{name}.sqlite"


def _ro(path):
    c = sqlite3.connect(Path(path).resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def ledger_paths(manifest):
    data = json.loads(Path(manifest).read_text())
    return [data["artifacts"]["ledger"]["path"], *data.get("source_ledger_order", [])]


def _name_pattern(record):
    return re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(v) for v in name_variants(record)) + r")(?!\w)", re.I
    )


def _template_key(quote, record):
    s = quote
    if record:
        for v in name_variants(record):
            s = re.sub(re.escape(v), "<ORT>", s, flags=re.I)
    return hash(re.sub(r"\W+", " ", s).strip().lower())


def mark_templates(store, municipalities, minimum_documents=3):
    """Flag edges whose place-neutral sentence recurs in >= N documents (boilerplate suspect).

    Streams the edge table; memory is one small hash set per distinct sentence."""
    documents = defaultdict(set)
    with store.conn() as c:
        rows = c.execute(
            "SELECT relation_id, subject_id, quote, source_sha256 FROM relations "
            "WHERE extraction_method=? AND source_sha256 IS NOT NULL",
            (TOPIC_EXTRACTOR,),
        )
        for r in rows:
            record = (
                municipalities.get(r["subject_id"][4:]) if r["subject_id"][:4] == "ags:" else None
            )
            documents[_template_key(r["quote"], record)].add(hash(r["source_sha256"]))
    suspect = {k for k, v in documents.items() if len(v) >= minimum_documents}
    flagged = 0
    if not suspect:
        return flagged
    with store.conn() as c:
        updates = []
        for r in c.execute(
            "SELECT relation_id, subject_id, quote, ambiguity FROM relations "
            "WHERE extraction_method=? AND source_sha256 IS NOT NULL",
            (TOPIC_EXTRACTOR,),
        ):
            record = (
                municipalities.get(r["subject_id"][4:]) if r["subject_id"][:4] == "ags:" else None
            )
            if _template_key(r["quote"], record) in suspect and not r["ambiguity"]:
                updates.append((r["relation_id"],))
        c.executemany(
            "UPDATE relations SET ambiguity='TEMPLATE_TEXT_SUSPECT' WHERE relation_id=?", updates
        )
        flagged = len(updates)
    return flagged


def build(manifest, store_path, *, batch=200, limit_units=None, extractor=TOPIC_EXTRACTOR):
    """Build/extend the candidate graph over all units of a workspace manifest."""
    if extractor != TOPIC_EXTRACTOR:
        raise ValueError("Unknown extractor for corpus build: " + extractor)
    started = time.monotonic()
    store = CandidateStore(store_path)
    municipalities, frames = {}, defaultdict(set)
    ledgers = ledger_paths(manifest)
    for ledger in ledgers:
        with _ro(ledger) as c:
            for row in c.execute("SELECT ags, record FROM municipalities"):
                municipalities.setdefault(row["ags"], json.loads(row["record"]))
            for row in c.execute("SELECT sha256, ags FROM associations"):
                frames[row["sha256"]].add(row["ags"])
    patterns = {}
    stats = Counter()
    with store.conn() as c:
        for subj, pred, obj, quote in structure_relations(municipalities):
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

    def named_in(ags, context):
        if ags not in patterns:
            patterns[ags] = _name_pattern(municipalities[ags])
        return bool(patterns[ags].search(context))

    def finish(c, sha, edges):
        if sha is None:
            return
        previous = counted.get(sha, 0)
        store.mark_run(c, sha, extractor, previous + edges)
        counted[sha] = previous + edges

    counted, skipped = {}, set()
    c = store.conn()
    pending = 0
    current, active, edges, seen_triples = None, False, 0, set()
    stop = False
    try:
        for ledger in ledgers:
            if stop:
                break
            with _ro(ledger) as source:
                cursor = source.execute(
                    "SELECT unit_id, sha256, text, heading, page_ref FROM units"
                )
                for row in cursor:
                    sha = row["sha256"]
                    if sha != current:
                        if active:
                            finish(c, current, edges)
                            stats["documents_processed"] += 1
                            pending += 1
                            if pending >= batch:
                                c.commit()
                                pending = 0
                        current, edges, seen_triples = sha, 0, set()
                        active = False
                        if sha in skipped:
                            continue
                        if sha not in counted and store.done(sha, extractor):
                            skipped.add(sha)
                            stats["documents_skipped_done"] += 1
                            continue
                        # The unit limit is honoured at document boundaries only, so no
                        # document is ever recorded as done after partial extraction.
                        if (
                            limit_units is not None
                            and sha not in counted
                            and stats["units_scanned"] >= limit_units
                        ):
                            stats["limit_reached"] = 1
                            stop = True
                            break
                        active = True
                    elif not active:
                        continue
                    stats["units_scanned"] += 1
                    unit = dict(row)
                    frame = sorted(frames.get(sha, ()))
                    if len(frame) != 1:
                        stats["units_without_single_source_frame"] += 1
                    for rel in extract_unit_topics(unit, frame, municipalities):
                        for key in ("subject", "object"):
                            if key in rel:
                                etype, eid, label = rel.pop(key)
                                store.entity(c, eid, etype, label, "verbatim label in quote")
                                rel[key + "_id"] = eid
                        for key in ("subject_id", "object_id"):
                            if rel[key].startswith("ags:"):
                                a = rel[key][4:]
                                store.entity(
                                    c,
                                    rel[key],
                                    "Municipality",
                                    municipalities[a]["name"],
                                    "official AGS",
                                )
                        named = [
                            rel[k][4:]
                            for k in ("subject_id", "object_id")
                            if rel[k].startswith("ags:")
                        ]
                        context = rel["quote"] + " " + (rel.get("heading") or "")
                        rel["checks"]["municipality_named_in_quote_or_heading"] = all(
                            named_in(a, context) for a in named
                        )
                        if not rel["checks"]["municipality_named_in_quote_or_heading"]:
                            rel["ambiguity"] = rel.get("ambiguity") or "SUBJECT_NOT_NAMED_IN_QUOTE"
                        ok = (
                            rel["checks"]["municipality_named_in_quote_or_heading"]
                            and rel["checks"]["quote_verbatim"]
                            and rel["checks"]["single_source_frame"]
                            and rel["checks"]["object_in_quote"]
                        )
                        triple = (
                            rel["subject_id"],
                            rel["predicate"],
                            rel["object_id"],
                            rel["quote"],
                        )
                        if triple in seen_triples:
                            stats["duplicates_suppressed"] += 1
                            continue
                        seen_triples.add(triple)
                        rel["status"] = "AUTOMATICALLY_CHECKED" if ok else "CANDIDATE"
                        store.add_relation(c, rel)
                        edges += 1
        if active:
            finish(c, current, edges)
            stats["documents_processed"] += 1
        c.commit()
    finally:
        c.close()
    stats["template_suspect_edges"] = mark_templates(store, municipalities)
    return summarize(store, stats, extractor, started)


def summarize(store, stats, extractor, started):
    with store.conn() as c:
        by_predicate, by_topic = Counter(), Counter()
        for r in c.execute(
            "SELECT predicate, topic, count(*) n FROM relations WHERE extraction_method=? "
            "AND source_sha256 IS NOT NULL GROUP BY 1,2",
            (extractor,),
        ):
            by_predicate[r["predicate"]] += r["n"]
            for topic in (r["topic"] or "").strip("|").split("|"):
                if topic:
                    by_topic[topic] += r["n"]
        municipalities = c.execute(
            "SELECT count(DISTINCT subject_id) FROM relations WHERE extraction_method=? "
            "AND source_sha256 IS NOT NULL AND subject_id LIKE 'ags:%'",
            (extractor,),
        ).fetchone()[0]
        organizations = c.execute(
            "SELECT count(DISTINCT object_id) FROM relations WHERE extraction_method=? "
            "AND source_sha256 IS NOT NULL AND object_id LIKE 'org:%'",
            (extractor,),
        ).fetchone()[0]
    return dict(
        extractor=extractor,
        store=str(store.path),
        units_scanned=stats["units_scanned"],
        run=dict(stats),
        edges=sum(by_predicate.values()),
        edges_by_predicate=dict(sorted(by_predicate.items())),
        edges_by_topic=dict(sorted(by_topic.items())),
        organizations=organizations,
        municipalities_with_edge=municipalities,
        seconds=round(time.monotonic() - started, 2),
        status="COMPLETE" if not stats.get("limit_reached") else "PARTIAL",
    )
