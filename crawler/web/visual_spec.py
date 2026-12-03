"""Typed visualization intents (PRD R6). The orchestrator emits data, never executable code.

A deterministic frontend renderer draws the spec. ``validate`` enforces visual integrity:
known chart kinds only, every row traceable to evidence IDs or an explicit no-evidence state,
numeric encodings only from declared computed fields, caveats for coverage-type measures.
"""

from __future__ import annotations

import re

SCHEMA = "klima-visual-spec-v1"
KINDS = {"comparison_table", "bar", "timeline", "map", "network", "line", "aggregate_table"}
REQUEST = re.compile(
    r"visualisier|diagramm|grafik|chart|schaubild|als (?:tabelle|balken)|stelle .* dar"
    r"|zeig\w* .* (?:als|im) ",
    re.I,
)
# Numeric fields a renderer may encode, with what they measure.
MEASURES = {
    "topic_passages_indexed": dict(
        label="Durchsuchbare Fundstellen zum Thema",
        unit="Passagen",
        semantics="DATA_COVERAGE_NOT_PLANNING_PROGRESS",
        caveat=(
            "Die Balken zeigen, wie viele durchsuchbare Textstellen zum Thema im Datenbestand "
            "liegen. Das misst die Datenabdeckung, nicht den Fortschritt der Wärmeplanung."
        ),
    ),
}


def requested(question: str) -> bool:
    return bool(REQUEST.search(question))


def from_comparison(parent: dict) -> dict:
    comparison = parent["comparison"]
    rows = []
    shared = {}
    for row in comparison["rows"]:
        for eid in row["evidence_ids"]:
            shared.setdefault(eid, []).append(row["name"])
    for row in comparison["rows"]:
        others = sorted({n for eid in row["evidence_ids"] for n in shared[eid] if n != row["name"]})
        rows.append(
            dict(
                ags=row["ags"],
                name=row["name"],
                district=row["district"],
                population=row["population"],
                evidence_status=row["evidence_status"],
                statement=row["first_statement"],
                evidence_ids=row["evidence_ids"],
                source_urls=row["source_urls"],
                topic_passages_indexed=row["topic_passages_indexed"],
                shared_source_with=others,
            )
        )
    caveats = [MEASURES["topic_passages_indexed"]["caveat"]]
    if any(r["shared_source_with"] for r in rows):
        caveats.append(
            "Einige Gemeinden teilen sich eine Quelle (z. B. Dokumente einer "
            "Verwaltungsgemeinschaft). Diese Aussagen sind nicht unabhängig voneinander."
        )
    if any(r["evidence_status"] != "BELEGSTELLE_GEFUNDEN" for r in rows):
        caveats.append("Fehlende Belegstellen sind als Lücke markiert, nicht als „kein Plan“.")
    caveats.append(
        "Einwohnerzahlen: Gemeindeverzeichnis (Wikidata-Kandidat), nicht amtlich geprüft."
    )
    return dict(
        schema=SCHEMA,
        kind="comparison_table",
        alternatives=["bar"],
        title="Vergleich: " + ", ".join(r["name"] for r in rows),
        analytic_question="Welche belegten Aussagen liegen je Gemeinde zum Thema vor?",
        source_turn_id=parent["turn_id"],
        dataset_snapshot=parent.get("dataset_snapshot"),
        selection_rule=comparison["selection"].get("criterion"),
        measure=dict(field="topic_passages_indexed", **MEASURES["topic_passages_indexed"]),
        rows=rows,
        caveats=caveats,
        rendering="DETERMINISTIC_FRONTEND_RENDERER_NO_GENERATED_CODE",
    )


def validate(spec: dict) -> list[str]:
    """Return integrity violations; empty means renderable."""
    errors = []
    if spec.get("schema") != SCHEMA:
        errors.append("UNKNOWN_SCHEMA")
    if spec.get("kind") not in KINDS:
        errors.append("UNKNOWN_KIND")
    for alt in spec.get("alternatives", []):
        if alt not in KINDS:
            errors.append("UNKNOWN_ALTERNATIVE:" + str(alt))
    measure = spec.get("measure") or {}
    computed = spec.get("kind") in ("line", "aggregate_table")
    if computed and not spec.get("computation"):
        errors.append("AGGREGATE_WITHOUT_COMPUTATION_RULE")
    if measure and not computed and measure.get("field") not in MEASURES:
        errors.append("UNDECLARED_MEASURE")
    if spec.get("kind") == "map":
        for row in spec.get("rows", []):
            lon, lat = row.get("lon"), row.get("lat")
            if lon is not None and not (8.9 < lon < 13.9 and 47.2 < lat < 50.6):
                errors.append("POINT_OUTSIDE_BAVARIA:" + str(row.get("ags")))
            if row.get("category") not in (spec.get("categories") or []):
                errors.append("UNDECLARED_CATEGORY:" + str(row.get("ags")))
    if measure and not measure.get("semantics"):
        errors.append("MEASURE_WITHOUT_SEMANTICS")
    if not spec.get("caveats"):
        errors.append("MISSING_CAVEATS")
    for row in spec.get("rows", []):
        has_evidence = bool(row.get("evidence_ids"))
        if row.get("evidence_status") == "BELEGSTELLE_GEFUNDEN" and not has_evidence:
            errors.append("ROW_CLAIMS_EVIDENCE_WITHOUT_IDS:" + str(row.get("ags")))
        if not has_evidence and row.get("statement"):
            errors.append("STATEMENT_WITHOUT_EVIDENCE:" + str(row.get("ags")))
        value = row.get(measure.get("field")) if measure else None
        if measure and not computed and not isinstance(value, int):
            errors.append("NON_INTEGER_MEASURE:" + str(row.get("ags")))
    for edge in spec.get("edges") or []:
        prov = edge.get("provenance") or {}
        if edge.get("evidence_class") == "CANDIDATE_RELATION" and not (
            prov.get("relation_id") and prov.get("source_sha256")
        ):
            errors.append("EDGE_WITHOUT_PROVENANCE:" + str(edge.get("target")))
        if edge.get("status") == "HUMAN_VERIFIED" and edge.get("evidence_class") != (
            "CANDIDATE_RELATION"
        ):
            errors.append("UNEXPLAINED_HUMAN_STATUS:" + str(edge.get("target")))
    if any(isinstance(v, str) and "<script" in v.casefold() for v in _strings(spec)):
        errors.append("MARKUP_IN_SPEC")
    return errors


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def present(engine, owner, cid, data, parent):
    """Visualization turn bound to the parent's comparison; no new retrieval or generation."""
    import copy

    if not parent or not requested(data.question) or not parent.get("comparison"):
        return None
    if re.search(r"landkreis|regierungsbezirk|\bbayern\b|bayernweit", data.question, re.I):
        # An explicitly named area is a new analytic scope, not the parent's comparison.
        return None
    spec = from_comparison(parent)
    errors = validate(spec)
    from crawler.web.general_assistant import answer

    turn = answer(
        engine, owner, cid, data, parent, "product", "BOUND_PARENT_VISUALIZATION", persist=False
    )
    if errors:
        turn.update(
            answer_status="ERROR",
            answer="Die Visualisierung wurde nicht erzeugt, weil die Datenprüfung "
            "fehlgeschlagen ist: " + ", ".join(errors),
            diagnostics=dict(visual_integrity_errors=errors),
        )
    else:
        missing = [
            r["name"] for r in spec["rows"] if r["evidence_status"] != "BELEGSTELLE_GEFUNDEN"
        ]
        turn.update(
            answer_status=parent.get("answer_status", "PARTIAL"),
            answer=(
                "Hier ist der Vergleich als Tabelle; als Alternative gibt es ein Balkendiagramm "
                "der durchsuchbaren Fundstellen je Gemeinde. Jede Zeile verweist auf ihre "
                "Belegstellen. "
                + ("Ohne passende Belegstelle: " + ", ".join(missing) + ". " if missing else "")
                + "Wichtig: "
                + " ".join(spec["caveats"][:2])
            ),
            claims=copy.deepcopy(parent.get("claims", [])),
            visualization_spec=spec,
        )
    turn.update(
        context_scope=copy.deepcopy(parent["context_scope"]),
        context_labels=parent.get("context_labels", []),
        inherited_scope=True,
        dataset_snapshot=parent.get("dataset_snapshot"),
        generation_provider="deterministic_visual_spec",
        model_version="none",
        prompt_version=SCHEMA,
        generation_label="Visualisierung aus der vorherigen Antwort · keine neue Recherche",
        query_plan=dict(method="none", intent="VISUALIZATION", selection="REUSE_PARENT_COMPARISON"),
        missing_aspects=[],
    )
    turn["diagnostics"] = dict(
        turn.get("diagnostics") or {},
        retrieval="REUSED_PARENT_COMPARISON",
        parent_turn_id=parent["turn_id"],
        new_evidence=False,
    )
    turn["comparison"] = copy.deepcopy(parent["comparison"])
    turn["conversation_state"] = copy.deepcopy(parent["conversation_state"])
    turn["conversation_state"]["research_question"] = data.question
    turn["conversation_state"].setdefault("events", []).append(
        dict(
            kind="VISUALIZATION_FROM_PARENT", parent_turn_id=parent["turn_id"], kind_of=spec["kind"]
        )
    )
    engine.store.save(owner, cid, turn)
    return turn


def present_area(engine, owner, cid, data, parent, scope, registry):
    """Area analytics turn (map / aggregation / time series); no retrieval, no generation."""
    import copy

    from crawler.web.analytics import NETWORK_REQUEST, build, status_summary
    from crawler.web.analytics import requested as wants

    routing_question = data.question
    if (
        parent
        and parent.get("answer_status") == "CLARIFICATION_REQUIRED"
        and NETWORK_REQUEST.search(parent.get("question") or "")
        and not NETWORK_REQUEST.search(data.question)
    ):
        # The reply only disambiguates places; the pending request is the parent's network.
        workspace = getattr(engine.service, "workspace", None)
        combined = (parent.get("question") or "") + " " + data.question
        try:
            ids = workspace.resolve_ags([], question=combined) if workspace else []
        except ValueError:
            ids = []
        if ids:
            scope = dict(scope, municipality_ids=ids)
            routing_question = combined
    if not wants(routing_question) or not registry:
        return None

    if NETWORK_REQUEST.search(data.question) and not scope.get("municipality_ids"):
        # A relation network needs resolved municipalities; never substitute a Bavaria status map.
        return None
    spec = build(engine.service, routing_question, registry, scope.get("municipality_ids", []))
    errors = validate(spec)
    from crawler.web.general_assistant import answer

    turn = answer(engine, owner, cid, data, parent, "product", "AREA_ANALYTICS", persist=False)
    if errors:
        turn.update(
            answer_status="ERROR", answer="Visualisierung nicht erzeugt: " + ", ".join(errors[:5])
        )
    else:
        n = len(spec["rows"])
        turn.update(
            answer_status="PARTIAL",
            answer=(
                f"{spec['title']}: {n} Einträge. Verbandszugehörigkeiten stammen aus dem "
                f"KWW-Datensatz der dena (Stand {spec['external_dataset']['dataset_date']}, "
                "Sekundärquelle), Organisationsbeziehungen aus ungeprüften Graph-Kandidaten. "
                "Jede Kante lässt sich mit ihrer Herkunft öffnen."
                if spec.get("kind") == "network"
                else f"{spec['title']}: {n} Einträge. "
                + (status_summary(spec["rows"]) + " " if spec.get("kind") == "map" else "")
                + f"Grundlage ist der KWW-Datensatz der dena "
                f"(Stand {spec['external_dataset']['dataset_date']}), eine Sekundärquelle. "
                "Einzelne Punkte oder Zeilen lassen sich öffnen. " + " ".join(spec["caveats"][:1])
            ),
            visualization_spec=spec,
        )
    turn.update(
        context_scope=copy.deepcopy(scope),
        generation_provider="deterministic_area_analytics",
        model_version="none",
        prompt_version="area-analytics-v1",
        generation_label=(
            "Datenauswertung (KWW-Status, Wikidata-Koordinaten) · keine Modellgenerierung"
        ),
        query_plan=dict(
            method="area_analytics", intent="VISUAL_ANALYTICS", selection=spec.get("kind")
        ),
        missing_aspects=[],
    )
    turn["diagnostics"] = dict(
        turn.get("diagnostics") or {}, retrieval="EXTERNAL_STATUS_AGGREGATION"
    )
    engine.store.save(owner, cid, turn)
    return turn


def present_graph(engine, owner, cid, data, parent, scope, registry):
    """Native relational graph turn; None when the graph has no matching relation."""
    import copy

    from crawler.web.graph_relational import answer as graph_answer
    from crawler.web.graph_relational import intent as graph_intent

    if not graph_intent(data.question):
        return None
    hit = graph_answer(engine.service, data.question, registry, scope.get("municipality_ids", []))
    if hit is None:
        return None
    text, spec, receipt = hit
    errors = validate(spec)
    from crawler.web.general_assistant import answer

    turn = answer(engine, owner, cid, data, parent, "product", "GRAPH_RELATIONAL", persist=False)
    turn.update(
        answer_status="ERROR" if errors else "PARTIAL",
        answer=("Graphansicht nicht erzeugt: " + ", ".join(errors[:5])) if errors else text,
        visualization_spec=None if errors else spec,
        context_scope=copy.deepcopy(scope),
        generation_provider="deterministic_graph_traversal",
        model_version="none",
        prompt_version=receipt["version"],
        generation_label="Native Graphsuche · ungeprüfte Kandidaten · keine Modellgenerierung",
        query_plan=dict(
            method="graph_native", intent="GRAPH_RELATIONAL", selection=receipt["intent"]
        ),
        missing_aspects=[],
    )
    turn["diagnostics"] = dict(
        turn.get("diagnostics") or {}, graph=receipt, retrieval="NATIVE_GRAPH_TRAVERSAL"
    )
    engine.store.save(owner, cid, turn)
    return turn
