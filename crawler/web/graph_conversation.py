"""Explicit presentation of the same bound parent graph, never a new factual discovery."""

import copy
import re


def present(engine, owner, cid, data, parent, state):
    if not parent or not re.search(
        r"zeige.*(?:organisation|akteur|beziehung)", data.question, re.I
    ):
        return None
    if state["scope"]["municipality_ids"] != parent["context_scope"]["municipality_ids"]:
        return None
    if state["scope"]["reference_year"] != parent["context_scope"]["reference_year"]:
        return None
    graph = parent.get("graph", {})
    anchors = {e["evidence_id"]: e for c in parent.get("claims", []) for e in c["evidence"]}
    claims = []
    for node in graph.get("nodes", []):
        if node.get("entity_type") not in {"Organization", "Actor"}:
            continue
        ids = {
            eid
            for edge in graph.get("edges", [])
            if node["id"] in {edge["source"], edge["target"]}
            for eid in edge.get("evidence_ids", [])
            if eid in anchors
        }
        if ids:
            claims.append(
                dict(
                    claim_id="graph-view:" + node["id"],
                    text=node["label"],
                    evidence=[anchors[e] for e in sorted(ids)],
                    evidence_kind="EXTRACTED_ENTITY",
                    support_status="PROVENANCE_BOUND_GRAPH_ENTITY_NOT_INDEPENDENTLY_VALIDATED",
                )
            )
    if not claims:
        return None
    from crawler.web.general_assistant import answer

    turn = answer(
        engine, owner, cid, data, parent, "product", "BOUND_PARENT_GRAPH_VIEW", persist=False
    )
    turn.update(
        answer_status="PARTIAL",
        answer="Dokumentierte Akteure aus dem bisherigen Antwortgraphen:\n"
        + "\n".join(c["text"] for c in claims),
        claims=claims,
        graph=copy.deepcopy(graph),
        context_scope=copy.deepcopy(parent["context_scope"]),
        context_labels=parent.get("context_labels", []),
        inherited_scope=True,
        generation_provider="deterministic_graph_projection",
        model_version="none",
        prompt_version="bound-graph-view-v1",
        generation_label="Beleggebundene Graphansicht · keine neue Modellgenerierung",
        query_plan=dict(method="graph", intent="GRAPH_VIEW", selection="REUSE_BOUND_PARENT_GRAPH"),
        missing_aspects=[
            "Extrahierte Akteure und Relationen sind nicht unabhängig fachlich validiert."
        ],
        diagnostics=dict(
            retrieval="REUSED_BOUND_PARENT_GRAPH",
            parent_turn_id=parent["turn_id"],
            new_evidence=False,
            graph_benefit="NOT_EVALUATED",
        ),
    )
    turn["conversation_state"] = copy.deepcopy(parent["conversation_state"])
    turn["conversation_state"]["research_question"] = data.question
    engine.store.save(owner, cid, turn)
    return turn
