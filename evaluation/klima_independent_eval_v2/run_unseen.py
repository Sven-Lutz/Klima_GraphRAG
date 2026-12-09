r"""Independent municipal question smoke tests; DOES NOT edit V7 or frozen datasets.

Copy the entire klima_independent_eval_v2 folder to project/evaluation/.
From the project root:
  .\.venv312\Scripts\python.exe -B evaluation\klima_independent_eval_v2\run_unseen.py --check
  .\.venv312\Scripts\python.exe -B evaluation\klima_independent_eval_v2\run_unseen.py --run --stage retrieval --max-cases 1
  .\.venv312\Scripts\python.exe -B evaluation\klima_independent_eval_v2\run_unseen.py --run --stage answer --max-cases 1

The existing canonical query CLI is used without changing its code. The CLI currently
has no explicit --reference-date option: the date is stated in each user question,
but this is NOT proof that the internal verifier used that date. Treat these runs
as exploratory until reference-date binding is checked in the local query.py.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
QUESTIONS = PACKAGE / 'questions'
MANIFEST = QUESTIONS / 'manifest.json'
DATE = '2026-10-15'
FIELDS = {'question_id','split','municipality_id','municipality','language','category','reference_date','question'}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_questions(split: str):
    info = json.loads(MANIFEST.read_text(encoding='utf-8'))
    filename = f'unseen_{split}_v2.csv'
    path = QUESTIONS / filename
    assert digest(path) == info['sha256'][filename], f'QUESTION FILE CHANGED: {filename}'
    with path.open(newline='',encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        assert FIELDS.issubset(reader.fieldnames or []), f'Missing required columns: {filename}'
        rows = list(reader)
    expected = 54 if split=='dev' else 18
    assert len(rows)==expected, f'Expected {expected} {split} questions, found {len(rows)}'
    assert len({r['question_id'] for r in rows})==len(rows)
    for r in rows:
        assert re.fullmatch(r'NEW-\d{3}',r['question_id'])
        assert re.fullmatch(r'\d{8}',r['municipality_id'])
        assert r['reference_date']==DATE
        assert r['split']==split
        assert r['language'] in {'en','de'}
        assert r['municipality_id'] in info['municipalities']
        assert info['municipalities'][r['municipality_id']]==r['municipality']
        assert r['question'].strip()
    return rows, info


def local_benchmark_check(root:Path, all_questions:list[dict]):
    """Detect exact/near-identical text, not semantic overlap."""
    normalize=lambda s:re.sub(r'[^\w]+',' ',s.casefold()).strip()
    new={normalize(r['question']) for r in all_questions}
    clashes=[]
    for filename in ['heldout_policy_benchmark_20261015.csv','multi_policy_benchmark_v1_20261015.csv']:
        p=root/'evaluation'/filename
        if p.is_file():
            with p.open(encoding='utf-8-sig',newline='') as f:
                for r in csv.DictReader(f):
                    question=(r.get('question') or r.get('question_text') or '').strip()
                    if question and normalize(question) in new:
                        clashes.append((filename,r.get('benchmark_id'),question))
    return clashes


def project_check(root:Path):
    required={
        'canonical CLI':root/'crawler'/'scripts'/'query.py',
        'frozen SQLite snapshot':root/'crawler'/'data'/'db'/'FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite',
        'snapshot manifest':root/'crawler'/'data'/'db'/'FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite.manifest.json',
        'answer generation':root/'crawler'/'core'/'answer_generation.py',
        'retrieval':root/'crawler'/'core'/'retrieval.py',
        'intent':root/'crawler'/'core'/'question_intent.py',
    }
    for label,path in required.items():
        print(('PASS' if path.is_file() else 'MISSING'),label,':',path.relative_to(root))
    return required


def parse_json_output(stdout:str):
    """Do not assume the CLI emits only JSON; retain raw output in any case."""
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        return None


def main():
    parser=argparse.ArgumentParser(description='Read-only question-suite validation and optional one-question smoke run.')
    parser.add_argument('--check',action='store_true',help='Only validate suite and project; this is the default')
    parser.add_argument('--run',action='store_true',help='Run the canonical query CLI, recording outputs in a NEW directory')
    parser.add_argument('--split',choices=['dev','blind'],default='dev')
    parser.add_argument('--unlock-blind',action='store_true',help='Explicitly permit reserved blind questions (final evaluation only)')
    parser.add_argument('--stage',choices=['retrieval','answer'],default='retrieval')
    parser.add_argument('--max-cases',type=int,default=1,help='Number of questions for a new smoke run; default 1')
    parser.add_argument('--project-root',type=Path,default=Path.cwd())
    parser.add_argument('--generation-model',default='llama3.1:8b')
    parser.add_argument('--start-at',type=int,default=1,help='1-based starting case')
    args=parser.parse_args()

    if args.check and args.run:
        parser.error('Choose either --check or --run')
    if args.max_cases<1:
        parser.error('--max-cases must be >=1')
    if args.split=='blind' and not args.unlock_blind:
        parser.error('Blind set is reserved. Use --unlock-blind only after final development freeze.')
    root=args.project_root.resolve()
    rows,info=read_questions(args.split)
    other,_=read_questions('blind' if args.split=='dev' else 'dev')
    assert len({r['question_id'] for r in rows+other})==72
    assert len({r['question'].casefold().strip() for r in rows+other})==72
    city_counts=Counter(r['municipality_id'] for r in rows+other)
    assert set(city_counts)==set(info['municipalities']), 'Suite city scope mismatch'
    assert len(city_counts)==9 and set(city_counts.values())=={8}, 'Expected eight questions per city'
    files=project_check(root)
    problems=[label for label,path in files.items() if not path.is_file()]
    clashes=local_benchmark_check(root,rows+other)
    print('SUITE:',info['suite'],'|',args.split,len(rows),'questions')
    print('SHA256:',info['sha256'][f'unseen_{args.split}_v2.csv'])
    print('LANGUAGES:',dict(Counter(r['language'] for r in rows)))
    print('BENCHMARK EXACT-TEXT COLLISIONS:',len(clashes))
    for x in clashes: print('COLLISION:',x)
    if problems or clashes:
        raise SystemExit('Validation failed; no queries executed')
    if not args.run:
        print('CHECK PASSED: read-only; no queries executed, no files changed')
        print('NEXT: --run --stage retrieval --max-cases 1')
        return

    # Never reuse the previous V7 checkpoint or write alongside frozen benchmark results.
    if args.start_at<1 or args.start_at+args.max_cases-1>len(rows):
        parser.error('Invalid case range for selected split')
    timestamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    base=root/'evaluation'/'unseen_runs_v2'
    run_dir=base/f'{args.split}_{args.stage}_{timestamp}_{os.getpid()}'
    run_dir.mkdir(parents=True,exist_ok=False)
    log_path=run_dir/'answer_run_log.jsonl'
    result_path=run_dir/'raw_results.jsonl'

    paths={key:str(path.relative_to(root)) for key,path in files.items()}
    run_info={
        'suite':info['suite'],'split':args.split,'stage':args.stage,
        'start_at':args.start_at,'max_cases':args.max_cases,
        'reference_date_in_question':DATE,
        'reference_date_bound_in_AnswerRequest':args.stage=='answer',
        'note':'Answer runs bind reference date explicitly; policy validity still requires source verification',
        'question_file_sha256':info['sha256'][f'unseen_{args.split}_v2.csv'],
        'generation_model':args.generation_model,
        'paths':paths,
        'sha256_of_active_code':{
            str(files[label].relative_to(root)):digest(files[label])
            for label in ('canonical CLI','answer generation','retrieval','intent')
        }
    }
    (run_dir/'run_manifest.json').write_text(json.dumps(run_info,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

    for r in rows[args.start_at-1:args.start_at-1+args.max_cases]:
        cmd=[sys.executable,'-B','-m','crawler.scripts.query',
             '--db',str(files['frozen SQLite snapshot']),
             '--manifest',str(files['snapshot manifest']),
             '--mode','semantic_lexical','--lexical-db',str(root/'crawler'/'data'/'db'/'FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite'),'--top-k','20',
             '--municipality-id',r['municipality_id'],
             '--output','json']
        if args.stage=='answer':
            cmd+=['--answer','--reference-date',r['reference_date'],'--answer-run-log',str(log_path),
                  '--generation-model',args.generation_model,
                  '--prompt-version','grounded-answer-v4',
                  '--generation-temperature','0',
                  '--generation-seed','42',
                  '--max-output-tokens','768',
                  '--generation-timeout-seconds','360']
        cmd.append(r['question'])
        print('RUN',r['question_id'],r['municipality'],r['category'],f'[{args.stage}]',flush=True)
        try:
            proc=subprocess.run(cmd,cwd=root,env={**os.environ,'PYTHONPATH':str(root),'PYTHONUTF8':'1'},
                                capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=900)
            status='completed' if proc.returncode==0 else 'cli_failed'
            data=parse_json_output(proc.stdout)
            output={'question_id':r['question_id'],'question':r['question'],
                    'municipality_id':r['municipality_id'],'stage':args.stage,
                    'status':status,'exit_code':proc.returncode,
                    'json_output':data,
                    'raw_stdout':proc.stdout[-100000:],
                    'stderr_tail':proc.stderr[-12000:]}
        except subprocess.TimeoutExpired as e:
            output={'question_id':r['question_id'],'question':r['question'],
                    'municipality_id':r['municipality_id'],'stage':args.stage,
                    'status':'cli_timeout','exit_code':None,
                    'raw_stdout':str(e.stdout)[-12000:],
                    'stderr_tail':str(e.stderr)[-12000:]}
        with result_path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(output,ensure_ascii=False,default=str)+'\n')
        print('STATUS',output['status'],'EXIT',output['exit_code'])
        print('RESULT FILE:',result_path)
        if output['status']!='completed':
            print('DIAGNOSTIC:',str(output.get('stderr_tail',''))[-700:])
            raise SystemExit(1)
    print('SMOKE RUN COMPLETE. Preserve raw_results.jsonl for review. No benchmark or core files modified.')

if __name__=='__main__':
    main()
