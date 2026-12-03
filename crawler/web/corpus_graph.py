"""Progressive corpus navigation through the existing provenance-bound GraphExplorer."""

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, Response


def attach_corpus_graph(app, service, actor, assets):
    @app.get("/corpus-graph")
    def page():
        return FileResponse(assets / "corpus_graph.html")

    def workspace(request):
        actor(request)
        w = getattr(service, "workspace", None)
        if not w or not w.relations_db:
            raise HTTPException(404, "No manifested corpus graph configured")
        getattr(service.retriever, "baseline", service.retriever).check_identity()
        return w

    @app.get("/api/chat/corpus-graph/entities")
    def entities(request: Request, q: str = Query(default="", max_length=100)):
        w = workspace(request)
        return {
            "snapshot": w.snapshot_id,
            "entities": [
                {"id": key, "label": value["label"], "type": value["entity_type"]}
                for key, value in sorted(w.entities.items())
                if q.casefold() in value["label"].casefold()
            ][:100],
            "validation": "PROVISIONAL_NOT_HUMAN_GOLD",
        }

    @app.get("/api/chat/corpus-graph")
    def graph(
        request: Request,
        root: str = Query(max_length=200),
        depth: int = Query(default=1, ge=1, le=3),
        predicate: str = Query(default="", max_length=100),
        municipality: str = Query(default="", max_length=8),
        year: int | None = Query(default=None, ge=1800, le=2100),
    ):
        from crawler.web.graph_explorer import GraphExplorer

        w = workspace(request)
        if root not in w.entities or (municipality and municipality not in w.municipalities):
            raise HTTPException(422, "Known graph root and municipality required")
        import copy

        scoped = copy.copy(w)
        if municipality:
            scoped.relation_rows = [
                r
                for r in w.relation_rows
                if municipality in (r["record"].get("claim_scope_ags") or [])
            ]
        result = GraphExplorer(scoped).subgraph(root, depth, predicate=predicate, year=year)
        relations = {r["relation_id"]: r for r in w.relation_rows}
        for edge in result["edges"]:
            edge["evidence_id"] = relations[edge["id"]]["evidence_id"]
        if municipality:
            result["edges"] = [
                e for e in result["edges"] if municipality in (e["claim_scope_ags"] or [])
            ]
            ids = {root} | {x for e in result["edges"] for x in (e["source"], e["target"])}
            result["nodes"] = [n for n in result["nodes"] if n["id"] in ids]
        result["filters"]["municipality"] = municipality
        # Filtered payload needs its own binding; never retain a pre-filter hash.
        import hashlib
        import json

        result.pop("subgraph_sha256", None)
        result["subgraph_sha256"] = hashlib.sha256(
            json.dumps(result, sort_keys=True).encode()
        ).hexdigest()
        return result

    @app.get("/api/chat/corpus-original/{eid}")
    def original(eid: str, request: Request):
        from crawler.web.workbench_runtime import original_for_anchor

        w = workspace(request)
        if eid not in w.evidence_rows:
            raise HTTPException(404, "Unknown manifested graph evidence")
        source = w.evidence_rows[eid]
        sha = source["source_sha256"]
        body, media, filename = original_for_anchor(service, {"source_sha256": sha})
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "X-Original-SHA256": sha,
                "Content-Security-Policy": (
                    "sandbox; default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
                ),
            },
        )
