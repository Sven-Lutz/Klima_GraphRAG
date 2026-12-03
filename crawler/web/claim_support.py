"""Lexical coverage gate between a generated claim and its bound source span (4B assistant).

A bound span (exact model quote, typography-resolved or the supplied whole sentence) proves only
where the claim points, not that the span says it. This gate demands that most content words of
the claim occur in that span. Municipality names in scope and question scaffolding do not count,
so "Es gibt ein Wärmenetz in X" bound to "Wärmeplanung: X" fails. It is stricter than the frozen
one-word overlap rule and never relaxes it. Semantic entailment is still NOT established.
"""

from __future__ import annotations

import re

VERSION = "claim-span-coverage-v1"
THRESHOLD = 0.6
STOP = set(
    (
        "dass eine einer eines einem einen sind wird wurde wurden werden nach durch über unter "
        "sowie diese dieser dieses haben hatte auch noch nicht kein keine mehr sehr seit beim "
        "bzw gibt stand derzeit aktuell aktuellen gemeinde stadt markt kommune"
    ).split()
)


def _tokens(text, exclude):
    return {
        w
        for w in re.findall(r"\w{4,}", text.casefold())
        if w not in STOP and w not in exclude and not w.isdigit()
    }


def coverage(claim_text, quote, place_names=()):
    exclude = {t for name in place_names for t in re.findall(r"\w{4,}", name.casefold())}
    content = _tokens(claim_text, exclude)
    if not content:
        return 0.0
    return len(content & _tokens(quote, exclude)) / len(content)


def split(claims, place_names=()):
    """(kept, dropped) claims; dropped ones carry their measured coverage."""
    kept, dropped = [], []
    for claim in claims:
        quote = " ".join(e.get("quote", "") for e in claim.get("evidence", []))
        value = coverage(claim["text"], quote, place_names)
        if value < THRESHOLD:
            dropped.append(dict(text=claim["text"][:300], coverage=round(value, 2)))
        else:
            kept.append(claim)
    return kept, dropped


def check(claims, place_names=()):
    """Return covered claims; raise ValueError when none remains."""
    kept, _ = split(claims, place_names)
    if claims and not kept:
        raise ValueError("Claim content not covered by bound source span")
    return kept
