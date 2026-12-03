"""Native relational questions over the candidate graph (no retrieval fallback, no model).

Every result edge is a stored relation bound to a verbatim passage (relation id, source sha256,
quote) with its review status. Candidates are exploratory and are always labelled as such. If the
graph has no matching relation, ``answer`` returns None so the regular hybrid path answers. The
caller records that this was a fallback, never a native hit.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from research.graph_candidates.query import (
    organizations_serving_multiple,
    responsibility_timeline,
)

VERSION = "graph-relational-v1"
MULTI_ORG = re.compile(
    r"welche\w* (?:organisation|büro|firma|institut|dienstleister|planer)\w*"
    r".{0,40}(?:mehrere|mehreren|viele|verschiedene) gemeinden",
    re.I,
)
SHARED = re.compile(
    r"welche gemeinden.{0,60}(?:teilen|gleiche|selbe|gemeinsame|ebenfalls)"
    r".{0,40}(?:organisation|büro|planer|dienstleister|institut)",
    re.I,
)
CHANGED = re.compile(r"zuständigkeit\w*.{0,40}(?:veränder|gewechselt|wechsel|entwickel)", re.I)
MULTI_SOURCE = re.compile(r"(?:über|aus) mehrere\w* quellen", re.I)
PROJECT = re.compile(r"welche beschlüsse.{0,40}projekt", re.I)


def intent(question):
    for name, pattern in (
        ("ORGANIZATIONS_SERVING_MULTIPLE", MULTI_ORG),
        ("SHARED_ORGANIZATION", SHARED),
        ("RESPONSIBILITY_CHANGE", CHANGED),
        ("MULTI_SOURCE_RELATIONS", MULTI_SOURCE),
        ("DECISIONS_FOR_PROJECT", PROJECT),
    ):
        if pattern.search(question):
            return name
    return None


class _ReadOnlyStore:
    def __init__(self, path):
        self.path = Path(path)

    def conn(self):
        c = sqlite3.connect(f"file:{self.path}?immutable=1", uri=True)
        c.row_factory = sqlite3.Row
        return c


def graph_store(service):
    manifest = getattr(service, "manifest_path", None)
    if not manifest:
        return None
    root = Path(manifest).resolve().parents[1] / "data" / "graph-candidates"
    for name in ("pilot-03.sqlite", "pilot-02.sqlite"):
        if (root / name).exists():
            return _ReadOnlyStore(root / name)
    return None


def _edge(org_label, ags, rel, registry):
    return dict(
        source="org:" + org_label,
        target=ags,
        label=rel["predicate"],
        evidence_class="CANDIDATE_RELATION",
        status=rel["status"],
        valid_time=rel.get("valid_time"),
        provenance=dict(
            relation_id=rel["relation_id"],
            source_sha256=rel["source_sha256"],
            quote=(rel.get("quote") or "")[:300],
            organization_surface_label=rel.get("organization_surface_label"),
            organization_link_basis=rel.get("organization_link_basis"),
        ),
    )


def answer(service, question, registry, scope_ids):
    """Return (text, spec, receipt) for a native relational hit, else None."""
    kind = intent(question)
    store = graph_store(service)
    if not kind or store is None or not registry:
        return None
    if kind == "DECISIONS_FOR_PROJECT":
        # The candidate graph has no project entities yet; never improvise one.
        return None
    nodes, edges, lines = {}, [], []
    if kind in ("ORGANIZATIONS_SERVING_MULTIPLE", "MULTI_SOURCE_RELATIONS", "SHARED_ORGANIZATION"):
        found = organizations_serving_multiple(store)
        if kind == "MULTI_SOURCE_RELATIONS":
            found = [f for f in found if f["multi_source"]]
        if kind == "SHARED_ORGANIZATION":
            wanted = {"ags:" + a for a in scope_ids}
            if not wanted:
                return None
            found = [f for f in found if wanted & set(f["municipalities"])]
        for f in found[:12]:
            names = [
                registry.get(a[4:], {}).get("name", a[4:]) for a in sorted(f["municipalities"])
            ]
            lines.append(
                f"{f['organization']}: {len(names)} Gemeinden "
                f"({', '.join(names[:8])}{' …' if len(names) > 8 else ''}), "
                f"{f['source_count']} Quellen"
            )
            nodes.setdefault(
                "org:" + f["organization"],
                dict(id="org:" + f["organization"], label=f["organization"], kind="organization"),
            )
            for a, rels in f["municipalities"].items():
                ags = a[4:]
                nodes.setdefault(
                    ags,
                    dict(id=ags, label=registry.get(ags, {}).get("name", ags), kind="municipality"),
                )
                for rel in rels[:2]:
                    edges.append(_edge(f["organization"], ags, rel, registry))
    elif kind == "RESPONSIBILITY_CHANGE":
        if not scope_ids:
            return None
        for ags in scope_ids:
            t = responsibility_timeline(store, ags)
            name = registry.get(ags, {}).get("name", ags)
            nodes.setdefault(ags, dict(id=ags, label=name, kind="municipality"))
            for r in t["relations"]:
                lines.append(
                    f"{name}: {r['organization']} ({r['predicate']}, "
                    f"{r['valid_time'] or 'ohne Datum'})"
                )
                nodes.setdefault(
                    "org:" + r["organization"],
                    dict(
                        id="org:" + r["organization"], label=r["organization"], kind="organization"
                    ),
                )
                edges.append(
                    _edge(
                        r["organization"],
                        ags,
                        dict(r, organization_surface_label=None, organization_link_basis=None),
                        registry,
                    )
                )
            if t["relations"] and not t["observed_changes"]:
                lines.append(f"{name}: keine dokumentierte Änderung der Organisation.")
    if not edges:
        return None
    spec = dict(
        schema="klima-visual-spec-v1",
        kind="network",
        alternatives=["comparison_table"],
        title="Graphbeziehungen (Kandidaten)",
        analytic_question=question,
        nodes=list(nodes.values()),
        edges=edges[:150],
        rows=[
            dict(ags=e["target"], evidence_ids=[], evidence_status=e["evidence_class"])
            for e in edges[:150]
        ],
        external_dataset=None,
        redistribution="LOCAL_RESEARCH_ONLY",
        measure=None,
        source_turn_id=None,
        dataset_snapshot=None,
        caveats=[
            "Automatisch extrahierte, ungeprüfte Graph-Kandidaten; keine menschlich "
            "verifizierten Fakten.",
            "Organisationsnamen sind regelbasiert zusammengeführt (Rechtsform, Teilmenge, "
            "Kürzel); die Originalschreibweise steht an jeder Kante.",
            "Fehlende Kanten bedeuten nicht, dass keine Beziehung besteht.",
        ],
        rendering="DETERMINISTIC_FRONTEND_RENDERER_NO_GENERATED_CODE",
    )
    text = "Native Graphsuche (ungeprüfte Kandidaten, jede Kante mit Quellstelle):\n" + "\n".join(
        "• " + x for x in lines[:20]
    )
    receipt = dict(
        version=VERSION,
        intent=kind,
        store=store.path.name,
        edges=len(edges),
        retrieval="NATIVE_GRAPH_TRAVERSAL",
        fallback=False,
        verified_only=False,
    )
    return text, spec, receipt
