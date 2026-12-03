"""Separate product/general conversation from source-bound research; no quality oracle.

R2 (grounding): a question that names a registered Bavarian municipality or asks for a local
fact (status, responsibility, decision, commissioning) is never answered from general model
knowledge, even when it is phrased like a definition ("Was ist der Stand ... in X?").
"""

import re

VERSION = "assistant-policy-v2"

# Cues that the user asks for a documented local fact rather than a concept.
LOCAL_FACT = re.compile(
    r"\b(?:stand|status|zuständig\w*|verantwortlich\w*|beauftragt\w*|beauftragung|beschlossen"
    r"|beschluss\w*|gemeinderat\w*|stadtrat\w*|landkreis\w*|gemeinde\w*|kommune\w*|stadt|markt"
    r"|in bayern|bayerisch\w*|umgesetzt|geplant|frist\w*|wann)\b",
    re.I,
)


def route(question, requested="auto", names_place=False):
    """Return (mode, reason). ``names_place``: the registry resolved or flagged a municipality."""
    if requested != "auto":
        return requested, "EXPLICIT_USER_MODE"
    q = question.casefold().strip()
    if re.search(
        r"was (?:kannst|könntest) du|dein(?:em|en)? datenbestand|welche informationen.*daten", q
    ):
        return "product", "PRODUCT_CAPABILITIES_NOT_MUNICIPAL_FACTS"
    if re.fullmatch(r"(?:hallo|hi|hey|guten (?:tag|morgen|abend)|danke|vielen dank)[!. ]*", q):
        return "general", "SOCIAL_NO_RETRIEVAL"
    if names_place:
        return "research", "REGISTERED_MUNICIPALITY_NAMED"
    if re.match(r"(?:erkläre|erklär|was (?:ist|sind|bedeutet)|wie funktioniert|warum sind)\b", q):
        if LOCAL_FACT.search(q):
            return "research", "LOCAL_FACT_CUE_IN_DEFINITION_FORM"
        return "general", "CONCEPTUAL_EXPLANATION_NO_CORPUS_CLAIM"
    if re.search(r"vergleich.*(?:bm25|dense|hybrid|graphrag)", q) and not re.search(
        r"mess|experiment|laufzeit|lokal|ergebnis", q
    ):
        return "general", "METHOD_EXPLANATION_NOT_EXPERIMENT_RESULT"
    return "research", "SOURCE_BOUND_RESEARCH_DEFAULT"
