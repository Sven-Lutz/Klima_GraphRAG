r"""Read-only: how far is the BGE-M3 embedding of a DB? Counts chunks and embedding rows
(per model/dimension if such columns exist). Safe while the embedding job is running.

Usage:
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_bge_progress.py `
     ".\crawler\data\db\KLIMA_CONSOLIDATED_V1_20261204_182053_BGE_WORK.sqlite"
"""
import pathlib, sqlite3, sys

def main(p):
    con = sqlite3.connect(f"file:{pathlib.Path(p).resolve().as_posix()}?mode=ro", uri=True, timeout=30)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    if "chunks" in tables:
        print(f"chunks: {con.execute('SELECT COUNT(*) FROM chunks').fetchone()[0]:,}")
    for t in tables:
        if "embed" not in t.lower() or t.lower().endswith(("_data", "_idx", "_config", "_docsize", "_content")):
            continue
        cols = [c[1] for c in con.execute(f'PRAGMA table_info("{t}")')]
        n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        print(f"{t}: {n:,} rows   columns={cols}")
        grp = [c for c in cols if c.lower() in ("model", "model_name", "embedding_model", "dimension",
                                                "embedding_dimension", "model_revision", "status")]
        if grp:
            q = f'SELECT {", ".join(chr(34)+g+chr(34) for g in grp)}, COUNT(*) FROM "{t}" GROUP BY {", ".join(chr(34)+g+chr(34) for g in grp)}'
            for row in con.execute(q):
                print("   ", dict(zip(grp + ["count"], row)))
    con.close()

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
