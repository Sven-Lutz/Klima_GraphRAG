"""Native graph retrieval over the corpus-scale candidate graph (topic-graph-rules-v1).

Entity-anchored traversal (municipality -> organization -> other municipalities, <= 2 hops);
the evidence units of the traversed edges become passages with an explicit trace. An empty
traversal returns an explicit empty result with a reason; the caller decides on (and records) a
fallback, which is never counted as graph success. Edges are automatically extracted candidates
(not human-verified); a graph path is documented co-mention or a stated role, not causation.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from crawler.core.retrieval import RetrievalResult
from crawler.web.bavaria import make_scope
from research.bavaria.topic_coverage import COMPILED, TOPICS
from research.graph_candidates.native import METHOD, store_info, traverse

VERSION = "native-graph-product-v1"
QUALIFICATION = (
    "Native Graph-Traversierung über regelbasiert extrahierte, nicht manuell verifizierte "
    "Kandidatenrelationen (Gemeinde-Organisation-Gemeinde, höchstens 2 Hops); technisch "
    "ausgeführt, fachlich nicht validiert. Ein Graphpfad belegt Nennung oder genannte Rolle, "
    "keine Kausalität; fehlende Kanten sind kein Beleg für Nichtexistenz."
)


def question_topic(question, explicit=""):
    """One coverage topic for the traversal filter, or None (ties: first in TOPICS order)."""
    if explicit in TOPICS:
        return explicit
    hits = {name: len(pattern.findall(question or "")) for name, pattern in COMPILED.items()}
    hits = {k: v for k, v in hits.items() if v}
    if not hits:
        return None
    best = max(hits.values())
    return next(name for name in TOPICS if hits.get(name) == best)


class NativeGraph:
    def __init__(self, workspace, store_path, *, hops=2, expected_sha256=None):
        self.workspace = workspace
        self.store_path = Path(store_path).resolve(strict=True)
        self.hops = hops
        self.info = store_info(self.store_path)
        if not self.info["has_topic_column"] or not self.info["role_edges"]:
            raise ValueError(
                "Graph store has no topic-graph role edges (build it with "
                "scripts/research/graph_candidates_corpus.py): " + str(self.store_path)
            )
        digest = hashlib.sha256()
        with self.store_path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        self.sha256 = digest.hexdigest()
        if expected_sha256 and expected_sha256 != self.sha256:
            raise ValueError("Graph store hash does not match the configured graph_store_sha256")

    def binding(self):
        return dict(
            store=self.store_path.name,
            sha256=self.sha256,
            extractors=self.info["extractors"],
            role_edges=self.info["role_edges"],
            method=METHOD,
            qualification=QUALIFICATION,
        )

    def retrieve(self, request, *, label=None):
        from crawler.web.product_retrieval import passage

        w = self.workspace
        label = label or request.mode.value
        try:
            targets = w.resolve_ags(list(request.municipality_ids) or None, request.query)
        except ValueError as error:
            return self._empty(request, label, "AMBIGUOUS_OR_INVALID_MUNICIPALITY", [], str(error))
        topic = question_topic(request.query, request.topic)
        found = traverse(
            self.store_path,
            targets,
            topic=topic,
            question=request.query,
            hops=self.hops,
            edge_limit=max(request.top_k * 3, 12),
        )
        trace = found["trace"]
        if found["finding"] != "GRAPH_EVIDENCE":
            return self._empty(request, label, found["reason"], targets, None, trace)
        units = list(dict.fromkeys(e["unit_id"] for e in found["edges"]))
        rows = {r["unit_id"]: r for r in w._unit_rows([], units)}
        items, evidence, dropped = [], {}, []
        for e in found["edges"]:
            row = rows.get(e["unit_id"])
            if row is None or e["quote"] not in row["text"]:
                dropped.append(dict(relation_id=e["relation_id"], reason="quote_not_in_unit"))
                continue
            if row["sha256"] != e["source_sha256"]:
                dropped.append(dict(relation_id=e["relation_id"], reason="source_hash_mismatch"))
                continue
            if e["unit_id"] in {i.source_id for i in items}:
                continue
            row = {**row, "score": 1.0 / (len(items) + 1)}
            item = passage(row, w.snapshot_id, len(items) + 1, METHOD)
            items.append(item)
            evidence[item.evidence_id] = [
                x["relation_id"] for x in found["edges"] if x["unit_id"] == e["unit_id"]
            ]
            if len(items) >= request.top_k:
                break
        if not items:
            return self._empty(
                request,
                label,
                "EDGE_EVIDENCE_NOT_VERIFIABLE_IN_LEDGER",
                targets,
                None,
                trace,
                dropped,
            )
        return RetrievalResult(
            request.query,
            label,
            w.snapshot_id,
            request.projection_id,
            tuple(items),
            warnings=(
                "Graph-Evidenz stammt aus automatisch extrahierten, nicht manuell "
                "verifizierten Kandidatenrelationen.",
            ),
            search_scope=make_scope(request, targets, "native_graph_traversal"),
            diagnostics=dict(
                method=VERSION,
                graph_hit=True,
                fallback=False,
                graph=dict(
                    trace=trace,
                    topic=topic,
                    targets=targets,
                    evidence_relations=evidence,
                    dropped=dropped,
                    store=self.binding(),
                ),
                arms=[dict(method="graph_native", graph_hit=True, hops=trace["hops"])],
                qualification=QUALIFICATION,
                independent_quality="NOT_EVALUATED",
            ),
        )

    def _empty(self, request, label, reason, targets, detail=None, trace=None, dropped=()):
        return RetrievalResult(
            request.query,
            label,
            self.workspace.snapshot_id,
            request.projection_id,
            (),
            warnings=(f"Keine Graph-Evidenz: {reason}",),
            search_scope=make_scope(request, targets, "native_graph_traversal"),
            diagnostics=dict(
                method=VERSION,
                graph_hit=False,
                fallback=False,
                empty_reason=reason,
                graph=dict(
                    trace=trace,
                    targets=targets,
                    detail=detail,
                    dropped=list(dropped),
                    store=self.binding(),
                ),
                arms=[dict(method="graph_native", graph_hit=False, reason=reason)],
                independent_quality="NOT_EVALUATED",
            ),
        )
