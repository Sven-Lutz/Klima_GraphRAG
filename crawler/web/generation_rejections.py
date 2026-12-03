"""Classify why a generated answer was rejected. Codes only; never raw provider text.

The validator itself (conversation_generation.py) is hash-bound to the frozen research arm,
so classification happens here, from the validator's own fixed messages plus a recomputation
on the (optionally captured) raw response. Classification is diagnostic, not a quality label.
"""

import json
import re
import unicodedata

CATEGORIES = (
    "NUMBER_CHANGED",
    "TIME_CHANGED",
    "MODALITY_OR_UNCERTAINTY_LOST",
    "UNIT_CHANGED",
    "JSON_INVALID",
    "CLAIM_SOURCE_BINDING",
    "MALFORMED_CLAIM",
    "TOPIC_MISMATCH",
    "ROLE_ACTOR_MISMATCH",
    "BUDGET_REFUSAL",
    "OTHER",
)
_YEAR = re.compile(r"^(?:19|20)\d\d$")


def _numbers(s):
    s = unicodedata.normalize("NFKC", s).replace("−", "-")
    return {re.sub(r"\s+", "", t) for t in re.findall(r"(?<!\w)[+−-]?\s*\d+(?:[.,]\d+)*", s)}


def _unsupported_numbers(raw_response, context):
    """Numbers in claim texts that are absent from the claim's bound quote."""
    try:
        rows = json.loads(raw_response)["claims"]
        supplied = {e["evidence_id"]: e["quote"] for e in json.loads(context.split("\n", 1)[0])}
    except (ValueError, KeyError, TypeError):
        return set()
    out = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        quote = row.get("quote") if isinstance(row.get("quote"), str) else ""
        source = supplied.get(row.get("evidence_id"), "")
        support = quote if quote and quote in source else source
        out |= _numbers(str(row.get("text", ""))) - _numbers(support)
    return out


def classify(exc, raw_response=None, context=None):
    """Return (category, validator_rule). validator_rule is a fixed internal message key."""
    msg = str(exc)
    if isinstance(exc, json.JSONDecodeError):
        return "JSON_INVALID", "json_decode"
    if isinstance(exc, (KeyError, TypeError)):
        return "CLAIM_SOURCE_BINDING", "unknown_label_or_field"
    rules = [
        ("Unsupported numeric token", "NUMBER_CHANGED", "numeric"),
        ("Unit changed", "UNIT_CHANGED", "unit"),
        ("Uncertainty qualifier lost", "MODALITY_OR_UNCERTAINTY_LOST", "uncertainty"),
        ("Modal qualifier lost", "MODALITY_OR_UNCERTAINTY_LOST", "modal"),
        ("Unresolved original span", "CLAIM_SOURCE_BINDING", "span"),
        ("No substantive source overlap", "CLAIM_SOURCE_BINDING", "overlap"),
        ("not covered by bound source span", "CLAIM_SOURCE_BINDING", "span_coverage"),
        ("Question echo", "MALFORMED_CLAIM", "question_echo"),
        ("Invalid claim", "MALFORMED_CLAIM", "invalid_claim"),
        ("Bounded claim list", "MALFORMED_CLAIM", "claim_list"),
        ("Question term not supported", "TOPIC_MISMATCH", "question_term_injected"),
        ("budget", "BUDGET_REFUSAL", "budget"),
        ("topic", "TOPIC_MISMATCH", "topic"),
        ("actor-role mismatch", "ROLE_ACTOR_MISMATCH", "role_actor"),
        ("no explicit role evidence", "ROLE_ACTOR_MISMATCH", "role_evidence"),
        ("Negative factual claim", "CLAIM_SOURCE_BINDING", "negation"),
    ]
    for needle, category, rule in rules:
        if needle.casefold() in msg.casefold():
            if category == "NUMBER_CHANGED" and raw_response and context:
                bad = _unsupported_numbers(raw_response, context)
                if bad and all(_YEAR.match(n.lstrip("+-")) for n in bad):
                    return "TIME_CHANGED", "numeric_year"
            return category, rule
    return "OTHER", type(exc).__name__
