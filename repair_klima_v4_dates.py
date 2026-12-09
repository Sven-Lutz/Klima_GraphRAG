"""Repair V4's strict same-document enactment-date anchor without modifying any databases.

Usage from project root (.venv312 active):
    python repair_klima_v4_dates.py --check
    python repair_klima_v4_dates.py --apply
    python repair_klima_v4_dates.py --audit
    python repair_klima_v4_dates.py --undo

Assumptions: the previous V4 bridge was successfully installed. Patches only
crawler/core/answer_generation.py. The current V4 adapter already reads exact
same-document SQLite date chunks, so its search path does not need replacement.
"""
from __future__ import annotations

import argparse
import ast
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path.cwd().resolve()
TARGET = ROOT / 'crawler/core/answer_generation.py'
BACKUP = TARGET.with_name(TARGET.name + '.before_v4_date_repair.bak')
REPAIR_MARKER = 'KLIMA_V4_DATE_ANCHOR_REPAIR_20261108'
OLD_START = 'def _policy_document_rule_effective_date(source_text: str) -> tuple[str, bool] | None:\n'
OLD_END = '\ndef _policy_source_claim_candidates(\n'

# Uses the existing _policy_quote_date() parser for the date itself. A general
# "the 2026 guidelines" title or file URL is NOT an enactment date.
NEW_FN = '''# KLIMA_V4_DATE_ANCHOR_REPAIR_20261108
# This recognizer is deliberately source-local. Callers require the same
# document id, exact source URL and original SQLite provenance.
def _policy_document_rule_effective_date(source_text: str) -> tuple[str, bool] | None:
    """Recognize explicit enactment of this municipal rule in source text.

    Distinguish enactment from expiration, document publication, unrelated
    laws and example dates. Ambiguous competing enactment dates abstain.
    """
    source = ' '.join(source_text.split())
    # Only a complete, unambiguous numeric or German/English day-month-year
    # is eligible. A bare year is never a policy start date.
    day_month_year = (r'(?:\\d{1,2}\\.\\s*(?:Januar|Februar|März|Maerz|April|Mai|Juni|'
                      r'Juli|August|September|Oktober|November|Dezember|January|'
                      r'February|March|May|June|July|October|December)\\s+20\\d{2}'
                      r'|\\d{1,2}\\.\\s*\\d{1,2}\\.\\s*20\\d{2}'
                      r'|20\\d{2}-\\d{2}-\\d{2})')
    starts = []
    # Strongest form: explicit statement about THIS regulation.
    named = (r'\\b(?:diese|die|der|vorliegende|vorliegender|aktuelle)\\s+'
             r'(?:(?:städtische|kommunale|geänderte|neue)\\s+)?'
             r'(?:förder|foerder)?(?:richtlinie|satzung|regelung)\\b'
             r'[^.!?]{0,55}?\\b(?:tritt|gilt)\\s+(?:am|ab|vom|zum)\\s+'
             r'(' + day_month_year + r')')
    for match in re.finditer(named, source, re.I):
        # "gilt am" or "vom" alone may be a publication reference; require
        # enactment semantics in the nearby text.
        clause = source[match.start():match.end() + 45]
        if (re.search(r'\\btritt\\b', clause, re.I) and
                re.search(r'\\bin\\s+Kraft\\b', clause, re.I)) or re.search(
                    r'\\bgilt\\s+ab\\b', clause, re.I):
            starts.append(match.group(1))
    # For some PDF extractions the heading/subject is separated from the date
    # clause. Accept only "tritt <DATE> in Kraft" with an immediately preceding
    # "Richtlinie/Satzung" or "Inkrafttreten" label, not a quoted external law.
    enact = (r'\\btritt\\s+(?:am|ab|zum)\\s+(' + day_month_year
             + r')\\s+in\\s+Kraft\\b')
    for match in re.finditer(enact, source, re.I):
        before = source[max(0, match.start() - 200):match.start()]
        short = before.split('.')[-1]
        has_policy_anchor = bool(re.search(
            r'\\b(?:förder|foerder)?(?:richtlinie|satzung|regelung)\\b'
            r'|\\bInkrafttreten\\b', short, re.I))
        external_law = bool(re.search(
            r'\\b(?:gesetz|verordnung|EEG|BGB|BayBO)\\b', short[-100:], re.I))
        if has_policy_anchor and not external_law:
            starts.append(match.group(1))
    precise_dates = set()
    for token in starts:
        parsed = _policy_quote_date(token)
        if parsed is not None and parsed[1]:
            precise_dates.add(parsed)
    return next(iter(precise_dates)) if len(precise_dates) == 1 else None

'''


def patch(source: str) -> str:
    if REPAIR_MARKER in source:
        raise RuntimeError('This repair is already installed; do not install twice')
    if 'KLIMA_POLICY_V4_BRIDGE_20261108' not in source:
        raise RuntimeError('Original V4 bridge is missing; refusing to modify source')
    if source.count(OLD_START) != 1 or source.count(OLD_END) != 1:
        raise RuntimeError('Unexpected resolver layout; refusing to modify source')
    left = source.index(OLD_START)
    right = source.index(OLD_END, left)
    original = source[left:right]
    if 'def _policy_document_rule_effective_date(' not in original or 'return next(iter(dates))' not in original:
        raise RuntimeError('Rule-date function has been edited; refusing to overwrite')
    result = source[:left] + NEW_FN + source[right:]
    ast.parse(result)
    return result


def read_patch():
    if not TARGET.is_file():
        raise RuntimeError('Run from Klima_GraphRAG project root; answer_generation.py not found')
    if BACKUP.exists():
        raise RuntimeError('Backup already exists; inspect before attempting another repair')
    raw = TARGET.read_bytes()
    crlf = b'\r\n' in raw
    current = raw.decode('utf-8').replace('\r\n', '\n')
    updated = patch(current)
    encoded = updated.replace('\n', '\r\n').encode('utf-8') if crlf else updated.encode('utf-8')
    return raw, encoded


def install():
    before, after = read_patch()
    BACKUP.write_bytes(before)
    try:
        TARGET.write_bytes(after)
        ast.parse(TARGET.read_text(encoding='utf-8'))
    except Exception:
        TARGET.write_bytes(before)
        BACKUP.unlink(missing_ok=True)
        raise
    print('PATCHED:', TARGET.relative_to(ROOT))
    print('BACKUP:', BACKUP.relative_to(ROOT))
    print('No SQLite database, index, cache, vector or benchmark modified.')


def undo():
    if not BACKUP.is_file():
        raise RuntimeError('No matching backup exists; nothing restored')
    if REPAIR_MARKER not in TARGET.read_text(encoding='utf-8'):
        raise RuntimeError('Target no longer contains this repair; refusing to overwrite later changes')
    TARGET.write_bytes(BACKUP.read_bytes())
    BACKUP.unlink()
    print('RESTORED:', TARGET.relative_to(ROOT))


def audit(json_path: Path):
    import json
    from crawler.core.answer_generation import (_policy_document_rule_effective_date,
                                                _policy_source_claim_candidates,
                                                _policy_quote_mentions_target)
    from crawler.core.question_intent import extract_question_intent
    from crawler.core.answer_context import build_answer_context, EvidenceBudget, POLICY_CLASSIFICATION_PROMPT_VERSION_V9
    from crawler.core.retrieval import RetrievalRequest, RetrievalMode
    from klima_v4_evidence_adapter import V4EvidenceRetriever

    evidence_path = (ROOT / json_path).resolve()
    payload = json.loads(evidence_path.read_text(encoding='utf-8'))
    intent = extract_question_intent(payload['query'])
    v4 = V4EvidenceRetriever(evidence_path, ROOT, municipality_name=intent.municipality_name)
    rr = RetrievalRequest(query=payload['query'], manifest_path=str(evidence_path), mode=RetrievalMode.LEXICAL,
                          top_k=16, municipality_ids=(payload['municipality_id'],))
    retrieval = v4.retrieve(rr)
    ctx = build_answer_context(retrieval, budget=EvidenceBudget(max_items=16,max_characters=48000),
                               prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V9)
    print('QUESTION:', payload['query'])
    print('VERIFIED SOURCE ITEMS:', len(retrieval.items))
    anchors = [r for r in retrieval.items if r.retrieval_traces[0].method == 'v4_document_date']
    print('DATE ANCHOR ITEMS:', len(anchors))
    for a in anchors:
        print('  DATE:', _policy_document_rule_effective_date(a.evidence_text),
              '| Source:', a.document.source_url, '| Chunk:', a.chunk_id)
    claims, overflow = _policy_source_claim_candidates(payload['query'], payload['municipality_id'],ctx,retrieval)
    print('SOURCE CLAIM CANDIDATES:', len(claims), '| Overflow:', overflow)
    for c in claims[:12]:
        print(' ',c['status'],c['issuer'],c['citation'],c['quote'][:155])
    if not anchors:
        print('WARNING: No separate verified date chunk was found in the original SQLite source.')
        print('The PDF-repair cache is not automatically counted as indexed, cited evidence.')
        print('Do NOT infer a dated Yes answer from an unverified JSON date hint.')
    elif not claims:
        print('WARNING: No locally scannable policy claim; model extraction must provide an exact source quote.')
    else:
        print('AUDIT OK: source candidates and date context available for the existing resolver.')
    print('AUDIT COMPLETE: no generation, no database changes.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check', action='store_true')
    g.add_argument('--apply', action='store_true')
    g.add_argument('--audit', action='store_true')
    g.add_argument('--undo', action='store_true')
    p.add_argument('--evidence', type=Path, default=Path('evaluation/regensburg_pv_evidence_v4.json'))
    a = p.parse_args()
    try:
        if a.check:
            read_patch()
            print('CHECK OK: exact V4 resolver source found; proposed repair parses correctly; no files changed.')
        elif a.apply:
            install()
        elif a.undo:
            undo()
        else:
            audit(a.evidence)
    except Exception as e:
        print('STOP:',type(e).__name__ + ':',e,file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
