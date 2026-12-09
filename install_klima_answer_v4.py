"""Install a narrowly scoped V4->canonical answer bridge with reversible backups.

Run in project root (not from the ZIP): python install_klima_answer_v4.py --apply
Patches ONLY three source files; two new standalone modules ship beside it.
Original PDF-V2, V3, embedding, and lexical databases are never modified.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path.cwd().resolve()
HASHES = {
 'crawler/core/answer_generation.py': 'eeab6cdbda8a2579b11f04f031663f1c97102ca0360c59a1da65d8deb923e6a4',
 'crawler/core/question_intent.py': '71821149f7a6c7f614792ec1f015fa3dd5dbbf2c222657604490180d7f7298e9',
 'crawler/core/retrieval_query_expansion.py': '731ab340efb0646e3384d55134f373738e66716060be0c761b139b8ea1c7a220',
}
MARKER = 'KLIMA_POLICY_V4_BRIDGE_20261108'


def require_once(s, old, new, note):
    if s.count(old) != 1:
        raise RuntimeError(f'Unexpected {note} layout; no changes made')
    return s.replace(old, new, 1)


def patch_generation(s):
    old = "    reason: str = ''\n\n    def answer_text(self) -> str:"
    new = "    reason: str = ''\n    date_citation: str = ''\n\n    def answer_text(self) -> str:"
    s = require_once(s, old, new, 'PolicyClaimDecision')
    old = "        return f'{self.verdict}: {statement} as of {self.effective_date} [{self.citation}]'"
    new = ("        date_ref = (f' [{self.date_citation}]' if self.date_citation "
           "and self.date_citation != self.citation else '')\n"
           "        return f'{self.verdict}: {statement} effective {self.effective_date} [{self.citation}]{date_ref}'")
    s = require_once(s, old, new, 'claim answer renderer')
    helper = '''# KLIMA_POLICY_V4_BRIDGE_20261108: same-document rule-date evidence only.
def _policy_v4_same_document_rule_date(item, context, retrieval):
    """A date is usable only from another SELECTED, cited chunk of the SAME rule.

    This never transfers utility dates to municipal claims, never uses JSON date
    metadata as truth, and refuses contradictory enactment dates.
    """
    by_id = {e.evidence_id: e for e in retrieval.items}
    dates = set()
    labels = {}
    for citation, eid in zip(context.citations.citations,
                             context.selected_evidence_ids, strict=True):
        candidate = by_id.get(eid)
        if candidate is None or candidate.source_type != 'chunk':
            continue
        if (candidate.document.document_id != item.document.document_id or
                candidate.document.source_url != item.document.source_url or
                candidate.database_snapshot_id != item.database_snapshot_id):
            continue
        parsed = _policy_document_rule_effective_date(candidate.evidence_text)
        if parsed is not None:
            dates.add(parsed)
            labels[parsed] = citation.label
    if len(dates) != 1:
        return None
    selected = next(iter(dates))
    return selected, labels[selected]


def _policy_v4_generic_pv_subtype_exclusion(quote: str, family: str) -> bool:
    """A ban on balcony/free-field PV is not a ban on *all* photovoltaics."""
    return family == 'photovoltaics_general' and bool(re.search(
        r'\\b(?:freifl[aä]chen|balkonkraftwerk|steckersolar|steckerfertig|'
        r'gebrauchte|bereits\\s+installierte)\\w*', quote, re.I,
    ))


'''
    s = require_once(s, 'def resolve_municipal_policy_claims(\n', helper+'def resolve_municipal_policy_claims(\n', 'resolver insertion')
    old = "            else:\n                status = 'ACTIVE'\n                signals = pos\n            # For multiple status changes"
    new = ("            else:\n                status = 'ACTIVE'\n                signals = pos\n"
           "            if status in ('ENDED', 'EXCLUDED') and _policy_v4_generic_pv_subtype_exclusion(sentence, intent.policy_family):\n"
           "                continue\n            # For multiple status changes")
    s = require_once(s, old, new, 'source-claim scan')
    old = "        if not _policy_status_supported(quote, intent.policy_family, status):\n            uncertain = True\n            continue\n        if _policy_effective_date_explicit(quote):"
    new = ("        if not _policy_status_supported(quote, intent.policy_family, status):\n"
           "            uncertain = True\n            continue\n"
           "        if status in ('ENDED', 'EXCLUDED') and _policy_v4_generic_pv_subtype_exclusion(quote, intent.policy_family):\n"
           "            continue\n"
           "        date_citation = label\n"
           "        if _policy_effective_date_explicit(quote):")
    s = require_once(s, old, new, 'claim validation')
    old = "            source_date = _policy_source_local_active_date(\n                item.evidence_text, quote, intent.policy_family,\n            )\n        elif status == 'EXCLUDED':"
    new = ("            source_date = _policy_source_local_active_date(\n"
           "                item.evidence_text, quote, intent.policy_family,\n"
           "            )\n"
           "            if source_date is None:\n"
           "                same_doc = _policy_v4_same_document_rule_date(item, context, retrieval)\n"
           "                if same_doc is not None:\n"
           "                    source_date, date_citation = same_doc\n"
           "        elif status == 'EXCLUDED':")
    s = require_once(s, old, new, 'active document-level date')
    old = "            source_date = _policy_document_rule_effective_date(item.evidence_text)\n        else:\n            source_date = None"
    new = ("            source_date = _policy_document_rule_effective_date(item.evidence_text)\n"
           "            if source_date is None:\n"
           "                same_doc = _policy_v4_same_document_rule_date(item, context, retrieval)\n"
           "                if same_doc is not None:\n"
           "                    source_date, date_citation = same_doc\n"
           "        else:\n            source_date = None")
    s = require_once(s, old, new, 'excluded document-level date')
    old = "        valid.append((effective, precise, status, label, quote))"
    new = "        valid.append((effective, precise, status, label, quote, date_citation))"
    s = require_once(s, old, new, 'validated claim tuple')
    old = "    effective, precise, status, label, quote = winners[0]"
    new = "    effective, precise, status, label, quote, date_citation = winners[0]"
    s = require_once(s, old, new, 'winner tuple')
    s = require_once(s, "        return PolicyClaimDecision('YES', label, effective, status)",
                     "        return PolicyClaimDecision('YES', label, effective, status, date_citation=date_citation)", 'YES result')
    s = require_once(s, "    return PolicyClaimDecision('NO', label, effective, status)",
                     "    return PolicyClaimDecision('NO', label, effective, status, date_citation=date_citation)", 'NO result')
    return s


def patch_intent(s):
    s = require_once(s, '    "regensburg": "09362000",',
        '    "regensburg": "09362000",\n    "aschaffenburg": "09661000",\n    "schweinfurt": "09662000",',
        'city-name AGS lookup')
    s = require_once(s, '    "09362000": "Regensburg",',
        '    "09362000": "Regensburg",\n    "09661000": "Aschaffenburg",\n    "09662000": "Schweinfurt",',
        'AGS canonical city names')
    append = '''\n# KLIMA_POLICY_V4_BRIDGE_20261108: general PV is broader than rooftop or balcony PV.
_klima_pv_previous_extract = extract_question_intent

def extract_question_intent(question: str) -> QuestionIntent:
    intent = _klima_pv_previous_extract(question)
    if intent.policy_family is not None:
        return intent
    q = str(question).casefold()
    if re.search(r'\\b(?:photovoltaik\\w*|pv[- ]?anlagen?|pv|solarstrom)\\b', q):
        return _klima_intent_replace(intent, policy_family='photovoltaics_general')
    return intent
'''
    if 'KLIMA_GENERAL_POLICY_FAMILY_COVERAGE_V1_END' not in s:
        raise RuntimeError('General policy intent coverage expected but not found')
    return s + append


def patch_terms(s):
    insert = '''    # KLIMA_POLICY_V4_BRIDGE_20261108: an intentionally broad PV family.
    "photovoltaics_general": (
        "Photovoltaik", "Photovoltaikanlage", "Photovoltaikanlagen",
        "PV-Anlage", "Solarstrom", "PV-Förderung",
    ),
'''
    return require_once(s, '_POLICY_TERMS: dict[str, tuple[str, ...]] = {\n',
                        '_POLICY_TERMS: dict[str, tuple[str, ...]] = {\n'+insert, 'policy terms')


def planned():
    paths = {}
    for relative, digest in HASHES.items():
        path = ROOT / relative
        if not path.is_file():
            raise RuntimeError(f'Missing required code file: {relative}')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            if MARKER in raw.decode('utf-8', errors='replace'):
                raise RuntimeError(f'Already installed: {relative} (do not install twice)')
            raise RuntimeError(f'Local {relative} differs from uploaded copy; refusing to overwrite')
        crlf = b'\r\n' in raw
        s = raw.decode('utf-8').replace('\r\n', '\n')
        if relative.endswith('answer_generation.py'):
            revised = patch_generation(s)
        elif relative.endswith('question_intent.py'):
            revised = patch_intent(s)
        else:
            revised = patch_terms(s)
        ast.parse(revised)
        encoded = revised.replace('\n', '\r\n').encode('utf-8') if crlf else revised.encode('utf-8')
        paths[path] = encoded
    for name in ('klima_v4_evidence_adapter.py', 'klima_answer_v4.py'):
        target = ROOT / name
        if not target.is_file():
            raise RuntimeError(f'Missing new script from ZIP: {name}')
        code = target.read_text(encoding='utf-8')
        ast.parse(code)
    return paths


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true')
    group.add_argument('--apply', action='store_true')
    group.add_argument('--undo', action='store_true')
    args = parser.parse_args()
    if args.undo:
        for relative in HASHES:
            target = ROOT / relative
            bak = target.with_name(target.name + '.before_klima_v4.bak')
            if not bak.is_file():
                raise SystemExit(f'Missing backup: {bak}; no restoration attempted')
        for relative in HASHES:
            target = ROOT / relative
            bak = target.with_name(target.name + '.before_klima_v4.bak')
            shutil.copy2(bak, target)
            print('RESTORED:', relative)
        print('New V4 standalone scripts were left in place; original source modules restored.')
        return
    plan = planned()  # fail closed BEFORE writing anything
    for target in plan:
        backup = target.with_name(target.name + '.before_klima_v4.bak')
        if backup.exists():
            raise SystemExit(f'Backup already exists, aborting: {backup}')
    if args.check:
        print('CHECK OK: 3 source files match uploaded copies; syntax patches validated.')
        print('No source databases or code files changed.')
        return
    for target in plan:
        backup = target.with_name(target.name + '.before_klima_v4.bak')
        shutil.copy2(target, backup)
        target.write_bytes(plan[target])
        print('PATCHED:', target.relative_to(ROOT), '| BACKUP:', backup.name)
    print('NEW SCRIPTS VERIFIED: klima_v4_evidence_adapter.py, klima_answer_v4.py')
    print('INSTALL COMPLETE. Original databases and saved embeddings remain untouched.')


if __name__ == '__main__':
    run()
