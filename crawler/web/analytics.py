"""Area analytics for typed visualizations: map, district/region aggregation, time series.

Every row/point carries provenance: KWW row SHA (external status, secondary source), coverage
level from the snapshot-bound coverage matrix, and coordinates from Wikidata (CC0). Aggregates
are reproducible counts with the rule stated in the spec. Missing values stay missing (never 0
as "no planning"). KWW terms forbid publishing copies/parallel offers of the atlas, so every
spec built from KWW data is marked LOCAL_RESEARCH_ONLY.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from crawler.web.external_status import store as kww_store

VERSION = "area-analytics-v1"
REQUEST = re.compile(
    r"netzwerk|beziehung|zusammenh[aä]ng|\bkarte\b|kartogra|landkreis\w*|regierungsbezirk\w*"
    r"|in ganz bayern|bayernweit"
    r"|\bbayern\b.*(?:entwicklung|verlauf|zeitreihe|anteil)"
    r"|(?:entwicklung|verlauf|zeitreihe|anteil)\b.*\bin bayern\b",
    re.I,
)
# Enumeration of the heat-planning status across several municipalities. A status
# word is required so that relation questions ("arbeiten zusammen") are not captured.
STATUS_ENUMERATION = re.compile(
    r"\b(?:welche|wie\s?viele|anzahl|liste)\b[^?]*\b(?:kommunen|gemeinden|städte|orte)\b"
    r"[^?]*w[äa]rmeplan\w*[^?]*\b(?:abgeschlossen|fertig\w*|beschlossen|vorliegen\w*|"
    r"stand|status|begonnen|gestartet|im prozess|noch keine?)\b"
    r"|\b(?:welche|wie\s?viele|anzahl|liste)\b[^?]*\b(?:kommunen|gemeinden|städte|orte)\b"
    r"[^?]*\b(?:abgeschlossen\w*|fertig\w*|beschlossen\w*)\b[^?]*w[äa]rmeplan",
    re.I,
)
STATUS_ORDER = ["abgeschlossen", "im Prozess", "Stand unbekannt", "kein Eintrag"]


def requested(question):
    return bool(REQUEST.search(question) or STATUS_ENUMERATION.search(question))


def status_summary(rows, list_limit=25):
    """German sentence with counts per KWW category; names only when the list is short."""
    counts = Counter(r.get("category") or "kein Eintrag" for r in rows)
    parts = [f"{counts.get(c, 0)} {c}" for c in STATUS_ORDER]
    text = f"Laut KWW-Datensatz (von {len(rows)} Gemeinden): " + ", ".join(parts) + "."
    completed = sorted(r["name"] for r in rows if r.get("category") == "abgeschlossen")
    if completed and len(completed) <= list_limit:
        text += " Mit Status „abgeschlossen“: " + ", ".join(completed) + "."
    elif completed:
        text += " Die vollständige Liste steht in der Tabelle."
    return text


def _root(service):
    manifest = getattr(service, "manifest_path", None)
    return Path(manifest).resolve().parents[1] if manifest else None


def points(service):
    root = _root(service)
    path = root / "data" / "external" / "municipality-points-20261119.json" if root else None
    return json.loads(path.read_text())["points"] if path and path.exists() else {}


def kww_rows(service):
    path = kww_store(service)
    if path is None:
        return {}, {}
    with sqlite3.connect(f"file:{path}?immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        meta = dict(c.execute("SELECT key, value FROM metadata").fetchall())
        rows = {r["ags"]: dict(r) for r in c.execute("SELECT * FROM status WHERE in_registry=1")}
    return meta, rows


def area(question, registry, scope_ids):
    """Resolve the analysed area: explicit scope, a Regierungsbezirk, a Landkreis, or Bavaria."""
    q = question.casefold()
    regions = sorted({r["region"] for r in registry.values()})
    for region in regions:
        if region.casefold() in q:
            return f"Regierungsbezirk {region}", [
                a for a, r in registry.items() if r["region"] == region
            ]
    districts = sorted(
        {r["district"] for r in registry.values() if r.get("district")}, key=len, reverse=True
    )
    for district in districts:
        if (
            re.search(r"(?<!\w)" + re.escape(district.casefold()) + r"(?!\w)", q)
            and "landkreis" in q
        ):
            return f"Landkreis {district}", [
                a for a, r in registry.items() if r["district"] == district
            ]
    if scope_ids and not re.search(r"bayern", q):
        return "Auswahl", list(scope_ids)
    return "Bayern", list(registry)


def build(service, question, registry, scope_ids):
    if NETWORK_REQUEST.search(question) and scope_ids:
        return network(service, list(scope_ids), registry)
    meta, kww = kww_rows(service)
    pts = points(service)
    label, ids = area(question, registry, scope_ids)
    caveats = [
        "Status laut KWW-Datensatz der dena (Sekundärquelle, eigene Kategorien; „abgeschlossen“ "
        "umfasst auch angekündigte oder als Entwurf vorliegende Pläne).",
        "Nur zur lokalen Forschung: Die KWW-Nutzungsbedingungen untersagen die Veröffentlichung "
        "von Kopien oder Parallelangeboten des Wärmewendeatlas.",
    ]
    common = dict(
        schema="klima-visual-spec-v1",
        dataset_snapshot=None,
        source_turn_id=None,
        redistribution="LOCAL_RESEARCH_ONLY",
        rendering="DETERMINISTIC_FRONTEND_RENDERER_NO_GENERATED_CODE",
        external_dataset=dict(
            citation=meta.get("citation"),
            file_sha256=meta.get("file_sha256"),
            dataset_date=meta.get("dataset_date"),
        ),
    )
    q = question.casefold()
    if re.search(r"entwicklung|verlauf|zeitreihe|seit \d{4}|über die zeit", q):
        years = Counter()
        unknown_date = 0
        for a in ids:
            r = kww.get(a)
            if r and r["kww_status"] == "abgeschlossen":
                if r["publication_year"]:
                    years[int(r["publication_year"])] += 1
                else:
                    unknown_date += 1
        series, total = [], 0
        for y in range(min(years) if years else 2020, max(years) + 1 if years else 2021):
            total += years.get(y, 0)
            series.append(dict(x=y, y=total, added=years.get(y, 0)))
        return dict(
            common,
            kind="line",
            alternatives=["comparison_table"],
            title=f"Veröffentlichte Wärmepläne (kumuliert) – {label}",
            analytic_question=(
                "Wie viele Gemeinden haben laut KWW bis zu welchem Jahr einen Wärmeplan "
                "veröffentlicht?"
            ),
            measure=dict(
                field="y",
                label="Gemeinden mit Status „abgeschlossen“ (kumuliert)",
                unit="Gemeinden",
                semantics="COUNT_OF_EXTERNAL_STATUS_BY_PUBLICATION_YEAR",
            ),
            series=series,
            rows=[
                dict(
                    ags=None,
                    name=str(p["x"]),
                    evidence_ids=[],
                    evidence_status="BERECHNET",
                    statement=None,
                    value=p["y"],
                )
                for p in series
            ],
            computation=f"Zählung je Veröffentlichungsjahr über {len(ids)} Gemeinden; kumuliert.",
            caveats=caveats
            + [
                f"{unknown_date} Gemeinden mit Status „abgeschlossen“ ohne Veröffentlichungsjahr "
                "sind nicht enthalten (nicht als 0 gezählt).",
                "KWW ergänzt fehlende Tage/Monate (1. des Monats bzw. 1. Juni); "
                "Jahreswerte sind robuster.",
            ],
        )
    if re.search(r"landkreis\w*|regierungsbezirk\w*", q) and not re.search(r"\bkarte\b", q):
        key = "district" if "landkreis" in q and not label.startswith("Landkreis") else "region"
        if label.startswith("Regierungsbezirk"):
            key = "district"
        groups = defaultdict(Counter)
        for a in ids:
            r = kww.get(a)
            groups[registry[a].get(key) or "unbekannt"][
                r["kww_status"] if r else "kein Eintrag"
            ] += 1
        rows = []
        for name, counts in sorted(groups.items()):
            n = sum(counts.values())
            rows.append(
                dict(
                    ags=None,
                    name=name,
                    evidence_ids=[],
                    evidence_status="BERECHNET",
                    statement=None,
                    counts={s: counts.get(s, 0) for s in STATUS_ORDER},
                    municipalities=n,
                    share_completed=round(counts.get("abgeschlossen", 0) / n, 3) if n else None,
                )
            )
        return dict(
            common,
            kind="aggregate_table",
            alternatives=["bar"],
            title=(
                "Wärmeplanung nach "
                + ("Landkreis" if key == "district" else "Regierungsbezirk")
                + f" – {label}"
            ),
            analytic_question=(
                "Wie verteilt sich der Planungsstand laut KWW auf die Gebietseinheiten?"
            ),
            measure=dict(
                field="share_completed",
                label="Anteil „abgeschlossen“",
                unit="Anteil",
                semantics="SHARE_OF_MUNICIPALITIES_BY_EXTERNAL_STATUS",
            ),
            group_by=key,
            rows=rows,
            computation=(
                "Anzahl Gemeinden je Status; Anteil = abgeschlossen / Gemeinden der Einheit."
            ),
            caveats=caveats,
        )
    # Map (default for "Karte" and area questions).
    coverage = {}
    root = _root(service)
    if root:
        snapshot = json.loads(Path(service.manifest_path).read_text()).get("snapshot_id", "")
        cpath = root / "data" / "coverage" / f"matrix-{snapshot.split(':')[-1][:8]}.json"
        if cpath.exists():
            coverage = {r["ags"]: r["level"] for r in json.loads(cpath.read_text())}
    rows = []
    for a in ids:
        p = pts.get(a)
        r = kww.get(a)
        rows.append(
            dict(
                ags=a,
                name=registry[a]["name"],
                district=registry[a].get("district"),
                lon=p["lon"] if p else None,
                lat=p["lat"] if p else None,
                coordinate_ambiguous=bool(p and p.get("ambiguous")),
                category=r["kww_status"] if r else "kein Eintrag",
                coverage_level=coverage.get(a),
                kww_row_sha256=r["row_sha256"] if r else None,
                evidence_ids=[],
                evidence_status="EXTERNE_STATUSANGABE" if r else "KEINE_ANGABE",
                statement=None,
            )
        )
    return dict(
        common,
        kind="map",
        alternatives=["aggregate_table"],
        title=f"Stand der Wärmeplanung – {label}",
        analytic_question=(
            "Wo ist die kommunale Wärmeplanung laut KWW abgeschlossen, im Prozess oder unbekannt?"
        ),
        measure=None,
        categories=STATUS_ORDER,
        rows=rows,
        coordinates="Wikidata P625 je AGS (CC0), ein Punkt je Gemeinde; keine Gemeindegrenzen.",
        caveats=caveats
        + [
            "Punkte stehen für Gemeinden, nicht für Flächen. "
            "Gemeindegrenzen (VG250) sind nicht eingebunden.",
            "„Kein Eintrag“ bedeutet fehlende Angabe, nicht „keine Planung“.",
        ],
    )


NETWORK_REQUEST = re.compile(r"netzwerk|beziehung|zusammenh[aä]ng|\bgraph\b|wer arbeitet mit", re.I)


def network(service, scope_ids, registry):
    """Typed network: municipalities, administrative associations (KWW/GVZ), organisations
    from graph candidates. Every edge carries provenance; candidate edges are unreviewed."""
    meta, kww = kww_rows(service)
    nodes, edges = {}, []
    for a in scope_ids:
        nodes[a] = dict(id=a, label=registry[a]["name"], kind="municipality")
        r = kww.get(a)
        if r and r["association_type"] and r["association_type"] != "verbandsfreie Gemeinde":
            vid = "assoc:" + r["association_key"]
            nodes.setdefault(vid, dict(id=vid, label=r["association_name"], kind="association"))
            edges.append(
                dict(
                    source=a,
                    target=vid,
                    label="Mitglied",
                    evidence_class="EXTERNAL_STATUS",
                    provenance=dict(kww_row_sha256=r["row_sha256"]),
                    status="EXTERNAL_DATA",
                )
            )
    root = _root(service)
    graph_db = root / "data" / "graph-candidates" / "pilot-03.sqlite" if root else None
    if graph_db is None or not graph_db.exists():
        graph_db = root / "data" / "graph-candidates" / "pilot-02.sqlite" if root else None
    if graph_db is not None and graph_db.exists() and scope_ids:
        ids = {"ags:" + a: a for a in scope_ids}
        marks = ",".join("?" for _ in ids)
        with sqlite3.connect(f"file:{graph_db}?immutable=1", uri=True) as c:
            c.row_factory = sqlite3.Row
            # Only source-bound relations; AGS structure edges (PART_OF) carry no passage.
            for r in c.execute(
                "SELECT r.relation_id, r.predicate, r.quote, r.source_sha256, r.unit_id, r.status, "
                "r.valid_time, r.subject_id, r.object_id, s.label AS subj, s.entity_type AS st, "
                "o.label AS obj, o.entity_type AS ot "
                "FROM relations r JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id "
                f"WHERE r.source_sha256 IS NOT NULL AND (r.subject_id IN ({marks}) "
                f"OR r.object_id IN ({marks})) ORDER BY r.relation_id",
                (*ids, *ids),
            ):
                target = ids.get(r["subject_id"]) or ids.get(r["object_id"])
                if target is None:
                    continue
                own_subject = r["subject_id"] in ids
                other = r["obj"] if own_subject else r["subj"]
                etype = (r["ot"] if own_subject else r["st"]) or "Organization"
                kind = {"Organization": "organization", "PlanStatus": "status"}.get(etype, "entity")
                oid = ("org:" if kind == "organization" else kind + ":") + other
                nodes.setdefault(oid, dict(id=oid, label=other, kind=kind))
                edges.append(
                    dict(
                        source=oid,
                        target=target,
                        label=r["predicate"],
                        evidence_class="CANDIDATE_RELATION",
                        status=r["status"],
                        valid_time=r["valid_time"],
                        provenance=dict(
                            relation_id=r["relation_id"],
                            source_sha256=r["source_sha256"],
                            unit_id=r["unit_id"],
                            quote=r["quote"][:300],
                        ),
                    )
                )
                if len(edges) > 120:
                    break
    return dict(
        schema="klima-visual-spec-v1",
        kind="network",
        alternatives=["comparison_table"],
        title="Beziehungen: " + ", ".join(registry[a]["name"] for a in scope_ids),
        analytic_question=(
            "Wie hängen Gemeinden, Verwaltungsgemeinschaften und beteiligte Organisationen "
            "zusammen?"
        ),
        nodes=list(nodes.values()),
        edges=edges,
        rows=[
            dict(
                ags=e["target"],
                evidence_ids=[],
                evidence_status=e["evidence_class"],
                statement=None,
            )
            for e in edges
        ],
        external_dataset=dict(
            citation=meta.get("citation"),
            file_sha256=meta.get("file_sha256"),
            dataset_date=meta.get("dataset_date"),
        ),
        redistribution="LOCAL_RESEARCH_ONLY",
        measure=None,
        source_turn_id=None,
        dataset_snapshot=None,
        caveats=[
            "Verwaltungsbeziehungen laut KWW-Datensatz (Gemeindeverzeichnis-Grundlage).",
            "Organisationsbeziehungen sind automatisch extrahierte, ungeprüfte Kandidaten.",
            "Fehlende Kanten bedeuten nicht, dass keine Beziehung besteht.",
        ],
        rendering="DETERMINISTIC_FRONTEND_RENDERER_NO_GENERATED_CODE",
    )
