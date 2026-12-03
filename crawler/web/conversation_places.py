"""Registry-backed place recognition: unknown places and typos are never guessed.

A locative phrase "in <Name>" that matches no registered Bavarian municipality yields a
clarification with close registry spellings (difflib), instead of an unscoped search whose
passages could belong to any municipality.
"""

from __future__ import annotations

import difflib
import re

VERSION = "registry-places-v1"
NOT_PLACES = {
    "bayern",
    "deutschland",
    "europa",
    "betrieb",
    "planung",
    "umsetzung",
    "entwurf",
    "vergleich",
    "prognose",
    "rathaus",
    "verwaltungsbetrieb",
    "zukunft",
    "zusammenarbeit",
    "kraft",
    "summe",
    "zahlen",
    "form",
    "kürze",
    "höhe",
    "arbeit",
    "abstimmung",
}
LOCATIVE = re.compile(
    r"\b(?:in|im ort|in der gemeinde|in der stadt)\s+"
    r"([A-ZÄÖÜ][\w.-]+(?:\s+(?:an der|am|im|in der|bei|ob der|a\.\s?d\.)\s+[A-ZÄÖÜ][\w.-]+)?)"
)


def _names(workspace):
    names = getattr(workspace, "_place_names", None)
    if names is None:
        names = sorted({m["name"] for m in workspace.municipalities.values()})
        workspace._place_names = names
    return names


def similar(workspace, word, n=3, cutoff=0.8):
    return difflib.get_close_matches(word, _names(workspace), n=n, cutoff=cutoff)


def is_place(workspace):
    def check(word):
        if word.casefold() in NOT_PLACES:
            return False
        return bool(similar(workspace, word, n=1, cutoff=0.75))

    return check


def unknown_place(workspace, question):
    """Return (name, suggestions) for a locative place absent from the registry, else None."""
    for match in LOCATIVE.finditer(question):
        name = match.group(1).rstrip(".")
        if name.casefold() in NOT_PLACES:
            continue
        registry = {n.casefold() for n in _names(workspace)}
        first = name.split()[0]
        if name.casefold() in registry or first.casefold() in registry:
            continue
        return name, similar(workspace, name)
    return None


def clarification(name, suggestions):
    if suggestions:
        return (
            f"„{name}“ finde ich nicht im bayerischen Gemeindeverzeichnis. Meinen Sie "
            + " oder ".join(f"„{s}“" for s in suggestions)
            + "?"
        )
    return (
        f"„{name}“ ist keine Gemeinde im bayerischen Gemeindeverzeichnis (2 056 Gemeinden). "
        "Bitte prüfen Sie die Schreibweise oder nennen Sie eine bayerische Gemeinde."
    )


def _spelling_variants(record):
    names = {record["name"], record.get("official_name", record["name"]).split(",")[0]}
    # "Kempten (Allgäu)" is commonly written "Kempten": the bare name is a variant too.
    return {n.strip() for name in names for n in (name, re.sub(r"\s*\(.*?\)", "", name)) if n}


def exact_spelling_matches(workspace, question):
    """AGS whose name occurs in the question with its exact spelling (umlauts not folded).

    Used only to settle what the folded registry match leaves open: "Fürth" vs "Furth",
    or "Kempten" for the official "Kempten (Allgäu)". Returns all matching AGS; callers
    accept the result only when it is unique.
    """
    folded_question = question.casefold()
    hits = set()
    for ags, record in workspace.municipalities.items():
        for name in _spelling_variants(record):
            if len(name) >= 4 and re.search(
                r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", folded_question
            ):
                hits.add(ags)
    # A longer matched name supersedes a shorter one it contains ("Neuburg an der Donau").
    names = {a: max(_spelling_variants(workspace.municipalities[a]), key=len) for a in hits}
    return sorted(
        a
        for a in hits
        if not any(
            b != a and names[a].casefold() in names[b].casefold() and len(names[b]) > len(names[a])
            for b in hits
        )
    )
