#!/usr/bin/env python3
"""Read-only two-channel comparison: frozen retrieval vs historical sidecar evidence.

This does NOT inject new chunks into Klima's citation registry and cannot generate
YES/NO policy labels.  It reads saved baseline JSONL and a versioned FTS5 index,
then produces a separate research audit packet without modifying either source.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path


REFERENCE_DATE = '2026-10-15'
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INDEX_BASE = ROOT / 'evaluation' / 'coverage_supplements' / 'ingolstadt' / 'derived_indices_v1'
DEFAULT_BASELINE_BASE = ROOT / 'evaluation' / 'unseen_runs_v1'

STOP = {
    'der', 'die', 'das', 'dem', 'den', 'des', 'ein', 'eine', 'einer', 'und', 'oder',
    'ist', 'war', 'zum', 'zur', 'von', 'mit', 'für', 'auf', 'bei', 'am', 'im', 'in',
    'als', 'durch', 'wurde', 'wurden', 'stadt', 'october', 'oct', 'oktober', 'the',
    'did', 'does', 'has', 'have', 'was', 'were', 'of', 'for', 'and', 'with', 'from',
    '2026', '2025', '2024', '2023', 'ingolstadt', 'municipal', 'separate', 'provide',
    'finanziell', 'finanziellen', 'installation'
}
SOLAR_PATTERN = re.compile(r'(?iu)(?:photovolta\w*|solar\w*|\bpv\b|\bpv[- ]?anlage\w*|dach[- ]?pv|balkonkraftwerk\w*)')


def solar_topic(question: str) -> bool:
    """Generic domain gate, independent of benchmark question IDs."""
    return bool(SOLAR_PATTERN.search(question))


def search_terms(query: str) -> list[str]:
    raw = re.findall(r'[^\W_]+', query.casefold(), flags=re.UNICODE)
    terms = [s for s in raw if (len(s) >= 4 or s == 'pv') and s not in STOP]
    if any(s.startswith(('photovolta', 'solar', 'dach', 'pv')) for s in terms):
        terms += ['photovoltaik', 'photovoltaikanlagen', 'solaranlagen', 'pv', 'dach']
    if any(s.startswith(('förder', 'foerder', 'zuschuss', 'bezuschuss', 'subsid')) for s in terms):
        terms += ['förderung', 'fördermittel', 'zuschüsse', 'zuschuss', 'gefördert']
    result = []
    for term in terms:
        if term not in result:
            result.append(term)
    return result[:22]


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f'Baseline results missing: {path}')
    records = []
    for i, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), start=1):
        if line.strip():
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f'Expected JSON object on line {i}')
            records.append(value)
    if not records:
        raise ValueError('Baseline results JSONL is empty')
    ids = [r.get('question_id') for r in records]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate question IDs in baseline file; choose one specific run')
    return records


def choose_default_baseline(question_id: str | None) -> Path:
    files = sorted(DEFAULT_BASELINE_BASE.glob('dev_retrieval_*/raw_results.jsonl'),
                   key=lambda p: p.parent.name, reverse=True)
    for path in files:
        try:
            rows = read_jsonl(path)
            if question_id is None or any(r.get('question_id') == question_id for r in rows):
                return path
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    raise FileNotFoundError('No usable unseen development retrieval baseline; supply --baseline')


def choose_default_index() -> Path:
    indices = sorted(DEFAULT_INDEX_BASE.glob('index_v1_*/manifest.json'))
    if len(indices) != 1:
        raise ValueError('Expected exactly one sidecar index; supply --index-dir explicitly')
    return indices[0].parent


def read_index(index_dir: Path):
    manifest_path = index_dir / 'manifest.json'
    db_path = index_dir / 'supplement.sqlite'
    if not (manifest_path.is_file() and db_path.is_file()):
        raise FileNotFoundError('Sidecar index or manifest missing; build the index first')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('index_type') != 'isolated_fts5_historical_evidence':
        raise ValueError('Unexpected index type: refusing comparison')
    if manifest.get('municipality_id') != '09161000':
        raise ValueError('Unexpected municipality in sidecar index')
    if manifest.get('reference_date') != REFERENCE_DATE:
        raise ValueError('Reference date mismatch: refusing comparison')
    if manifest.get('asof_answer') != 'UNVERIFIED':
        raise ValueError('Index incorrectly claims historical answer has been verified')
    if manifest.get('version') != index_dir.name:
        raise ValueError('Index manifest version and directory disagree')
    con = sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True)
    con.execute('PRAGMA query_only=ON')
    try:
        if con.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('Sidecar SQLite integrity check failed')
        count = con.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
        if count != manifest.get('chunk_count'):
            raise ValueError('Sidecar chunk count and manifest disagree')
        specs = {s['id']: s for s in manifest['sources']}
        db_sources = con.execute('SELECT source_id, document_sha256 FROM sources').fetchall()
        if len(db_sources) != len(specs) or any(specs.get(k, {}).get('sha256') != h for k,h in db_sources):
            raise ValueError('Sidecar source hashes do not match manifest')
    finally:
        con.close()
    return manifest


def supplemental_hits(index_dir: Path, question: str, municipality_id: str, top_k: int):
    if municipality_id != '09161000' or not solar_topic(question):
        return [], 'not_in_sidecar_scope'
    terms = search_terms(question)
    if not terms:
        return [], 'no_search_terms'
    fts_query = ' OR '.join(f'"{s}"' for s in terms)
    db_path = index_dir / 'supplement.sqlite'
    con = sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True)
    con.execute('PRAGMA query_only=ON')
    try:
        rows = con.execute('''
            SELECT c.chunk_id, c.source_id, c.page_number, c.evidence_text,
                   c.text_sha256, s.source_url, s.document_type,
                   s.metadata_json, bm25(chunk_search) AS relevance
            FROM chunk_search
            JOIN chunks c ON c.chunk_id = chunk_search.chunk_id
            JOIN sources s ON s.source_id = c.source_id
            WHERE chunk_search MATCH ? AND c.municipality_id = ?
            ORDER BY relevance ASC, c.chunk_id ASC
            LIMIT ?
        ''', (fts_query, municipality_id, top_k)).fetchall()
    finally:
        con.close()
    hits = []
    for rank, (chunk_id, source_id, page, body, text_hash, url, kind, meta_raw, score) in enumerate(rows, 1):
        if hashlib.sha256(body.encode('utf-8')).hexdigest() != text_hash:
            raise ValueError(f'Sidecar chunk text hash does not match: {chunk_id}')
        meta = json.loads(meta_raw)
        hits.append({
            'channel': 'supplement_historical',
            'rank_within_channel': rank,
            'evidence_id': f'sidecar:{chunk_id}',
            'source_id': source_id,
            'source_url': url,
            'page_number': page,
            'document_type': kind,
            'document_sha256': meta['sha256'],
            'evidence_text': body,
            'fts5_bm25_lower_is_better': score,
            'reference_date': REFERENCE_DATE,
            'valid_on_reference_date': 'UNVERIFIED',
            'v7_citation_registry_compatible': False,
            'historical_end_reported': meta.get('historical_end_reported'),
            'document_date': meta.get('document_date'),
        })
    return hits, 'searched'


def baseline_hits(record: dict):
    data = record.get('json_output') or {}
    if record.get('status') != 'completed' or record.get('exit_code') != 0:
        raise ValueError(f'Baseline question {record.get("question_id")} did not complete successfully')
    if not isinstance(data, dict):
        raise ValueError('Baseline output was not parsed JSON')
    out = []
    for item in data.get('items') or []:
        doc = item.get('document') or {}
        out.append({
            'channel': 'frozen_v7',
            'rank_within_channel': item.get('rank'),
            'chunk_id': item.get('chunk_id'),
            'document_id': doc.get('document_id'),
            'source_url': doc.get('source_url'),
            'heading_context': doc.get('heading_context'),
            'evidence_text': item.get('evidence_text'),
            'retrieval_score_original_semantic': item.get('retrieval_score'),
            'citation_registered_in_baseline': any(
                c.get('chunk_id') == item.get('chunk_id')
                for c in ((data.get('citation_registry') or {}).get('citations') or [])
            ),
        })
    return out


def compare_record(record: dict, index_dir: Path, version: str, top_k: int):
    q = record.get('question')
    ags = record.get('municipality_id')
    if not isinstance(q, str) or not isinstance(ags, str):
        raise ValueError('Malformed question or municipality_id in baseline')
    baseline = baseline_hits(record)
    extra, status = supplemental_hits(index_dir, q, ags, top_k)
    historical_urls = {h['source_url'] for h in extra}
    baseline_urls = {h.get('source_url') for h in baseline}
    return {
        'question_id': record['question_id'],
        'question': q,
        'municipality_id': ags,
        'reference_date': REFERENCE_DATE,
        'baseline_mode': (record.get('json_output') or {}).get('mode'),
        'sidecar_index_version': version,
        'sidecar_scope': status,
        'baseline_evidence': baseline,
        'historical_sidecar_evidence': extra,
        'diagnostics': {
            'baseline_candidates': len(baseline),
            'baseline_distinct_urls': len(baseline_urls - {None}),
            'sidecar_candidates': len(extra),
            'sidecar_distinct_urls': len(historical_urls),
            'new_official_document_urls_not_in_baseline': sorted(historical_urls - baseline_urls),
            'human_relevance_review_required': True,
            'gold_answer_verified': False,
            'asof_policy_status': 'UNVERIFIED',
            'scores_must_not_be_compared_across_channels': True,
        },
        'safeguards': (
            'Baseline results and historical sidecar are independent evidence channels. '
            'NO ranking-score fusion or V7 citation-ID fabrication. '
            'NO YES/NO prediction. Historical records alone cannot prove 2026 availability.'
        ),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='Read-only validation of input files')
    mode.add_argument('--compare', action='store_true', help='Generate a separate two-channel retrieval audit')
    ap.add_argument('--baseline', type=Path, help='Previously saved unseen raw_results.jsonl')
    ap.add_argument('--index-dir', type=Path, help='Versioned index_v1_<hash> folder')
    ap.add_argument('--question-id', default='NEW-002', help='Select question from baseline, or use --all')
    ap.add_argument('--all', action='store_true', help='Audit every record in supplied baseline file')
    ap.add_argument('--top-k', type=int, default=8)
    ap.add_argument('--output-dir', type=Path, help='Destination for new audit files (never overwrites)')
    args = ap.parse_args()
    if not 1 <= args.top_k <= 100:
        ap.error('--top-k must be between 1 and 100')
    try:
        baseline_path = (args.baseline or choose_default_baseline(None if args.all else args.question_id)).resolve()
        index_dir = (args.index_dir or choose_default_index()).resolve()
        rows = read_jsonl(baseline_path)
        manifest = read_index(index_dir)
        selected = rows if args.all else [r for r in rows if r.get('question_id') == args.question_id]
        if not selected:
            raise ValueError(f'Question {args.question_id} is not in selected baseline')
        for r in selected:
            if r.get('status') != 'completed' or r.get('exit_code') != 0:
                raise ValueError(f'Incomplete baseline result: {r.get("question_id")}')
            if not isinstance(r.get('json_output'), dict):
                raise ValueError(f'No JSON baseline output for {r.get("question_id")}')
        print('BASELINE:', baseline_path)
        print('SIDECAR:', index_dir)
        print('SIDECAR CHUNKS:', manifest['chunk_count'])
        print('QUESTIONS:', len(selected))
        if args.check:
            print('CHECK PASSED: read-only, no files changed')
            return 0
        packets = [compare_record(r, index_dir, manifest['version'], args.top_k) for r in selected]
        if args.output_dir:
            output_dir = args.output_dir.resolve()
        else:
            timestamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            output_dir = ROOT / 'evaluation' / 'bridge_audits_v1' / f'audit_{timestamp}_{len(selected)}q'
        output_dir.mkdir(parents=True, exist_ok=False)
        packet_file = output_dir / 'two_channel_retrieval.json'
        packet_file.write_text(json.dumps({
            'tool': 'klima_retrieval_bridge_v1',
            'baseline_path': str(baseline_path),
            'sidecar_index_version': manifest['version'],
            'baseline_file_sha256': hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
            'reference_date': REFERENCE_DATE,
            'results': packets,
        }, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        summary = output_dir / 'comparison_summary.csv'
        with summary.open('w', encoding='utf-8-sig', newline='') as f:
            fields = ['question_id', 'municipality_id', 'scope', 'baseline_candidates',
                      'baseline_distinct_urls', 'sidecar_candidates',
                      'sidecar_distinct_urls', 'new_official_document_urls',
                      'historical_policy_validity_2026']
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for packet in packets:
                d = packet['diagnostics']
                writer.writerow({
                    'question_id': packet['question_id'],
                    'municipality_id': packet['municipality_id'],
                    'scope': packet['sidecar_scope'],
                    'baseline_candidates': d['baseline_candidates'],
                    'baseline_distinct_urls': d['baseline_distinct_urls'],
                    'sidecar_candidates': d['sidecar_candidates'],
                    'sidecar_distinct_urls': d['sidecar_distinct_urls'],
                    'new_official_document_urls': len(d['new_official_document_urls_not_in_baseline']),
                    'historical_policy_validity_2026': 'UNVERIFIED',
                })
        print('\n=== AUDIT SUMMARY ===')
        for packet in packets:
            d = packet['diagnostics']
            print(f"{packet['question_id']}: original={d['baseline_candidates']} candidates; "
                  f"supplement={d['sidecar_candidates']} historical candidates; "
                  f"new original-source URLs={len(d['new_official_document_urls_not_in_baseline'])}; "
                  f"scope={packet['sidecar_scope']}")
        print('AUDIT:', packet_file)
        print('SUMMARY:', summary)
        print('2026 POLICY VALIDITY: UNVERIFIED')
        print('NO FROZEN FILES OR PRODUCTION CITATIONS MODIFIED')
        return 0
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as e:
        print('ERROR:', e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
