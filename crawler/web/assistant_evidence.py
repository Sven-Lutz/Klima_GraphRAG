"""Conservative topical whole-span assembly; never a semantic-entailment certification."""

import re
import unicodedata

from crawler.web.query_planning import content_terms
from crawler.web.sentence_spans import sentence_spans


class _Span:
    """Match-like view (group/start) on an exact sentence span of the source quote."""

    def __init__(self, text, start, end):
        self._text, self._start, self._end = text, start, end

    def group(self):
        return self._text[self._start : self._end]

    def start(self):
        return self._start


def topic_missing(question, text):
    if re.search(r"photovoltaik|\bpv\b", question, re.I) and not re.search(
        r"photovoltaik|\bpv\b", text, re.I
    ):
        return "PHOTOVOLTAIC_TOPIC_NOT_PRESENT"
    if re.search(r"ladesäul", question, re.I) and not re.search(r"ladesäul|ladepunkt", text, re.I):
        return "CHARGING_TOPIC_NOT_PRESENT"
    return None


def _topical_overlap(terms, text):
    """Question terms present exactly or as a compound prefix/suffix (>= 5 letters)."""
    present = content_terms(text)
    count = 0
    for term in terms:
        if term in present or (
            len(term) >= 5 and any(w.startswith(term) or w.endswith(term) for w in present)
        ):
            count += 1
    return count


def assemble(question, claims, names=(), activity_required=False):
    terms = content_terms(question, names)
    selected = []
    for claim in claims:
        anchors = []
        for anchor in claim["evidence"]:
            quote = anchor["quote"]
            spans = [
                _Span(quote, start, end)
                for start, end in sentence_spans(quote)
                if 25 <= end - start <= 450
            ]
            spans = [m for m in spans if not topic_missing(question, m.group())]
            # Headings, link texts and fragments are shown verbatim but never synthesised from.
            spans = [m for m in spans if is_statement(m.group())]
            if activity_required:
                spans = [
                    m
                    for m in spans
                    if re.search(
                        r"entwickel|betreib|durchführ|erricht|untersuch|erstellt|beauftragt|forsch|arbeitet|\bplant\b|förder",
                        m.group(),
                        re.I,
                    )
                ]
            spans.sort(key=lambda m: (-_topical_overlap(terms, m.group()), m.start()))
            best = next((m for m in spans if _topical_overlap(terms, m.group())), None)
            if best is None:
                continue
            text = best.group().strip()
            offset = quote.index(text)
            anchors.append(
                {
                    **anchor,
                    "quote": text,
                    "offset_start": anchor.get("offset_start", 0) + offset,
                    "offset_end": anchor.get("offset_start", 0) + offset + len(text),
                }
            )
        if anchors:
            selected.append({**claim, "evidence": anchors})
    return selected


def verify_claim_topics(question, claims):
    for claim in claims:
        for anchor in claim["evidence"]:
            quote = anchor["quote"]
            if topic_missing(question, quote):
                raise ValueError("Claim citation does not carry the requested topic")
            if re.search(r"\b(?:nicht|kein\w*|ohne)\b", claim["text"], re.I) and not re.search(
                r"\b(?:nicht|kein\w*|ohne)\b", quote, re.I
            ):
                raise ValueError("Negative factual claim lacks explicit negative source evidence")


# Status/completion vocabulary: a generated claim may use it only when its cited passage does.
_STRONG_STATUS = {
    "COMPLETED": r"abgeschlossen|fertig\w*stell|fertig\b|vollendet",
    "ADOPTED": r"beschlossen|verabschiedet|genehmigt|in kraft",
    "IMPLEMENTED": r"umgesetzt|realisiert|in betrieb|errichtet|installiert",
    "COMMISSIONED": r"beauftragt|vergeben",
}


def modal_strengthening(claim):
    """Return the status classes a generated claim asserts without support in its evidence."""
    quotes = " ".join(e.get("quote", "") for e in claim.get("evidence", []))
    unsupported = []
    for name, pattern in _STRONG_STATUS.items():
        if re.search(pattern, claim.get("text", ""), re.I) and not re.search(pattern, quotes, re.I):
            unsupported.append(name)
    return unsupported


# Request/place words that legitimately appear in a question and an answer without being a
# claim about the source (generic request verbs, administrative nouns, time adverbs).
_QUESTION_FILLER = frozenset(
    "welche welcher welches gibt vergleiche vergleich konkrete konkreten verfolgt verfolgen "
    "macht machen stand bisher bereits stadt gemeinde markt kommune kommunen bayerischen "
    "bayerische bayern entwickelt entwicklung gesetzt belegt belegen offiziellen offizielle "
    "angaben dokumente nachweislich jahre zunehmende quelle quellen dokument informationen "
    "information beschreibe berichtet".split()
)


def _terms(text):
    return set(re.findall(r"[a-zäöüß]{5,}", unicodedata.normalize("NFKC", text).casefold()))


def _covered(term, present):
    """Exact or compound-tolerant (shared affix of at least six letters) presence."""
    for word in present:
        short, long_ = (term, word) if len(term) <= len(word) else (word, term)
        if short == long_ or (
            len(short) >= 6 and (long_.startswith(short) or long_.endswith(short))
        ):
            return True
    return False


def injected_question_terms(question, text, quote, names=()):
    """Question terms restated in a claim although its cited span does not contain them.

    A claim such as "Die Wärmeplanung hat … 68,35 % erzielt" citing a sentence about a
    lighting retrofit passes span and number checks; the topic was copied from the question,
    not from the source. Municipality names are exempt because attribution is carried by
    the evidence provenance. This is a lexical guard, not an entailment test.
    """
    omitted = _QUESTION_FILLER | {t for name in names for t in _terms(name)}
    asked = {t for t in _terms(question) - omitted}
    source = _terms(quote)
    # Only capitalised words (German nouns): modifiers such as "kommunale" restate the domain
    # rather than add a topic, and are left to human review.
    nouns = {
        w.casefold()
        for w in re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{4,}", unicodedata.normalize("NFKC", text))
    }
    return sorted(t for t in nouns - omitted if _covered(t, asked) and not _covered(t, source))


def verify_question_terms(question, claims, names=()):
    """Reject generated claims whose topic noun was copied from the question, not the span."""
    for claim in claims:
        for anchor in claim["evidence"]:
            if injected_question_terms(question, claim["text"], anchor["quote"], names):
                raise ValueError("Question term not supported by the cited span")


# Approximation markers bound to a number ("rund 8.000", "etwa 30 %", "bis zu 5 MW").
_APPROX = re.compile(
    r"\b(rund|etwa|ungefähr|ca\.|circa|knapp|annähernd|nahezu|fast|über|mehr als|weniger als|"
    r"bis zu|mindestens|höchstens)\s+(\d[\d.,]*)",
    re.I,
)


def lost_approximations(text, quote):
    """Numbers that carry an approximation marker in the span but appear bare in the claim."""
    lost = []
    for marker, number in _APPROX.findall(quote):
        if number in text and not re.search(
            r"(?:rund|etwa|ungefähr|ca\.|circa|knapp|annähernd|nahezu|fast|über|mehr als|"
            r"weniger als|bis zu|mindestens|höchstens)\s+" + re.escape(number),
            text,
            re.I,
        ):
            lost.append(f"{marker} {number}")
    return lost


def verify_approximations(claims):
    for claim in claims:
        for anchor in claim["evidence"]:
            if lost_approximations(claim["text"], anchor["quote"]):
                raise ValueError("Uncertainty qualifier lost: approximate number stated as exact")


def is_statement(text):
    """A complete statement: terminal punctuation and at least six words (not a heading/link)."""
    stripped = text.strip()
    return bool(re.search(r"[.!?…]$", stripped)) and len(stripped.split()) >= 6
