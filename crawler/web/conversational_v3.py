"""Bounded native pipelines over existing immutable retrieval and relation contracts."""

import re
from contextlib import closing
from dataclasses import replace

from crawler.core.retrieval import RetrievalMode, RetrievalResult
from research.bavaria.workspace.core import read_only


def decompose(question):
    """Source-independent punctuation/clause decomposition, original always retained."""
    parts = [
        p.strip()
        for p in re.split(r"[;\n]+|\s+und\s+(?=wer\b|wie\b|welche\b|was\b)", question, flags=re.I)
        if p.strip()
    ]
    return list(dict.fromkeys([question, *parts]))[:3]


class V3Retriever:
    def __init__(self, native, projection, *, kww_path=None):
        self.native, self.workspace, self.projection = native, native.workspace, projection
        self.baseline = native.baseline
        self.supported_modes = [*native.supported_modes, "sql", "graphrag"]
        self.unavailable_reasons = getattr(native, "unavailable_reasons", {})
        # Native architectures are active only when a candidate-graph store is configured
        # (config key graph_store, backend "native"); otherwise the legacy relations02 path.
        self.graph_native = getattr(native, "graph_native", None)
        self.kww_path = kww_path
        self.method_notes = {}
        if self.graph_native is not None:
            from crawler.web.native_graph import QUALIFICATION
            from crawler.web.structured_sql import SECONDARY

            self.method_notes = {
                "graph": QUALIFICATION,
                "graphrag": (
                    "GraphRAG (technisch, unvalidiert): Evidenz der nativen Graph-Traversierung "
                    "wird an den lokalen Chat-Generator übergeben. " + QUALIFICATION
                ),
                "sql": (
                    "Deterministische SQL-Abfragen über KWW-Statustabelle und extrahierte "
                    "Statuskanten; nicht ausdrückbare Fragen liefern UNSUPPORTED_BY_SQL. "
                    + SECONDARY
                ),
            }

    def retrieve(self, request):
        request.validate()
        if self.graph_native is not None and request.mode is RetrievalMode.SQL:
            from crawler.web.structured_sql import retrieve_structured

            self.baseline.check_identity()
            return retrieve_structured(
                self.workspace,
                request,
                kww_path=self.kww_path,
                graph_path=self.graph_native.store_path,
            )
        if self.graph_native is not None and request.mode is RetrievalMode.GRAPH_RAG:
            self.baseline.check_identity()
            return self.graph_native.retrieve(request)
        if request.mode in {RetrievalMode.SQL, RetrievalMode.GRAPH_RAG}:
            return self.structured(request)
        queries = decompose(request.query)
        if len(queries) == 1:
            return self.native.retrieve(request)
        arms = [self.native.retrieve(replace(request, query=q)) for q in queries]
        scores, items = {}, {}
        for arm in arms:
            for rank, item in enumerate(arm.items, 1):
                items[item.evidence_id] = item
                scores[item.evidence_id] = scores.get(item.evidence_id, 0) + 1 / (60 + rank)
        ordered = sorted(items, key=lambda eid: (-scores[eid], eid))[: request.top_k]
        return replace(
            arms[0],
            query=request.query,
            items=tuple(
                replace(items[eid], rank=i + 1, retrieval_score=scores[eid])
                for i, eid in enumerate(ordered)
            ),
            diagnostics={
                "pipeline": "conversational-v3-multiquery-rrf",
                "queries": queries,
                "rrf_constant": 60,
                "independent_quality": "NOT_EVALUATED",
            },
        )

    def structured(self, request):
        w = self.workspace
        base = self.native.baseline
        base.check_identity()
        targets = w.resolve_ags(list(request.municipality_ids), request.query)
        # Reuse the frozen planner. SQL is the selection representation, not a new oracle.
        _, plan = w.relation_retrieval(request.query, targets, request.top_k)
        seeds = [r["relation_id"] for r in plan["selected_relations"]]
        selected = set(seeds)
        if request.mode is RetrievalMode.GRAPH_RAG:
            frontier = {
                node
                for r in w.relation_rows
                if r["relation_id"] in selected
                for node in (r["subject_id"], r["object_id"])
            }
            for _ in range(2):
                following = set(frontier)
                for r in w.relation_rows:
                    rec = r["record"]
                    if targets and not set(targets) & set(rec.get("claim_scope_ags") or []):
                        continue
                    if request.reference_year and str(request.reference_year) not in str(
                        rec.get("reference_time") or ""
                    ):
                        continue
                    if r["subject_id"] in frontier or r["object_id"] in frontier:
                        selected.add(r["relation_id"])
                        following.update([r["subject_id"], r["object_id"]])
                    if len(selected) >= 24:
                        break
                frontier = following
        ids = list(dict.fromkeys([*seeds, *sorted(selected - set(seeds))]))[:24]
        with closing(read_only(w.relations_db)) as conn:
            # Bound, parameterized, read-only SQL. No Text2SQL or arbitrary query execution.
            rows = (
                conn.execute(
                    "SELECT relation_id FROM relations WHERE relation_id IN ("
                    + ",".join("?" for _ in ids)
                    + ") ORDER BY relation_id LIMIT 24",
                    ids,
                ).fetchall()
                if ids
                else []
            )
        admitted = frozenset(r[0] for r in rows)
        if not admitted:
            return RetrievalResult(
                request.query,
                request.mode.value,
                w.snapshot_id,
                self.projection,
                (),
                warnings=("No typed relation evidence",),
            )
        mandatory = frozenset(seeds) & admitted
        result = base.retrieve(
            replace(request, mode=RetrievalMode.GRAPH, projection_id=self.projection),
            relation_ids=mandatory,
        )
        extra = admitted - mandatory
        remaining = request.top_k - len(result.items)
        if extra and remaining:
            addition = base.retrieve(
                replace(
                    request,
                    mode=RetrievalMode.GRAPH,
                    projection_id=self.projection,
                    top_k=remaining,
                ),
                relation_ids=extra,
            )
            retained = {item.evidence_id for item in result.items}
            merged = [*result.items, *(i for i in addition.items if i.evidence_id not in retained)]
            result = replace(
                result, items=tuple(replace(item, rank=i + 1) for i, item in enumerate(merged))
            )
        return replace(
            result,
            mode=request.mode.value,
            diagnostics={
                "pipeline": "conversational-v3-typed-relations",
                "selection": "PARAMETERIZED_READ_ONLY_SQL",
                "seed_relation_ids": seeds,
                "candidate_relation_ids": sorted(admitted),
                "navigation_hops": 2 if request.mode is RetrievalMode.GRAPH_RAG else 0,
                "scope_semantics": "CLAIM_SCOPE",
                "community_global_graphrag": False,
                "context_budget": "Complete required-source bundles; unchanged top_k gate",
                "independent_quality": "NOT_EVALUATED",
            },
        )
