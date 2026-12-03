"""German-aware sentence spans over exact source text (offsets are preserved, nothing rewritten).

The earlier splitter ``[^.!?]+[.!?]`` cut at every period, so "rund 8.000 Einwohner",
"vom 26. Mai 2009", "Hauptrouten 1. Ordnung" and "bspw." produced truncated quotations
("… für die rund 8.") that the generator then restated as complete facts. A period ends a
sentence here only when it is followed by whitespace (or the end of the text) and is not
part of a number, an ordinal (one or two digits, e.g. dates), a single-letter initial or a
common abbreviation. This is a segmentation rule, not a relevance or support judgement.
"""

import re

ABBREVIATIONS = frozenset(
    "abs bspw bzw ca dr evtl ggf gem hr inkl insb jh max min mio mrd nr prof rd str tel "
    "usw vgl vs zb zzgl zt ua uvm dh etc sog bzgl ehem einschl lt ff st ca".split()
)
_BOUNDARY = re.compile(r"[.!?]+(?=\s|$)|\n{2,}")


def _is_sentence_end(text: str, end: int) -> bool:
    """``end`` is the index just after the terminal punctuation run."""
    if text[end - 1] in "!?":
        return True
    before = text[: end - 1]
    token = re.search(r"([\w.]+)$", before)
    if not token:
        return True
    word = token.group(1)
    bare = word.replace(".", "").casefold()
    if re.fullmatch(r"\d{1,2}", word):  # ordinal / day of month: "26. Mai", "1. Ordnung"
        following = text[end:].lstrip()
        return not following or not (following[0].isalnum())
    if bare in ABBREVIATIONS or (len(bare) == 1 and bare.isalpha()):
        return False
    if "." in word and re.fullmatch(r"(?:[a-zäöü]\.)+[a-zäöü]", word, re.I):  # "z.B", "u.a"
        return False
    return True


def sentence_spans(text: str):
    """Yield ``(start, end)`` offsets of sentences in ``text`` (whitespace-trimmed)."""
    start = 0
    for match in _BOUNDARY.finditer(text):
        end = match.end()
        if not match.group().startswith("\n") and not _is_sentence_end(text, end):
            continue
        segment_end = end if not match.group().startswith("\n") else match.start()
        yield from _trimmed(text, start, segment_end)
        start = end
    yield from _trimmed(text, start, len(text))


def _trimmed(text: str, start: int, end: int):
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if end > start:
        yield start, end


def sentences_of(text: str):
    """Sentence strings in order; convenience wrapper over :func:`sentence_spans`."""
    return [text[s:e] for s, e in sentence_spans(text)]
