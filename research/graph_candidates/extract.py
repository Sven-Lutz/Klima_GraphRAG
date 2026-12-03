"""Deterministic, evidence-bound extraction for the municipal heat-planning pilot (no LLM).

Each relation quotes one verbatim sentence of a ledger unit. Rules are deliberately narrow;
recall is not the goal of the pilot, auditable precision under human review is.
"""

from __future__ import annotations

import hashlib
import re

from research.graph_candidates.store import stable_id

EXTRACTOR = "heat-planning-rules-v3"
TOPIC_EXTRACTOR = "topic-graph-rules-v1"
ROLE_PREDICATES = ("COMMISSIONED", "PREPARES_OR_PARTNERS", "MENTIONED_WITH")
MAX_ORGS_PER_SENTENCE = 3
STRUCTURE = "ags-structure-v1"
REGIONS = {
    "091": "Oberbayern",
    "092": "Niederbayern",
    "093": "Oberpfalz",
    "094": "Oberfranken",
    "095": "Mittelfranken",
    "096": "Unterfranken",
    "097": "Schwaben",
}
TOPIC = re.compile(r"[Ww]ärmeplan|\bKWP\b")
LEGAL = r"(?:GmbH(?:\s*&\s*Co\.\s*KG)?|mbH|e\.\s?V\.|AG|KG|GbR|PartGmbB|eG)"
ORG = re.compile(
    r"((?:(?:[A-ZÄÖÜ][\w\-&.]*|&|und|für|der|-)\s+){0,6}?[A-ZÄÖÜ][\w\-&.]*\s+" + LEGAL + r")"
)
ORG_PAREN = re.compile(r"([A-ZÄÖÜ][\w\-]{1,40}\s+\([^()]{3,80}\)\s+(?:GmbH|mbH|e\.\s?V\.|AG|eG))")
PARTNER = re.compile(r"(?:zusammen|gemeinsam)\s+mit\s+(?:dem|der|den)?\s*", re.I)
TITLE_VERB = re.compile(r"\b(?:ist|sind|wurde|wurden|hat|haben|wird|werden|liegt|finden)\b", re.I)
INSTITUTION = re.compile(
    r"((?:Energieagentur|Institut|Ingenieurbüro|Stadtwerke|Landratsamt)"
    r"(?:\s+(?:für|der|des)\s+[A-ZÄÖÜ][\w\-]+|\s+[A-ZÄÖÜ][\w\-]+){1,3})"
)
DATE = re.compile(
    r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?((?:19|20)\d{2})\b|"
    r"\b(Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)"
    r"\s+((?:19|20)\d{2})\b"
)
MONTHS = {
    m: i
    for i, m in enumerate(
        (
            "Januar Februar März April Mai Juni Juli August September Oktober November Dezember"
        ).split(),
        1,
    )
}


def sentences(text):
    """Sentence spans on a length-preserving masked copy (keeps 'e. V.' and dates intact)."""
    masked = re.sub(r"e\. V\.", "e._V.", text)
    masked = re.sub(r"(\d)\. ", r"\1._", masked)
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ„\"])", masked):
        yield start, m.start()
        start = m.end()
    if start < len(text):
        yield start, len(text)


def organizations(sentence):
    found = [m.group(1).strip() for m in ORG_PAREN.finditer(sentence)]
    found += [m.group(1).strip() for m in ORG.finditer(sentence)]
    found += [m.group(1).strip() for m in INSTITUTION.finditer(sentence)]
    cleaned = []
    for org in found:
        org = re.sub(r"^(?:der|die|das|Die|Der|Das|und|für|-)\s+", "", org).strip()
        if len(org) >= 5 and org not in cleaned:
            cleaned.append(org)
    # Drop fragments contained in a longer organization name of the same sentence.
    return [o for o in cleaned if not any(o != x and o in x for x in cleaned)]


def valid_time(sentence):
    m = DATE.search(sentence)
    if not m:
        return None
    if m.group(1):
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return f"{m.group(5)}-{MONTHS[m.group(4)]:02d}"


def modality(sentence):
    """Plan-status modality; a decision to PREPARE a plan is not adoption of the plan."""
    s = sentence.lower()
    if re.search(r"umfrage|befragung|fragebogen", s):
        return "MENTIONED"
    decided = re.search(r"beschlossen|beschluss", s) and re.search(
        r"durchzuführen|zu entwickeln|zu erstellen|aufzustellen|durchführung|erstellung", s
    )
    if decided:
        return "DECIDED_TO_PREPARE"
    if re.search(r"beschlossen|verabschiedet", s):
        return "PLAN_ADOPTED"
    if re.search(r"\bmuss\b|\bsoll\b|bis (?:ende|spätestens)|frist", s) and re.search(
        r"abgeschlossen|erstellt|erarbeitet|durchgeführt|fertig|veröffentlicht", s
    ):
        return "DEADLINE_OR_INTENDED"
    if re.search(r"abgeschlossen|abschlussbericht|fertiggestellt", s):
        if len(sentence.split()) < 12 and not TITLE_VERB.search(sentence):
            return "REPORT_TITLE_OR_LINK"  # a link/heading is weaker than a completion claim
        return "COMPLETED_REPORTED"
    if "beauftragt" in s or "auftrag" in s:
        return "COMMISSIONED"
    if re.search(r"\bgeplant\b|\bplant\b", s):
        return "DEADLINE_OR_INTENDED"
    return "MENTIONED"


def org_id(label):
    norm = re.sub(r"\s+", " ", label).strip().casefold()
    return "org:" + stable_id("Organization", norm)


def extract_unit(unit, frame_ags, municipalities):
    """Yield candidate relations for one ledger unit (dict with unit_id, sha256, text...)."""
    text = unit["text"]
    text_sha = hashlib.sha256(text.encode()).hexdigest()
    single = len(frame_ags) == 1
    for a, b in sentences(text):
        sentence = text[a:b].strip()
        if not TOPIC.search(sentence) or len(sentence) > 1200:
            continue
        mod = modality(sentence)
        when = valid_time(sentence)
        orgs = organizations(sentence)
        base = dict(
            source_sha256=unit["sha256"],
            unit_id=unit["unit_id"],
            quote=sentence,
            heading=unit.get("heading"),
            page_ref=unit.get("page_ref"),
            valid_time=when,
            modality=mod,
            extraction_method=EXTRACTOR,
        )
        ambiguity = None if single else "MULTIPLE_OR_NO_SOURCE_FRAME"
        subject = "ags:" + frame_ags[0] if single else None
        checks = dict(
            quote_verbatim=sentence in text,
            unit_text_sha256=text_sha,
            single_source_frame=single,
            frame_semantics="SOURCE_ASSOCIATION_NOT_CLAIM_SUBJECT",
        )
        if mod == "COMMISSIONED" and orgs and subject:
            for org in orgs[:2]:
                yield dict(
                    base,
                    subject_id=subject,
                    predicate="COMMISSIONED_HEAT_PLANNING",
                    object=("Organization", org_id(org), org),
                    checks={**checks, "object_in_quote": org in sentence},
                    ambiguity=ambiguity or ("MULTIPLE_ORGANIZATIONS" if len(orgs) > 1 else None),
                )
        elif (
            orgs
            and subject
            and (
                re.search(r"erstellt|erarbeitet|Erstellung|Erarbeitung", sentence)
                or PARTNER.search(sentence)
            )
        ):
            for org in orgs[:2]:
                yield dict(
                    base,
                    subject_id=org_id(org),
                    subject=("Organization", org_id(org), org),
                    predicate="PREPARES_HEAT_PLAN_FOR",
                    object_id=subject,
                    checks={**checks, "object_in_quote": org in sentence},
                    ambiguity=ambiguity or ("MULTIPLE_ORGANIZATIONS" if len(orgs) > 1 else None),
                )
        if subject and mod in (
            "DECIDED_TO_PREPARE",
            "PLAN_ADOPTED",
            "COMPLETED_REPORTED",
            "REPORT_TITLE_OR_LINK",
            "DEADLINE_OR_INTENDED",
        ):
            yield dict(
                base,
                subject_id=subject,
                predicate="HEAT_PLAN_STATUS",
                object=("PlanStatus", "status:" + mod, mod),
                checks={**checks, "object_in_quote": True},
                ambiguity=ambiguity,
            )


def structure_relations(municipalities):
    """Gemeinde -> Landkreis -> Regierungsbezirk from the official AGS code structure."""
    for ags, record in municipalities.items():
        kreis, rb = ags[:5], ags[:3]
        yield (
            ("Municipality", "ags:" + ags, record["name"]),
            "PART_OF",
            ("District", "kreis:" + kreis, record.get("district") or kreis),
            f"AGS {ags} -> Kreisschlüssel {kreis}",
        )
        yield (
            ("District", "kreis:" + kreis, record.get("district") or kreis),
            "PART_OF",
            ("AdministrativeRegion", "rb:" + rb, REGIONS.get(rb, rb)),
            f"Kreisschlüssel {kreis} -> Regierungsbezirk {rb}",
        )


def topics_of(sentence):
    """Coverage topics (research.bavaria.topic_coverage.TOPICS) whose vocabulary matches."""
    from research.bavaria.topic_coverage import COMPILED

    return sorted(name for name, pattern in COMPILED.items() if pattern.search(sentence))


def topic_key(topics):
    """Delimited topic attribute; a LIKE '%|topic|%' filter never matches a prefix by accident."""
    return "|" + "|".join(topics) + "|" if topics else None


def role_of(sentence, mod):
    if mod == "COMMISSIONED":
        return "COMMISSIONED"
    if PARTNER.search(sentence) or re.search(
        r"erstellt|erarbeitet|Erstellung|Erarbeitung", sentence
    ):
        return "PREPARES_OR_PARTNERS"
    return "MENTIONED_WITH"


def extract_unit_topics(unit, frame_ags, municipalities):
    """Corpus-scale extraction (``topic-graph-rules-v1``) for one ledger unit.

    Topic gate: a sentence must match >= 1 of the ten coverage topics. Edges
    Municipality -[ROLE]-> Organization need >= 1 organization in the same sentence and a single
    source frame (the frame is a source association, not a claim subject). HEAT_PLAN_STATUS edges
    are kept for heat-planning sentences. Nothing is inferred beyond one verbatim sentence.
    """
    text = unit["text"]
    text_sha = hashlib.sha256(text.encode()).hexdigest()
    single = len(frame_ags) == 1
    subject = "ags:" + frame_ags[0] if single else None
    for a, b in sentences(text):
        sentence = text[a:b].strip()
        if len(sentence) > 1200:
            continue
        topics = topics_of(sentence)
        if not topics:
            continue
        mod = modality(sentence)
        orgs = organizations(sentence)
        base = dict(
            source_sha256=unit["sha256"],
            unit_id=unit["unit_id"],
            quote=sentence,
            heading=unit.get("heading"),
            page_ref=unit.get("page_ref"),
            valid_time=valid_time(sentence),
            modality=mod,
            extraction_method=TOPIC_EXTRACTOR,
            topic=topic_key(topics),
        )
        ambiguity = None if single else "MULTIPLE_OR_NO_SOURCE_FRAME"
        checks = dict(
            quote_verbatim=sentence in text,
            unit_text_sha256=text_sha,
            single_source_frame=single,
            frame_semantics="SOURCE_ASSOCIATION_NOT_CLAIM_SUBJECT",
        )
        if subject and orgs:
            predicate = role_of(sentence, mod)
            for org in orgs[:MAX_ORGS_PER_SENTENCE]:
                yield dict(
                    base,
                    subject_id=subject,
                    predicate=predicate,
                    object=("Organization", org_id(org), org),
                    checks={**checks, "object_in_quote": org in sentence},
                    ambiguity=ambiguity or ("MULTIPLE_ORGANIZATIONS" if len(orgs) > 1 else None),
                )
        if (
            subject
            and "heat_planning" in topics
            and TOPIC.search(sentence)
            and mod
            in (
                "DECIDED_TO_PREPARE",
                "PLAN_ADOPTED",
                "COMPLETED_REPORTED",
                "REPORT_TITLE_OR_LINK",
                "DEADLINE_OR_INTENDED",
            )
        ):
            yield dict(
                base,
                subject_id=subject,
                predicate="HEAT_PLAN_STATUS",
                object=("PlanStatus", "status:" + mod, mod),
                checks={**checks, "object_in_quote": True},
                ambiguity=ambiguity,
            )
