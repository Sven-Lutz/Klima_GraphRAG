"""Provisional typed-role consistency, never independent semantic entailment."""

import hashlib
import re
import unicodedata
from pathlib import Path

from crawler.web.query_planning import requested_graph_role_predicates

RELATION_LABELS = {
    "COMMISSIONED_FOR": "beauftragt für",
    "AUTHORS": "erstellt",
    "PLANS": "plant",
    "FUNDS": "finanziert",
    "OPERATES": "betreibt",
}


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def graph_context(question, graph):
    wanted = requested_graph_role_predicates(question)
    edges = [
        e
        for e in graph.get("edges", [])
        if e.get("kind") == "assertion" and (not wanted or e.get("label") in wanted)
    ]
    return {
        **graph,
        "edges": [
            {**e, "label": RELATION_LABELS.get(e.get("label"), e.get("label"))} for e in edges
        ],
    }


def verify_roles(question, claims, workspace):
    wanted = requested_graph_role_predicates(question)
    checked = 0
    if wanted and workspace:
        for claim in claims:
            for anchor in claim["evidence"]:
                unit = anchor.get("source_id") or anchor.get("segment_id")
                candidates = []
                for relation in workspace.relation_rows:
                    if relation["predicate"] not in wanted:
                        continue
                    evidence = workspace.evidence_rows[relation["evidence_id"]]
                    if evidence["unit_id"] != unit:
                        continue
                    key = "object_id" if relation["predicate"] == "FUNDED_BY" else "subject_id"
                    candidates.append(workspace.entities[relation[key]]["label"])
                if candidates:
                    # A valid source quote is insufficient when the asserted actor differs.
                    if not any(
                        normalize(actor) in normalize(claim["text"])
                        and normalize(actor) in normalize(anchor["quote"])
                        for actor in candidates
                    ):
                        raise ValueError("Typed actor-role mismatch or incomplete role answer")
                    checked += 1
                elif not re.search(
                    r"beauftrag|erstell|plant|planen|verfass|finanz|förder|betreib",
                    anchor["quote"],
                    re.I,
                ):
                    raise ValueError("Role question has no explicit role evidence")
    return {
        "version": "provisional-role-consistency-v3",
        "typed_checks": checked,
        "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "semantic_entailment": "NOT_EVALUATED",
        "reference": "PROVISIONAL_SIDECAR_NOT_HUMAN_GOLD",
    }
