"""Native traversal over the candidate graph; status is always reported, never merged.

``verified_only=True`` returns only HUMAN_VERIFIED relations, the only ones allowed to
support a firm answer. Exploratory callers may see candidates, labelled as such.
"""

from __future__ import annotations

import re
from collections import defaultdict

USABLE = ("CANDIDATE", "AUTOMATICALLY_CHECKED", "HUMAN_REVIEW_PENDING", "HUMAN_VERIFIED")


def _statuses(verified_only):
    return ("HUMAN_VERIFIED",) if verified_only else USABLE


def relations_for(store, entity_id, *, verified_only=False):
    marks = ",".join("?" for _ in _statuses(verified_only))
    with store.conn() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT r.*, s.label subject_label, o.label object_label FROM relations r "
                "JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id "
                f"WHERE (r.subject_id=? OR r.object_id=?) AND r.status IN ({marks}) "
                "AND r.source_sha256 IS NOT NULL ORDER BY r.relation_id",
                (entity_id, entity_id, *_statuses(verified_only)),
            )
        ]


def shared_organization_paths(store, ags, *, verified_only=False):
    """Two-hop paths municipality -> organization -> other municipality, each hop evidenced."""
    start = "ags:" + ags
    first = [
        r
        for r in relations_for(store, start, verified_only=verified_only)
        if r["predicate"] in ("COMMISSIONED_HEAT_PLANNING", "PREPARES_HEAT_PLAN_FOR")
    ]
    paths = []
    for hop in first:
        org = hop["object_id"] if hop["subject_id"] == start else hop["subject_id"]
        for second in relations_for(store, org, verified_only=verified_only):
            other = second["object_id"] if second["subject_id"] == org else second["subject_id"]
            if other.startswith("ags:") and other != start:
                paths.append(
                    dict(
                        via=org,
                        to=other,
                        hops=[hop["relation_id"], second["relation_id"]],
                        statuses=[hop["status"], second["status"]],
                    )
                )
    return paths


def status_timeline(store, ags, *, verified_only=False):
    """Plan-status relations ordered by documented time; conflicts are reported, not resolved."""
    rows = [
        r
        for r in relations_for(store, "ags:" + ags, verified_only=verified_only)
        if r["predicate"] == "HEAT_PLAN_STATUS"
    ]
    by_status = defaultdict(list)
    for r in rows:
        by_status[r["object_label"]].append(r["valid_time"])
    order = ["DECIDED_TO_PREPARE", "DEADLINE_OR_INTENDED", "COMPLETED_REPORTED", "PLAN_ADOPTED"]
    conflicts = []
    dated = sorted((t, s) for s, ts in by_status.items() for t in ts if t and s in order)
    for (t1, s1), (t2, s2) in zip(dated, dated[1:]):
        if order.index(s2) < order.index(s1):
            conflicts.append(dict(earlier=(t1, s1), later=(t2, s2), kind="STATUS_REGRESSION"))
    return dict(
        relations=rows,
        statuses=sorted(by_status),
        conflicts=conflicts,
        semantics="DOCUMENTED_STATUS_MENTIONS_NOT_VALIDATED_STATE",
    )


ROLE_QUESTION = re.compile(r"\b(wer|welche[rs]? (?:firma|büro|organisation|institut))\b", re.I)
STATUS_QUESTION = re.compile(r"\b(stand|status|beschlossen|abgeschlossen|fertig)\b", re.I)


def native_answer(store, workspace, question, *, verified_only=False):
    """Question -> municipality (AGS resolver) -> intent -> evidenced relations; no fallback."""
    try:
        targets = workspace.resolve_ags(None, question)
    except ValueError:
        # Ambiguous place names are never guessed; the caller must disambiguate.
        return dict(finding="AMBIGUOUS_MUNICIPALITY", relations=[], targets=[], statuses=[])
    if not targets:
        return dict(finding="NO_MUNICIPALITY_RESOLVED", relations=[], targets=[], statuses=[])
    if ROLE_QUESTION.search(question):
        predicates = {"COMMISSIONED_HEAT_PLANNING", "PREPARES_HEAT_PLAN_FOR"}
    elif STATUS_QUESTION.search(question):
        predicates = {"HEAT_PLAN_STATUS"}
    else:
        predicates = {"COMMISSIONED_HEAT_PLANNING", "PREPARES_HEAT_PLAN_FOR", "HEAT_PLAN_STATUS"}
    rels = [
        r
        for a in targets
        for r in relations_for(store, "ags:" + a, verified_only=verified_only)
        if r["predicate"] in predicates
    ]
    return dict(
        finding="NATIVE_GRAPH_RELATIONS" if rels else "NO_NATIVE_RELATION",
        targets=targets,
        predicates=sorted(predicates),
        relations=rels,
        statuses=sorted({r["status"] for r in rels}),
        fallback=False,
    )


ORG_PREDICATES = ("COMMISSIONED_HEAT_PLANNING", "PREPARES_HEAT_PLAN_FOR")


_LEGAL = re.compile(
    r"\s*(?:GmbH\s*&\s*Co\.\s*KG|GmbH|mbH|e\.\s?V\.|AG|KG|GbR|PartGmbB|eG)\b\.?", re.I
)


def clean_label(label):
    """Last non-empty line without leading article: drops heading noise like 'Ausblick'."""
    lines = [x.strip() for x in (label or "").splitlines() if x.strip()]
    text = lines[-1] if lines else ""
    return re.sub(r"^(?:Das|Die|Der|des|der)\s+", "", text)


def _tokens(label):
    return re.findall(r"\w+", _LEGAL.sub(" ", clean_label(label)).casefold())


def _acronym(token_original):
    return 2 <= len(token_original) <= 6 and any(ch.isupper() for ch in token_original[1:])


def link_organizations(labels):
    """Deterministic alias linking (no model): legal form removed, token subset (>= 2 tokens)
    or an embedded acronym (IfE). Returns {label: (canonical_label, basis)}."""
    labels = sorted(set(labels), key=lambda x: (-len(_tokens(x)), x))
    parent = {x: x for x in labels}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    for i, a in enumerate(labels):
        ta = set(_tokens(a))
        originals_a = re.findall(r"\w+", clean_label(a))
        for b in labels[:i]:
            tb = set(_tokens(b))
            if not ta or not tb:
                continue
            same = ta == tb
            subset = len(ta) >= 2 and ta < tb
            acronym = len(ta) == 1 and _acronym(originals_a[0] if originals_a else "") and ta <= tb
            if same or subset or acronym:
                parent[find(a)] = find(b)
                break
    out = {}
    for x in labels:
        root = find(x)
        basis = "IDENTICAL_LABEL" if root == x else "ALIAS_RULE_LEGAL_FORM_SUBSET_OR_ACRONYM"
        out[x] = (clean_label(root), basis)
    return out


def _org_edges(store, verified_only):
    """(organization id, organization label, municipality id, relation row) for role edges."""
    marks = ",".join("?" for _ in _statuses(verified_only))
    with store.conn() as c:
        rows = [
            dict(r)
            for r in c.execute(
                "SELECT r.*, s.label subject_label, s.entity_type subject_type, "
                "o.label object_label, o.entity_type object_type FROM relations r "
                "JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id "
                f"WHERE r.predicate IN (?,?) AND r.status IN ({marks}) "
                "AND r.source_sha256 IS NOT NULL ORDER BY r.relation_id",
                (*ORG_PREDICATES, *_statuses(verified_only)),
            )
        ]
    labels = [
        r["subject_label"] if r["subject_type"] == "Organization" else r["object_label"]
        for r in rows
    ]
    links = link_organizations(labels)
    for r in rows:
        if r["subject_type"] == "Organization" and r["object_id"].startswith("ags:"):
            label, ags = r["subject_label"], r["object_id"]
        elif r["object_type"] == "Organization" and r["subject_id"].startswith("ags:"):
            label, ags = r["object_label"], r["subject_id"]
        else:
            continue
        canonical, basis = links[label]
        r["organization_surface_label"] = label
        r["organization_link_basis"] = basis
        yield "orgcanon:" + canonical.casefold(), canonical, ags, r


def organizations_serving_multiple(store, *, minimum=2, verified_only=False):
    """Organizations with role edges to >= ``minimum`` distinct municipalities.

    Each municipality link keeps its own relation ids and sources; a link is never inferred.
    """
    by_org = defaultdict(lambda: dict(label=None, municipalities=defaultdict(list)))
    for org, label, ags, row in _org_edges(store, verified_only):
        by_org[org]["label"] = label
        by_org[org]["municipalities"][ags].append(
            dict(
                relation_id=row["relation_id"],
                predicate=row["predicate"],
                status=row["status"],
                source_sha256=row["source_sha256"],
                valid_time=row["valid_time"],
                quote=(row["quote"] or "")[:300],
                organization_surface_label=row.get("organization_surface_label"),
                organization_link_basis=row.get("organization_link_basis"),
            )
        )
    out = [
        dict(
            organization_id=org,
            organization=v["label"],
            municipalities=dict(v["municipalities"]),
            source_count=len(
                {e["source_sha256"] for es in v["municipalities"].values() for e in es}
            ),
            multi_source=len(
                {e["source_sha256"] for es in v["municipalities"].values() for e in es}
            )
            > 1,
        )
        for org, v in by_org.items()
        if len(v["municipalities"]) >= minimum
    ]
    return sorted(out, key=lambda x: (-len(x["municipalities"]), x["organization"] or ""))


def responsibility_timeline(store, ags, *, verified_only=False):
    """Documented organization roles for one municipality ordered by valid time.

    A change of organization over time is reported as observed; it is not resolved."""
    start = "ags:" + ags
    rows = sorted(
        (
            dict(
                organization=label,
                organization_id=org,
                predicate=row["predicate"],
                valid_time=row["valid_time"],
                relation_id=row["relation_id"],
                source_sha256=row["source_sha256"],
                status=row["status"],
                quote=row["quote"],
            )
            for org, label, a, row in _org_edges(store, verified_only)
            if a == start
        ),
        key=lambda x: (x["valid_time"] is None, x["valid_time"] or "", x["relation_id"]),
    )
    dated_orgs = [r["organization_id"] for r in rows if r["valid_time"]]
    changes = [dict(before=a, after=b) for a, b in zip(dated_orgs, dated_orgs[1:]) if a != b]
    return dict(
        relations=rows,
        observed_changes=changes,
        undated=sum(r["valid_time"] is None for r in rows),
        semantics="DOCUMENTED_ROLE_MENTIONS_NOT_VALIDATED_RESPONSIBILITY",
    )
