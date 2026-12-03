"""Explicit geographic scope tiers for product retrieval; never a silent filter relaxation.

Tier ``frame``: units whose source is associated with the requested municipality (existing,
unchanged). Tier ``mention``: units from OTHER sources that verifiably name the municipality
as a whole word AND match the topical query terms in the same unit. Mentions of names shared
by several Bavarian municipalities are accepted only from sources framed in the same
Landkreis (AGS prefix); otherwise they are rejected as ambiguous, not guessed.

A mention proves that a passage talks about a place name, not that its claims apply to the
municipality. Results carry ``scope_tier`` so callers and evaluations can separate tiers.
"""

from __future__ import annotations

import re
from collections import Counter

from research.bavaria.workspace.core import roots

VERSION = "geo-mention-scope-v2"
# Evidence tiers; never merged. A = source associated with the place (existing frame).
TIER_DIRECT = "A_direct_source"
TIER_FOCUS = "B_external_place_focus"  # place name in the section heading of another source
TIER_MENTION = "C_mention_only"  # place name in the text only; applicability unchecked
TIER_NONE = "D_no_suitable_evidence"
_ABBREVIATIONS = (("a.d.", "an der "), ("b.", "bei "), ("i.", "im "), ("a.", "am "))
CANDIDATE_LIMIT = 400


def _fts(terms):
    return " OR ".join('"' + t.replace('"', '""') + '"' for t in sorted(terms))


def name_ambiguity(workspace, name):
    """Bavarian municipalities whose name equals ``name`` or extends it with a suffix.

    "Egling" vs "Egling a.d.Paar" or "Garching" vs "Garching a.d.Alz": a bare mention of the
    shorter name cannot be attributed safely, so both count as same-name municipalities.
    """
    names = getattr(workspace, "_geo_names", None)
    if names is None:
        names = [m["name"].casefold() for m in workspace.municipalities.values()]
        workspace._geo_names = names
    key = name.casefold()
    pattern = re.compile(re.escape(key) + r"(?!\w)")
    return sum(1 for n in names if n == key or (n.startswith(key) and pattern.match(n)))


def name_variants(record):
    """Registered name, official name without status suffix, and expanded abbreviations."""
    names = {record["name"]}
    official = (record.get("official_name") or "").split(",")[0].strip()
    if official:
        names.add(official)
    for n in list(names):
        for short, long in _ABBREVIATIONS:
            if short in n:
                names.add(re.sub(r"\s+", " ", n.replace(short, long)).strip())
            if long.strip() in n:
                names.add(n.replace(long, short))
    return sorted(n for n in names if len(n) >= 3)


def mention_rows(workspace, index, ags, topic_terms, k):
    """Return (rows, diagnostics) for units outside the frame of ``ags`` that name it."""
    record = workspace.municipalities[ags]
    name = record["name"]
    variants = name_variants(record)
    variant_terms = [[x for x in roots(v) if x] for v in variants]
    variant_terms = [v for v in variant_terms if v]
    name_terms = sorted({x for v in variant_terms for x in v})
    topic = set(topic_terms) - set(name_terms)
    diagnostics = dict(
        method=VERSION,
        ags=ags,
        name=name,
        variants=variants,
        name_terms=name_terms,
        topic_terms=sorted(topic),
        same_name_municipalities=name_ambiguity(workspace, name),
    )
    if not variant_terms or not topic:
        return [], {**diagnostics, "finding": "NO_NAME_OR_TOPIC_TERMS", "tier": TIER_NONE}
    expression = (
        "("
        + " OR ".join("(" + " AND ".join('"' + x + '"' for x in v) + ")" for v in variant_terms)
        + ") AND ("
        + _fts(topic)
        + ")"
    )
    with index.conn() as c:
        hits = c.execute(
            "SELECT u.unit_id, bm25(terms) AS score FROM terms JOIN units u ON u.id = terms.rowid "
            "WHERE terms MATCH ? AND u.id NOT IN (SELECT id FROM frames WHERE ags = ?) "
            "ORDER BY score LIMIT ?",
            (expression, ags, CANDIDATE_LIMIT),
        ).fetchall()
    scores = {unit_id: -score for unit_id, score in hits}
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(v) for v in variants) + r")(?!\w)", re.I
    )
    ambiguous = diagnostics["same_name_municipalities"] > 1
    kept, rejected = [], Counter()
    for row in workspace._unit_rows([], list(scores)):
        text = (row.get("heading") or "") + "\n" + row["text"]
        if not pattern.search(text):
            rejected["name_not_whole_word"] += 1
            continue
        frames = [a for a in (row.get("frame_ags") or "").split(",") if a]
        if ambiguous and not any(a[:5] == ags[:5] for a in frames):
            rejected["ambiguous_name_other_district"] += 1
            continue
        row["score"] = scores[row["unit_id"]]
        row["scope_tier"] = TIER_FOCUS if pattern.search(row.get("heading") or "") else TIER_MENTION
        kept.append(row)
    kept.sort(key=lambda r: (-r["score"], r["unit_id"]))
    return kept[:k], {
        **diagnostics,
        "fts_expression": expression,
        "candidates": len(hits),
        "kept": len(kept),
        "rejected": dict(rejected),
        "finding": "MENTION_EVIDENCE" if kept else "NO_VERIFIED_MENTION",
        "tiers": dict(Counter(r["scope_tier"] for r in kept[:k])) or {TIER_NONE: 1},
        "semantics": "PLACE_NAME_MENTION_NOT_CLAIM_SCOPE_VALIDATION",
    }
