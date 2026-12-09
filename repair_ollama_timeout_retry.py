"""Safely add bounded retries for intermittent Ollama embedding timeouts.

Run from Klima_GraphRAG root after the previous process has exited:
    python repair_ollama_timeout_retry.py

This patch changes ONLY network request retry handling for /api/embed.
The embedding model, model digest, preprocessing parameters, vector data,
source databases, and artifact identity remain unchanged.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
import shutil

TARGET = Path('klima_ollama_hybrid.py')
OLD = '''    result = api("/api/embed", {"model": MODEL, "input": texts,
                                 "truncate": False, "keep_alive": "10m"},
                 timeout=900)
'''
NEW = '''    # Keep the original embedding payload and identity unchanged.
    # Only retry transient socket failures; each successful batch is already
    # saved atomically by build(), so progress remains safely resumable.
    for attempt in range(1, 4):
        try:
            result = api("/api/embed", {"model": MODEL, "input": texts,
                                         "truncate": False, "keep_alive": "10m"},
                         timeout=300)
            break
        except (TimeoutError, ConnectionError) as exc:
            lengths = [len(text) for text in texts]
            print(f"OLLAMA TEMPORARY FAILURE: attempt {attempt}/3; "
                  f"text lengths={lengths}; {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            if attempt == 3:
                raise RuntimeError(
                    "The same embedding batch failed three times. "
                    f"Text lengths (characters): {lengths}. "
                    "Previously saved embeddings remain intact. "
                    "Please share this error; do not delete databases."
                ) from exc
            import time
            time.sleep(10 * attempt)
'''

def main():
    if not TARGET.is_file():
        raise SystemExit('Could not find klima_ollama_hybrid.py. Run from your project root.')
    code = TARGET.read_text(encoding='utf-8')
    if 'OLLAMA TEMPORARY FAILURE: attempt' in code:
        print('Retry patch already installed; no changes needed.')
        return
    if code.count(OLD) != 1:
        raise SystemExit('The expected original embedding request was not found exactly once. '
                         'No changes made. Share the file for a safe custom fix.')
    changed = code.replace(OLD, NEW, 1)
    ast.parse(changed, filename=str(TARGET))
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = TARGET.with_name(f'klima_ollama_hybrid.before_timeout_fix_{stamp}.py')
    if backup.exists():
        raise SystemExit(f'Backup already exists: {backup}. No changes made.')
    shutil.copy2(TARGET, backup)
    TARGET.write_text(changed, encoding='utf-8')
    print('SUCCESS: Added up to 3 attempts for intermittent embedding timeouts.')
    print('Model, embedding payload, preprocessing and artifact ID unchanged.')
    print('Saved SQLite embeddings were not modified.')
    print(f'Backup: {backup}')
    print('Resume: python klima_ollama_hybrid.py --build --batch 1')

if __name__ == '__main__':
    main()
