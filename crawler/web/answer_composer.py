"""Deterministic, question-focused composition of verified source sentences.

Used where the generative path was rejected or unavailable. Instead of dumping whole
passages, it selects the sentences of each admitted claim that address the question,
groups them by the claim's evidence kind (plan vs. reported implementation vs. forecast)
and states explicitly what the selected passages do *not* establish.

Every bullet is an exact substring of its claim's verified span; nothing is paraphrased,
so grounding is unchanged (verbatim support, not independent entailment). The lead
sentence is a template over counts and evidence kinds only, never model output.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from crawler.web.evidence_synthesis import navigation_only_sentence, sentences
from research.bavaria.workspace.core import norm, roots

METHOD = "question-focused-verbatim-composition-v1"

GROUPS = (
    ("COMPLETED", "Laut Quelle abgeschlossen, umgesetzt oder in Betrieb"),
    ("DECIDED", "Beschlossen oder beauftragt"),
    ("PLAN", "Geplant, vorgesehen oder in Bearbeitung"),
    ("FORECAST", "Prognosen und Potenziale (keine Umsetzung)"),
    ("OTHER", "Weitere Belegaussagen"),
)
_FORECAST = re.compile(
    r"prognos|voraussichtlich|szenario|potenzial|hochrechnung|\b(?:wird|werden)\b.*\berwartet\b"
)
_INTENT = re.compile(
    r"\b(?:soll|sollen|sollte|sollten|werden soll|kunftig|kommenden|zukunftig|beabsichtigt|"
    r"bis (?:spatestens|zum|ende)|muss|mussen)\b"
)
_COMPLETED = re.compile(
    r"umgesetzt|abgeschlossen|fertiggestellt|in betrieb|eingeweiht|abschlussbericht|"
    r"\b(?:wurde|wurden|ist|sind)\b.*\b(?:installiert|gebaut|errichtet|saniert|erstellt|"
    r"verabschiedet)\b"
)
_DECIDED = re.compile(r"beschlossen|beschluss|verabschiedet|beauftragt|vergeben")
_PLAN = re.compile(
    r"ziel|geplant|\bplant\b|planung|\bsoll\b|\bsollen\b|angestrebt|vorgesehen|entwurf|"
    r"\bbeginnt\b|erstellung|antrag"
)


def sentence_status(sentence):
    """Sentence-level modality; claim-level kinds are too coarse (a PLAN span can hold a
    completion sentence). Forecast wording wins, so 'voraussichtlich fertiggestellt' is
    never shown as completed. Lexical cue, not an entailment judgement."""
    folded = norm(sentence)
    for status, pattern in (
        ("FORECAST", _FORECAST),
        ("PLAN", _INTENT),
        ("COMPLETED", _COMPLETED),
        ("DECIDED", _DECIDED),
        ("PLAN", _PLAN),
    ):
        if pattern.search(folded):
            return status
    return "OTHER"


_STOP = set(
    roots(
        "was wie wer wann wo welche welcher welches gibt es ist sind der die das den dem des "
        "ein eine einen in im und oder zu zur zum von für mit auf bei dort hier stand aktuell "
        "bisher bereits schon muss müssen wurde wurden quelle quellen belegt belegen vorlegen "
        "davon dazu"
    )
)
_FIGURE = re.compile(r"^(?:abbildung|abb\.|tabelle|quelle:|seite \d)", re.I)


def _clean(text):
    return " ".join(text.split())


def _question_terms(question, place_names):
    omit = _STOP | {t for name in place_names for t in roots(name)}
    return {t for t in roots(question) if len(t) > 2} - omit


def _score(sentence, terms):
    present = set(roots(sentence))
    hits = sum(1 for t in terms if t in present or any(p.startswith(t) for p in present))
    return hits


def select_sentences(span, terms, limit=2, max_chars=320):
    """Exact sentences of ``span`` that best address ``terms``, in source order."""
    candidates = []
    for position, raw in enumerate(sentences(span)):
        sentence = _clean(raw)
        if navigation_only_sentence(sentence) or _FIGURE.match(sentence):
            continue
        if len(sentence) > max_chars or len(sentence.split()) < 6:
            continue
        # Mostly-list fragments (layout residue) carry no statement.
        if sum(ch.isalpha() for ch in sentence) < 0.6 * len(sentence):
            continue
        candidates.append((_score(sentence, terms), position, sentence))
    if not candidates:
        return []
    best = max(score for score, _, _ in candidates)
    if best == 0:
        chosen = candidates[:1]
    else:
        chosen = sorted((c for c in candidates if c[0] > 0), key=lambda c: (-c[0], c[1]))[:limit]
    return [sentence for _, _, sentence in sorted(chosen, key=lambda c: c[1])]


def _source_label(claim):
    evidence = (claim.get("evidence") or [{}])[0]
    host = urlparse(evidence.get("source_url") or "").netloc
    return host.removeprefix("www.") or "Quelle"


def compose(question, claims, place_names=(), user_question=None):
    """Return ``(answer_text, receipt)``; ``answer_text`` is empty when nothing is usable."""
    terms = _question_terms(question, place_names)
    grouped = {}
    used = []
    seen = set()
    for index, claim in enumerate(claims, start=1):
        span = _clean(claim.get("text") or "")
        picked = [p for p in select_sentences(claim.get("text") or "", terms) if p not in seen]
        if not picked:
            continue
        for sentence in picked:
            if sentence not in span:  # verbatim invariant; never show an altered sentence
                raise ValueError("composed sentence is not a substring of its claim span")
            seen.add(sentence)
            status = sentence_status(sentence)
            grouped.setdefault(status, []).append((index, sentence, _source_label(claim)))
            used.append(dict(claim_index=index, status=status))
    if not used:
        return "", dict(method=METHOD, status="NO_USABLE_SENTENCE", used=[])

    statuses = {u["status"] for u in used}
    claim_count = len({u["claim_index"] for u in used})
    sources = {_source_label(claims[u["claim_index"] - 1]) for u in used}
    where = " und ".join(place_names) if place_names else "die gewählte Auswahl"
    lead = (
        f"Für {where} wurden {claim_count} Belegstelle"
        f"{'n' if claim_count != 1 else ''} aus {len(sources)} Quelle"
        f"{'n' if len(sources) != 1 else ''} ausgewählt. "
    )
    if "COMPLETED" in statuses:
        lead += (
            "Mindestens eine Quelle bezeichnet etwas ausdrücklich als abgeschlossen oder "
            "umgesetzt (siehe erster Abschnitt); als umgesetzt gilt nur, was die Quelle so angibt."
        )
    elif statuses & {"DECIDED", "PLAN"}:
        lead += (
            "In den ausgewählten Sätzen wird nichts ausdrücklich als abgeschlossen oder "
            "umgesetzt bezeichnet; sie beschreiben Beschlüsse, Planungen oder Absichten."
        )
    else:
        lead += "Ein Umsetzungsstand geht aus den ausgewählten Sätzen nicht ausdrücklich hervor."
    if "FORECAST" in statuses:
        lead += " Prognosen und Potenziale sind keine Ergebnisse."

    shown = set(roots(" ".join(sentence for group in grouped.values() for _, sentence, _ in group)))
    gaps = sorted(
        t
        for t in _question_terms(user_question or question, place_names)
        if not any(p.startswith(t) or t.startswith(p) for p in shown if len(p) > 3)
    )
    words = re.findall(r"[\wÄÖÜäöüß-]+", user_question or question)
    # Report only unanswered *domain topics* (heat, heat planning, mobility …), never question
    # or discourse words ("sieht", "aus", "Vergleich"), which are not information needs.
    from crawler.web.conversation_aspects import _DOMAIN

    surface = [
        w for w in dict.fromkeys(next((w for w in words if t in roots(w)), t) for t in gaps)
        if _DOMAIN.search(w)
    ]
    if surface:
        lead += (
            " Zu „" + "“, „".join(surface) + "“ enthält keine der ausgewählten Stellen eine "
            "Aussage; die Frage ist insoweit mit diesen Belegen nicht beantwortbar."
        )

    lines = [lead]
    for status, label in GROUPS:
        if status not in grouped:
            continue
        lines += ["", f"{label}:"]
        for index, sentence, host in grouped[status]:
            lines.append(f"• „{sentence}“ [{index}, {host}]")
    lines += [
        "",
        "Die Zitate sind wörtliche Auszüge; die vollständigen Belegstellen sind unter "
        "den Quellen einsehbar. Fehlende Belege beweisen nicht, dass etwas nicht existiert.",
    ]
    receipt = dict(
        method=METHOD,
        status="COMPOSED_VERBATIM_SENTENCES",
        question_terms=sorted(terms),
        used=used,
        omitted_claims=len(claims) - claim_count,
        unanswered_terms=gaps,
        semantics="VERBATIM_SUBSTRINGS_NOT_MODEL_TEXT_NOT_ENTAILMENT",
    )
    return "\n".join(lines), receipt


def is_focused_on(question, text):
    """Diagnostic helper used by replay: share of question terms present in ``text``."""
    terms = _question_terms(question, ())
    if not terms:
        return None
    present = set(roots(norm(text)))
    return sum(1 for t in terms if t in present) / len(terms)
