"""Entity-anchored traversal over the corpus-scale candidate graph (read-only).

Anchors: resolved municipalities (and organizations named in the question). Traversal:
municipality -> organization -> other municipalities, at most two hops, optionally restricted to
one coverage topic. Every returned edge carries its verbatim quote and unit id; the trace lists
operations, nodes, edges and hops. A traversal that finds nothing returns an explicit empty
result with a reason; it never widens the topic or falls back to another method by itself.
A graph path documents co-mention or a stated role, never causation.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from research.graph_candidates.extract import ROLE_PREDICATES, org_id, organizations

METHOD = "native-graph-candidates-v1"
STATUS_RANK = {
    "HUMAN_VERIFIED": 0,
    "AUTOMATICALLY_CHECKED": 1,
    "HUMAN_REVIEW_PENDING": 2,
    "CANDIDATE": 3,
}
USABLE = tuple(STATUS_RANK)
STATUS_QUESTION = re.compile(
    r"\b(stand|status|beschlossen|abgeschlossen|fertig|verabschiedet)\b", re.I
)
MAX_HOPS = 2


def open_store(path):
    """Read-only handle; refuses a missing file instead of creating an empty store."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Graph store not found: {path}")
    c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def store_info(path):
    """Schema and provenance check: tables, topic column, extractor versions, counts."""
    with open_store(path) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"entities", "relations", "extraction_runs"} <= tables:
            raise ValueError("Not a candidate graph store (tables missing): " + str(path))
        columns = {r["name"] for r in c.execute("PRAGMA table_info(relations)")}
        extractors = {
            r["extraction_method"]: r["n"]
            for r in c.execute(
                "SELECT extraction_method, count(*) n FROM relations "
                "WHERE source_sha256 IS NOT NULL GROUP BY 1"
            )
        }
        return dict(
            has_topic_column="topic" in columns,
            extractors=extractors,
            role_edges=sum(
                c.execute(
                    "SELECT count(*) FROM relations WHERE source_sha256 IS NOT NULL AND "
                    "predicate IN (%s)" % ",".join("?" for _ in ROLE_PREDICATES),
                    ROLE_PREDICATES,
                ).fetchone()
            ),
        )


def _edge_sql(extra_where, parameters, limit, has_topic):
    marks = ",".join("?" for _ in USABLE)
    topic = "r.topic" if has_topic else "NULL AS topic"
    return (
        f"SELECT r.relation_id, r.subject_id, r.predicate, r.object_id, r.unit_id, "
        f"r.source_sha256, r.quote, r.status, r.ambiguity, r.valid_time, r.modality, "
        f"r.extraction_method, {topic}, s.label subject_label, s.entity_type subject_type, "
        f"o.label object_label, o.entity_type object_type FROM relations r "
        f"JOIN entities s ON s.entity_id=r.subject_id "
        f"JOIN entities o ON o.entity_id=r.object_id "
        f"WHERE r.status IN ({marks}) AND r.source_sha256 IS NOT NULL AND r.unit_id IS NOT NULL "
        f"AND {extra_where} ORDER BY CASE r.status WHEN 'HUMAN_VERIFIED' THEN 0 "
        f"WHEN 'AUTOMATICALLY_CHECKED' THEN 1 WHEN 'HUMAN_REVIEW_PENDING' THEN 2 ELSE 3 END, "
        f"r.ambiguity IS NOT NULL, r.relation_id LIMIT {int(limit)}",
        [*USABLE, *parameters],
    )


def _rank(edge):
    return (
        STATUS_RANK.get(edge["status"], 9),
        edge["ambiguity"] is not None,
        edge["relation_id"],
    )


def _topic_clause(topic, has_topic):
    if not topic:
        return "1=1", []
    if not has_topic:
        return "0=1", []
    return "r.topic LIKE ?", [f"%|{topic}|%"]


def traverse(
    path,
    anchors,
    *,
    topic=None,
    question="",
    hops=MAX_HOPS,
    edge_limit=40,
    per_org=6,
    verified_only=False,
):
    """Traverse from municipality anchors (AGS strings) and organizations named in ``question``.

    Returns dict(finding, reason, edges, trace). ``edges`` are the evidence edges in hop order;
    ``trace`` = operations, nodes, edges, hops."""
    hops = max(1, min(int(hops), MAX_HOPS))
    operations, nodes, edges = [], {}, {}
    result = dict(
        finding="NO_GRAPH_EVIDENCE",
        reason=None,
        edges=[],
        trace=dict(
            method=METHOD, operations=operations, nodes=[], edges=[], hops=0, topic=topic or None
        ),
    )
    ags_anchors = ["ags:" + a for a in anchors]
    with open_store(path) as c:
        has_topic = "topic" in {r["name"] for r in c.execute("PRAGMA table_info(relations)")}
        topic_sql, topic_params = _topic_clause(topic, has_topic)
        statuses = ("HUMAN_VERIFIED",) if verified_only else USABLE

        def run(where, params, limit):
            sql, p = _edge_sql(where, params, limit, has_topic)
            rows = [dict(r) for r in c.execute(sql, p)]
            return [r for r in rows if r["status"] in statuses]

        def register(edge, hop):
            if edge["relation_id"] in edges:
                return False
            edge["hop"] = hop
            edges[edge["relation_id"]] = edge
            for side in ("subject", "object"):
                nodes.setdefault(
                    edge[side + "_id"],
                    dict(
                        id=edge[side + "_id"],
                        type=edge[side + "_type"],
                        label=edge[side + "_label"],
                    ),
                )
            return True

        # Organizations named in the question are anchors as well (exact normalised label).
        org_anchors = []
        for label in organizations(question or ""):
            row = c.execute(
                "SELECT entity_id FROM entities WHERE entity_id=? AND entity_type='Organization'",
                (org_id(label),),
            ).fetchone()
            if row:
                org_anchors.append(row["entity_id"])
        operations.append(
            dict(
                op="ANCHOR",
                municipalities=ags_anchors,
                organizations=org_anchors,
                topic=topic or None,
            )
        )
        if not ags_anchors and not org_anchors:
            result["reason"] = "NO_ANCHOR"
            return _finish(result, nodes, edges)
        roles = ",".join("?" for _ in ROLE_PREDICATES)
        first, orgs = [], {}
        if ags_anchors:
            marks = ",".join("?" for _ in ags_anchors)
            first = run(
                f"r.subject_id IN ({marks}) AND r.predicate IN ({roles}) AND {topic_sql}",
                [*ags_anchors, *ROLE_PREDICATES, *topic_params],
                edge_limit * 4,
            )
            first.sort(key=_rank)
        if org_anchors:
            marks = ",".join("?" for _ in org_anchors)
            first += run(
                f"r.object_id IN ({marks}) AND r.predicate IN ({roles}) AND {topic_sql}",
                [*org_anchors, *ROLE_PREDICATES, *topic_params],
                edge_limit * 4,
            )
        operations.append(
            dict(op="EXPAND", hop=1, relation="municipality-[ROLE]->organization", found=len(first))
        )
        for e in sorted(first, key=_rank)[:edge_limit]:
            if register(e, 1):
                orgs[e["object_id"]] = e["object_label"]
        status_edges = []
        if ags_anchors and STATUS_QUESTION.search(question or ""):
            marks = ",".join("?" for _ in ags_anchors)
            status_edges = run(
                f"r.subject_id IN ({marks}) AND r.predicate='HEAT_PLAN_STATUS'",
                list(ags_anchors),
                edge_limit,
            )
            for e in sorted(status_edges, key=_rank)[:edge_limit]:
                register(e, 1)
            operations.append(
                dict(op="STATUS_LOOKUP", predicate="HEAT_PLAN_STATUS", found=len(status_edges))
            )
        if hops >= 2 and orgs:
            marks = ",".join("?" for _ in orgs)
            second = run(
                f"r.object_id IN ({marks}) AND r.predicate IN ({roles}) AND {topic_sql}",
                [*orgs, *ROLE_PREDICATES, *topic_params],
                edge_limit * 8,
            )
            excluded = set(ags_anchors)
            per, kept = {}, []
            for e in sorted(second, key=_rank):
                if e["subject_id"] in excluded or not e["subject_id"].startswith("ags:"):
                    continue
                if per.get(e["object_id"], 0) >= per_org:
                    continue
                per[e["object_id"]] = per.get(e["object_id"], 0) + 1
                kept.append(e)
            operations.append(
                dict(
                    op="EXPAND",
                    hop=2,
                    relation="organization<-[ROLE]-other municipality",
                    via=sorted(orgs),
                    found=len(kept),
                )
            )
            for e in kept[: max(0, edge_limit - len(edges))]:
                register(e, 2)
        if not edges:
            result["reason"] = "NO_EDGE_FOR_ANCHOR_AND_TOPIC" if topic else "NO_EDGE_FOR_ANCHOR"
            return _finish(result, nodes, edges)
        result.update(finding="GRAPH_EVIDENCE", reason=None)
        return _finish(result, nodes, edges)


def _finish(result, nodes, edges):
    ordered = sorted(edges.values(), key=lambda e: (e["hop"], *_rank(e)))
    result["edges"] = ordered
    trace = result["trace"]
    trace["nodes"] = sorted(nodes.values(), key=lambda n: n["id"])
    trace["edges"] = [
        dict(
            relation_id=e["relation_id"],
            subject=e["subject_id"],
            predicate=e["predicate"],
            object=e["object_id"],
            hop=e["hop"],
            unit_id=e["unit_id"],
            status=e["status"],
            ambiguity=e["ambiguity"],
            topic=e["topic"],
            extraction_method=e["extraction_method"],
        )
        for e in ordered
    ]
    trace["hops"] = max((e["hop"] for e in ordered), default=0)
    return result
