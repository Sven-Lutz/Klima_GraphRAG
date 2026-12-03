"""Deterministic structured retrieval (``mode=sql``): fixed, parameterised SQL over tables.

Tables: the KWW status table (dena; secondary source with its own categories, local research
only) and the HEAT_PLAN_STATUS edges of the candidate graph store (automatically extracted,
not human-verified). The question is mapped to one of a small set of query shapes by explicit
rules; there is no text-to-SQL. A question that no shape expresses returns
``UNSUPPORTED_BY_SQL``; this module never delegates to another retrieval method.

Shapes: STATUS_COUNTS (by region / district / size class / total), LIST_BY_STATUS,
MUNICIPALITY_STATUS.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from crawler.core.retrieval import RetrievalResult
from crawler.web.bavaria import make_scope

VERSION = "structured-sql-v1"
UNSUPPORTED = "UNSUPPORTED_BY_SQL"
KWW_STATUS = {
    "abgeschlossen": "abgeschlossen",
    "fertig": "abgeschlossen",
    "im prozess": "im Prozess",
    "in arbeit": "im Prozess",
    "stand unbekannt": "Stand unbekannt",
    "unbekannt": "Stand unbekannt",
}
EDGE_STATUS = {"beschlossen": "PLAN_ADOPTED", "verabschiedet": "PLAN_ADOPTED"}
COUNT = re.compile(r"\b(wie\s?viele|anzahl|zähl\w*)\b", re.I)
LIST = re.compile(r"\b(welche|liste|nenne|zeige|aufzähl\w*)\b", re.I)
PLACES = re.compile(r"\b(gemeinden|kommunen|städte|stadte|orte)\b", re.I)
STATUS_WORDS = re.compile(
    r"\b(stand|status|abgeschlossen|fertig\w*|im prozess|in arbeit|unbekannt|beschlossen|"
    r"verabschiedet|wärmeplan\w*)\b",
    re.I,
)
SIZE = re.compile(r"\b(größe\w*|grösse\w*|einwohner\w*|größenklasse\w*)\b", re.I)
ROW_LIMIT = 200
SECONDARY = (
    "KWW-Datensatz der dena: Sekundärquelle mit eigenen Statuskategorien („abgeschlossen“ "
    "umfasst auch angekündigte oder als Entwurf vorliegende Pläne); nur zur lokalen Forschung."
)
EDGE_CAVEAT = (
    "Statuskanten sind automatisch extrahierte Kandidaten (je ein wörtlicher Satz einer Quelle), "
    "nicht manuell verifiziert; sie dokumentieren Statusnennungen, keinen validierten Zustand."
)


def _ro(path):
    c = sqlite3.connect(Path(path).resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def classify(question, targets, registry):
    """Return (shape, parameters) or (None, reason)."""
    q = question or ""
    lowered = q.casefold()
    status = next((v for k, v in KWW_STATUS.items() if k in lowered), None)
    edge_status = next((v for k, v in EDGE_STATUS.items() if k in lowered), None)
    if COUNT.search(q) and (PLACES.search(q) or STATUS_WORDS.search(q)):
        group = None
        if re.search(r"regierungsbezirk\w*", lowered) and not _named_region(lowered, registry):
            group = "region"
        elif re.search(r"landkreis\w*|kreis(?:e|en)\b", lowered) and not _named_district(
            lowered, registry
        ):
            group = "district"
        elif SIZE.search(q):
            group = "size"
        return "STATUS_COUNTS", dict(group=group, status=status)
    if LIST.search(q) and PLACES.search(q) and (status or edge_status):
        return "LIST_BY_STATUS", dict(status=status, edge_status=edge_status)
    if targets and len(targets) <= 8 and STATUS_WORDS.search(q):
        return "MUNICIPALITY_STATUS", dict(targets=list(targets))
    return None, "QUESTION_SHAPE_NOT_EXPRESSIBLE_AS_FIXED_STATUS_QUERY"


def _named_region(lowered, registry):
    return next(
        (
            r
            for r in sorted({v.get("region") for v in registry.values()} - {None}, key=len)
            if r.casefold() in lowered
        ),
        None,
    )


def _named_district(lowered, registry):
    for d in sorted({v.get("district") for v in registry.values()} - {None}, key=len, reverse=True):
        if re.search(r"(?<!\w)" + re.escape(d.casefold()) + r"(?!\w)", lowered):
            return d
    return None


def _scope(question, registry, targets):
    lowered = question.casefold()
    region = _named_region(lowered, registry)
    if region:
        return f"Regierungsbezirk {region}", [
            a for a, r in registry.items() if r.get("region") == region
        ]
    district = _named_district(lowered, registry) if "landkreis" in lowered else None
    if district:
        return f"Landkreis {district}", [
            a for a, r in registry.items() if r.get("district") == district
        ]
    if targets and not re.search(r"bayern", lowered):
        return "Auswahl", list(targets)
    return "Bayern", list(registry)


def _registry_table(c, registry, ags_list):
    c.execute("CREATE TEMP TABLE registry(ags TEXT PRIMARY KEY, region TEXT, district TEXT)")
    c.executemany(
        "INSERT INTO registry VALUES (?,?,?)",
        [(a, registry[a].get("region"), registry[a].get("district")) for a in ags_list],
    )


def kww_meta(c):
    return dict(c.execute("SELECT key, value FROM metadata").fetchall())


def _query(c, sql, params, table, *, evidence_class, limit=None):
    rows = [dict(r) for r in c.execute(sql, params)]
    truncated = limit is not None and len(rows) > limit
    return dict(
        query=sql,
        parameters=list(params),
        table=table,
        evidence_class=evidence_class,
        row_count=len(rows),
        rows=rows[:limit] if limit else rows,
        truncated=truncated,
    )


def run_structured(question, *, registry, targets, kww_path=None, graph_path=None):
    """Execute the matched shape. Returns dict(finding, shape, queries, provenance, text, ...)."""
    shape, params = classify(question, targets, registry)
    base = dict(version=VERSION, question=question)
    if shape is None:
        return dict(base, finding=UNSUPPORTED, shape=None, reason=params, queries=[], text=None)
    if not kww_path and not (graph_path and shape == "MUNICIPALITY_STATUS"):
        return dict(
            base,
            finding=UNSUPPORTED,
            shape=shape,
            reason="NO_STRUCTURED_TABLE_CONFIGURED",
            queries=[],
            text=None,
        )
    queries, provenance, lines, caveats = [], {}, [], []
    label, ags_list = _scope(question, registry, targets)
    if kww_path:
        c = _ro(kww_path)
        meta = kww_meta(c)
        provenance["kww"] = dict(
            store=Path(kww_path).name,
            file_sha256=meta.get("file_sha256"),
            dataset_date=meta.get("dataset_date"),
            source_url=meta.get("source_url"),
            citation=meta.get("citation"),
            source_class="SECONDARY_EXTERNAL_STATUS",
            use=meta.get("redistribution") or "LOCAL_RESEARCH_ONLY",
        )
        caveats.append(SECONDARY)
    else:
        c = None
    try:
        if shape == "STATUS_COUNTS":
            _registry_table(c, registry, ags_list)
            group = params["group"]
            column = {"region": "g.region", "district": "g.district", "size": "s.wpg_size"}.get(
                group, "'gesamt'"
            )
            where = "WHERE s.in_registry=1" + (" AND s.kww_status=?" if params["status"] else "")
            sql = (
                f"SELECT {column} AS grp, s.kww_status AS status, count(*) AS n "
                "FROM registry g JOIN status s ON s.ags=g.ags "
                f"{where} GROUP BY 1, 2 ORDER BY 1, 2"
            )
            q = _query(
                c,
                sql,
                [params["status"]] if params["status"] else [],
                "kww.status",
                evidence_class="EXTERNAL_STATUS",
            )
            q["scope"] = label
            queries.append(q)
            total = sum(r["n"] for r in q["rows"])
            by = {}
            for r in q["rows"]:
                by.setdefault(r["grp"] or "unbekannt", {})[r["status"]] = r["n"]
            for g, counts in sorted(by.items()):
                lines.append(
                    f"{g}: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) + "."
                )
            missing = (
                len(ags_list)
                - c.execute(
                    "SELECT count(*) FROM registry g JOIN status s ON s.ags=g.ags "
                    "WHERE s.in_registry=1"
                ).fetchone()[0]
            )
            if missing:
                lines.append(f"{missing} Gemeinden ohne KWW-Eintrag (nicht als 0 gezählt).")
            lines.insert(
                0,
                f"Laut KWW-Datensatz (Stand {provenance['kww']['dataset_date']}; Sekundärquelle), "
                f"{label}, {total} Gemeinden mit Eintrag:",
            )
        elif shape == "LIST_BY_STATUS":
            if params["status"]:
                _registry_table(c, registry, ags_list)
                sql = (
                    "SELECT s.ags, s.name, s.kww_status, s.publication_date, s.row_sha256 "
                    "FROM registry g JOIN status s ON s.ags=g.ags "
                    "WHERE s.in_registry=1 AND s.kww_status=? ORDER BY s.ags LIMIT ?"
                )
                q = _query(
                    c,
                    sql,
                    [params["status"], ROW_LIMIT + 1],
                    "kww.status",
                    evidence_class="EXTERNAL_STATUS",
                    limit=ROW_LIMIT,
                )
                q["scope"] = label
                queries.append(q)
                lines.append(
                    f"Laut KWW ({label}): {q['row_count'] if not q['truncated'] else ROW_LIMIT}"
                    f"{'+' if q['truncated'] else ''} Gemeinden mit Status „{params['status']}“."
                )
                if q["truncated"]:
                    caveats.append(f"Liste auf {ROW_LIMIT} Zeilen begrenzt.")
            if params["edge_status"] and graph_path:
                g = _ro(graph_path)
                try:
                    marks = ",".join("?" for _ in ags_list)
                    sql = (
                        "SELECT r.subject_id, e.label, r.object_id, r.unit_id, r.source_sha256, "
                        "r.quote, r.status FROM relations r JOIN entities e "
                        "ON e.entity_id=r.subject_id WHERE r.predicate='HEAT_PLAN_STATUS' "
                        "AND r.object_id=? AND r.source_sha256 IS NOT NULL "
                        f"AND r.subject_id IN ({marks}) ORDER BY r.subject_id LIMIT ?"
                    )
                    q = _query(
                        g,
                        sql,
                        [
                            "status:" + params["edge_status"],
                            *["ags:" + a for a in ags_list],
                            ROW_LIMIT + 1,
                        ],
                        "graph.relations",
                        evidence_class="CANDIDATE_GRAPH_EDGE",
                        limit=ROW_LIMIT,
                    )
                    q["scope"] = label
                    queries.append(q)
                    caveats.append(EDGE_CAVEAT)
                    lines.append(
                        f"Kandidatenkanten ({label}): {q['row_count']} Nennungen mit Status "
                        f"{params['edge_status']}."
                    )
                finally:
                    g.close()
            elif params["edge_status"]:
                lines.append("Kein Graph-Store konfiguriert: Statuskanten nicht abfragbar.")
            if not queries:
                return dict(
                    base,
                    finding=UNSUPPORTED,
                    shape=shape,
                    reason="NO_STRUCTURED_TABLE_FOR_STATUS",
                    queries=[],
                    text=None,
                )
        else:  # MUNICIPALITY_STATUS
            ids = params["targets"]
            if c is not None:
                marks = ",".join("?" for _ in ids)
                q = _query(
                    c,
                    "SELECT ags, name, kww_status, publication_date, publication_date_precision, "
                    "final_report_public, plan_link, row_sha256, wpg_size FROM status "
                    f"WHERE ags IN ({marks}) ORDER BY ags",
                    ids,
                    "kww.status",
                    evidence_class="EXTERNAL_STATUS",
                )
                queries.append(q)
                found = {r["ags"]: r for r in q["rows"]}
                for a in ids:
                    name = registry.get(a, {}).get("name", a)
                    r = found.get(a)
                    lines.append(
                        f"{name}: KWW-Status „{r['kww_status']}“"
                        + (
                            f", Veröffentlichung {r['publication_date']}"
                            if r["publication_date"]
                            else ""
                        )
                        + "."
                        if r
                        else f"{name}: kein Eintrag im KWW-Datensatz."
                    )
            if graph_path:
                g = _ro(graph_path)
                try:
                    marks = ",".join("?" for _ in ids)
                    q = _query(
                        g,
                        "SELECT r.relation_id, r.subject_id, r.object_id AS status_id, r.modality, "
                        "r.valid_time, r.unit_id, r.source_sha256, r.quote, r.status, r.ambiguity "
                        "FROM relations r WHERE r.predicate='HEAT_PLAN_STATUS' "
                        f"AND r.source_sha256 IS NOT NULL AND r.subject_id IN ({marks}) "
                        "ORDER BY r.subject_id, r.valid_time IS NULL, r.valid_time, r.relation_id "
                        "LIMIT ?",
                        ["ags:" + a for a in ids] + [ROW_LIMIT],
                        "graph.relations",
                        evidence_class="CANDIDATE_GRAPH_EDGE",
                    )
                    queries.append(q)
                    caveats.append(EDGE_CAVEAT)
                    lines.append(f"{q['row_count']} extrahierte Statusnennungen in Quellen.")
                finally:
                    g.close()
    finally:
        if c is not None:
            c.close()
    return dict(
        base,
        finding="STRUCTURED_RESULT",
        shape=shape,
        scope=label,
        queries=queries,
        provenance=provenance,
        caveats=caveats,
        text="\n".join([*lines, *caveats]),
    )


def retrieve_structured(workspace, request, *, kww_path=None, graph_path=None):
    """RetrievalResult for ``mode=sql``; edge quotes become passages, tables stay in diagnostics."""
    from crawler.web.product_retrieval import passage

    try:
        targets = workspace.resolve_ags(list(request.municipality_ids) or None, request.query)
    except ValueError as error:
        return _result(workspace, request, (), [], dict(finding=UNSUPPORTED, reason=str(error)))
    outcome = run_structured(
        request.query,
        registry=workspace.municipalities,
        targets=targets,
        kww_path=kww_path,
        graph_path=graph_path,
    )
    units = []
    for q in outcome.get("queries", []):
        if q["table"] == "graph.relations":
            units += [r["unit_id"] for r in q["rows"] if r.get("unit_id")]
    items = []
    if units:
        rows = {r["unit_id"]: r for r in workspace._unit_rows([], list(dict.fromkeys(units)))}
        quotes = {
            r["unit_id"]: r["quote"]
            for q in outcome["queries"]
            for r in q["rows"]
            if r.get("quote")
        }
        for uid in dict.fromkeys(units):
            row = rows.get(uid)
            if row is None or quotes[uid] not in row["text"]:
                continue
            items.append(
                passage({**row, "score": 1.0}, workspace.snapshot_id, len(items) + 1, VERSION)
            )
            if len(items) >= request.top_k:
                break
    return _result(workspace, request, tuple(items), targets, outcome)


def _result(workspace, request, items, targets, outcome):
    unsupported = outcome["finding"] == UNSUPPORTED
    return RetrievalResult(
        request.query,
        request.mode.value,
        workspace.snapshot_id,
        request.projection_id,
        items,
        warnings=(
            (f"{UNSUPPORTED}: {outcome.get('reason')}",)
            if unsupported
            else ("Strukturierte Tabellenabfrage; KWW ist eine Sekundärquelle.",)
        ),
        search_scope=make_scope(request, targets, "structured_sql"),
        diagnostics=dict(
            method=VERSION,
            fallback=False,
            reason=UNSUPPORTED if unsupported else None,
            structured_sql=outcome,
            arms=[dict(method="sql", finding=outcome["finding"], shape=outcome.get("shape"))],
            independent_quality="NOT_EVALUATED",
        ),
    )
