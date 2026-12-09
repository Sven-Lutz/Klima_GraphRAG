"""Klima GraphRAG evidence guard v1.4.1 — opt-in, read-only reranking and source diversity.

This guard checks topical and support-type relevance of retrieved passages. It
DOES NOT verify current policy validity, verify primary documents, or assign
YES/NO labels. It does not retrieve any additional documents.

Commands:
  python evidence_guard.py selftest
  python evidence_guard.py audit file1.jsonl file2.jsonl ... [--out audit.json]
  python evidence_guard.py live "Question?" --db ... --manifest ... --mode semantic
  python evidence_guard.py batch-dev --project-root . --max-cases 54
  python evidence_guard.py compare --baseline old1.jsonl old2.jsonl old3.jsonl --hybrid new.jsonl
  python evidence_guard.py rank-case --results hybrid_results.jsonl --question-id NEW-039
  python evidence_guard.py context-case --results hybrid_results.jsonl --question-id NEW-009 [--snapshot frozen.sqlite] [--manifest frozen.sqlite.manifest.json]
  python evidence_guard.py context-audit --results hybrid_results.jsonl [--snapshot frozen.sqlite] [--manifest frozen.sqlite.manifest.json] [--out new.json]

The live command delegates to the existing canonical CLI without changing its
source. It wraps retrieval in memory *for this process only*, including the
canonical grounded answer flow when --answer is explicitly supplied.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from collections import defaultdict
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from typing import Any
import unicodedata

GUARD_VERSION = "klima-evidence-guard-v1.4.1"

CITY_HOSTS = {
    "09161000": ("ingolstadt.de",),
    "09162000": ("muenchen.de",),
    "09362000": ("regensburg.de",),
    "09462000": ("bayreuth.de",),
    "09562000": ("erlangen.de",),
    "09563000": ("fuerth.de",),
    "09564000": ("nuernberg.de",),
    "09663000": ("wuerzburg.de",),
    "09761000": ("augsburg.de",),
}

MONTHS = {
    "januar": 1, "january": 1, "februar": 2, "february": 2,
    "maerz": 3, "march": 3, "april": 4, "mai": 5, "may": 5,
    "juni": 6, "june": 6, "juli": 7, "july": 7, "august": 8,
    "september": 9, "oktober": 10, "october": 10,
    "november": 11, "dezember": 12, "december": 12,
}


def norm(text: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(c for c in raw if not unicodedata.combining(c))


def matches(rx: str, text: str) -> bool:
    return bool(re.search(rx, text, re.I))


def classify(question: str) -> tuple[str, str, date | None]:
    q = norm(question)
    if matches(r"balkon|balcony|stecker.{0,18}solar|plug.{0,5}in.{0,12}solar|small plug.in solar|mini.pv", q):
        topic = "balcony_pv"
    elif matches(r"dach.{0,40}(?:photovolta|\bpv\b)|(?:photovolta|\bpv\b).{0,50}dach|roof.{0,40}(?:solar|pv|photovolta)|rooftop", q):
        topic = "rooftop_pv"
    elif matches(r"warmepump|heat.pump", q):
        topic = "heat_pump"
    elif matches(r"energetisch.{0,35}sanier|gebaudesanier|dammung|building.{0,20}(?:retrofit|renovat)|insulation", q):
        topic = "retrofit"
    elif matches(r"wallbox|ladestation|ladepunkt|charging.{0,40}(?:point|station)|electric.car charging|ev charging", q):
        topic = "ev_charging"
    elif matches(r"energieberat|energy.advi|energy.consult", q):
        topic = "energy_advice"
    elif matches(r"fernwarme|district.heating|warmeplan|warmenetz|heating.network", q):
        topic = "district_heating_area"
    elif matches(r"hitzeschutz|hitzeaktionsplan|hitzemanagement|sommerhitze|heat.protection|heat.action|heat.protect", q):
        topic = "public_heat_protection"
    else:
        topic = "unknown"

    if topic == "energy_advice":
        support = "advice"
    elif topic == "district_heating_area":
        support = "area_plan"
    elif topic == "public_heat_protection":
        support = "adopted_measure"
    elif matches(r"finanzi|(?:stadt|city).{0,17}(?:fund|subsid|grant)|zuschuss|forde|grant|subsid|funding|financ|financial", q):
        support = "financial"
    else:
        support = "unspecified"

    as_of = None
    pattern = r"\b(\d{1,2})\.?\s*(januar|january|februar|february|marz|maerz|march|april|mai|may|juni|june|juli|july|august|september|oktober|october|november|dezember|december)\s+(20\d\d)\b"
    found = re.search(pattern, q)
    if found:
        try:
            as_of = date(int(found.group(3)), MONTHS[found.group(2)], int(found.group(1)))
        except (ValueError, KeyError):
            pass
    return topic, support, as_of


def topic_strength(topic: str, text: str) -> int:
    t = norm(text)
    if topic == "unknown":
        return 1
    if topic == "balcony_pv":
        return 2 if matches(r"balkonkraftwerk|balkonsolar|stecker.{0,22}(?:solar|pv|photovolta)|steckbar.{0,25}photovolta|plug.{0,8}in.{0,12}solar|mini.pv.anlag", t) else 0
    if topic == "rooftop_pv":
        if matches(r"balkonkraftwerk|balkonsolar|stecker.{0,16}solar", t) and not matches(r"dach.{0,60}(?:photovolta|\bpv\b|solar)|(?:photovolta|\bpv\b|solar).{0,60}dach", t):
            return 0
        if matches(r"dach.{0,100}(?:photovolta|\bpv\b|solar)|(?:photovolta|\bpv\b|solar).{0,100}dach|rooftop.{0,50}(?:pv|solar)", t):
            return 2
        return 1 if matches(r"photovolta|\bpv.anlag|solarstrom|solaranlag", t) else 0
    if topic == "heat_pump":
        return 2 if matches(r"warmepump|heat.pump", t) else 0
    if topic == "retrofit":
        if matches(r"gebaudesanier|energetisch.{0,35}sanier|energetisch.{0,35}modernis|dammung|warmeschutz.{0,20}gebaude|insulation|building retrofit", t):
            return 2
        return 1 if matches(r"sanierung|modernisierung|energiestandard", t) else 0
    if topic == "ev_charging":
        if matches(r"wallbox|ladestation|ladepunkt|ladesaule|ladeinfrastruktur|charging.{0,25}(?:point|station|infrastructure)", t):
            return 2
        return 1 if matches(r"elektromobilitat|e.mobility", t) else 0
    if topic == "energy_advice":
        return 2 if (matches(r"energieberat|energy.advi|energiesparberat|energieeffizienzberat|energiekarawane", t) or (matches(r"erstberat", t) and matches(r"heizung|photovolta|energi|sanier", t))) else (1 if matches(r"berat|consult|beratung", t) else 0)
    if topic == "district_heating_area":
        if matches(r"fernwarme|warmenetze?|district.heating|warmeplan|warmeversorgung", t):
            return 2 if matches(r"gebiet|eignung|quartier|stadtteil|teilraum|karte|versorgungszone|neighbou?rhood|area|zone|potenzial|potential", t) else 1
        return 0
    if topic == "public_heat_protection":
        if matches(r"hitzeschutz|hitzema.nahm|hitzeaktionsplan|hitzemanagement|sommerhitze|heat.protection|heat.action", t):
            return 2 if matches(r"offentlich|einrichtung|schule|verwaltung|beschlossen|beschluss|public|facility|institution", t) else 1
        return 0
    return 0


def support_strength(support: str, text: str) -> int:
    t = norm(text)
    if support == "unspecified":
        return 1
    if support == "financial":
        if matches(r"zuschuss|bezuschuss|forderprogramm|gefordert|forderantrag|forderung.{0,25}(?:betrag|euro|kosten|anlage)|stadt.{0,50}fordert|subsid|city.funded|municipal.grant|\bgrant\b|funding.program", t):
            return 2
        return 1 if matches(r"forder|foerder|finanzi|financ|funding|\bgrant\b", t) else 0
    if support == "advice":
        return 2 if matches(r"energieberat|energiekarawane|energy.advi|unabhangig.{0,20}berat|kostenlos.{0,40}berat|kostenlos.{0,40}erstberat|erstberat.{0,90}(?:kostenlos|kostenfrei|unabhangig|unabha.ngig)", t) else (1 if matches(r"berat|advi|consult", t) else 0)
    if support == "area_plan":
        return 2 if matches(r"eignungsgebiet|fernwarmegebiet|warmenetzeignung|warmenetzgebiet|warmeplan.{0,80}(?:quartier|gebiet|karte|stadtteil)|fernwarme.{0,70}(?:gebiet|quartier|karte|zone)|neighbou?rhood.{0,40}district.heating", t) else (1 if matches(r"warmeplan|fernwarme|district.heating|warmenetze", t) else 0)
    if support == "adopted_measure":
        return 2 if matches(r"hitzeschutz.{0,100}(?:beschloss|massnahme|massnahmen|umgesetzt|aktionsplan|konzept)|(?:beschloss|massnahme|massnahmen).{0,100}hitzeschutz|heat.action.plan", t) else (1 if matches(r"hitzeschutz|hitzeaktionsplan|hitzemanagement|sommerhitze|heat.protection", t) else 0)
    return 1


def authority(city_id: str | None, url: str) -> str:
    hostname = (urlsplit(str(url or "")).hostname or "").casefold()
    if not hostname:
        return "unverified_host"
    if any(hostname == h or hostname.endswith("." + h) for h in CITY_HOSTS.get(str(city_id), ())):
        return "city_official_host"
    if matches(r"(?:^|\.)(?:swm|rewag|n.ergie|sw.i|swi.netze)\.", hostname):
        return "utility_host"
    return "other_host"


def historic_expiry(text: str, reference: date | None) -> str | None:
    """Find explicit old expiry language; no inference about new program renewals."""
    if reference is None:
        return None
    t = norm(text)
    for match in re.finditer(r"(?:bis\s+(?:zum\s+)?(?:ende(?:\s+des\s+jahres)?\s+)?|(?:endet|endete|ausgelaufen|galt bis|valid until|until end of)\s+)(?:\d{1,2}[.\s]+\d{1,2}[.\s]+)?(20\d{2})", t):
        year = int(match.group(1))
        if year < reference.year:
            return str(year)
    return None


def _sentences(excerpt: str) -> list[str]:
    """Evidence-local only. Sentence boundaries are approximate (German/English)."""
    return [norm(s) for s in re.split(r"(?<=[.!?])\s+|\n\s*\n", str(excerpt or "")) if s.strip()]


def claim_directness(topic: str, support: str, excerpt: str) -> tuple[int, str]:
    """Conservative, *non-verifying* claim fit for ordering already-accepted hits.

    Return 0=background, 1=partial, 2=specific supporting detail,
    3=explicit requested claim. None means a verified 2026 policy verdict.
    Items aren't discarded based on this score: it only changes ordering.
    """
    text = norm(excerpt)
    sentences = _sentences(excerpt)
    if not text or topic == "unknown":
        return 0, "unknown_or_empty_claim"

    if topic == "district_heating_area" and support == "area_plan":
        # A legal/energy framework mentioning district heat is not evidence that
        # this city published areas suitable for district-heating expansion.
        heating = r"fernwarme|warmenetz|w[a]?rmepump|district.heating|heiztechnolog|heating.technolog"
        locations = r"eignungsgebiet|eignung.{0,25}gebiet|gebiet|stadtteil|stadtblock|quartier|versorgungszone|teilraum|neighbou?rhood|spatial.area"
        local_plan = r"warmeplan|warmeplanung|heating.plan|warmekataster"
        publication = r"veroffentlich|beschloss|beschlossen|abgerufen|abrufbar|online|published|adopted|auf.{0,5}karte|zeigt.{0,30}welche"
        # Adjacent statements may jointly establish the claim: council adopted
        # the plan; next sentence lists heating technologies by named areas.
        for i in range(len(sentences)):
            window = " ".join(sentences[i:i+3])
            if (matches(local_plan, window) and matches(heating, window)
                    and matches(locations, window) and matches(publication, window)):
                return 3, "published_municipal_heat_plan_identifies_areas"
        if matches(heating, text) and matches(locations, text) and matches(local_plan, text):
            return 2, "heat_plan_and_geographic_area_details"
        if matches(local_plan, text) and matches(publication, text):
            return 1, "plan_publication_without_specific_area_evidence"
        return 0, "generic_heating_or_legal_background"

    if support == "financial":
        # A subsidized vehicle *using* rooftop PV electricity is not a subsidy
        # for the PV installation itself. Existing relevance gate is preserved.
        if topic in {"rooftop_pv", "balcony_pv"}:
            if topic_strength(topic, text) == 2 and financial_support_tied_to_measure(topic, excerpt):
                return 3, "funding_explicitly_tied_to_requested_installation"
            if topic_strength(topic, text) >= 1 and support_strength(support, text) >= 1:
                return 1, "funding_and_topic_cooccur_without_explicit_link"
            return 0, "no_requested_financial_claim"
        for s in sentences:
            if topic_strength(topic, s) >= 2 and support_strength("financial", s) >= 2:
                return 3, "funding_and_requested_measure_same_sentence"
        if topic_strength(topic, text) == 2 and support_strength(support, text) == 2:
            return 1, "funding_and_measure_only_document_level"
        return 0, "no_requested_financial_claim"

    if support == "advice":
        if matches(r"energieberat|energy.advi|energiekarawane|erstberat.{0,90}(?:kostenlos|kostenfrei|unabhangig|unabha.ngig)", text):
            if matches(r"bietet|angebot|kostenlos|kostenfrei|free|offers|provides|unabhangig|unabh[a]?ngig|erstberat", text):
                return 3, "explicit_energy_advice_offer"
            return 2, "energy_advice_program_described"
        return 0, "general_advisory_background"

    if support == "adopted_measure":
        if topic_strength(topic, text) >= 2 and matches(r"beschloss|beschlossen|umgesetzt|eingefuhrt|adopted|implemented", text):
            return 3, "explicit_heat_protection_measure_or_decision"
        if topic_strength(topic, text) >= 1:
            return 1, "heat_protection_discussed_without_adoption"
        return 0, "general_background"

    return (1, "topic_context_only") if topic_strength(topic, text) else (0, "general_background")


# Conservative evidence dimensions. These are excerpt-level assessments only:
# a source hosted by a municipality does NOT make its grant municipally funded,
# and a discontinued program is evidence for review, not a city-wide NO verdict.
CITY_NAMES = {
    "09161000": "ingolstadt", "09162000": "munchen", "09362000": "regensburg",
    "09462000": "bayreuth", "09562000": "erlangen", "09563000": "furth",
    "09564000": "nurnberg", "09663000": "wurzburg", "09761000": "augsburg",
}


def funding_body(excerpt: str, city_id: str | None) -> str:
    """Find explicit FUNDING PROVIDER, not merely the webpage publisher.

    Return city, federal, state, utility, mixed or unverified. Mixed evidence is
    review-only. Do not invent a body for a generic 'funding' mention.
    """
    t = norm(excerpt)
    city = CITY_NAMES.get(str(city_id), "")
    external = set()
    if matches(r"\bkfw\b|\bbafa\b|bundesregierung|bundesforder|bundesmittel|bundesprogramm|federal.{0,30}(?:grant|fund|subsid)", t):
        external.add("federal")
    if matches(r"bayerisch.{0,30}(?:forder|programm|staatsregierung)|freistaat bayern|landesforder|state.funded|staatlich.{0,15}gefordert", t):
        external.add("state")
    if matches(r"\brew ag\b|\brew ags\b|\brewag\b|\bn.ergie\b|\bswm\b|stadtwerke|versorgungsunternehmen|utility.{0,20}(?:grant|fund|subsid)", t):
        external.add("utility")
    city_word = r"(?:stadt|landeshauptstadt|kommune|stadtverwaltung)"
    city_funding = bool(
        matches(rf"\b{city_word}\s+{city}\b.{{0,110}}(?:forde|finanzier|zuschuss|bezuschuss|unterstutz|subsid|grant)", t)
        or matches(rf"(?:zuschuss|forde|bezuschuss|grant|subsid).{{0,90}}(?:der|von|durch|bei)\s+{city_word}\s+{city}\b", t)
        or (city and matches(rf"forder(?:antrag|programm|richtlinie).{{0,90}}(?:der|bei|von)\s+stadt\s+{city}\b", t))
        or (city and matches(rf"richtlinie\s+der\s+stadt\s+{city}\b.{{0,140}}forder", t))
        or (city and matches(rf"(?:stadtische|kommunale)\s+forder(?:ung|ungen|programm).{{0,80}}{city}", t))
    )
    # Detect city support phrased without the city name (on city host only
    # the phrase itself is still just a weak indicator). City confidence is
    # decided by explicit language, never host alone.
    city_program = bool(
        city == "munchen" and matches(r"munchner\s+forderprogramm\s+klimaneutrale\s+gebaude|\bfkg\s+stockt.{0,90}bundesforderung", t)
    )
    if city_program and external and external == {"federal"}:
        # A clearly named CITY top-up of a federal grant remains a city
        # program. Federal funds are a prerequisite, not its sole provider.
        return "city_top_up"
    if city_funding and external:
        return "mixed"
    if city_funding or city_program:
        return "city"
    if len(external) > 1:
        return "mixed_external"
    if external:
        return next(iter(external))
    return "unverified"


def evidence_polarity(topic: str, excerpt: str) -> str:
    """Direct exclusion/cessation of the REQUESTED measure, not generic negation."""
    t = norm(excerpt)
    # An exclusion in a sentence about the exact product is meaningful.
    for sentence in _sentences(excerpt):
        if topic_strength(topic, sentence) == 0:
            continue
        if matches(r"nicht\s+(?:mit)?gefordert|nicht\s+forderfahig|ausgeschlossen|keine\s+forderung|not\s+eligible|not\s+funded", sentence):
            return "explicit_exclusion"
        if matches(r"(?:20\d{2}).{0,85}(?:zuschuss|forder|subsid|grant).{0,65}nicht\s+mehr|(?:zuschuss|forder|subsid|grant).{0,65}(?:20\d{2}).{0,40}nicht\s+mehr", sentence):
            return "discontinued_program"
    # Connected positive and negative sentences: 'Seit 2022 Zuschuss fuer
    # Balkonkraftwerke. Mit der Foerderperiode 2026 gibt es diesen Zuschuss
    # nicht mehr.' Do NOT infer that every city grant ended.
    for a,b in zip(_sentences(excerpt), _sentences(excerpt)[1:]):
        if topic_strength(topic,a) >= 1 and matches(r"zuschuss|forder|subsid|grant",a) and matches(r"(?:20\d{2}).{0,70}(?:gibt\s+es\s+.+nicht\s+mehr|nicht\s+mehr)|(?:zuschuss|forderung).{0,25}nicht\s+mehr|(?:abgeschafft|eingestellt|ausgelaufen)", b):
            return "discontinued_program"
    if matches(r"(?:20\d{2}).{0,50}(?:zuschuss|forderung).{0,30}nicht\s+mehr", t) and topic_strength(topic,t)>=1:
        return "discontinued_program"
    if topic_strength(topic,t) >= 1 and support_strength("financial",t) >= 1:
        return "possible_positive"
    return "unverified"


def measure_fit(topic: str, question: str, excerpt: str) -> tuple[str,str]:
    """Check whether a passage funds the ACTIVITY requested, not just its topic.

    'related' remains reviewable; no machine YES/NO is inferred.
    """
    t, q = norm(excerpt), norm(question)
    ts = topic_strength(topic,t)
    if ts == 0:
        return "mismatch", "requested_measure_absent"
    if topic == "heat_pump" and matches(r"install|einbau|anschaffung|kauf|errichtung|montage|equipment", q):
        planning = matches(r"standortgutachten|larmgutachten|akustisch.{0,30}fachplanung|gemeinschaftlich.{0,30}planung|standort.{0,20}plan|site.assessment",t)
        installation_funded = matches(r"(?:forder|zuschuss|finanzier).{0,65}(?:einbau|installation|anschaffung|kauf|errichtung)|(?:einbau|installation|anschaffung|kauf|errichtung).{0,65}(?:forder|zuschuss|finanzier)",t)
        if planning and not installation_funded:
            return "mismatch", "funded_activity_is_site_assessment_not_installation"
    if topic == "ev_charging" and matches(r"privat|haushalt|home|wohngebaude|household|at home|wallbox",q):
        if matches(r"park.and.ride|parkplatz|offentlich.{0,25}lade|public.{0,25}charging|stadtwerke bamberg",t) and not matches(r"privat|wohngebaude|heim|home|wallbox",t):
            return "mismatch", "public_or_other_city_charging_not_private_home"
        if not matches(r"privat|wohngebaude|haus|heim|home|wallbox|stellplatz",t):
            return "related", "private_home_eligibility_not_established"
    if topic == "rooftop_pv" and matches(r"mehrfamilienhaus|mehrfamilienhauser|gemeinschaftliche.{0,35}gebaudeversorgung|mieterstrom",t):
        return "conditional", "restricted_to_multifamily_or_shared_supply"
    return "exact", "requested_measure_identified"


@dataclass(frozen=True)
class Review:
    source_index: int
    evidence_id: str
    source_url: str
    decision: str
    topic_strength: int
    support_strength: int
    authority: str
    expiry_year: str | None
    reason: str
    score: int
    claim_strength: int = 0
    claim_reason: str = "not_assessed"
    funding_body: str = "unverified"
    measure_fit: str = "unverified"
    measure_reason: str = "not_assessed"
    polarity: str = "unverified"

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)


def financial_support_tied_to_measure(topic: str, excerpt: str) -> bool:
    """Require subsidy language to finance *this* measure, not another measure.

    Also permits an explicit, adjacent explanatory sentence ("Dabei wird ...")
    about a rooftop PV installation. Other cross-sentence associations stay in
    the review queue because co-occurrence in a document is not a policy claim.
    """
    sentences = [s.strip() for s in re.split(
        r"(?<=[.!?])\s+|\n\s*\n", str(excerpt or "")
    ) if s.strip()]
    for sentence in sentences:
        if topic_strength(topic, sentence) < 2 or support_strength("financial", sentence) < 2:
            continue
        s = norm(sentence)
        # A subsidized vehicle may be charged with rooftop-PV electricity;
        # that does not make the PV installation a subsidized measure.
        if topic == "rooftop_pv" and matches(
            r"(?:energiequelle|stromquelle|strombezugs?|zum laden|ladevorgang)", s
        ) and matches(r"fahrzeug|elektromobil|pedelec|laden", s) and not matches(
            r"(?:pv|photovolta|dach).{0,85}(?:zuschuss|bezuschuss|forder|foerder|subsid|grant)|"
            r"(?:zuschuss|bezuschuss|forder|foerder|subsid|grant).{0,85}(?:pv|photovolta|dach)", s
        ):
            continue
        return True
    if topic == "rooftop_pv":
        for prior, following in zip(sentences, sentences[1:]):
            if (topic_strength(topic, prior) >= 1
                    and support_strength("financial", prior) >= 2
                    and topic_strength(topic, following) == 2
                    and matches(r"^\s*(?:dabei|hierbei|hierfur|hierzu|diese|this|in this case)\b", norm(following))):
                return True
    return False


def assess(question: str, city_id: str | None, item: dict[str, Any], index: int) -> Review:
    topic, support, reference = classify(question)
    doc = item.get("document") or {}
    snippet = str(item.get("evidence_text") or "")
    url = str(doc.get("source_url") or item.get("source_url") or "")
    topic_score = topic_strength(topic, snippet)
    support_score = support_strength(support, snippet)
    auth = authority(city_id, url)
    expiry = historic_expiry(snippet, reference)
    evidence_id = str(item.get("evidence_id") or item.get("source_id") or "")
    body = funding_body(snippet, city_id) if support == "financial" else "not_applicable"
    fit, fit_reason = measure_fit(topic, question, snippet)
    polarity = evidence_polarity(topic, snippet) if support == "financial" else "not_applicable"
    municipal_marker = matches(r"stadt.{0,26}(?:forder|unterstutz|zuschuss)|landeshauptstadt.{0,50}forde|city.{0,25}(?:grant|fund|subsid)|municipal.{0,25}(?:grant|subsid)", norm(snippet))
    if city_id and city_id not in {str(x) for x in doc.get("municipality_ids", ())}:
        decision, reason = "reject", "city_metadata_mismatch"
    elif topic_score == 0:
        decision, reason = "reject", "no_topic_match_in_excerpt"
    elif support_score == 0:
        decision, reason = "reject", "no_requested_support_type_in_excerpt"
    elif support == "financial" and polarity in {"explicit_exclusion", "discontinued_program"}:
        # Relevant counterevidence needs human chronology/measure checking.
        # Never pass it to an LLM as evidence of an ACTIVE grant.
        decision, reason = "review", "negative_or_discontinued_evidence_requires_policy_review"
    elif expiry:
        decision, reason = "historical", "expiry_before_reference_not_current_evidence"
    elif fit == "mismatch":
        decision, reason = "review", fit_reason
    elif support == "financial" and body in {"federal", "state", "utility", "mixed", "mixed_external"}:
        decision, reason = "review", "funding_body_not_exclusively_municipal"
    elif support == "financial" and body not in {"city", "city_top_up"}:
        decision, reason = "review", "municipal_funding_authority_unverified"
    elif support == "financial" and fit in {"related", "conditional"}:
        decision, reason = "review", fit_reason
    elif support == "financial" and topic in {"rooftop_pv", "balcony_pv"} and topic_score == 2 and support_score == 2 and not financial_support_tied_to_measure(topic, snippet):
        decision, reason = "review", "funding_language_not_tied_to_requested_measure"
    elif support == "financial" and auth != "city_official_host":
        decision, reason = "review", ("secondary_source_city_funding_claim_needs_primary_confirmation" if municipal_marker else "funding_authority_not_established")
    elif topic_score == 1 or support_score == 1:
        decision, reason = "review", "partial_topic_or_support_match"
    else:
        decision, reason = "candidate", "topic_and_support_match"
    score = 5 * topic_score + 4 * support_score + (3 if auth == "city_official_host" else 0)
    if decision == "historical":
        score -= 15
    if decision == "reject":
        score -= 100
    claim_strength, claim_reason = claim_directness(topic, support, snippet)
    if support == "financial" and (decision != "candidate"):
        # High textual match is not a direct POSITIVE city grant when it is a
        # revoked grant, third-party program, or a differently funded activity.
        claim_strength = min(claim_strength, 1)
        claim_reason = f"nonaffirmative_or_unverified:{reason}"
    return Review(index, evidence_id, url, decision, topic_score, support_score,
                  auth, expiry, reason, score, claim_strength, claim_reason,
                  body, fit, fit_reason, polarity)


def select(question: str, city_id: str | None, items: list[dict[str, Any]], *, max_per_url: int = 2, strict: bool = True) -> tuple[list[int], list[Review]]:
    """Select only plausible evidence; conservative review items stay labeled uncertain.

    An explicitly expired scheme is withheld from the live answer context so it
    cannot be mistaken for current funding. It remains in the audit results.
    Exact source identities and evidence snippets are never modified.
    """
    if max_per_url < 1:
        raise ValueError("max_per_url must be >= 1")
    reviews = [assess(question, city_id, item, i) for i, item in enumerate(items)]
    allowed = {"candidate"} if strict else {"candidate", "review"}
    # Direct claim evidence precedes general context, while original evidence
    # IDs, text, rank traces, and the set of accepted candidates stay intact.
    ordered = sorted((r for r in reviews if r.decision in allowed),
                     key=lambda r: (-r.claim_strength, -r.score, r.source_index))
    used: Counter[str] = Counter()
    selected: list[int] = []
    for r in ordered:
        # Never let two exact excerpts from the same document consume every slot.
        key = r.source_url.split("#", 1)[0].rstrip("/") or r.evidence_id
        if used[key] >= max_per_url:
            continue
        used[key] += 1
        selected.append(r.source_index)
    return selected, reviews


def guarded_retrieval_result(result: Any, question: str, city_id: str | None) -> Any:
    """Copy-on-write adapter for the canonical immutable RetrievalResult."""
    if classify(question)[0] == "unknown":
        return replace(result, warnings=tuple(result.warnings) + (
            f"{GUARD_VERSION}: skipped (question type not recognized); original results preserved.",
        ))
    original = list(result.items)
    serialized = [item.to_dict() for item in original]
    selected, reviews = select(question, city_id, serialized)
    filtered = tuple(replace(original[ix], rank=i) for i, ix in enumerate(selected, start=1))
    counts = Counter(r.decision for r in reviews)
    note = (
        f"{GUARD_VERSION}: selected={len(filtered)}/{len(original)}; "
        f"explicit_claim_candidates={sum(reviews[ix].claim_strength == 3 for ix in selected)}; "
        f"rejected={counts['reject']}; historical={counts['historical']}; "
        f"review={counts['review']}; negative_review={sum(r.polarity in ('explicit_exclusion', 'discontinued_program') for r in reviews)}; NOT a verified policy-validity verdict; "
        "missing evidence is not proof of no policy."
    )
    return replace(result, items=filtered, warnings=tuple(result.warnings) + (note,))


def audit_records(paths: list[str]) -> dict[str, Any]:
    raw = []
    for path in paths:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            for line in handle:
                if line.strip():
                    raw.append(json.loads(line))
    successes: dict[str, dict] = {}
    failure_count = 0
    for record in raw:
        if record.get("status") == "completed" and record.get("exit_code") == 0 and isinstance(record.get("json_output"), dict):
            key = record.get("question_id")
            if key in successes:
                raise ValueError(f"duplicate successful question_id: {key}")
            successes[key] = record
        else:
            failure_count += 1
    by_city: dict[str, Counter] = {}
    cases = []
    total_before = 0
    total_after = 0
    cities_with_any = set()
    for question_id, record in sorted(successes.items()):
        question = record["question"]
        city_id = str(record.get("municipality_id") or "")
        items = record["json_output"].get("items") or []
        selected, reviews = select(question, city_id, items)
        review_selection, _ = select(question, city_id, items, strict=False)
        city = by_city.setdefault(city_id, Counter())
        city["questions"] += 1
        city["raw_passages"] += len(items)
        city["kept_passages"] += len(selected)
        city["plausible_with_human_review"] += len(review_selection)
        city["questions_with_candidates"] += int(bool(selected))
        city["explicit_claim_candidates"] += sum(reviews[ix].claim_strength == 3 for ix in selected)
        city["questions_with_explicit_claim"] += int(any(reviews[ix].claim_strength == 3 for ix in selected))
        total_before += len(items)
        total_after += len(selected)
        city[f"topic_{classify(question)[0]}"] += 1
        for decision in Counter(r.decision for r in reviews):
            city["evidence_" + decision] += sum(r.decision == decision for r in reviews)
        if selected:
            cities_with_any.add(city_id)
        cases.append({
            "question_id": question_id,
            "municipality_id": city_id,
            "question": question,
            "topic": classify(question)[0],
            "support": classify(question)[1],
            "as_of": str(classify(question)[2]) if classify(question)[2] else None,
            "raw_count": len(items),
            "retained_count": len(selected),
            "human_review_queue_count": len(review_selection),
            "retained": [{**reviews[ix].to_dict(), "excerpt": str(items[ix].get("evidence_text") or "")[:400]} for ix in selected],
            "human_review_queue": [{**reviews[ix].to_dict(), "excerpt": str(items[ix].get("evidence_text") or "")[:400]} for ix in review_selection if reviews[ix].decision == "review"],
            "rejected_or_historical": [r.to_dict() for r in reviews if r.decision in {"reject", "historical"}],
            "needs_policy_review": True,
        })
    return {
        "version": GUARD_VERSION,
        "caution": "Heuristic triage ONLY. Retained passages are NOT gold-relevant labels and NOT proof of policy validity. Filtered items may include false negatives.",
        "completed_unique_questions": len(successes),
        "failure_records_ignored": failure_count,
        "raw_passages": total_before,
        "retained_candidate_passages": total_after,
        "explicit_claim_candidates": sum(c["explicit_claim_candidates"] for c in by_city.values()),
        "questions_with_explicit_claim": sum(c["questions_with_explicit_claim"] for c in by_city.values()),
        "human_review_queue_passages": sum(c["plausible_with_human_review"]-c["kept_passages"] for c in by_city.values()),
        "negative_or_discontinued_review_passages": sum(
            sum(r.get("polarity") in {"explicit_exclusion", "discontinued_program"} for r in case["human_review_queue"])
            for case in cases
        ),
        "cities": {k: dict(v) for k, v in sorted(by_city.items())},
        "cases": cases,
    }



def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_dev_v2(root: Path) -> tuple[list[dict[str, str]], str]:
    """Use ONLY the 54 development questions; do not read reserved questions."""
    folder = root / "evaluation" / "klima_independent_eval_v2" / "questions"
    manifest_path = folder / "manifest.json"
    csv_path = folder / "unseen_dev_v2.csv"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    expected = manifest["sha256"][csv_path.name]
    actual = sha256(csv_path)
    if actual != expected:
        raise ValueError(f"Development question SHA256 mismatch: {actual} != {expected}")
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    from collections import Counter as _Counter
    city_counts = _Counter(r.get("municipality_id") for r in rows)
    if not (len(rows) == 54 and len({r.get("question_id") for r in rows}) == 54
            and set(city_counts) == set(CITY_HOSTS)
            and set(city_counts.values()) == {6}
            and all(r.get("split") == "dev" and r.get("reference_date") == "2026-10-15"
                    and r.get("question") and r.get("question_id", "").startswith("NEW-") for r in rows)):
        raise ValueError("Development split identity/count/city validation failed")
    return rows, actual


def _index_compatibility(lexical: Path, expected_id: str) -> None:
    con = sqlite3.connect(lexical.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        meta = dict(con.execute("SELECT key,value FROM metadata"))
        if meta.get("source_snapshot_id") != expected_id:
            raise ValueError("Incompatible lexical index; do not bypass the snapshot check")
        if meta.get("index_type") != "sqlite-fts5-unicode61":
            raise ValueError("Unexpected lexical index type")
    finally:
        con.close()


def _bytes_as_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value or "")


def batch_dev(argv: list[str]) -> None:
    """Resumable raw hybrid retrieval. Never executes reserved tests or Ollama."""
    parser = argparse.ArgumentParser(description="Resume-safe hybrid RAW retrieval for V2 development questions only")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--max-cases", type=int, default=54,
                        help="Maximum new attempts in this invocation (successful cases are skipped)")
    parser.add_argument("--timeout", type=int, default=900, help="Per-question timeout in seconds")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--resume", type=Path, help="Resume an existing batch-dev output folder")
    args = parser.parse_args(argv)
    if args.max_cases < 1 or args.timeout < 1 or not 1 <= args.top_k <= 100:
        parser.error("Require --max-cases>=1, --timeout>=1, and 1<=--top-k<=100")

    root = args.project_root.resolve()
    snapshot = root / "crawler/data/db/FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite"
    snapshot_manifest = Path(str(snapshot) + ".manifest.json")
    lexical = root / "crawler/data/db/FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite"
    canonical = root / "crawler/scripts/query.py"
    retrieval_module = root / "crawler/core/retrieval.py"
    intent_module = root / "crawler/core/question_intent.py"
    for path in (snapshot, snapshot_manifest, lexical, canonical, retrieval_module, intent_module):
        if not path.is_file():
            raise FileNotFoundError(path)
    rows, question_sha = load_dev_v2(root)
    manifest_data = json.loads(snapshot_manifest.read_text(encoding="utf-8-sig"))
    snapshot_id = str(manifest_data["manifest_id"])
    if not snapshot_id.startswith("snapshot-manifest-sha256:"):
        raise ValueError("Unexpected frozen snapshot identity")
    _index_compatibility(lexical, snapshot_id)

    origin = {
        "purpose": "RAW semantic+lexical retrieval for 54 development questions; no guard or Ollama",
        "suite": "municipal-policy-unseen-v2-corrected-scope",
        "split": "dev",
        "question_file_sha256": question_sha,
        "snapshot_id": snapshot_id,
        "snapshot_manifest_sha256": sha256(snapshot_manifest),
        "lexical_index_metadata_id": snapshot_id,
        "query_py_sha256": sha256(canonical),
        "retrieval_py_sha256": sha256(retrieval_module),
        "intent_py_sha256": sha256(intent_module),
        "lexical_index_size_bytes": lexical.stat().st_size,
        "guard_version_for_audit": GUARD_VERSION,
        "top_k": args.top_k,
        "mode": "semantic_lexical",
    }
    if args.resume is None:
        base = root / "evaluation" / "unseen_runs_v2"
        base.mkdir(parents=True, exist_ok=True)
        suffix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = base / f"hybrid_raw_{suffix}_{os.getpid()}"
        out.mkdir(exist_ok=False)
        (out / "run_manifest.json").write_text(json.dumps(origin, indent=2) + "\n", encoding="utf-8")
    else:
        out = args.resume.resolve()
        if not out.is_dir():
            raise FileNotFoundError(f"Resume folder missing: {out}")
        saved = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        if saved != origin:
            raise ValueError("Resume manifest differs from current corpus, code, dataset, or settings")
    results = out / "raw_results.jsonl"
    completed: set[str] = set()
    if results.exists():
        with results.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if line.strip():
                    record = json.loads(line)
                    if (record.get("status") == "completed" and record.get("exit_code") == 0
                            and isinstance(record.get("json_output"), dict)):
                        completed.add(record["question_id"])
    valid_ids = {row["question_id"] for row in rows}
    if not completed.issubset(valid_ids):
        raise ValueError("Resume results contain unexpected question IDs")

    attempts = 0
    for row in rows:
        key = row["question_id"]
        if key in completed:
            continue
        if attempts >= args.max_cases:
            break
        attempts += 1
        cmd = [sys.executable, "-B", "-m", "crawler.scripts.query",
               "--db", str(snapshot), "--manifest", str(snapshot_manifest),
               "--lexical-db", str(lexical), "--mode", "semantic_lexical",
               "--top-k", str(args.top_k), "--municipality-id", row["municipality_id"],
               "--output", "json", row["question"]]
        print(f"RUN {key} {row['municipality']} [{attempts}/{args.max_cases}]", flush=True)
        try:
            proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=args.timeout,
                                  env={**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(root)})
            try:
                parsed = json.loads(proc.stdout)
            except json.JSONDecodeError:
                parsed = None
            status = "completed" if proc.returncode == 0 and isinstance(parsed, dict) else "cli_failed"
            record = {
                "question_id": key, "question": row["question"],
                "municipality_id": row["municipality_id"],
                "stage": "retrieval", "status": status, "exit_code": proc.returncode,
                "json_output": parsed, "stderr_tail": proc.stderr[-2500:],
                "raw_stdout": proc.stdout[-2000:] if parsed is None else "",
            }
        except subprocess.TimeoutExpired as exc:
            record = {
                "question_id": key, "question": row["question"],
                "municipality_id": row["municipality_id"],
                "stage": "retrieval", "status": "cli_timeout", "exit_code": None,
                "stderr_tail": _bytes_as_text(exc.stderr)[-2500:],
            }
        with results.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"STATUS {record['status']} EXIT {record['exit_code']}", flush=True)
        if record["status"] == "completed":
            completed.add(key)
    print(f"COMPLETED {len(completed)}/54; REMAINING {54-len(completed)}")
    print("RAW RESULTS:", results)
    if completed:
        report = audit_records([str(results)])
        target = out / "guard_audit.json"
        # Audit is a derived view of this append-only run, not original evidence.
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("GUARD AUDIT:", target)
        print("STRICT CANDIDATES:", report["retained_candidate_passages"])
        print("QUESTIONS WITH STRICT CANDIDATES:",
              sum(v["questions_with_candidates"] for v in report["cities"].values()))
    if len(completed) < 54:
        print("RESUME COMMAND: python evidence_guard.py batch-dev --project-root . --top-k",
              args.top_k, "--resume", str(out))
    else:
        print("ALL 54 DEVELOPMENT CASES COMPLETE. Reserved 18 test questions untouched.")
    print("NO OLLAMA / NO CORE OR SNAPSHOT MODIFICATIONS")


def compare_runs(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description="Compare heuristic evidence triage between raw retrieval runs")
    parser.add_argument("--baseline", nargs="+", required=True, help="Original semantic raw_results files")
    parser.add_argument("--hybrid", nargs="+", required=True, help="New hybrid raw_results file(s)")
    args = parser.parse_args(argv)
    previous, improved = audit_records(args.baseline), audit_records(args.hybrid)
    prev_cases = {r["question_id"]: r for r in previous["cases"]}
    new_cases = {r["question_id"]: r for r in improved["cases"]}
    both = sorted(set(prev_cases) & set(new_cases))
    print(f"COMPARISON: Same {GUARD_VERSION} heuristic applied to BOTH raw candidate pools")
    print(f"BASELINE cases={len(prev_cases)} hybrid cases={len(new_cases)} common={len(both)}")
    if len(both) != 54:
        print("WARNING: Full 54-question comparison is not yet possible")
    for k in both:
        if (prev_cases[k]["question"] != new_cases[k]["question"]
                or prev_cases[k]["municipality_id"] != new_cases[k]["municipality_id"]):
            raise ValueError(f"Dataset mismatch: {k}")
    def counts(cases):
        return (sum(c["raw_count"] for c in cases),
                sum(c["retained_count"] for c in cases),
                sum(bool(c["retained_count"]) for c in cases),
                sum(c["human_review_queue_count"]-c["retained_count"] for c in cases))
    old = counts([prev_cases[k] for k in both]); new = counts([new_cases[k] for k in both])
    print("Measure                  Semantic    Hybrid")
    for name, a, b in zip(("Raw passages", "Strict candidates", "Questions with strict", "Additional review"),old,new):
        print(f"{name:<25}{a:>8} {b:>9}")
    print("CITY                 Semantic strict Q    Hybrid strict Q")
    city_ids = sorted({prev_cases[k]["municipality_id"] for k in both})
    for city_id in city_ids:
        group = [k for k in both if prev_cases[k]["municipality_id"] == city_id]
        a = sum(bool(prev_cases[k]["retained_count"]) for k in group)
        b = sum(bool(new_cases[k]["retained_count"]) for k in group)
        print(f"{city_id:<22}{a:<21}{b}")
    print("WARNING: Heuristic candidate coverage is NOT measured recall, precision, or policy accuracy.")

def live(argv: list[str]) -> None:
    if not argv or argv[0].startswith("-"):
        raise SystemExit('Usage: evidence_guard.py live "Original question" --db ... --manifest ...')
    original_question = argv[0]
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    from crawler.core.question_intent import extract_question_intent
    import crawler.scripts.query as canonical_cli
    inferred = extract_question_intent(original_question).municipality_id
    original_class = canonical_cli.CanonicalRetriever

    class GuardedRetriever(original_class):
        def retrieve(self, request):
            result = super().retrieve(request)
            city = inferred or (request.municipality_ids[0] if len(request.municipality_ids) == 1 else None)
            return guarded_retrieval_result(result, original_question, city)

    canonical_cli.CanonicalRetriever = GuardedRetriever  # in-memory only, original source untouched
    canonical_cli.main(argv)


def selftest() -> None:
    q = "On 15 October 2026, did Regensburg have a city-funded balcony photovoltaic subsidy?"
    city = "09362000"
    def make(text, url="https://www.regensburg.de/test", docid="a"):
        return {"evidence_id": docid + text[:4], "evidence_text": text,
                "document": {"municipality_ids": [city], "source_url": url}}
    samples = [
        make("A foundation offers scientific scholarships and research grants", docid="foundation"),
        make("Die Stadt Regensburg unterstützt Sie mit einem Zuschuss, wenn Sie auf Ihrem Dach Photovoltaikmodule installieren.", docid="roof"),
        make("Die Stadt Regensburg fördert Balkonkraftwerke mit einem Zuschuss von 150 Euro.", docid="balcony"),
        make("Die Stadt Regensburg förderte Balkonkraftwerke mit 150 Euro bis Ende 2024.", docid="past"),
        make("REWAG unterstützt Balkonkraftwerke finanziell.", url="https://www.rewag.de/solar", docid="utility"),
    ]
    selected, review = select(q, city, samples)
    assert 2 in selected, (selected, review)
    assert 0 not in selected and 1 not in selected and 3 not in selected
    assert review[3].decision == "historical", review[3]
    assert review[4].decision == "review", review[4]
    assert 4 not in selected
    assert classify("Förderte Ingolstadt zum 15. Oktober 2026 Dach-Photovoltaik finanziell?")[0] == "rooftop_pv"
    assert classify("On 15 October 2026, did Fürth offer district-heating areas?")[0] == "district_heating_area"
    assert classify("Hatte Bayreuth Maßnahmen zum Hitzeschutz in öffentlichen Einrichtungen festgelegt?")[0] == "public_heat_protection"
    assert classify(q)[2] == date(2026, 10, 15)
    assert historic_expiry("Die Anschaffung wird bis zum Ende des Jahres 2024 bezuschusst", date(2026, 10, 15)) == "2024"
    assert classify("On 15 October 2026, did Würzburg provide financial support for balcony photovoltaic installations?")[0] == "balcony_pv"
    assert topic_strength("balcony_pv", "Dach-Photovoltaik Förderprogramm") == 0
    assert topic_strength("rooftop_pv", "Dach-Photovoltaik Förderprogramm") == 2
    assert authority("09362000", "https://www.regensburg.de/klima") == "city_official_host"
    # Regression: a municipal EV subsidy that mentions rooftop PV as its
    # charging electricity source is NOT a subsidy for the PV installation.
    ev_guideline = (
        "Die Stadt Regensburg ist für Förderanträge im Rahmen der Elektromobilität zuständig. "
        "Der Kauf des Fahrzeugs erfolgt nach Förderzusage. "
        "Eine Photovoltaikanlage, installiert auf dem Hausdach der antragstellenden "
        "Person, wird als Energiequelle anerkannt. "
        "Eine nach dieser Richtlinie geförderte Maßnahme darf nicht doppelt gefördert werden."
    )
    roof_q = "Gab es in Regensburg am 15. Oktober 2026 einen städtischen Zuschuss für Photovoltaikanlagen auf privaten Hausdächern?"
    assert assess(roof_q, city, make(ev_guideline), 0).decision == "review"
    roof_grant = "Die Stadt Regensburg unterstützt Sie mit einem Zuschuss, wenn Sie auf Ihrem Dach Photovoltaikmodule installieren."
    assert financial_support_tied_to_measure("rooftop_pv", roof_grant)
    assert assess(roof_q, city, make(roof_grant), 0).decision == "candidate"
    adjacent_grant = (
        "Die Stadt Würzburg fördert die erstmalige Einrichtung einer gemeinschaftlichen "
        "Gebäudeversorgung mit Solarstrom auf Mehrfamilienhäusern. "
        "Dabei wird eine PV-Anlage auf dem Dach installiert und der Strom verteilt."
    )
    assert financial_support_tied_to_measure("rooftop_pv", adjacent_grant)
    # The Würzburg statement describes a narrowly scoped multifamily program;
    # it must not be silently treated as a general Regensburg grant.
    assert assess(roof_q, city, make(adjacent_grant), 0).decision == "review"


    from dataclasses import dataclass as _dc
    @_dc(frozen=True)
    class MockItem:
        rank: int
        evidence_id: str
        evidence_text: str
        document: Any
        def to_dict(self):
            return {"rank": self.rank, "evidence_id": self.evidence_id, "evidence_text": self.evidence_text, "document": self.document}
    @_dc(frozen=True)
    class MockResult:
        items: tuple
        warnings: tuple = ()
    fake = MockResult(items=(
        MockItem(1,"x","Research foundation scholarships", {"municipality_ids": [city], "source_url": "https://www.regensburg.de/unrelated"}),
        MockItem(2,"y","Die Stadt Regensburg fördert Balkonkraftwerke mit 150 Euro Zuschuss.", {"municipality_ids": [city], "source_url": "https://www.regensburg.de/solar"}),
    ))
    guarded = guarded_retrieval_result(fake, q, city)
    assert len(guarded.items) == 1 and guarded.items[0].rank == 1 and guarded.items[0].evidence_id == "y"
    assert fake.items[0].rank == 1 and len(fake.items) == 2  # immutable original
    assert len(guarded_retrieval_result(fake, "What is graph retrieval?", city).items) == 2
    # NEW-039 regression: generic federal legislation must appear *after*
    # Nürnberg's detailed locally-published suitability-area explanation.
    heating_q = "Had Nürnberg published neighborhood-specific district-heating suitability areas by 15 October 2026?"
    generic_legal = make("Einordnung der kommunalen Wärmeplanung mit dem Gebäudeenergiegesetz. Wärmeplanung nach Novelle des Gebäudeenergiegesetzes; strategisches Planungsinstrument und Pflicht.", url="https://www.nuernberg.de/legal", docid="law")
    municipal_specific = make("Im Juni 2025 hat der Nürnberger Stadtrat einen kommunalen Wärmeplan beschlossen. Dieser Wärmeplan zeigt detailliert auf, welche Heiztechnologien, beispielsweise Fernwärme oder Wärmepumpen, in welchen Gebieten der Stadt zukünftig ausgebaut werden müssen. Mit der Veröffentlichung des Plans stehen die Gebiete online.", url="https://www.nuernberg.de/internet/klima/waermeversorgung.html", docid="area")
    municipal_generic = make("Mit der Veröffentlichung des Wärmeplans im Mai 2025 möchte Nürnberg über nachhaltige Wärmeversorgungslösungen informieren.", url="https://www.nuernberg.de/internet/referat6/energie.html", docid="published")
    for sample in (generic_legal, municipal_specific, municipal_generic):
        sample["document"]["municipality_ids"] = ["09564000"]
    one = assess(heating_q, "09564000", generic_legal, 0)
    two = assess(heating_q, "09564000", municipal_specific, 1)
    assert two.claim_strength == 3, two
    assert one.claim_strength < two.claim_strength, (one, two)
    assert claim_directness("district_heating_area", "area_plan", generic_legal["evidence_text"])[0] < 3
    rank, tests = select(heating_q, "09564000", [generic_legal, municipal_generic, municipal_specific])
    assert rank and rank[0] == 2, (rank, tests)
    # Existing categorical decisions are unchanged by rank scoring.
    assert assess(roof_q, city, make(ev_guideline), 0).decision == "review"
    # Real-world regression patterns from 54 saved development questions.
    reg_balcony = (
        "Förderantrag zur Richtlinie der Stadt Regensburg zum Förderprogramm "
        "Regensburg effizient - Förderung der Photovoltaik. "
        "Steckersolargeräte (Balkonkraftwerke) werden nicht gefördert!"
    )
    r = assess(q, city, make(reg_balcony), 0)
    assert r.decision == "review" and r.polarity == "explicit_exclusion", r
    r = assess(q, city, make("Kunden der REWAG können Zuschüsse für Balkonkraftwerke erhalten."), 0)
    assert r.decision == "review" and r.funding_body == "utility", r

    def example(qid, question, city_id, snippet, url=None):
        host = CITY_HOSTS[city_id][0]
        return assess(question, city_id, {
            "evidence_id": qid,
            "evidence_text": snippet,
            "document": {"municipality_ids": [city_id],
                         "source_url": url or f"https://www.{host}/official"},
        }, 0)
    r = example("NEW-035", "Did Nürnberg offer its own grants to homeowners for installing heat pumps?", "09564000",
                "Die Bundesregierung und die Bayerische Staatsregierung fördern Wärmepumpen durch KfW und BAFA.")
    assert r.decision == "review" and r.funding_body in {"mixed_external", "federal", "state"}, r
    r = example("NEW-045", "Did Bayreuth offer a municipal subsidy for a private home EV charging point?", "09462000",
                "Stadtwerke Bamberg errichteten Ladesäulen auf einem Park-and-Ride-Parkplatz, "
                "unterstützt vom bayerischen Förderprogramm Ladeinfrastruktur.")
    assert r.decision != "candidate" and r.measure_fit == "mismatch", r
    r = example("NEW-057", "Did Würzburg itself provide financial support for balcony photovoltaic installations at home?", "09663000",
                "Seit 2022 hat die Stadt den Kauf von Balkonkraftwerken mit einem Zuschuss von 200 Euro "
                "unterstützt. Mit der Förderperiode 2026 gibt es diesen Zuschuss nicht mehr.")
    assert r.decision == "review" and r.polarity == "discontinued_program", r
    r = example("NEW-059", "Did Würzburg offer its own grants to homeowners for installing heat pumps?", "09663000",
                "Die Stadt Würzburg fördert ein gemeinschaftliches Standortgutachten Wärmepumpe, "
                "also eine akustische Fachplanung für zwei Gebäude.")
    assert r.decision == "review" and r.measure_fit == "mismatch", r
    r = example("NEW-061", "Was financial support from Würzburg available for private electric-car charging stations?", "09663000",
                "Ladestationen an Wohngebäuden mit privater Nutzung werden über das KfW Programm 440 gefördert.")
    assert r.decision == "review" and r.funding_body == "federal", r
    r = example("NEW-062", "Bot die Stadt Würzburg kostenlose Energieberatung an?", "09663000",
                "Erstberatung zu Ihrem Energieeffizienprojekt- unabhängig und kostenlos. Ein Angebot der Stadt Würzburg.")
    assert r.decision == "candidate" and r.claim_strength == 3, r
    r = example("NEW-009", "Did München provide financial support for balcony photovoltaic installations?", "09162000",
                "Es werden nur Stecker-Solar-Geräte gefördert. Münchner Förderprogramm Klimaneutrale Gebäude, Stand 2023.",
                "https://stadt.muenchen.de/fkg_2023.pdf")
    assert r.decision == "candidate" and r.funding_body == "city", r
    r = example("NEW-012", "Did München subsidize building insulation in 2026?", "09162000",
                "Das FKG stockt bei einer energetischen Sanierung die Bundesförderung für effiziente Gebäude auf. "
                "Förderfähig sind Dämmmaßnahmen für das Gebäude.", "https://stadt.muenchen.de/fkg.pdf")
    assert r.funding_body == "city_top_up", r
    print("PASS evidence guard v1.4 base selftest: exact-measure, funding-body, negative-policy, advice and direct-rank regressions")


def rank_case(argv: list[str]) -> None:
    """Read an existing raw JSONL run; explain V1.2 post-retrieval ordering."""
    parser = argparse.ArgumentParser(description="Explain direct-claim reranking for one saved development question")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--question-id", required=True)
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    matching = []
    with args.results.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row.get("question_id") == args.question_id and row.get("status") == "completed" and row.get("exit_code") == 0:
                    matching.append(row)
    if len(matching) != 1:
        raise ValueError(f"Expected exactly one completed record for {args.question_id}, found {len(matching)}")
    case = matching[0]
    items = case["json_output"]["items"]
    selected, reviews = select(case["question"], case["municipality_id"], items)
    print("=== DIRECT CLAIM RERANKING ===")
    print("Guard:", GUARD_VERSION)
    print("Question:", args.question_id, case["question"])
    print(f"Raw items: {len(items)}; accepted candidate items: {len(selected)}")
    print("Reminder: claim-fit tiers do NOT establish policy validity on the reference date")
    for pos, index in enumerate(selected[:args.limit], 1):
        it, rev = items[index], reviews[index]
        print(f"\nRANK {pos} <- original rank {it.get('rank', index + 1)} | claim-fit {rev.claim_strength}/3")
        print("Why:", rev.claim_reason)
        print("Source:", rev.source_url)
        print("Citation/evidence ID:", it.get("evidence_id"))
        print("Excerpt:", " ".join(str(it.get("evidence_text") or "").split())[:420])
    print("\nREAD ONLY: no questions, core files, snapshot or retrieval results modified")



# Optional document-context verification, experimental.  This routine does
# NOT modify canonical retrieval objects or assert an as-of policy verdict.
# It links an exact requested measure to a *same-document* issuer preamble.
# City-hosted pages, similarly named URLs, or co-occurrence in another
# document are not sufficient to establish municipal funding authority.

def _context_doc_key(item: dict[str, Any], city_id: str) -> tuple[str, str] | None:
    doc = item.get("document") or {}
    did = str(doc.get("document_id") or "").strip()
    url = str(doc.get("source_url") or "").strip()
    if not did or not url or not url.startswith(("https://", "http://")):
        return None
    if city_id not in {str(x) for x in doc.get("municipality_ids", ())}:
        return None
    return did, url


def _issuer_preamble(text: str, city_id: str) -> tuple[bool, str]:
    """Return a strong document-wide program issuer statement if present.

    This is stricter than funding_body(): a sentence about *some* funding
    on a city website is NOT an issuer preamble for all measures on that page.
    """
    t = norm(text)
    city = CITY_NAMES.get(city_id, "")
    if not city:
        return False, "city_unrecognized"
    body = funding_body(text, city_id)
    if body not in {"city", "city_top_up"}:
        return False, "issuer_not_explicit_city"
    # Require program/richtlinie scope, not merely a municipal grant in a
    # council meeting alongside other agenda items.
    title = matches(r"forderprogramm|forderrichtlinie|richtlinie der stadt|climate.funding.program|preambel", t)
    whole_document_program = matches(r"(?:das vorliegende|dieses|unser)\s+.{0,60}(?:forderprogramm|forderrichtlinie)|preambel.{0,100}forderprogramm|richtlinie der stadt", t)
    city_named = matches(rf"\b(?:landeshauptstadt|stadt|kommune|munizipalitat)\s+{re.escape(city)}\b", t)
    named_scheme = (
        (city_id == "09162000" and matches(r"forderprogramm klimaneutrale gebaude|munchner forderprogramm|\bfkg\b", t))
        or (city_id == "09663000" and matches(r"forderprogramm klimastadt wurzburg", t))
        or (city_id == "09362000" and matches(r"regensburg effizient", t))
    )
    # Named city programs with explicit municipal issuer, including top-ups.
    if (whole_document_program and city_named and title) or (named_scheme and title and body in {"city", "city_top_up"}):
        return True, "same_document_municipal_program_preamble"
    return False, "no_document_wide_issuer_statement"


def _anchor_context_eligible(question: str, city_id: str, item: dict[str, Any], review: Review) -> tuple[bool, str]:
    topic, support, ref_date = classify(question)
    text = str(item.get("evidence_text") or "")
    if support != "financial":
        return False, "not_a_financial_claim"
    if review.decision != "review":
        return False, "already_candidate_or_other_decision"
    if review.reason not in {"municipal_funding_authority_unverified", "funding_body_not_exclusively_municipal", "funding_language_not_tied_to_requested_measure"}:
        return False, "review_reason_not_resolvable_by_issuer_preamble"
    if review.funding_body not in {"unverified", "federal"}:
        # Explicit state/utility/mixed funding cannot be reattributed to a
        # municipality because another part of the document mentions a city.
        return False, "explicit_third_party_or_mixed_funding"
    if review.funding_body == "federal" and not matches(r"\bfkg\b|klimaneutrale gebaude", norm(text)):
        return False, "federal_program_not_explicit_city_topup"
    if (review.topic_strength < 2 or review.support_strength < 2
            or review.measure_fit != "exact" or review.polarity != "possible_positive"):
        return False, "requested_measure_or_polarity_not_exact_positive"
    if topic in {"balcony_pv", "rooftop_pv"} and not financial_support_tied_to_measure(topic, text):
        return False, "financial_support_not_tied_to_requested_measure"
    if review.authority != "city_official_host":
        return False, "issuer_host_not_official"
    if historic_expiry(text, ref_date):
        return False, "anchor_has_expired_policy"
    # The base snippet-level polarity heuristic can miss variants such as
    # "nicht mehr gefördert". Never link an explicitly negative anchor into
    # a *possible positive* issuer context.
    if _scoped_document_negative(topic, text, ref_date)[0] == "strong_conflict":
        return False, "anchor_explicitly_excludes_or_ends_requested_support"
    return True, "anchor_has_exact_measure_without_issuer"


def _raw_context_sources(items: list[dict[str, Any]], city_id: str) -> dict[tuple[str, str], list[dict[str, Any]]]:
    sources: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for i, item in enumerate(items):
        key = _context_doc_key(item, city_id)
        if key is None:
            continue
        sources[key].append({
            "source_kind": "retrieved_chunk",
            "source_index": i,
            "document_id": key[0],
            "source_url": key[1],
            "chunk_id": str(item.get("chunk_id") or ""),
            "evidence_id": str(item.get("evidence_id") or ""),
            "text": str(item.get("evidence_text") or ""),
        })
    return sources


class FrozenContextReader:
    """Read-only sibling-chunk lookup against exactly the original snapshot.

    Does not trust a lexical index to resolve document context. Verifies that
    run and database manifests agree before opening source rows. Each donor
    exposes its original chunk ID; no synthetic citation IDs are created.
    """
    def __init__(self, snapshot: Path, manifest: Path, expected_snapshot_id: str):
        manifest_data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if manifest_data.get("manifest_id") != expected_snapshot_id:
            raise ValueError("Snapshot manifest ID differs from saved raw retrieval provenance; refusing context lookup")
        self.con = sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)
        self.con.execute("PRAGMA query_only=ON")
        required = {"chunks", "documents_raw", "municipality_documents"}
        tables = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required.issubset(tables):
            self.con.close()
            raise ValueError("Frozen snapshot does not contain expected provenance tables")
        self._cache: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    def close(self):
        self.con.close()

    def sibling_chunks(self, document_id: str, url: str, city_id: str) -> list[dict[str, Any]]:
        key = document_id, url, city_id
        if key in self._cache:
            return self._cache[key]
        # The input document ID, municipality mapping and canonical URL ALL
        # must match; never combine two different versions or city assignments.
        rows = self.con.execute("""
            SELECT c.chunk_id, c.text, c.heading_context
            FROM chunks AS c
            JOIN documents_raw AS d ON d.document_id=c.document_id
            JOIN municipality_documents AS md ON md.document_id=c.document_id
            WHERE c.document_id=? AND d.url_canonical=? AND md.municipality_id=?
            ORDER BY c.rowid
            LIMIT 800
        """, (document_id, url, city_id)).fetchall()
        sources = []
        for chunk_id, chunk_text, heading in rows:
            if not isinstance(chunk_text, str) or not chunk_text.strip():
                continue
            sources.append({
                "source_kind": "frozen_snapshot_chunk",
                "source_index": None,
                "document_id": document_id,
                "source_url": url,
                "chunk_id": str(chunk_id),
                # No canonical citation/evidence ID exists for a sibling that
                # was not in the original returned retrieval results.
                "evidence_id": None,
                "text": chunk_text,
                "heading_context": heading,
                "text_sha256": hashlib.sha256(chunk_text.encode("utf-8")).hexdigest(),
            })
        self._cache[key] = sources
        return sources



def _scoped_document_negative(topic: str, content: str, reference: date | None) -> tuple[str, str, str]:
    """Classify sibling text without equating unrelated deadlines with policy expiry.

    Return (strong_conflict | administrative_context | predecessor_context |
            ambiguous_context | none, reason, supporting_excerpt).

    This is deliberately separate from evidence_polarity/historic_expiry used
    on *retrieved candidate passages*. Context snippets are often much larger
    and may cover multiple unrelated subsidy sections or past program versions.
    Only strong_conflict blocks a contextual issuer link. A nonblocking link
    still has UNVERIFIED as-of validity and cannot become a YES answer.
    """
    sent = _sentences(content)
    observed: list[tuple[str, str, str]] = []
    # Detect a cessation/exclusion of the *named* municipal program without
    # requiring an individual measure. An earlier program's replacement is
    # not proof that its successor stopped operating.
    named_current_program = r"(?:\bfkg\b|forderprogramm klimaneutrale gebaude)"
    program_end = r"(?:eingestellt|ausgelaufen|beendet|aufgehoben|nicht\s+mehr\s+(?:fortgefuhrt|angeboten|weitergefuhrt)|(?:endete|endet|galt bis)\s+(?:am\s+)?(?:\d{1,2}[.\s]+\d{1,2}[.\s]+)?20\d{2})"
    grant_end = r"(?:zuschuss(?:programm)?|forder(?:programm|ung|richtlinie)?|subsid|grant).{0,110}(?:eingestellt|ausgelaufen|beendet|aufgehoben|nicht\s+mehr\s+(?:fortgefuhrt|angeboten|gewahrt|weitergefuhrt)|(?:endete|endet|galt bis)\s+(?:am\s+)?(?:\d{1,2}[.\s]+\d{1,2}[.\s]+)?20\d{2})"
    grant_end_reverse = r"(?:eingestellt|ausgelaufen|beendet|aufgehoben).{0,90}(?:zuschuss|forder(?:programm|ung|richtlinie)?|subsid|grant)"
    excluded = r"(?:nicht\s+(?:mehr\s+)?(?:gefordert|forderfahig|bezuschusst)|keine\s+(?:forderung|zuschusse|zuschuss|finanzierung)|von\s+der\s+forderung\s+ausgeschlossen|(?:nicht|keine)\s+.+?\s+(?:fordern|bezuschussen)|not\s+(?:eligible|funded)|excluded\s+from\s+funding)"
    admin = r"(?:antrag(?:sfrist|stellung|slaufzeit|szeitraum)?|verwendungsnachweis|bewilligung|durchfuhrungsfrist|massnahmenbeginn|forderungsvoraussetzung|honorarvertrag|antragsdauer|fristverlangerung)"
    for sentence in sent:
        t = sentence.strip()
        if not t:
            continue
        # A document introduction often says 'FKG ersetzt bisheriges FES'.
        # Replacement of the predecessor is not discontinuation of FKG.
        if matches(r"\bfkg\b.{0,80}ersetzt.{0,100}\bfes\b|\bfes\b.{0,100}(?:durch|von)\s+(?:das\s+)?\bfkg\b\s+ersetzt", t):
            observed.append(('predecessor_context', 'new_fkg_replaces_prior_fes', t[:350])); continue
        # In a two-program sentence 'FES wurde eingestellt' is about the
        # predecessor, not about the newer FKG guideline.
        if matches(r"\bfes\b.{0,80}" + program_end, t) and not matches(named_current_program + r".{0,70}" + program_end, t):
            observed.append(('predecessor_context', 'prior_fes_program_only', t[:350])); continue
        has_topic = topic_strength(topic, t) >= 1
        has_current_end = matches(named_current_program + r".{0,95}" + program_end, t)
        has_grant_end = matches(grant_end, t) or matches(grant_end_reverse, t)
        has_denial = matches(excluded, t)
        has_admin = matches(admin, t)
        # Explicit discontinuation of the current whole municipal program
        # is material even if a chunk doesn't repeat balcony PV/insulation.
        if has_current_end:
            observed.append(('strong_conflict', 'named_current_municipal_program_ended', t[:350])); continue
        # Administrative 'Antragslaufzeit ist nicht verlaengerbar' and
        # 'Antraege bis 2023' do NOT establish that the policy ended.
        if has_admin and not (has_grant_end or has_denial):
            if matches(r"nicht|keine|endet|galt bis|frist|laufzeit|verlangern|verlangerung|bis\s+(?:zum\s+)?20\d{2}", t):
                observed.append(('administrative_context', 'application_or_project_deadline_only', t[:350]))
            continue
        # Exact topical exclusion or cessation with a bounded statement.
        # The topic and negative funding statement must occur together.
        if has_topic and (has_denial or has_grant_end):
            if topic == "retrofit" and matches(r"(?:ol|gas).{0,25}heiz", t) and not matches(r"(?:dammung|gebaudehulle).{0,90}(?:nicht\s+gefordert|nicht\s+forderfahig|ausgeschlossen)", t):
                observed.append(('ambiguous_context', 'other_measure_excluded_within_retrofit_context', t[:350]))
            elif has_admin and not matches(r"(?:zuschuss|forder(?:ung|programm|richtlinie)|subsid|grant).{0,80}(?:eingestellt|ausgelaufen|beendet|nicht\s+mehr)", t):
                observed.append(('ambiguous_context', 'funding_term_in_administrative_clause', t[:350]))
            else:
                observed.append(('strong_conflict', 'same_statement_requested_measure_excluded_or_ended', t[:350]))
            continue
        if has_admin and (has_grant_end or has_denial):
            observed.append(('ambiguous_context', 'ambiguous_application_or_policy_termination', t[:350])); continue
        # Historical dates in a broad sibling chunk are not sufficient to
        # establish expiry of the *requested* program, unlike a scoped claim.
        if reference and historic_expiry(t, reference):
            observed.append(('ambiguous_context', 'unscoped_historical_expiry', t[:350]))
    for kind in ('strong_conflict', 'ambiguous_context', 'administrative_context', 'predecessor_context'):
        for entry in observed:
            if entry[0] == kind:
                return entry
    return 'none', 'no_scoped_negative_policy_evidence', ''


def contextual_review(question: str, city_id: str, items: list[dict[str, Any]],
                      *, reader: FrozenContextReader | None = None) -> dict[str, Any]:
    selected, reviews = select(question, city_id, items)
    groups = _raw_context_sources(items, city_id)
    topic, support, reference = classify(question)
    proposals = []
    for i, (item, rev) in enumerate(zip(items, reviews)):
        eligible, why = _anchor_context_eligible(question, city_id, item, rev)
        if not eligible:
            continue
        key = _context_doc_key(item, city_id)
        if not key:
            continue
        possible = list(groups.get(key, ()))
        if reader is not None:
            possible += reader.sibling_chunks(key[0], key[1], city_id)
        # Exclude duplicate chunk identities. Retrieved items take precedence
        # because they already have a canonical evidence ID.
        unique = {}
        for donor in possible:
            donor_key = donor.get("chunk_id") or donor.get("evidence_id")
            unique.setdefault(donor_key, donor)
        possible = list(unique.values())
        # Contradictory status within the same document requires human review.
        negative = []
        nonblocking_notes = []
        valid_donors = []
        for donor in possible:
            if donor.get("chunk_id") and donor["chunk_id"] == item.get("chunk_id"):
                continue
            content = donor["text"]
            kind, neg_reason, excerpt = _scoped_document_negative(topic, content, reference)
            if kind == "strong_conflict":
                negative.append((donor, neg_reason, excerpt))
            elif kind in {"ambiguous_context", "administrative_context", "predecessor_context"}:
                nonblocking_notes.append((donor, kind, neg_reason, excerpt))
            is_issuer, reason = _issuer_preamble(content, city_id)
            if is_issuer:
                valid_donors.append((donor, reason))
        if rev.funding_body == "federal":
            # Even within the same document, a federal grant is never a
            # municipal grant unless an explicit CITY TOP-UP is documented.
            valid_donors = [(d, reason) for d, reason in valid_donors
                            if funding_body(d["text"], city_id) == "city_top_up"]
        if not valid_donors:
            continue
        valid_donors.sort(key=lambda pair: (0 if pair[0]["source_kind"] == "retrieved_chunk" else 1,
                                               pair[0].get("source_index") or 999999))
        donor, reason = valid_donors[0]
        contextual_status = (
            "CONTRADICTORY_DOCUMENT_REQUIRES_REVIEW" if negative
            else "POSSIBLE_CITY_TOP_UP_REQUIRES_MEASURE_DATE_REVIEW" if rev.funding_body == "federal"
            else "SAME_DOCUMENT_ISSUER_LINKED_UNVERIFIED_DATE"
        )
        proposals.append({
            "anchor_index": i,
            "original_decision": rev.decision,
            "original_reason": rev.reason,
            "context_status": contextual_status,
            "anchor_evidence_id": item.get("evidence_id"),
            "anchor_chunk_id": item.get("chunk_id"),
            "document_id": key[0],
            "source_url": key[1],
            "context_reason": reason,
            "authority_context": "city_program_document_statement",
            "measure_fit": rev.measure_fit,
            "polarity": rev.polarity,
            "policy_validity_as_of_reference_date": "UNVERIFIED",
            "donor": {
                "source_kind": donor["source_kind"],
                "source_index": donor.get("source_index"),
                "document_id": donor["document_id"],
                "chunk_id": donor["chunk_id"],
                "evidence_id": donor.get("evidence_id"),
                "source_url": donor["source_url"],
                "excerpt": " ".join(donor["text"].split())[:360],
                **({"text_sha256": donor["text_sha256"]} if donor.get("text_sha256") else {}),
            },
            "contradictory_chunks": [
                {"chunk_id": d["chunk_id"], "evidence_id": d.get("evidence_id"),
                 "reason": why, "trigger_excerpt": excerpt,
                 "text_sha256": d.get("text_sha256")}
                for d, why, excerpt in negative[:4]
            ],
            "nonblocking_context_notes": [
                {"chunk_id": d["chunk_id"], "classification": kind,
                 "reason": why, "trigger_excerpt": excerpt}
                for d, kind, why, excerpt in nonblocking_notes[:6]
            ],
        })
    # Preserve negative/exclusion, other-provider, and wrong-measure evidence
    # as attributed REVIEW SIGNALS. These are never promoted to affirmative
    # candidates or interpreted as a complete municipal policy inventory.
    review_signals = []
    for i, (item, rev) in enumerate(zip(items, reviews)):
        signal = None
        if rev.polarity in {"explicit_exclusion", "discontinued_program"}:
            signal = "negative_or_discontinued"
        elif rev.measure_fit == "mismatch" and rev.topic_strength > 0:
            signal = "wrong_funded_measure"
        elif (rev.funding_body in {"federal", "state", "utility", "mixed", "mixed_external"}
              and rev.topic_strength > 0 and rev.support_strength > 0):
            signal = "third_party_or_mixed_funding"
        if signal is None:
            continue
        doc = item.get("document") or {}
        review_signals.append({
            "source_index": i,
            "signal": signal,
            "decision": rev.decision,
            "reason": rev.reason,
            "document_id": doc.get("document_id"),
            "source_url": doc.get("source_url"),
            "evidence_id": item.get("evidence_id"),
            "chunk_id": item.get("chunk_id"),
            "funding_body": rev.funding_body,
            "measure_fit": rev.measure_fit,
            "polarity": rev.polarity,
            "policy_validity_as_of_reference_date": "UNVERIFIED",
            "excerpt": " ".join(str(item.get("evidence_text") or "").split())[:420],
        })
    return {
        "guard_version": GUARD_VERSION,
        "question": question,
        "municipality_id": city_id,
        "original_strict_candidate_count": len(selected),
        "original_review_count": sum(r.decision == "review" for r in reviews),
        "contextual_issuer_links": proposals,
        "review_signals": review_signals,
        "potential_context_recoveries": sum(p["context_status"] == "SAME_DOCUMENT_ISSUER_LINKED_UNVERIFIED_DATE" for p in proposals),
        "possible_city_topups_for_review": sum(p["context_status"] == "POSSIBLE_CITY_TOP_UP_REQUIRES_MEASURE_DATE_REVIEW" for p in proposals),
        "note": "Context links are for independent review, NOT automatic positive grants, policy-date validation, or generator evidence. Base guard decisions and canonical citations are unchanged.",
    }


def _load_saved_successes(paths: list[Path]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for path in paths:
        with path.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record.get("status") != "completed" or record.get("exit_code") != 0:
                    continue
                if not isinstance(record.get("json_output"), dict):
                    continue
                qid = str(record.get("question_id") or "")
                if not qid:
                    raise ValueError("Saved result missing question ID")
                if qid in result:
                    raise ValueError(f"Duplicate successful record for {qid}")
                result[qid] = record
    return result


def _snapshot_id_for_run(records: dict[str, dict[str, Any]]) -> str:
    ids = {r.get("json_output", {}).get("database_snapshot_id") for r in records.values()}
    if len(ids) != 1 or None in ids:
        raise ValueError("Raw retrieval records have mixed or missing snapshot IDs")
    return next(iter(ids))


def context_command(argv: list[str], *, one_case: bool) -> None:
    parser = argparse.ArgumentParser(description="Read-only same-document context review, never automatic policy verdict")
    parser.add_argument("--results", type=Path, nargs="+", required=True)
    parser.add_argument("--question-id", required=one_case)
    parser.add_argument("--snapshot", type=Path, help="Optional frozen V7 SQLite snapshot (read-only)")
    parser.add_argument("--manifest", type=Path, help="Required with --snapshot: original manifest")
    parser.add_argument("--out", type=Path, help="Write a NEW JSON report; refuses overwrite")
    args = parser.parse_args(argv)
    if bool(args.snapshot) != bool(args.manifest):
        parser.error("--snapshot and --manifest must be given together")
    if args.out and args.out.exists():
        parser.error(f"Refuse to overwrite existing output: {args.out}")
    records = _load_saved_successes(args.results)
    snapshot_id = _snapshot_id_for_run(records)
    if one_case:
        if args.question_id not in records:
            raise SystemExit(f"Question {args.question_id} not found in completed records")
        records = {args.question_id: records[args.question_id]}
    reader = FrozenContextReader(args.snapshot, args.manifest, snapshot_id) if args.snapshot else None
    try:
        cases = []
        for qid, row in sorted(records.items()):
            current = contextual_review(row["question"], str(row["municipality_id"]),
                                        row["json_output"].get("items") or [], reader=reader)
            cases.append({"question_id": qid, **current})
    finally:
        if reader is not None:
            reader.close()
    report = {
        "version": GUARD_VERSION,
        "snapshot_id": snapshot_id,
        "context_mode": "frozen_sqlite_same_doc" if args.snapshot else "saved_retrieved_chunks_only",
        "cases": cases,
        "questions": len(cases),
        "same_document_issuer_links": sum(len(c["contextual_issuer_links"]) for c in cases),
        "potential_context_recoveries": sum(c["potential_context_recoveries"] for c in cases),
        "possible_city_topups_for_review": sum(c["possible_city_topups_for_review"] for c in cases),
        "review_signals_count": sum(len(c["review_signals"]) for c in cases),
        "warning": "No automated YES/NO; independent issuer and as-of validity verification still required; no changes to base strict candidates.",
    }
    print(f"GUARD: {GUARD_VERSION} | CONTEXT: {report['context_mode']}")
    print(f"QUESTIONS: {report['questions']} | ISSUER LINKS: {report['same_document_issuer_links']} | POTENTIAL RECOVERIES: {report['potential_context_recoveries']} | CITY TOP-UPS FOR REVIEW: {report['possible_city_topups_for_review']}")
    for c in cases:
        if one_case or c["contextual_issuer_links"]:
            print(f"\n{c['question_id']}: original strict={c['original_strict_candidate_count']}, context links={len(c['contextual_issuer_links'])}")
        if one_case:
            for sig in c["review_signals"][:10]:
                print(f"  REVIEW: rank {sig['source_index']+1} {sig['signal']} / {sig['reason']} / body={sig['funding_body']} / polarity={sig['polarity']}")
        for p in c["contextual_issuer_links"][:10]:
            print(f"  anchor original rank {p['anchor_index'] + 1}; {p['context_status']}; doc={p['document_id']}")
            print(f"  donor {p['donor']['source_kind']} evidence={p['donor']['evidence_id']} chunk={p['donor']['chunk_id']}")
            print(f"  {p['donor']['excerpt'][:150]}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print("NEW REVIEW REPORT:", args.out)
    print("READ ONLY: V7 and original retrieval/guard decisions unchanged")



def document_context_selftest() -> None:
    import tempfile
    question = "On 15 October 2026, did München itself provide financial support for balcony photovoltaic installations at home?"
    city = "09162000"
    anchor = {
        "chunk_id": "anchor", "evidence_id": "e-anchor",
        "evidence_text": (
            "5.4 Stecker-Solar-Geräte (Balkonkraftwerke): Gefördert wird der Kauf "
            "und die Installation von steckbaren Photovoltaik-Stromerzeugungsgeräten. "
            "Der FKG-Antrag wird über das städtische Förderportal eingereicht."
        ),
        "document": {"document_id": "docA", "source_url": "https://stadt.muenchen.de/fkg.pdf", "municipality_ids": [city]}
    }
    municipal_preamble = {
        "chunk_id": "issuer", "evidence_id": "e-issuer",
        "evidence_text": "Das vorliegende Förderprogramm Klimaneutrale Gebäude (FKG) der Landeshauptstadt München ersetzt das frühere Programm.",
        "document": {"document_id": "docA", "source_url": "https://stadt.muenchen.de/fkg.pdf", "municipality_ids": [city]}
    }
    base = assess(question, city, anchor, 0)
    assert base.decision == "review" and base.funding_body == "unverified", base
    linked = contextual_review(question, city, [anchor, municipal_preamble])
    assert linked["potential_context_recoveries"] == 1, linked
    proposal = linked["contextual_issuer_links"][0]
    assert proposal["donor"]["evidence_id"] == "e-issuer"
    assert proposal["policy_validity_as_of_reference_date"] == "UNVERIFIED"
    wrong_doc = {**municipal_preamble, "document": {**municipal_preamble["document"], "document_id": "docB"}}
    assert not contextual_review(question, city, [anchor, wrong_doc])["contextual_issuer_links"]
    wrong_url = {**municipal_preamble, "document": {**municipal_preamble["document"], "source_url": "https://stadt.muenchen.de/other.pdf"}}
    assert not contextual_review(question, city, [anchor, wrong_url])["contextual_issuer_links"]
    other_city = {**municipal_preamble, "document": {**municipal_preamble["document"], "municipality_ids": ["09362000"]}}
    assert not contextual_review(question, city, [anchor, other_city])["contextual_issuer_links"]
    federal = {**municipal_preamble, "evidence_text": "Die KfW und das BAFA fördern Gebäude durch Bundesmittel. Förderprogramm Klimaneutrale Gebäude."}
    assert not contextual_review(question, city, [anchor, federal])["contextual_issuer_links"]
    exclusion = {**anchor, "evidence_text": "Stecker-Solar-Geräte (Balkonkraftwerke) werden nicht gefördert. Keine Zuschüsse für diese Anlagen."}
    assert not contextual_review(question, city, [exclusion, municipal_preamble])["contextual_issuer_links"]
    assert contextual_review(question, city, [exclusion, municipal_preamble])["review_signals"][0]["signal"] == "negative_or_discontinued"
    # Safety: a relevant measure subsidized by a third party must never
    # become a city grant because of an unrelated city program preamble.
    utility_anchor = {**anchor, "evidence_text": "Die Stadtwerke München fördern den Kauf von Balkonkraftwerken mit einem Zuschuss."}
    assert not contextual_review(question, city, [utility_anchor, municipal_preamble])["contextual_issuer_links"]
    topup_q = "Wurde die Dämmung privater Wohnhäuser in München am 15. Oktober 2026 durch ein städtisches Programm finanziell unterstützt?"
    topup_anchor = {
        "chunk_id": "insulation", "evidence_id": "e-insulation",
        "evidence_text": (
            "2. Einzelmaßnahmen (BEG-gekoppelt): energetische Sanierung und Dämmung der "
            "Gebäudehülle werden im FKG gefördert. Die Förderung ist an die "
            "Bundesförderung effiziente Gebäude gebunden."
        ),
        "document": {"document_id": "doc-topup", "source_url": "https://stadt.muenchen.de/fkg-topup.pdf", "municipality_ids": [city]},
    }
    topup_donor = {
        "chunk_id": "topup-issuer", "evidence_id": "e-topup-issuer",
        "evidence_text": (
            "Präambel: Das FKG stockt bei einer energetischen Sanierung die "
            "Bundesförderung für effiziente Gebäude auf. "
            "Münchner Förderprogramm Klimaneutrale Gebäude, Stand 2026."
        ),
        "document": {"document_id": "doc-topup", "source_url": "https://stadt.muenchen.de/fkg-topup.pdf", "municipality_ids": [city]},
    }
    topup_assessment = assess(topup_q, city, topup_anchor, 0)
    assert topup_assessment.decision == "review" and topup_assessment.funding_body == "federal", topup_assessment
    topup_link = contextual_review(topup_q, city, [topup_anchor, topup_donor])
    assert len(topup_link["contextual_issuer_links"]) == 1, topup_link
    assert topup_link["contextual_issuer_links"][0]["context_status"] == "POSSIBLE_CITY_TOP_UP_REQUIRES_MEASURE_DATE_REVIEW"
    not_topup = {**topup_donor, "evidence_text": "Bundesförderung für effiziente Gebäude durch KfW und BAFA. Das Förderprogramm ist bundesweit."}
    assert not contextual_review(topup_q, city, [topup_anchor, not_topup])["contextual_issuer_links"]
    with tempfile.TemporaryDirectory() as td:
        basepath = Path(td)
        db = basepath / "frozen.sqlite"
        manifest = basepath / "frozen.sqlite.manifest.json"
        manifest.write_text(json.dumps({"manifest_id": "snapshot-manifest-sha256:test"}), encoding="utf-8")
        con = sqlite3.connect(db)
        con.executescript("""
            CREATE TABLE chunks (chunk_id TEXT PRIMARY KEY, document_id TEXT, text TEXT, heading_context TEXT);
            CREATE TABLE documents_raw (document_id TEXT PRIMARY KEY, url_canonical TEXT);
            CREATE TABLE municipality_documents (document_id TEXT, municipality_id TEXT);
        """)
        con.execute("INSERT INTO documents_raw VALUES (?,?)", ("docA", "https://stadt.muenchen.de/fkg.pdf"))
        con.execute("INSERT INTO municipality_documents VALUES (?,?)", ("docA", city))
        con.execute("INSERT INTO chunks VALUES (?,?,?,?)", ("donor-from-db", "docA", municipal_preamble["evidence_text"], "Preambel"))
        con.commit(); con.close()
        reader = FrozenContextReader(db, manifest, "snapshot-manifest-sha256:test")
        try:
            linked = contextual_review(question, city, [anchor], reader=reader)
            assert linked["potential_context_recoveries"] == 1, linked
            donor = linked["contextual_issuer_links"][0]["donor"]
            assert donor["source_kind"] == "frozen_snapshot_chunk" and donor["chunk_id"] == "donor-from-db", donor
            assert donor["evidence_id"] is None and len(donor["text_sha256"]) == 64
        finally:
            reader.close()
        try:
            reader = FrozenContextReader(db, manifest, "snapshot-manifest-sha256:wrong")
        except ValueError:
            pass
        else:
            reader.close()
            raise AssertionError("Must fail closed on wrong snapshot")
    # V1.4.1 scope regression cases: do not confuse application period,
    # predecessor FES, and the active FKG issuer; preserve real exclusions.
    scoped = _scoped_document_negative
    reference = date(2026, 10, 15)
    assert scoped("balcony_pv", "Eine Verlängerung der Laufzeit des Antrags ist nicht möglich.", reference)[0] != "strong_conflict"
    assert scoped("retrofit", 'Das vorliegende Förderprogramm Klimaneutrale Gebäude (FKG) ersetzt das bisherige Förderprogramm Energieeinsparung (FES) der Landeshauptstadt München.', reference)[0] != "strong_conflict"
    assert scoped("balcony_pv", 'Die Antragsfrist für Stecker-Solar-Geräte endete 2023.', reference)[0] != "strong_conflict"
    assert scoped("balcony_pv", 'Stecker-Solar-Geräte (Balkonkraftwerke) sind von der Förderung ausgeschlossen.', reference)[0] == "strong_conflict"
    assert scoped("balcony_pv", 'Die Förderung für Balkonkraftwerke wurde zum 31.12.2024 eingestellt.', reference)[0] == "strong_conflict"
    assert scoped("retrofit", 'Das Förderprogramm Klimaneutrale Gebäude (FKG) wurde Ende 2024 eingestellt.', reference)[0] == "strong_conflict"
    assert scoped("retrofit", 'Das frühere Förderprogramm Energieeinsparung (FES) wurde eingestellt.', reference)[0] != "strong_conflict"
    assert scoped("retrofit", 'Im Rahmen der energetischen Sanierung wird auf die Förderung von Öl- und Gas-Heizungen verzichtet.', reference)[0] != "strong_conflict"
    # End-to-end same-document tests: synthetic false contradiction vs real.
    fake_admin = {**municipal_preamble, "chunk_id": "administrative", "evidence_text": (
        'Informationen für Stecker-Solar-Geräte: Die Laufzeit des Antrags kann nicht verlängert werden.')}
    res = contextual_review(question, city, [anchor, municipal_preamble, fake_admin])
    assert len(res['contextual_issuer_links']) == 1, res
    assert res['potential_context_recoveries'] == 1, res
    assert res['contextual_issuer_links'][0]['nonblocking_context_notes'], res
    predecessor = {**municipal_preamble, "chunk_id": "predecessor", "evidence_text": (
        'Das Förderprogramm Klimaneutrale Gebäude (FKG) ersetzt das bisherige Förderprogramm Energieeinsparung (FES) der Landeshauptstadt München.')}
    res = contextual_review(question, city, [anchor, municipal_preamble, predecessor])
    assert res['potential_context_recoveries'] == 1, res
    real_negative = {**municipal_preamble, "chunk_id": "current-negative", "evidence_text": (
        'Ab 2025 werden Stecker-Solar-Geräte (Balkonkraftwerke) nicht mehr gefördert.')}
    res = contextual_review(question, city, [anchor, municipal_preamble, real_negative])
    assert res['potential_context_recoveries'] == 0, res
    assert res['contextual_issuer_links'][0]['context_status'] == 'CONTRADICTORY_DOCUMENT_REQUIRES_REVIEW', res
    assert res['contextual_issuer_links'][0]['contradictory_chunks'][0]['trigger_excerpt'], res
    print("PASS evidence guard v1.4.1 document-context selftest: scope, administrative deadlines, successor program, real cessation, provenance")



def inspect_legacy_conflicts(argv: list[str]) -> None:
    """Explain existing V1.4 contradictions from exact frozen V7 chunk text.

    This is a read-only targeted lookup, not a 54-case retrieval rerun. It
    checks the same snapshot manifest and (doc ID, canonical URL, city) as
    contextual_review. New classifications are diagnostic, not policy verdicts.
    """
    parser = argparse.ArgumentParser(description="Inspect V1.4 old contradiction flags by their exact frozen chunk IDs")
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="NEW diagnostic JSON; refuse overwrite")
    args = parser.parse_args(argv)
    if args.out and args.out.exists():
        parser.error(f"Refuse to overwrite existing report: {args.out}")
    old = json.loads(args.audit.read_text(encoding="utf-8-sig"))
    expected = str(old.get("snapshot_id") or "")
    if not expected or old.get("context_mode") != "frozen_sqlite_same_doc":
        raise ValueError("An existing frozen V1.4 context report is required")
    reader = FrozenContextReader(args.snapshot, args.manifest, expected)
    findings = []
    try:
        for case in old.get("cases", []):
            question = case["question"]
            city = str(case["municipality_id"])
            topic, support, ref_date = classify(question)
            for link in case.get("contextual_issuer_links", []):
                doc_id, url = link["document_id"], link["source_url"]
                indexed = {d["chunk_id"]: d for d in reader.sibling_chunks(doc_id, url, city)}
                for conflict in link.get("contradictory_chunks", []):
                    key = conflict["chunk_id"]
                    donor = indexed.get(key)
                    if donor is None:
                        findings.append({
                            "question_id": case["question_id"], "document_id": doc_id,
                            "chunk_id": key, "status": "NOT_FOUND_IN_VERIFIED_FROZEN_DOCUMENT",
                        })
                        continue
                    content = donor["text"]
                    scoped, reason, trigger = _scoped_document_negative(topic, content, ref_date)
                    old_polarity = evidence_polarity(topic, content)
                    old_expiry = historic_expiry(content, ref_date)
                    old_trigger = bool(topic_strength(topic, content) >= 1 and
                                       (old_polarity in {"explicit_exclusion", "discontinued_program"} or old_expiry))
                    findings.append({
                        "question_id": case["question_id"], "question": question,
                        "municipality_id": city, "document_id": doc_id,
                        "source_url": url, "chunk_id": key, "topic": topic,
                        "old_v1_4_trigger_reproduced": old_trigger,
                        "old_v1_4_polarity": old_polarity,
                        "old_v1_4_historic_expiry_year": old_expiry,
                        "new_scoped_classification": scoped,
                        "new_scoped_reason": reason,
                        "trigger_excerpt": trigger,
                        "raw_excerpt": " ".join(content.split())[:1300],
                        "text_sha256": donor["text_sha256"],
                    })
    finally:
        reader.close()
    result = {
        "version": GUARD_VERSION,
        "original_report_version": old.get("version"),
        "snapshot_id": expected,
        "finding_count": len(findings),
        "findings": findings,
        "warning": "Scoped rules are diagnostic heuristics. Neither removal of an old warning nor an issuer link validates a policy on the reference date.",
    }
    print("OLD V1.4 CONTRADICTION FLAGS:", len(findings))
    for r in findings:
        print(f"\n{r['question_id']} {r['chunk_id']}: {r.get('new_scoped_classification', r.get('status'))}")
        if r.get("old_v1_4_trigger_reproduced") is not None:
            print("  Old condition confirmed:", r['old_v1_4_trigger_reproduced'],
                  "| old polarity:", r['old_v1_4_polarity'],
                  "| old expiry:", r['old_v1_4_historic_expiry_year'])
            print("  New reason:", r['new_scoped_reason'])
            print("  Full-chunk excerpt:", r['raw_excerpt'][:700])
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print("DIAGNOSTIC WRITTEN:", args.out)
    print("READ ONLY: no modifications to SQLite, raw retrieval or original reports")


def main(argv: list[str] | None = None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "inspect-conflicts":
        return inspect_legacy_conflicts(argv[1:])
    if argv and argv[0] == "context-case":
        return context_command(argv[1:], one_case=True)
    if argv and argv[0] == "context-audit":
        return context_command(argv[1:], one_case=False)
    if argv and argv[0] == "live":
        return live(argv[1:])
    if argv and argv[0] == "batch-dev":
        return batch_dev(argv[1:])
    if argv and argv[0] == "compare":
        return compare_runs(argv[1:])
    if argv and argv[0] == "rank-case":
        return rank_case(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("selftest")
    audit = sub.add_parser("audit")
    audit.add_argument("results", nargs="+", help="Existing development raw_results.jsonl files")
    audit.add_argument("--out", help="Optional NEW audit JSON path (never overwrites raw results)")
    args = parser.parse_args(argv)
    if args.action == "selftest":
        selftest()
        document_context_selftest()
    else:
        report = audit_records(args.results)
        print(f"GUARD: {report['version']}")
        print(f"COMPLETED UNIQUE QUESTIONS: {report['completed_unique_questions']}")
        print(f"PREVIOUS FAILURE RECORDS: {report['failure_records_ignored']}")
        print(f"RETRIEVED PASSAGES: {report['raw_passages']}")
        print(f"STRICT MATCH CANDIDATES: {report['retained_candidate_passages']}")
        print(f"ADDITIONAL WEAK/SECONDARY CANDIDATES FOR HUMAN REVIEW: {report['human_review_queue_passages']}")
        for city, values in report["cities"].items():
            print(f"CITY {city}: questions={values['questions']} retained={values['kept_passages']}/{values['raw_passages']} questions_with_candidates={values['questions_with_candidates']}")
        print("CAUTION: Candidate counts are not measured precision/recall or as-of policy accuracy.")
        if args.out:
            target = Path(args.out)
            if target.exists():
                raise SystemExit(f"Refuse to overwrite existing audit: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("AUDIT WRITTEN:", target)


if __name__ == "__main__":
    main()
