"""One-time Windows WAL resume repair for Klima_GraphRAG.

Run from repo root: python repair_hybrid_windows_resume.py
Repairs ONLY the V4 helper's opening mode for its dedicated working DB.
Does not delete/checkpoint/overwrite any SQLite databases or saved vectors.
"""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3

helper = Path('klima_hybrid_resume_v4.py')
work = Path('crawler/data/db/RECOVERY_RAG_PDF_V2_HYBRID_WORK.sqlite')
source = Path('crawler/data/db/RECOVERY_RAG_PDF_V2.sqlite')
old = (
    "def ro(path):\n"
    "    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)\n"
)
new = (
    "def ro(path):\n"
    "    # The build database may need WAL/shm recovery after an interrupted process.\n"
    "    # Only WORK may be opened read-write; input snapshots stay read-only.\n"
    "    path = Path(path)\n"
    "    mode = 'rw' if path.resolve() == WORK.resolve() else 'ro'\n"
    "    return sqlite3.connect(path.resolve().as_uri() + '?mode=' + mode, uri=True)\n"
)


def main() -> None:
    if not helper.is_file() or not work.is_file() or not source.is_file():
        raise SystemExit('Run from the Klima_GraphRAG root; helper and both databases must already exist.')
    source_before = source.stat()
    print('Opening the existing WORKING database in SQLite read-write mode...', flush=True)
    # mode=rw refuses to create a database. Opening/reading with rw permits
    # SQLite's normal recovery of leftover WAL state after an interrupted run.
    try:
        with closing(sqlite3.connect(work.resolve().as_uri() + '?mode=rw', uri=True, timeout=30)) as db:
            cols = [row[1] for row in db.execute('PRAGMA table_info(chunks)')]
            if 'chunk_id' not in cols or 'text' not in cols:
                raise RuntimeError('Unexpected chunks schema; refusing to patch helper')
            n = db.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]
            if n != 221415:
                raise RuntimeError(f'Working corpus has {n:,} chunks, expected 221,415; refusing to patch')
            tables = {row[0] for row in db.execute('SELECT name FROM sqlite_master WHERE type=?', ('table',))}
            if 'chunk_embeddings' not in tables:
                raise RuntimeError('Missing chunk_embeddings table; refusing to patch')
            vectors = db.execute('SELECT COUNT(*) FROM chunk_embeddings').fetchone()[0]
            print(f'WORKING DATABASE OK: {n:,} chunks; {vectors:,} stored vectors', flush=True)
    except sqlite3.Error as exc:
        raise SystemExit(
            f'SQLite cannot open the working copy read-write: {exc}. '
            'Check folder/file permissions and other active database processes before trying again.'
        ) from exc

    current = helper.read_text(encoding='utf-8')
    if new in current:
        print('Patch already installed. No code changes needed.', flush=True)
        return
    if current.count(old) != 1:
        raise RuntimeError('Expected V4 helper anchor not found exactly once; refusing unsafe edits')
    updated = current.replace(old, new, 1)
    ast.parse(updated, filename=str(helper))
    backup = helper.with_name('klima_hybrid_resume_v4.backup_' +
                              datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.py')
    if backup.exists():
        raise RuntimeError(f'Backup already exists: {backup}')
    shutil.copy2(helper, backup)
    helper.write_text(updated, encoding='utf-8')
    # Assert originals unchanged by this operation.
    after = source.stat()
    if (after.st_size, after.st_mtime_ns) != (source_before.st_size, source_before.st_mtime_ns):
        raise RuntimeError('Source database changed during repair; inspect external processes')
    print('PATCHED: klima_hybrid_resume_v4.py', flush=True)
    print('BACKUP:', backup, flush=True)
    print('Next: python klima_ollama_hybrid.py --build --batch 1', flush=True)


if __name__ == '__main__':
    main()
