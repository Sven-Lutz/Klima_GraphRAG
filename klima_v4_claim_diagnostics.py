"""Show why the EXISTING V4 municipal claim resolver abstains, without patching it.

Run from Klima_GraphRAG root with your .venv312 active:
    python klima_v4_claim_diagnostics.py --evidence evaluation\regensburg_pv_evidence_v4.json --model llama3.1:8b

Makes the same answer-generation request to Ollama and prints a conservative
branch-by-branch trace for each proposed/scanned claim. Does NOT relax the
actual decision rule or modify source databases, code, indexes, or embeddings.
Original answer-run JSONL will still be appended by your existing CLI.
"""
from __future__ import annotations

import argparse
import json
import runpy
import sys
from datetime import date
from pathlib import Path

import crawler.core.answer_generation as engine
from crawler.core.question_intent import extract_question_intent


def _trace_candidate(claim, *, origin, label_items, intent, municipality_id, context, retrieval, as_of):
    if not isinstance(claim, dict):
        return 'UNCERTAIN: claim is not a JSON object'
    label, quote = claim.get('citation'), claim.get('quote')
    status, issuer, model_date = claim.get('status'), claim.get('issuer'), claim.get('effective_date')
    if not all(isinstance(v, str) for v in (label, quote, status, issuer, model_date)):
        return 'UNCERTAIN: required fields must all be strings'
    item = label_items.get(label)
    if item is None:
        return 'UNCERTAIN: citation label is absent from selected evidence'
    if municipality_id not in item.document.municipality_ids:
        return 'UNCERTAIN: cited source belongs to a different municipality'
    if not engine._policy_official_host(item.document.source_url, intent.municipality_name):
        return 'SKIP: source is not the municipality official host'
    if issuer != 'MUNICIPALITY':
        if origin == 'SCAN' and issuer == 'UNKNOWN':
            return 'UNRESOLVED: municipality-site claim has unknown issuer'
        return 'SKIP: claim issuer is not MUNICIPALITY'
    if (len(quote) < 30 or len(quote.split()) < 5
            or engine._normalized_quote(quote) not in engine._normalized_quote(item.evidence_text)):
        return 'UNCERTAIN: quote is too short or not verbatim in cited original chunk'
    if not engine._policy_quote_mentions_target(quote, intent.policy_family):
        return 'SKIP: claim does not mention the requested policy family'
    if status == 'PLANNED':
        return 'SKIP: planned policy is not a current grant'
    if status not in ('ENDED', 'EXCLUDED', 'ACTIVE'):
        return 'UNCERTAIN: unsupported status'
    if not engine._policy_status_supported(quote, intent.policy_family, status):
        return 'UNCERTAIN: quoted text does not support declared status for this policy'
    if status in ('ENDED', 'EXCLUDED') and engine._policy_v4_generic_pv_subtype_exclusion(quote, intent.policy_family):
        return 'SKIP: exclusion applies to PV subtype, not all photovoltaics'
    date_citation = label
    if engine._policy_effective_date_explicit(quote):
        source_date = engine._policy_quote_date(quote)
        date_type = 'quote'
    elif status == 'ACTIVE':
        source_date = engine._policy_source_local_active_date(item.evidence_text, quote, intent.policy_family)
        date_type = 'nearby source sentence'
        if source_date is None:
            same_doc = engine._policy_v4_same_document_rule_date(item, context, retrieval)
            if same_doc is not None:
                source_date, date_citation = same_doc
                date_type = 'same-document guideline'
    elif status == 'EXCLUDED':
        source_date = engine._policy_document_rule_effective_date(item.evidence_text)
        date_type = 'guideline enactment in passage'
        if source_date is None:
            same_doc = engine._policy_v4_same_document_rule_date(item, context, retrieval)
            if same_doc is not None:
                source_date, date_citation = same_doc
                date_type = 'same-document guideline'
    else:
        source_date = None
        date_type = 'no supported ENDED anchor'
    if source_date is None:
        return 'UNRESOLVED: otherwise relevant claim has no verified effective date (' + date_type + ')'
    effective, precise = source_date
    if model_date and model_date != effective:
        return 'UNCERTAIN: model-supplied date ' + repr(model_date) + ' conflicts with verified ' + repr(effective)
    if date.fromisoformat(effective) > as_of:
        return 'SKIP: verified event is dated in the future'
    if not precise and effective[:4] == str(as_of.year):
        return 'UNCERTAIN: only a year is known within the queried year'
    return 'VALID: ' + status + ' effective ' + effective + ' via ' + date_type + ' [' + date_citation + ']'


def _trace(extracted_text, question, municipality_id, context, retrieval):
    print('\n===== V4 CLAIM-RESOLVER DIAGNOSTIC =====', flush=True)
    try:
        payload = json.loads(extracted_text)
    except Exception as exc:
        print('MODEL OUTPUT: cannot parse JSON:', str(exc), flush=True)
        return
    proposed = payload.get('claims', []) if isinstance(payload, dict) else []
    if not isinstance(proposed, list):
        print('MODEL OUTPUT: claims is not a list', flush=True)
        return
    intent = extract_question_intent(question)
    label_items = {
        citation.label: next((item for item in retrieval.items if item.evidence_id == eid), None)
        for citation, eid in zip(context.citations.citations, context.selected_evidence_ids, strict=True)
    }
    scanned, overflow = engine._policy_source_claim_candidates(question, municipality_id, context, retrieval)
    print('MODEL CLAIMS:', len(proposed), '| SOURCE-SCAN CLAIMS:', len(scanned), '| SCAN OVERFLOW:', overflow, flush=True)
    seen = set()
    totals = {}
    for origin, claims in (('MODEL', proposed), ('SCAN', scanned)):
        for i, claim in enumerate(claims, 1):
            if isinstance(claim, dict):
                key = (claim.get('citation'), engine._normalized_quote(claim.get('quote', ''))
                       if isinstance(claim.get('quote'), str) else None, claim.get('status'))
                if origin == 'SCAN' and key in seen:
                    continue
                seen.add(key)
            try:
                outcome = _trace_candidate(claim, origin=origin, label_items=label_items,
                                           intent=intent, municipality_id=municipality_id,
                                           context=context, retrieval=retrieval, as_of=date.today())
            except Exception as exc:
                outcome = 'TRACE ERROR: ' + type(exc).__name__ + ': ' + str(exc)
            category = outcome.partition(':')[0]
            totals[category] = totals.get(category, 0) + 1
            if origin == 'MODEL' or category in ('UNCERTAIN', 'UNRESOLVED', 'VALID'):
                info = ''
                if isinstance(claim, dict):
                    info = ' '.join(str(claim.get(k, '')) for k in ('citation', 'status', 'issuer'))
                    info += ' | quote=' + repr(str(claim.get('quote', ''))[:125])
                print(f'{origin} {i}: {outcome}\n  {info}', flush=True)
    print('DIAGNOSTIC COUNTS:', totals, flush=True)
    print('===== END DIAGNOSTIC =====\n', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True)
    parser.add_argument('--model', default='llama3.1:8b')
    parser.add_argument('--timeout', default='240')
    parser.add_argument('--output', default='evaluation/regensburg_pv_answer_diagnostic.json')
    args = parser.parse_args()
    saved = engine.resolve_municipal_policy_claims
    def traced(extracted_text, question, municipality_id, context, retrieval, **kwargs):
        _trace(extracted_text, question, municipality_id, context, retrieval)
        result = saved(extracted_text, question, municipality_id, context, retrieval, **kwargs)
        print('ACTUAL UNMODIFIED RESOLVER:', result.verdict, '|', result.reason, flush=True)
        return result
    engine.resolve_municipal_policy_claims = traced
    try:
        script = Path(__file__).with_name('klima_answer_v4.py')
        if not script.is_file():
            raise SystemExit('klima_answer_v4.py must be in the same project folder as this script')
        sys.argv = [str(script), '--evidence', args.evidence, '--generate', '--model', args.model,
                    '--timeout', args.timeout, '--output', args.output]
        runpy.run_path(str(script), run_name='__main__')
    finally:
        engine.resolve_municipal_policy_claims = saved


if __name__ == '__main__':
    main()
