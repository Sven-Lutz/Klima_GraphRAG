"""Information-need aspects of a turn: what the user asks about the inherited topic.

A follow-up such as "Wer ist dort zuständig?" keeps the topic (heat planning in a place) but
changes the requested aspect (responsible actor). Retrieval must target that aspect, and a
passage only answers it when it carries an aspect cue (an actor, a decision, a date). The cue
check is a conservative technical admission filter, not semantic entailment validation.

User corrections ("Nein, ich meinte X, nicht Y") change the *query*, never stored turns or
source facts. Event kinds follow docs/product/KLIMA_CONVERSATIONAL_EXCELLENCE_PRD.md (R5):
commissioning, decision to prepare and plan adoption are different events.
"""

from __future__ import annotations

import re

from crawler.web.query_planning import content_terms

VERSION = "conversation-aspects-v2"

# A domain topic names *what* is researched (heat, heat planning, mobility …). A follow-up
# without one ("Welche Maßnahmen wurden bereits umgesetzt?") or with an anaphor ("davon")
# refines the inherited topic instead of replacing it. Built from the coverage topic vocabulary
# (research/bavaria/topic_coverage.py) plus the base words users type.
_DOMAIN = re.compile(
    r"hitze|wärme|waerme|klima|emission|treibhaus|co2|co₂|energie|strom|solar|photovolt|\bpv\b"
    r"|wind|mobilit|verkehr|radweg|fahrrad|öpnv|nahverkehr|ladesäul|ladeinfra|sanier|starkregen"
    r"|hochwasser|überflut|anpass|effizien|begrün|bäume|baumpflanz|kühl|trinkbrunnen|wärmeplan",
    re.I,
)
_ANAPHOR = re.compile(r"\b(?:davon|dazu|daran|darunter|dabei|diese[nmrs]?|deren|dessen)\b", re.I)
_DEFINITION = re.compile(r"^\s*(?:was (?:ist|sind|bedeutet)|erklär|definier)", re.I)


_DATE = (
    r"\b(?:19|20)\d{2}\b|\b\d{1,2}\.\s?\d{1,2}\.(?:\s?\d{2,4})?"
    r"|\b\d{1,2}\.\s?(?:januar|februar|märz|april|mai|juni|juli|august|september|oktober"
    r"|november|dezember)\b"
)
_ACTOR = (
    r"beauftrag|auftrag|zuständig|ansprechp|verantwortlich|federführ|durchgeführt (?:von|durch)"
    r"|erstellt (?:von|durch)|\bgmbh\b|\bag\b|büro|institut|stadtwerk|energieagentur|planer"
)
_DECISION = r"beschl|gemeinderat|stadtrat|marktgemeinderat|kreistag|sitzung|vergabe|vergeben"

# name, question pattern, retrieval vocabulary, evidence cue patterns that must ALL match, label
ASPECTS = [
    (
        "DECISION_COMMISSIONING",
        r"beschluss zur beauftragung|beauftragung beschlossen|wann.*beauftragt|vergabe",
        "Beauftragung beauftragt Vergabe Beschluss Gemeinderat",
        (r"beauftrag|vergabe|vergeben|auftrag", _DATE),
        "Beschluss bzw. Zeitpunkt der Beauftragung",
    ),
    (
        "DECISION_ADOPTION",
        r"fertig\w*stell|abgeschlossen|verabschied|planbeschluss|beschluss des plans|endbericht",
        "fertiggestellt abgeschlossen verabschiedet Beschluss Wärmeplan Gemeinderat",
        (r"fertigg|abgeschloss|verabschied|beschl|vorgestellt|veröffentlicht", _DATE),
        "Fertigstellung oder Beschluss des Plans",
    ),
    (
        "DECISION_DATE",
        r"wann.*beschl|beschlossen|beschluss",
        "Beschluss beschlossen Gemeinderat Sitzung",
        (_DECISION, _DATE),
        "Beschlussdatum",
    ),
    (
        "DEADLINE",
        r"\bfrist|bis wann|deadline|spätestens",
        "Frist bis spätestens vorliegen",
        (_DATE,),
        "Frist",
    ),
    (
        "RESPONSIBLE_ACTOR",
        r"\bwer\b|zuständig|verantwortlich|ansprechpartner|beauftragt|auftragnehmer|dienstleister",
        "beauftragt Auftrag zuständig Ansprechpartner Dienstleister Ingenieurbüro Institut",
        (_ACTOR,),
        "zuständige oder beauftragte Stelle",
    ),
    (
        "EVENT_TIME",
        r"\bwann\b|seit wann|zeitpunkt|datum",
        "",
        (_DATE,),
        "Zeitpunkt",
    ),
    (
        "STATUS",
        r"\bstand\b|status|wie weit|aktuell",
        "Stand Erstellung Entwurf abgeschlossen Wärmeplanung",
        (),
        "aktueller Stand",
    ),
]
_BY_NAME = {a[0]: a for a in ASPECTS}

_CORRECTION = re.compile(
    r"^\s*(?:nein|falsch|nicht ganz|stimmt nicht|korrektur)\b[,.!:;\s]*(?P<body>.*)$", re.I | re.S
)
_INTENDED = re.compile(
    r"(?:ich meinte?|gemeint (?:ist|war)|sondern|es geht (?:mir )?um)\s+(?P<want>.+?)"
    r"(?:,?\s+nicht\s+(?P<not>[^.?!]+))?[.?!]?\s*$",
    re.I | re.S,
)
# Words that carry no topic of their own in a follow-up.
_FOLLOWUP_NOISE = {
    "wer",
    "wann",
    "wie",
    "was",
    "dort",
    "da",
    "das",
    "dies",
    "und",
    "denn",
    "zuständig",
    "verantwortlich",
    "beschlossen",
    "beschluss",
    "wurde",
    "worden",
    "ist",
    "sind",
    "damit",
    "beauftragt",
    "beauftragung",
    "stand",
    "status",
    "aktuell",
    "datum",
    "zeitpunkt",
    "frist",
    "vergleiche",
    "vergleich",
    "vergleichen",
    "ähnlichen",
    "ähnliche",
    "vergleichbaren",
    "gemeinden",
    "kommunen",
    "orten",
    "städten",
    "mit",
    "drei",
    "zwei",
    "vier",
    "fünf",
    "visualisiere",
    "visualisierung",
    "zeige",
    "zeig",
    "diagramm",
    "grafik",
    "tabelle",
    "unterschiede",
    "unterschied",
    "als",
    "darstellen",
    "stelle",
    "nein",
    "meinte",
    "nicht",
    "sondern",
    "gemeint",
    "fertigstellung",
    "zur",
    "zum",
    "den",
}


def detect(question: str) -> str | None:
    q = question.casefold()
    for name, pattern, *_ in ASPECTS:
        if re.search(pattern, q):
            return name
    return None


def correction(question: str) -> dict | None:
    """Return {'intended','rejected'} when the user corrects the previous turn."""
    head = _CORRECTION.match(question)
    if not head:
        return None
    body = _INTENDED.search(head.group("body"))
    if not body:
        return {"intended": head.group("body").strip(" .!?"), "rejected": None}
    return {
        "intended": body.group("want").strip(" .!?"),
        "rejected": (body.group("not") or "").strip(" .!?") or None,
    }


def has_own_topic(question: str, names=()) -> bool:
    terms = {t for t in content_terms(question, names) if len(t) > 3}
    noise = {t for w in _FOLLOWUP_NOISE for t in content_terms(w)}
    return bool(terms - noise)


def plan_turn(question: str, parent: dict | None, place_names=()) -> dict:
    """Aspect, topic inheritance and the retrieval query for this turn."""
    fix = correction(question) if parent else None
    basis = question
    events = []
    if fix:
        basis = fix["intended"]
        events.append(
            dict(
                kind="USER_CORRECTION",
                **fix,
                parent_turn_id=parent["turn_id"],
                effect="QUERY_ONLY_STORED_TURNS_AND_SOURCES_UNCHANGED",
            )
        )
    aspect = detect(basis)
    if fix and aspect is None and parent:
        aspect = (parent.get("conversation_state", {}).get("aspect") or {}).get("name")
    parent_state = (parent or {}).get("conversation_state", {})
    topic = parent_state.get("topic_question") or (parent or {}).get("question")
    own = has_own_topic(basis, place_names)
    refine = bool(
        parent
        and topic
        and own
        and not _DEFINITION.search(basis)
        and _DOMAIN.search(topic)
        # A correction always narrows the previous information need instead of replacing it.
        and (fix or not _DOMAIN.search(basis) or _ANAPHOR.search(basis))
    )
    inherit = bool(parent and topic and (not own or refine))
    if inherit:
        events.append(dict(kind="TOPIC_INHERITED_FOR_ASPECT", parent_turn_id=parent["turn_id"]))
    if refine:
        events.append(dict(kind="TOPIC_REFINED_BY_FOLLOW_UP", parent_turn_id=parent["turn_id"]))
    topic_text = topic if inherit else basis
    if aspect is None and inherit:
        # "Vergleiche das …" keeps the inherited information need (e.g. STATUS).
        aspect = detect(topic_text)
        if aspect:
            events.append(dict(kind="ASPECT_INHERITED_FROM_TOPIC", aspect=aspect))
    # Surface forms (not normalized roots): downstream overlap checks compare surface words.
    keep = content_terms(topic_text, place_names)
    terms = list(
        dict.fromkeys(w for w in re.findall(r"\w+", topic_text) if content_terms(w) & keep)
    )
    spec = _BY_NAME.get(aspect)
    query = " ".join(
        filter(
            None,
            [spec[2] if spec else "", " ".join(terms), basis if (refine or not inherit) else ""],
        )
    )
    return dict(
        version=VERSION,
        name=aspect,
        label=spec[4] if spec else None,
        cues=list(spec[3]) if spec else [],
        topic_inherited=inherit,
        topic_refined=refine,
        topic_question=topic_text,
        retrieval_query=re.sub(r"\s+", " ", query).strip() or question,
        events=events,
    )


def aspect_missing(aspect: dict | None, text: str) -> str | None:
    """Admission: a passage must carry every cue of the requested aspect."""
    if not aspect or not aspect.get("cues"):
        return None
    for cue in aspect["cues"]:
        if not re.search(cue, text, re.I):
            return "ASPECT_NOT_ADDRESSED:" + aspect["name"]
    return None


def gap_explanation(aspect: dict | None, place_labels, topic_hits: int) -> str:
    """User-facing explanation for an aspect that the retrieved sources do not carry."""
    where = " und ".join(place_labels) if place_labels else "dem gewählten Bereich"
    # Labels are nominative ("aktueller Stand"); quoting them keeps the sentence grammatical.
    need = (
        f"die Angabe „{aspect['label']}“"
        if aspect and aspect.get("label")
        else "den gefragten Aspekt"
    )
    if topic_hits:
        return (
            f"Zu {where} habe ich {topic_hits} passende Quellenstelle(n) zum Thema gefunden, "
            f"aber keine davon belegt {need}. Ich nenne deshalb keinen Wert, statt ihn zu "
            "vermuten. Mögliche Gründe: Das Dokument ist nicht im Datenbestand (z. B. ein "
            "Sitzungsprotokoll), oder es liegt nur als nicht durchsuchbarer Scan vor. Sie "
            "können nach dem Thema allgemein fragen oder Belege der vorherigen Antwort öffnen."
        )
    return (
        f"Zu {where} habe ich keine Quellenstelle gefunden, die {need} belegt. Das heißt "
        "nicht, dass es dazu nichts gibt – nur, dass es im aktuellen Datenbestand nicht "
        "nachweisbar ist. Sie können den Ort, das Thema oder den Zeitraum anders eingrenzen."
    )


# Canonical PRD R1 answer types; derived from the evidence-based internal status.
ANSWER_TYPES = {
    "ANSWERED": "ANSWERED",
    "PARTIAL": "PARTIALLY_ANSWERED",
    "CLARIFICATION_REQUIRED": "CLARIFICATION_REQUIRED",
    "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE",
    "CONFLICTING_EVIDENCE": "CONFLICTING_EVIDENCE",
    "OUTDATED_EVIDENCE": "OUTDATED_EVIDENCE",
    "ERROR": "TECHNICAL_FAILURE",
    "GENERAL_ANSWER": "GENERAL_EXPLANATION_NOT_MUNICIPAL_FACT",
}


def answer_type(turn: dict) -> str:
    if turn.get("conflicts") and turn.get("answer_status") in {"ANSWERED", "PARTIAL"}:
        return "CONFLICTING_EVIDENCE"
    return ANSWER_TYPES.get(turn.get("answer_status"), "UNCLASSIFIED")


STATUS_SENTENCE = re.compile(
    r"\b(?:lässt|lassen|wird|werden|wurde|wurden|ist|sind)\b[^.]{0,80}"
    r"\b(?:erstell\w*|erarbeit\w*|beauftragt|abgeschlossen|fertiggestellt|beschlossen|"
    r"begonnen|gestartet|veröffentlicht|vorgestellt)|\b(?:derzeit|aktuell|zurzeit)\b",
    re.I,
)


def status_rank(aspect, text):
    """Ordering preference for STATUS questions: passages that state a process status first.

    Only reorders admitted passages; never admits or rejects anything.
    """
    if not aspect or aspect.get("name") != "STATUS":
        return 0
    return 0 if STATUS_SENTENCE.search(text) else 1
