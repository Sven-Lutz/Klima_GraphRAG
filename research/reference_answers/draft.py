"""Deterministic, read-only drafting of source-bound reference-answer candidates.

For every question and scoped municipality, all text units associated with that municipality
are streamed from every ledger of an explicit workspace manifest (SQLite ``mode=ro``). Units
are split into complete sentences with exact offsets (``crawler.web.sentence_spans``), ranked
by lexical overlap with the question terms and the question's topic category
(``research.frontier_comparison.evidence_availability.TOPICS``) and emitted as *candidate
atomic claims*. A claim is the whitespace-normalised bound span itself; nothing is synthesised
beyond the span.

What this is: a deterministic recall aid for human reviewers, bound to unit ID, document
SHA256, URL, span offsets, authority evidence state and a heuristic modality.
What this is not: relevance, support, entailment, answer correctness or gold. Answerability
values are lexical draft heuristics over a bounded search space (archived units of the scoped
municipalities in this snapshot). NOT_ANSWERABLE_IN_CORPUS never means that the municipality
has no such activity.

Usage:
  python -m research.reference_answers.draft \
      --manifest "<App Support>/KlimaGraphRAG/config/workspace-reparse-20261120.json" \
      --selection research/frontier_comparison/exploratory_v1.json \
      --out generated/reference-drafts/<new-run-dir> [--pool <v3-scientific-benchmark-01.json>]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import heapq
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from crawler.web.sentence_spans import sentence_spans
from research.frontier_comparison.evidence_availability import (
    QUESTION_TOPICS,
    TOPICS,
    sentence_like,
)
from research.reference_answers import LABEL_STATUS, REPO_ROOT, require_private_output

VERSION = "reference-draft-v1"
SCHEMA = "klima-reference-draft-v1"
DEFAULT_AUTHORITY = REPO_ROOT / "generated/coverage/topic-fa318438/source_authority.csv"
DEFAULT_HOLDOUT = REPO_ROOT / "docs/research/HOLDOUT_REGISTRATION_20261118.json"

# --------------------------------------------------------------------------------------------
# Task families. DESIGN DECISION of this module (not part of the original protocol): local
# question types are mapped onto the protocol's T1-T9 families (RESEARCH_METHODOLOGY.md).
# --------------------------------------------------------------------------------------------
TASK_FAMILIES = {
    "fact": "T1", "measures": "T1", "status": "T1", "target": "T1",
    "exploratory_large_city": "T1",
    "numeric": "T2", "numbers": "T2",
    "temporal": "T3", "timeline": "T3", "history": "T3",
    "comparison": "T4", "comparison_large_cities": "T4",
    "actor": "T5",
    "multi_document": "T6",
    "conflict_search": "T7",
    "insufficient_causal": "T8", "insufficient_evidence_probe": "T8",
}
FAMILY_NAMES = {
    "T1": "direkte Faktenabfrage", "T2": "numerischer Fakt mit Einheit/Jahr",
    "T3": "kompatible historische Veränderung", "T4": "Gemeindevergleich",
    "T5": "Akteur/Maßnahme", "T6": "mehrdokumentige Kette", "T7": "Quellenkonflikt",
    "T8": "begrenzt unbeantwortbar / falsche Prämisse",
    "T9": "mehrdeutige/falsche Gemeinde bzw. Modalität",
}
# (component id, description, check). Checks: "claim:<feature>" = some claim has the feature;
# "question:<aggregate>" = aggregate over all claims; "reviewer" = never decided lexically.
COMPONENTS = {
    "T1": [("topical_statement", "Vollständiger Satz zum Thema, der einen Kernbegriff der Frage "
            "enthält", "claim:term_match")],
    "T2": [("number_with_unit", "Zahlenwert mit Einheit", "claim:number_unit"),
           ("reference_year", "Bezugsjahr/-zeitraum des Zahlenwerts", "claim:number_and_year")],
    "T3": [("dated_statements", "Mindestens zwei datierte Aussagen (verschiedene Jahre)",
            "question:two_years"),
           ("comparability", "Zeitpunkte beziehen sich auf vergleichbaren Gegenstand", "reviewer")],
    "T4": [("per_municipality", "Je Gemeinde mindestens eine thematische Aussage",
            "question:per_municipality"),
           ("comparability", "Aussagen sind sachlich und zeitlich vergleichbar", "reviewer")],
    "T5": [("actor_named", "Benannter Akteur (Stelle, Büro, Gremium, Unternehmen)",
            "claim:actor"),
           ("actor_role", "Rolle des Akteurs für das Vorhaben", "reviewer")],
    "T6": [("multi_document", "Aussagen aus mindestens zwei Dokumenten",
            "question:two_documents"),
           ("joint_support", "Dokumente stützen gemeinsam dieselbe Aussage", "reviewer")],
    "T7": [("comparable_statements", "Mindestens zwei Aussagen aus verschiedenen Dokumenten",
            "question:two_documents"),
           ("conflict_judgement", "Widerspruch oder Vereinbarkeit festgestellt", "reviewer")],
    "T8": [("measured_effect", "Gemessener Wert (nicht Plan/Prognose)",
            "claim:measurement"),
           ("causal_attribution", "Belegte Zuschreibung der Wirkung zum Vorhaben", "reviewer")],
}
TARGET_COMPONENT = ("target_year_or_value", "Zieljahr oder Zielwert", "claim:year")

# --------------------------------------------------------------------------------------------
# Lexical features (pure functions)
# --------------------------------------------------------------------------------------------
STOPWORDS = frozenset(
    """aber alle als also auch auf aus bei beim bis bisher dabei damit dann dass dem den denen
    der des die dies diese dieser dieses doch dort durch ein eine einem einen einer eines etwa
    für gegen gibt hat haben hatte ihre ihren ist jahre jahren kann kein keine letzten mehr mit
    nach nicht noch nur oder schon sehr seit sich sie sind über und uns unter vom von vor
    war waren wann warum was weit welche welchem welchen welcher welches wenn wer werden wie
    wird wurde wurden zum zur zwischen bisher nenne belegt belegte belegten belegen dokumentiert
    dokumentierten konkret konkrete konkreten stadt gemeinde markt kommune kommunen kommunale
    kommunalen offizielle offiziellen gesetzt verfolgt bereits gemeinsam lassen lässt mehreren
    originalen gut stand jahr will sein seine viel viele macht zahlen vergleiche vergleich
    unterscheiden unterscheidet bitte""".split()
)
NUMBER_UNIT = re.compile(
    r"\d[\d.,]*\s*(?:%|prozent|t\b|tonnen|kwh|mwh|gwh|twh|kwp|mwp|kw\b|mw\b|gw\b|euro|€|"
    r"mio|millionen|km|kilometer|m²|qm|hektar|ha\b|einwohner|haushalte|ladepunkte|"
    r"ladesäulen|stellplätze|gebäude|anlagen)",
    re.I,
)
YEAR = re.compile(r"\b(?:19[89]\d|20[0-5]\d)\b")
ACTOR = re.compile(
    r"\b(?:büro|ingenieur\w*|planungsbüro|gmbh|ag\b|e\.\s?v\.|stadtwerke|energieagentur|"
    r"landratsamt|landkreis|gemeinderat|stadtrat|marktgemeinderat|ausschuss|verwaltung|"
    r"klimaschutzmanage\w*|bürgermeister\w*|beauftragt\w*|dienstleister|zweckverband|"
    r"verwaltungsgemeinschaft|institut|hochschule|universität|netzbetreiber|bayernwerk|"
    r"genossenschaft)",
    re.I,
)
MODALITY = {
    "projection": re.compile(
        r"prognos|szenari|voraussichtlich|erwartet|hochrechnung|potenzial|potential|"
        r"könnte|würde|abgeschätzt|schätzung|"
        r"(?:können|kann) .{0,160}(?:vermieden|eingespart|erzeugt|reduziert|erreicht) werden",
        re.I),
    # target / intention cues: an intended future state, not a forecast
    "plan": re.compile(
        r"geplant|\bplant\b|planen|\bsoll\b|sollen|\bwill\b|wollen|beabsichtig|vorgesehen|"
        r"\bziel|strebt|anstreb|wird .{0,60}erstellt|bis (?:zum jahr )?20[2-5]\d", re.I),
    # counted only together with a number and unit (see classify_modality)
    "measurement": re.compile(
        r"betr(?:ug|ägt)|beliefen|belief|lag bei|liegt bei|gemessen|eingespart|einsparung von|"
        r"verbrauch|bilanz|erzeugt|erzeugten|emissionen|ausstoß|zählung|erfasst", re.I),
    "implementation": re.compile(
        r"umgesetzt|realisiert|errichtet|installiert|in betrieb|fertiggestellt|abgeschlossen|"
        r"eröffnet|saniert|eingeweiht|ausgebaut|angeschafft|eingeführt|beauftragt|begonnen|"
        r"gestartet|erstellt wurde|wurde erstellt|wurden .{0,40}(?:gebaut|installiert|errichtet)",
        re.I),
    # weak plan cues: decisions and future wording without a stated target
    "decision_or_future": re.compile(r"beschlossen|verabschiedet|künftig|zukünftig", re.I),
}
# Precedence when several categories match (the stronger epistemic category first). All
# matching categories stay visible in ``modality_signals``; the value is a heuristic draft.
MODALITY_ORDER = ("projection", "plan", "measurement", "implementation", "decision_or_future")
BOILERPLATE = re.compile(
    r"cookie|javascript|datenschutzerklärung|newsletter abonnieren|browser|"
    r"alle rechte vorbehalten|seite drucken|zum seitenanfang|barrierefreiheitserklärung",
    re.I,
)
DATE_HINT = re.compile(
    r"(?:stand|datum|veröffentlicht(?: am)?|erstellt(?: am)?|aktualisiert(?: am)?|"
    r"letzte änderung|zuletzt geändert)\s*[:\-]?\s*"
    r"(\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}|\d{1,2}/\d{4}|(?:januar|februar|märz|april|mai|juni|"
    r"juli|august|september|oktober|november|dezember)\s+\d{4}|\d{4})",
    re.I,
)
MAX_SENTENCE_CHARS = 700
FUTURE = re.compile(r"zukünftig|künftig|in zukunft", re.I)


def _topic_words() -> tuple[str, ...]:
    """Plain-letter alternatives of the topic vocabulary, used as a compound dictionary."""
    words = set()
    for pattern in TOPICS.values():
        for alt in re.split(r"[|()]", pattern):
            if re.fullmatch(r"[a-zäöüß]{5,}", alt):
                words.add(alt)
    return tuple(sorted(words))


TOPIC_WORDS = _topic_words()


def fold(text: str) -> str:
    text = text.casefold().replace("ß", "ss")
    return text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")


def normalise_ws(text: str) -> str:
    return " ".join(text.split())


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stem(word: str) -> str:
    for suffix in ("ungen", "en", "er", "es", "em", "e", "n", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 5:
            return word[: -len(suffix)]
    return word


def question_terms(question: str, exclude: tuple[str, ...] = ()) -> list[str]:
    """Distinct folded stems of content words; municipality-name tokens are excluded."""
    banned = {fold(w) for name in exclude for w in re.findall(r"\w+", name)}
    out: list[str] = []
    for word in re.findall(r"[\wäöüÄÖÜß-]+", question):
        token = word.casefold()
        folded = fold(token)
        if len(folded) < 4 or token in STOPWORDS or folded in banned or folded.isdigit():
            continue
        for part in folded.split("-"):
            if len(part) >= 4 and part not in banned:
                term = stem(part)
                if term not in out:
                    out.append(term)
                # true compound with a topic word: "mobilitaetsvorhaben" -> "mobilitaet"
                subs = [fold(w) for w in TOPIC_WORDS if fold(w) in part]
                if subs:
                    sub = max(subs, key=len)
                    if len(part) - len(sub) >= 4 and sub not in out:
                        out.append(sub)
    return out


def topic_pattern(topics: list[str]) -> re.Pattern | None:
    known = [TOPICS[t] for t in topics if t in TOPICS]
    return re.compile("|".join(known), re.I) if known else None


def infer_topics(question: dict) -> list[str]:
    """Explicit selection topic, else the frozen exploratory mapping, else regex on the text."""
    if question.get("topic") in TOPICS:
        return [question["topic"]]
    if question.get("id") in QUESTION_TOPICS:
        return list(QUESTION_TOPICS[question["id"]])
    text = question.get("natural_question") or question.get("question") or ""
    return [name for name, pattern in TOPICS.items() if re.search(pattern, text, re.I)]


def features(sentence: str) -> dict:
    years = sorted(set(YEAR.findall(sentence)))
    number_unit = bool(NUMBER_UNIT.search(sentence))
    modality, signals = classify_modality(sentence)
    return dict(
        number_unit=number_unit,
        years=years,
        actor=bool(ACTOR.search(sentence)),
        number_and_year=number_unit and bool(years),
        measurement=modality == "measurement" and number_unit,
        modality=modality,
        modality_signals=signals,
    )


def classify_modality(sentence: str) -> tuple[str, list[str]]:
    """Heuristic modality: plan / implementation / projection / measurement / unclear."""
    signals = [name for name in MODALITY_ORDER if MODALITY[name].search(sentence)]
    has_number = bool(NUMBER_UNIT.search(sentence))
    if "measurement" in signals and not has_number:
        signals.remove("measurement")
    if has_number and FUTURE.search(sentence) and "projection" not in signals:
        signals.insert(0, "projection")  # a future quantity is not a measured value
    if not signals:
        return "unclear", signals
    primary = signals[0]
    return ("plan" if primary == "decision_or_future" else primary), signals


def names_in(sentence: str, places: tuple[str, ...]) -> bool:
    folded = fold(sentence)
    for place in places:
        core = fold(place.split(" (")[0])
        if core and re.search(rf"(?<!\w){re.escape(core)}", folded):
            return True
    return False


def score_sentence(sentence: str, terms: list[str], pattern: re.Pattern | None,
                   family: str | None, places: tuple[str, ...] = ()) -> tuple[int, list[str], int]:
    """Return (score, matched question terms, topic hits). Deterministic, lexical only.

    3 per matched question term, 1 per distinct topic hit (max 3), +2 if the municipality is
    named, +2 if the family-specific feature is present (number for T2/T7, year for T3, actor
    for T5, measured value for T8).
    """
    folded = fold(sentence)
    matched = [t for t in terms if t in folded]
    topic_hits = len({m.group(0).casefold() for m in pattern.finditer(sentence)}) if pattern else 0
    score = 3 * len(matched) + min(topic_hits, 3) + (2 if names_in(sentence, places) else 0)
    feats = features(sentence)
    bonus = {
        "T2": feats["number_unit"], "T3": bool(feats["years"]), "T5": feats["actor"],
        "T8": feats["measurement"], "T7": feats["number_unit"],
    }.get(family or "", False)
    return score + (2 if bonus else 0), matched, topic_hits


def plausible_statement(sentence: str) -> bool:
    """Cheap structural filter applied before any (potentially costly) topic regex."""
    return (len(sentence) <= MAX_SENTENCE_CHARS and sentence_like(sentence)
            and not BOILERPLATE.search(sentence))


def eligible(sentence: str, matched: list[str], topic_hits: int) -> bool:
    if not plausible_statement(sentence):
        return False
    return topic_hits >= 1 or len(matched) >= 2


def detect_date_hint(text: str) -> dict | None:
    match = DATE_HINT.search(text)
    if not match:
        return None
    return dict(value=match.group(1), basis="STAND_OR_PUBLICATION_CUE_IN_TEXT",
                cue=match.group(0)[:80])


def formulation_variants(sentence: str) -> list[dict]:
    """Mechanical surface-form equivalences a reviewer may accept; not paraphrases."""
    out: list[dict] = []
    for match in re.finditer(r"\b\d{1,3}(?:\.\d{3})+\b", sentence):
        out.append({"from": match.group(0), "to": match.group(0).replace(".", "")})
    for match in re.finditer(r"\b\d+,\d+\b", sentence):
        out.append({"from": match.group(0), "to": match.group(0).replace(",", ".")})
    if "%" in sentence:
        out.append({"from": "%", "to": "Prozent"})
    if re.search(r"\bprozent\b", sentence, re.I):
        out.append({"from": "Prozent", "to": "%"})
    if "CO2" in sentence:
        out.append({"from": "CO2", "to": "CO₂"})
    if "CO₂" in sentence:
        out.append({"from": "CO₂", "to": "CO2"})
    return out


def task_family(task_type: str | None) -> str | None:
    return TASK_FAMILIES.get(task_type or "")


def required_components(family: str | None, task_type: str | None = None) -> list[tuple]:
    if family is None:
        return []
    components = list(COMPONENTS[family])
    if task_type == "target":
        components.append(TARGET_COMPONENT)
    return components


def assess_components(components: list[tuple], claims: list[dict],
                      municipalities: list[str]) -> list[dict]:
    """Lexical component status: MET / NOT_MET / REVIEWER_ONLY with supporting claim IDs."""
    out = []
    for cid, description, check in components:
        kind, _, name = check.partition(":")
        status, support = "NOT_MET", []
        if kind == "reviewer":
            status = "REVIEWER_ONLY"
            support = [c["claim_id"] for c in claims]
        elif kind == "claim":
            if name == "statement":
                support = [c["claim_id"] for c in claims]
            elif name == "year":
                support = [c["claim_id"] for c in claims if c["features"]["years"]]
            else:
                support = [c["claim_id"] for c in claims if c["features"].get(name)]
            status = "MET" if support else "NOT_MET"
        elif name == "two_years":
            years = {y for c in claims for y in c["features"]["years"]}
            support = [c["claim_id"] for c in claims if c["features"]["years"]]
            status = "MET" if len(years) >= 2 else "NOT_MET"
        elif name == "two_documents":
            docs = {c["document_sha256"] for c in claims}
            support = [c["claim_id"] for c in claims]
            status = "MET" if len(docs) >= 2 else "NOT_MET"
        elif name == "per_municipality":
            covered = {c["municipality_ags"] for c in claims}
            support = [c["claim_id"] for c in claims]
            status = "MET" if municipalities and set(municipalities) <= covered else "NOT_MET"
        out.append(dict(id=cid, description=description, check=check, status=status,
                        claim_ids=support))
    return out


def judge_answerability(family: str | None, scopes: list[dict], claims: list[dict],
                        components: list[dict]) -> tuple[str, str]:
    """Draft answerability over the bounded search space. Returns (value, reason)."""
    if family is None:
        return "NOT_EVALUATED", "task type has no T1-T8 family mapping (e.g. statewide aggregation)"
    if not scopes:
        return "NOT_EVALUATED", "no municipality scope"
    resolved = [s for s in scopes if s["resolution"] in ("POOL_TASK", "REGISTRY_NAME_EXACT")]
    if not resolved:
        return "NOT_EVALUATED", "no municipality could be resolved unambiguously"
    if not claims:
        if len(resolved) < len(scopes):
            return "NOT_EVALUATED", "unresolved municipality; search space incomplete"
        return "NOT_ANSWERABLE_IN_CORPUS", (
            "no eligible topical sentence in any archived unit of the scoped municipalities "
            "(lexical search; not evidence of absence)")
    if len(resolved) < len(scopes):
        return "PARTIAL", "unresolved municipality"
    if any(s["candidate_claims"] == 0 for s in scopes):
        return "PARTIAL", "at least one scoped municipality without candidate claim"
    statuses = {c["status"] for c in components}
    if statuses <= {"MET"}:
        return "ANSWERABLE", "all lexically checkable components have candidate claims"
    if "REVIEWER_ONLY" in statuses and "NOT_MET" not in statuses:
        return "PARTIAL", "remaining components need reviewer judgement"
    return "PARTIAL", "some required components lack candidate claims"


def missing_information(scopes: list[dict], components: list[dict]) -> list[str]:
    out = []
    for scope in scopes:
        if scope["resolution"] not in ("POOL_TASK", "REGISTRY_NAME_EXACT"):
            out.append(f"Gemeinde '{scope['name']}' nicht eindeutig aufgelöst "
                       f"({scope['resolution']})")
        elif scope["units"] == 0:
            out.append(f"{scope['name']} ({scope['ags']}): keine archivierten Texteinheiten")
        elif scope["candidate_claims"] == 0:
            out.append(f"{scope['name']} ({scope['ags']}): keine thematische vollständige Aussage "
                       "in den archivierten Einheiten gefunden")
    for comp in components:
        if comp["status"] == "NOT_MET":
            out.append(f"Bestandteil fehlt im Entwurf: {comp['description']}")
        elif comp["status"] == "REVIEWER_ONLY":
            out.append(f"Nur durch Prüfung entscheidbar: {comp['description']}")
    return out


def alternative_answer_forms(answerability: str, family: str | None) -> list[str]:
    """Question-level answer forms a reviewer may accept; templates, not content."""
    forms = {
        "ANSWERABLE": ["Antwort mit den belegten Aussagen und je Aussage dem Original-Beleg; "
                       "andere korrekte Belegbündel aus derselben Gemeinde sind gleichwertig."],
        "PARTIAL": ["Antwort mit den belegten Teilaspekten und ausdrücklicher Nennung der "
                    "fehlenden Bestandteile.",
                    "Begründete Abstention, wenn die belegten Teile die Frage nicht tragen."],
        "NOT_ANSWERABLE_IN_CORPUS": [
            "Aussage, dass im geprüften archivierten Bestand kein Beleg gefunden wurde, ohne "
            "Nichtexistenz der Maßnahme zu behaupten.",
            "Verweis auf fehlende/zu prüfende Primärquellen der Gemeinde."],
        "NOT_EVALUATED": ["Keine Vorgabe; Fragezuschnitt erst durch Prüfer festlegen."],
    }[answerability]
    if family == "T8":
        forms = forms + ["Trennung von geplanter/prognostizierter und gemessener Wirkung; "
                         "keine Kausalbehauptung ohne Beleg."]
    if family == "T7":
        forms = forms + ["Feststellung 'kein belegter Widerspruch gefunden' ist zulässig, "
                         "wenn vergleichbare Aussagen geprüft wurden."]
    return forms


def select_claims(candidates: list[dict], max_claims: int, max_per_document: int) -> list[dict]:
    """Highest score first; deterministic tie-break; at most ``max_per_document`` per source."""
    ordered = sorted(candidates, key=lambda c: (-c["_score"], c["document_sha256"],
                                                c["unit_id"], c["span"]["start"]))
    per_doc: Counter = Counter()
    out = []
    for cand in ordered:
        if per_doc[cand["document_sha256"]] >= max_per_document:
            continue
        per_doc[cand["document_sha256"]] += 1
        out.append(cand)
        if len(out) >= max_claims:
            break
    return out


def claim_within_span(claim: dict, unit_text: str) -> bool:
    """Invariant: the claim text is exactly the whitespace-normalised bound span."""
    start, end = claim["span"]["start"], claim["span"]["end"]
    quote = unit_text[start:end]
    return (sha256_text(quote) == claim["quote_sha256"]
            and normalise_ws(quote) == claim["claim_text"])


def context_around(text: str, start: int, end: int, limit: int = 300) -> tuple[str, str]:
    before = text[max(0, start - limit):start]
    after = text[end:end + limit]
    return before, after


def candidates_from_unit(unit: dict, question_id: str, terms: list[str],
                         pattern: re.Pattern | None, family: str | None,
                         places: tuple[str, ...] = ()) -> list[dict]:
    """Candidate claims of one unit (pure; ``unit`` needs unit_id, sha256, text)."""
    text = unit["text"]
    out = []
    for start, end in sentence_spans(text):
        quote = text[start:end]
        if not plausible_statement(quote):
            continue
        score, matched, topic_hits = score_sentence(quote, terms, pattern, family, places)
        if not eligible(quote, matched, topic_hits):
            continue
        before, after = context_around(text, start, end)
        feats = features(quote)
        feats.update(term_match=bool(matched), municipality_named=names_in(quote, places))
        claim_key = f"{question_id}|{unit['unit_id']}|{start}|{end}"
        out.append(dict(
            claim_id="C-" + sha256_text(claim_key)[:16],
            claim_text=normalise_ws(quote),
            restatement="VERBATIM_SPAN_WHITESPACE_NORMALISED",
            atomicity="SENTENCE_LEVEL_NOT_SPLIT",
            unit_id=unit["unit_id"],
            document_sha256=unit["sha256"],
            unit_text_sha256=sha256_text(text),
            quote_sha256=sha256_text(quote),
            span=dict(start=start, end=end, basis="python str offsets in units.text"),
            context_before=before,
            context_after=after,
            matched_terms=matched,
            topic_hits=topic_hits,
            features=feats,
            formulation_variants=formulation_variants(quote),
            _score=score,
        ))
    return out


# --------------------------------------------------------------------------------------------
# Read-only ledger access (streaming)
# --------------------------------------------------------------------------------------------
@dataclass
class Workspace:
    manifest: Path
    manifest_sha256: str
    snapshot_id: str
    ledgers: list[Path]
    ledger_checks: list[dict]
    municipalities: dict[str, dict] = field(default_factory=dict)
    by_name: dict[str, list[str]] = field(default_factory=dict)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def connect_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def open_workspace(manifest: Path, allow_drift: bool = False) -> Workspace:
    """Bind the manifest, verify every ledger hash, never substitute another database."""
    manifest = Path(manifest).expanduser()
    if not manifest.is_file():
        raise SystemExit(f"manifest not found: {manifest}")
    data = json.loads(manifest.read_text())
    if data.get("schema") != "bavaria-workspace-manifest-v1":
        raise SystemExit(f"unexpected manifest schema: {data.get('schema')}")
    expected = {v["path"]: v.get("sha256") for v in data["artifacts"].values()}
    paths = [data["artifacts"]["ledger"]["path"], *data.get("source_ledger_order", [])]
    ledgers, checks = [], []
    for raw in dict.fromkeys(paths):
        path = Path(raw)
        if not path.is_file():
            checks.append(dict(path=raw, status="MISSING"))
            continue
        actual = file_sha256(path)
        ok = actual == expected.get(raw)
        checks.append(dict(path=raw, sha256=actual, expected=expected.get(raw),
                           status="VERIFIED" if ok else "HASH_MISMATCH"))
        ledgers.append(path)
    bad = [c for c in checks if c["status"] != "VERIFIED"]
    if bad and not allow_drift:
        raise SystemExit(f"ledger verification failed: {json.dumps(bad)}")
    ws = Workspace(manifest, file_sha256(manifest), data["snapshot_id"], ledgers, checks)
    for path in ledgers:
        conn = connect_ro(path)
        try:
            for row in conn.execute("SELECT ags, record FROM municipalities ORDER BY ags"):
                if row["ags"] in ws.municipalities:
                    continue
                record = json.loads(row["record"])
                ws.municipalities[row["ags"]] = dict(
                    ags=row["ags"], name=record.get("name"),
                    official_name=record.get("official_name"),
                    population=record.get("population"), region=record.get("region"),
                    district=record.get("district"),
                    homepage=record.get("homepage_candidate"))
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    for ags, rec in ws.municipalities.items():
        for name in {rec["name"], rec["official_name"]} - {None}:
            ws.by_name.setdefault(name, []).append(ags)
    return ws


def resolve(name: str, ws: Workspace, pool_ags: list[str] | None, index: int) -> dict:
    if pool_ags and index < len(pool_ags):
        ags = pool_ags[index]
        rec = ws.municipalities.get(ags, {})
        return dict(name=name, ags=ags, resolution="POOL_TASK",
                    registry_name=rec.get("name"))
    matches = sorted(set(ws.by_name.get(name, [])))
    if len(matches) == 1:
        return dict(name=name, ags=matches[0], resolution="REGISTRY_NAME_EXACT",
                    registry_name=ws.municipalities[matches[0]]["name"])
    return dict(name=name, ags=None,
                resolution="AMBIGUOUS_NAME" if matches else "NAME_NOT_IN_REGISTRY",
                candidates=matches)


def stream_units(ws: Workspace, ags: str):
    """Yield deduplicated units of one municipality across ledgers (manifest order)."""
    seen: set[str] = set()
    for path in ws.ledgers:
        conn = connect_ro(path)
        try:
            # Two steps so SQLite uses the units(sha256) index instead of scanning all units.
            sources = conn.execute(
                "SELECT sha256, min(url) AS url, group_concat(DISTINCT authority) AS auth "
                "FROM associations WHERE ags = ? GROUP BY sha256 ORDER BY sha256",
                (ags,),
            ).fetchall()
            for source in sources:
                rows = conn.execute(
                    "SELECT unit_id, sha256, ordinal, text, heading, page_ref, kind FROM units "
                    "WHERE sha256 = ? ORDER BY ordinal, unit_id",
                    (source["sha256"],),
                )
                for row in rows:
                    key = sha256_text(normalise_ws(row["text"]))
                    if key in seen:
                        continue
                    seen.add(key)
                    yield dict(row, url=source["url"], association_authority=source["auth"],
                               ledger=str(path))
        except sqlite3.OperationalError:
            continue
        finally:
            conn.close()


class DocumentInfo:
    """Per-document archive time and date hint, cached; read-only."""

    def __init__(self, ws: Workspace):
        self.ws, self.cache = ws, {}

    def get(self, ledger: str, sha256: str) -> dict:
        key = (ledger, sha256)
        if key in self.cache:
            return self.cache[key]
        info = dict(archived_at=None, document_date_hint=None)
        conn = connect_ro(Path(ledger))
        try:
            row = conn.execute("SELECT min(at) FROM requests WHERE sha256 = ?",
                               (sha256,)).fetchone()
            info["archived_at"] = row[0] if row else None
            for unit in conn.execute(
                "SELECT text FROM units WHERE sha256 = ? ORDER BY ordinal LIMIT 60", (sha256,)
            ):
                hint = detect_date_hint(unit[0])
                if hint:
                    info["document_date_hint"] = hint
                    break
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
        self.cache[key] = info
        return info


class AuthorityTable:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows: dict[str, dict] = {}
        with self.path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                self.rows[row["ags"]] = row

    def lookup(self, ags: str, url: str | None, association: str | None) -> dict:
        host = (urlsplit(url).hostname or "").lower() if url else ""
        row = self.rows.get(ags)
        registered = (row or {}).get("host", "").lower()
        if row and host and (host == registered or host.endswith("." + registered)
                             or registered.endswith("." + host)):
            state = row["state"]
        elif row:
            state = "OTHER_HOST_NOT_ASSESSED"
        else:
            state = "NO_AUTHORITY_ROW"
        return dict(state=state, host=host, registered_host=registered or None,
                    signals=(row or {}).get("signals"), method=(row or {}).get("method"),
                    association_authority=association,
                    status="EVIDENCE_STATE_NOT_HUMAN_VERIFIED")


def holdout_overlap(holdout: Path | None, names: list[str]) -> list[str]:
    """Holdout case IDs whose *question text* names one of ``names`` (no labels are read)."""
    if not holdout or not Path(holdout).is_file():
        return []
    cases = json.loads(Path(holdout).read_text()).get("cases", [])
    hits = []
    for case in cases:
        text = case.get("question", "")
        if any(re.search(rf"\b{re.escape(n.split(' (')[0])}\b", text) for n in names if n):
            hits.append(case["id"])
    return hits


# --------------------------------------------------------------------------------------------
# Drafting
# --------------------------------------------------------------------------------------------
def load_questions(selection: Path) -> list[dict]:
    data = json.loads(Path(selection).read_text())
    questions = list(data.get("questions", []))
    questions += list((data.get("owner_exemplars") or {}).get("questions", []))
    return questions


def load_pool(pool: Path | None) -> dict[str, dict]:
    if not pool:
        return {}
    data = json.loads(Path(pool).read_text())
    return {task["task_id"]: task for task in data["tasks"]}


def pool_task(question: dict, pool: dict[str, dict]) -> dict | None:
    suffix = question.get("task_id_suffix")
    if not suffix:
        return None
    hits = [t for tid, t in pool.items() if tid.endswith(suffix)]
    return hits[0] if len(hits) == 1 else None


def draft_question(question: dict, ws: Workspace, authority: AuthorityTable,
                   docs: DocumentInfo, pool: dict[str, dict], holdout: Path | None,
                   max_claims: int, max_per_document: int, keep: int) -> dict:
    qid = question["id"]
    text = question.get("natural_question") or question.get("question")
    task_type = question.get("type")
    family = task_family(task_type)
    topics = infer_topics(question)
    pattern = topic_pattern(topics)
    names = list(question.get("municipalities") or [])
    terms = question_terms(text, tuple(names))
    ptask = pool_task(question, pool)
    pool_ags = (ptask or {}).get("municipality_ids")
    scopes, claims = [], []
    for index, name in enumerate(names):
        scope = resolve(name, ws, pool_ags, index)
        scope.update(units=0, documents=0, eligible_sentences=0, candidate_claims=0)
        if scope["ags"]:
            rec = ws.municipalities.get(scope["ags"], {})
            scope.update(population=rec.get("population"), region=rec.get("region"))
            heap: list = []
            documents: set[str] = set()
            sentence_seen: dict[str, dict] = {}
            counter = 0
            for unit in stream_units(ws, scope["ags"]):
                scope["units"] += 1
                documents.add(unit["sha256"])
                for cand in candidates_from_unit(unit, qid, terms, pattern, family, (name,)):
                    norm = sha256_text(cand["claim_text"].casefold())
                    if norm in sentence_seen:
                        sentence_seen[norm]["duplicate_units"] += 1
                        continue
                    scope["eligible_sentences"] += 1
                    cand.update(
                        municipality_ags=scope["ags"], municipality_name=name,
                        url=unit["url"], ledger=unit["ledger"], ordinal=unit["ordinal"],
                        heading=unit["heading"], page_ref=unit["page_ref"],
                        unit_kind=unit["kind"], duplicate_units=0,
                        _association=unit["association_authority"],
                    )
                    sentence_seen[norm] = cand
                    counter += 1
                    item = (cand["_score"], -counter, cand)
                    if len(heap) < keep:
                        heapq.heappush(heap, item)
                    elif item[:2] > heap[0][:2]:
                        evicted = heapq.heapreplace(heap, item)[2]
                        sentence_seen.pop(sha256_text(evicted["claim_text"].casefold()), None)
            scope["documents"] = len(documents)
            chosen = select_claims([h[2] for h in heap], max_claims, max_per_document)
            for cand in chosen:
                info = docs.get(cand["ledger"], cand["document_sha256"])
                cand["archived_at"] = dict(value=info["archived_at"],
                                           note="archive fetch time, not publication date")
                cand["source_date"] = (detect_date_hint(cand["claim_text"])
                                       or info["document_date_hint"])
                cand["authority"] = authority.lookup(scope["ags"], cand["url"],
                                                     cand.pop("_association"))
                cand["ledger"] = Path(cand["ledger"]).parent.name
            scope["candidate_claims"] = len(chosen)
            claims.extend(chosen)
        scopes.append(scope)
    components = assess_components(required_components(family, task_type), claims,
                                   [s["ags"] for s in scopes if s["ags"]])
    answerability, reason = judge_answerability(family, scopes, claims, components)
    groups = {c["id"]: c["claim_ids"] for c in components if c["status"] == "MET"}
    for cand in claims:
        cand["supports_components"] = [cid for cid, ids in groups.items()
                                       if cand["claim_id"] in ids]
        cand["draft_rank_score"] = cand.pop("_score")
        cand.pop("_association", None)
    return dict(
        schema=SCHEMA,
        label_status=LABEL_STATUS,
        human_gold=False,
        question_id=qid,
        question=text,
        template_question=question.get("template_question"),
        pool_task_id=(ptask or {}).get("task_id"),
        task_type=task_type,
        task_family=family,
        task_family_name=FAMILY_NAMES.get(family or ""),
        task_family_mapping="DESIGN_DECISION_reference-draft-v1",
        topics=topics,
        question_terms=terms,
        municipalities=scopes,
        required_components=components,
        claims=claims,
        answerability=answerability,
        answerability_reason=reason,
        answerability_basis="LEXICAL_DRAFT_HEURISTIC_BOUNDED_SEARCH_SPACE",
        missing_information=missing_information(scopes, components),
        alternative_evidence_groups=groups,
        acceptable_alternative_formulations=alternative_answer_forms(answerability, family),
        bounded_search_space=dict(
            scope="all archived units associated with the scoped AGS in all manifest ledgers",
            method="complete sentences, lexical question-term/topic overlap",
            not_covered="non-archived pages/documents, non-text content, other municipalities' "
                        "sources about this municipality, sentences without topic vocabulary",
        ),
        holdout_question_overlap=holdout_overlap(holdout, names),
    )


def git_head() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def summarise(records: list[dict]) -> dict:
    answer = Counter(r["answerability"] for r in records)
    per_q = [len(r["claims"]) for r in records]
    authority = Counter(c["authority"]["state"] for r in records for c in r["claims"])
    modality = Counter(c["features"]["modality"] for r in records for c in r["claims"])
    return dict(
        questions=len(records),
        answerability=dict(sorted(answer.items())),
        claims_total=sum(per_q),
        claims_per_question=dict(zip([r["question_id"] for r in records], per_q)),
        claims_per_question_median=sorted(per_q)[len(per_q) // 2] if per_q else None,
        authority=dict(sorted(authority.items())),
        modality=dict(sorted(modality.items())),
        municipality_states=dict(sorted(Counter(
            "NO_UNITS" if s["ags"] and s["units"] == 0 else
            "UNRESOLVED" if not s["ags"] else
            "NO_CANDIDATE" if s["candidate_claims"] == 0 else "CANDIDATES"
            for r in records for s in r["municipalities"]).items())),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True, action="append")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pool", type=Path, default=None,
                        help="v3 benchmark JSON to bind AGS via task_id_suffix (read-only)")
    parser.add_argument("--authority", type=Path, default=DEFAULT_AUTHORITY)
    parser.add_argument("--holdout", type=Path, default=DEFAULT_HOLDOUT)
    parser.add_argument("--max-claims", type=int, default=8,
                        help="per municipality")
    parser.add_argument("--max-per-document", type=int, default=3)
    parser.add_argument("--keep", type=int, default=60, help="streaming candidate heap size")
    parser.add_argument("--allow-ledger-drift", action="store_true")
    args = parser.parse_args(argv)

    out = require_private_output(args.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"output directory exists and is not empty: {out}")
    ws = open_workspace(args.manifest, args.allow_ledger_drift)
    snapshot_tag = ws.snapshot_id.split(":")[-1][:8]
    authority_note = ("SNAPSHOT_MATCH" if snapshot_tag in str(args.authority)
                      else "SNAPSHOT_NOT_ASSERTED_BY_PATH")
    authority = AuthorityTable(args.authority)
    docs = DocumentInfo(ws)
    pool = load_pool(args.pool)
    out.mkdir(parents=True, exist_ok=True)
    records, errors = [], []
    drafts_path = out / "drafts.jsonl"
    with drafts_path.open("w") as handle:
        for selection in args.selection:
            for question in load_questions(selection):
                try:
                    record = draft_question(question, ws, authority, docs, pool, args.holdout,
                                            args.max_claims, args.max_per_document, args.keep)
                except Exception as exc:  # keep partial state visible
                    errors.append(dict(question_id=question.get("id"), error=repr(exc)))
                    continue
                record["question_set"] = str(selection)
                records.append(record)
                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    code = {p: file_sha256(REPO_ROOT / p) for p in (
        "research/reference_answers/draft.py", "crawler/web/sentence_spans.py",
        "research/frontier_comparison/evidence_availability.py")}
    run = dict(
        schema="klima-reference-draft-run-v1",
        version=VERSION,
        label_status=LABEL_STATUS,
        human_gold=False,
        status="COMPLETE" if not errors else "PARTIAL_WITH_ERRORS",
        errors=errors,
        git_head=git_head(),
        code_sha256=code,
        manifest=dict(path=str(ws.manifest), sha256=ws.manifest_sha256,
                      snapshot_id=ws.snapshot_id, ledgers=ws.ledger_checks),
        authority_table=dict(path=str(args.authority), sha256=file_sha256(args.authority),
                             snapshot_binding=authority_note),
        selections=[dict(path=str(s), sha256=file_sha256(s)) for s in args.selection],
        pool=dict(path=str(args.pool), sha256=file_sha256(args.pool)) if args.pool else None,
        config=dict(max_claims_per_municipality=args.max_claims,
                    max_per_document=args.max_per_document, heap=args.keep),
        drafts=dict(path=drafts_path.name, sha256=file_sha256(drafts_path)),
        model_inference="NONE",
        rights="LOCAL_RESEARCH_ONLY_CONTAINS_MUNICIPAL_EXCERPTS",
        summary=summarise(records),
    )
    (out / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1))
    print(json.dumps(run["summary"], ensure_ascii=False, indent=1))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
