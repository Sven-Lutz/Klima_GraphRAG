"""Temporal event candidates for municipal heat planning (PRD R5), rule-based and reviewable.

An event candidate needs, in ONE sentence: an event-type cue AND an explicit date expression.
Time dimensions are kept apart and never inferred from one another:

- ``event_time``: date stated in the sentence for the event (granularity day/month/year);
- ``document_publication_time``: unknown unless the source states it (not guessed here);
- ``acquisition_time``: when the crawler fetched the document (from the ledger);
- ``system_knowledge_time``: when this snapshot first contained the passage (snapshot build).

Modality separates PLANNED/EXPECTED statements from REPORTED (past) ones, so "soll bis 2028
fertiggestellt werden" never becomes a completed plan. No interpolation, no undated events.
Every row is a CANDIDATE_UNREVIEWED: not a validated fact.
"""

from __future__ import annotations

import re

VERSION = "heat-planning-events-v1"

EVENT_TYPES = [
    # Order matters: the most specific type wins for one sentence.
    ("REPEAL", r"aufgehoben|aufhebung"),
    ("AMENDMENT", r"fortschreibung|fortgeschrieben|geändert|änderung des wärmeplan"),
    (
        "DECISION_TO_PLAN",
        r"(?:aufstellung|erstellung|durchführung)\s+(?:\w+\s+){0,4}"
        r"(?:beschlossen|beschluss)|beschloss\w*\s+(?:[\w.]+\s+){0,8}"
        r"(?:erstellung|aufstellung)",
    ),
    (
        "PLAN_ADOPTED",
        # Order-independent within the sentence; DECISION_TO_PLAN (Erstellung) is checked first.
        r"^(?=.*wärmeplan)(?=.*(?:beschlossen|verabschiedet|gebilligt|beschluss des))",
    ),
    ("COMMISSIONING", r"beauftragt|beauftragung|auftrag\s+(?:\w+\s+){0,3}vergeben|vergabe"),
    (
        "DRAFT_PUBLISHED",
        r"entwurf\w*\s+(?:[\w.]+\s+){0,8}(?:veröffentlicht|ausgelegt|vorgestellt)|"
        r"öffentliche auslegung",
    ),
    (
        "PARTICIPATION",
        r"bürgerbeteiligung|beteiligung|informationsveranstaltung|"
        r"bürgerinformation|infoabend|bürgerversammlung|umfrage",
    ),
    ("COMPLETION", r"abgeschlossen|fertiggestellt|fertigstellung|abschlussbericht"),
    ("PLANNING_START", r"auftakt|gestartet|begonnen|startschuss|beginn der"),
    ("IMPLEMENTATION", r"umgesetzt|in betrieb genommen|inbetriebnahme|realisiert"),
    (
        "DEADLINE",
        r"spätestens|frist\b|fristen|bis zum|bis spätestens|muss bis|müssen bis"
        r"|bis \w+ \d{4} vorlieg|bis \w+ \d{4} vorzulegen",
    ),
]
_TYPES = [(name, re.compile(p, re.I)) for name, p in EVENT_TYPES]
_MONTHS = {
    m: i
    for i, m in enumerate(
        (
            "januar februar märz april mai juni juli august september oktober november dezember"
        ).split(),
        1,
    )
}
_DATE = re.compile(
    r"(?P<d>\d{1,2})\.\s?(?P<m>\d{1,2})\.\s?(?P<y>(?:19|20)\d{2})"
    r"|(?P<d2>\d{1,2})\.\s?(?P<mn>januar|februar|märz|april|mai|juni|juli|august|september"
    r"|oktober|november|dezember)\s+(?P<y2>(?:19|20)\d{2})"
    r"|(?P<mn3>januar|februar|märz|april|mai|juni|juli|august|september|oktober|november"
    r"|dezember)\s+(?P<y3>(?:19|20)\d{2})"
    r"|(?P<y4>(?:19|20)\d{2})",
    re.I,
)
_PLANNED = re.compile(
    r"\b(?:soll\w*|wird|werden|geplant|voraussichtlich|vorgesehen|bis (?:zum|spätestens|ende)|"
    r"spätestens|muss|müssen|zukünftig|künftig|beabsichtigt)\b",
    re.I,
)
_REPORTED = re.compile(r"\b(?:wurde\w*|hat|haben|hatte|ist\s+\w+(?:t|en)\b|fand|startete)", re.I)
_SENTENCE = re.compile(
    r"(?:[^.!?\n]|\.(?=\s?(?:\d|januar|februar|märz|april|mai|juni|juli|august|september"
    r"|oktober|november|dezember)))+(?:[.!?]|\n|$)",
    re.I,
)


def parse_date(match):
    if match["y"]:
        y, m, d = int(match["y"]), int(match["m"]), int(match["d"])
        if 1 <= m <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{m:02d}-{d:02d}", "DAY"
        return None, None
    if match["y2"]:
        return (
            f"{int(match['y2']):04d}-{_MONTHS[match['mn'].casefold()]:02d}-{int(match['d2']):02d}",
            "DAY",
        )
    if match["y3"]:
        return f"{int(match['y3']):04d}-{_MONTHS[match['mn3'].casefold()]:02d}", "MONTH"
    return f"{int(match['y4']):04d}", "YEAR"


def sentences(text):
    for m in _SENTENCE.finditer(text):
        s = m.group().strip()
        if 20 <= len(s) <= 500:
            yield m.start() + (len(m.group()) - len(m.group().lstrip())), s


_HEAT = re.compile(r"wärme|waerme|heiz", re.I)
SENTENCE_TOPIC_TYPES = {"PARTICIPATION", "AMENDMENT", "PLANNING_START", "IMPLEMENTATION"}
_SENTENCE_TOPIC = re.compile(
    r"wärme|waerme|heiz|energienutzungsplan|klimaschutzkonzept|nahwärme|fernwärme|kwp", re.I
)
_CLIMATE = re.compile(r"wärme|waerme|heiz|klima|energie|netz|co2|treibhaus", re.I)
_STATUTE = re.compile(r"gesetz|\bwpg\b|§|einwohner|verordnung|aven\b", re.I)


def extract(text):
    """Return event candidates from one passage; each binds its exact sentence span."""
    out = []
    passage_topic = bool(_CLIMATE.search(text))  # topic is a passage property
    for start, sentence in sentences(text):
        hit = next(((n, p.search(sentence)) for n, p in _TYPES if p.search(sentence)), None)
        if hit is None or not passage_topic:
            continue
        event_type, cue = hit
        if event_type in SENTENCE_TOPIC_TYPES and not _SENTENCE_TOPIC.search(sentence):
            continue  # e.g. "Fahrradklima"-surveys, federal law amendments, generic starts
        if event_type == "PLAN_ADOPTED" and re.search(
            r"bundesregierung|bundestag|bundesrat|gesetz für|landtag", sentence, re.I
        ):
            event_type = "STATUTORY_DEADLINE"  # adoption of a law, not of a municipal plan
        if event_type == "DEADLINE":
            if not _HEAT.search(sentence):
                continue  # climate target years, contests, funding windows are not KWP events
            if _STATUTE.search(sentence):
                event_type = "STATUTORY_DEADLINE"
        elif (
            event_type in ("COMPLETION", "PLAN_ADOPTED")
            and _STATUTE.search(sentence)
            and (re.search(r"\bmuss|\bmüssen|spätestens", sentence, re.I))
        ):
            event_type = "STATUTORY_DEADLINE"
        dates = [
            parse_date(m) + (m.group(), abs(m.start() - cue.start()))
            for m in _DATE.finditer(sentence)
        ]
        dates = [d for d in dates if d[0]]
        if not dates:
            continue  # undated statements never become temporal events
        # The date closest to the event cue belongs to the event (not the most precise one).
        value, granularity, surface, _ = sorted(dates, key=lambda d: d[3])[0]
        if (
            event_type == "DEADLINE"
            and value[:4] in {"2040", "2045", "2050"}
            and re.search(r"treibhausgas|klimaneutral|zieljahr|dekarbonis|ziel", sentence, re.I)
        ):
            event_type = "LONG_TERM_TARGET"  # climate target year, not a planning deadline
        if event_type == "DEADLINE" or _PLANNED.search(sentence):
            modality = "PLANNED_OR_REQUIRED"
        elif _REPORTED.search(sentence):
            modality = "REPORTED_AS_HAPPENED"
        else:
            modality = "UNDETERMINED"
        out.append(
            dict(
                event_type=event_type,
                event_time=value,
                event_time_granularity=granularity,
                event_time_surface=surface,
                ambiguous_dates=len({d[0] for d in dates}) > 1,
                modality=modality,
                sentence=sentence,
                start_char=start,
                end_char=start + len(sentence),
                document_publication_time=None,
                extractor=VERSION,
                review_status="CANDIDATE_UNREVIEWED",
            )
        )
    return out
