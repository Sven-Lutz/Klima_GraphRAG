r"""Read-only: are specific chunk IDs indexed (embedding rows, lexical FTS rows)?
Also prints each chunk's metadata row (text truncated) to show which page it belongs to.

Usage (PowerShell):
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_chunk_index_check.py `
     ".\crawler\data\db\FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite" `
     ".\crawler\data\db\FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite"
"""
import pathlib, sqlite3, sys

IDS = {
    "44585cb3-a73a-487f-9dc2-c0eca72fef6d": "NEW-009 '0,40 Euro je Wp'",
    "af31bfba-2907-4fe6-920e-ffa4ce12644f": "NEW-009 '0,40 Euro je Wp'",
    "a7752678-d701-451d-aa28-22195b1e2ee1": "NEW-009 '0,40 Euro je Wp'",
    "3539e9c7-ec43-4c54-bfac-275b30368e6c": "NEW-066 'endete wie geplant' (rank 35)",
    "466cc98e-8637-4b27-9336-db70503658bf": "CONTROL NEW-057 Wuerzburg (was retrieved)",
}
SKIP_COL = ("text", "content", "body", "summary", "markdown", "html", "vector", "embedding", "blob")

def ro(p):
    return sqlite3.connect(f"file:{pathlib.Path(p).resolve().as_posix()}?mode=ro", uri=True)

def scan(con, label):
    hits = {i: [] for i in IDS}
    ids = list(IDS)
    ph = ",".join("?" * len(ids))
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        tl = t.lower()
        if tl.startswith("sqlite_") or tl.endswith(("_data", "_idx", "_docsize", "_config", "_content")):
            continue
        try:
            cols = [c[1] for c in con.execute(f'PRAGMA table_info("{t}")')]
        except sqlite3.DatabaseError:
            continue
        for c in cols:
            if any(s in c.lower() for s in SKIP_COL) and "id" not in c.lower():
                continue
            try:
                for (v,) in con.execute(f'SELECT "{c}" FROM "{t}" WHERE "{c}" IN ({ph})', ids):
                    hits[v].append(f"{t}.{c}")
            except sqlite3.DatabaseError:
                pass
    print(f"\n[{label}] tables/columns where each chunk id appears:")
    for i, where in hits.items():
        uniq = sorted(set(where))
        print(f"  {i[:8]} {IDS[i]:42s} {'; '.join(uniq) if uniq else '*** NOT FOUND ***'}")

def describe(con):
    print("\n[snapshot] chunk metadata:")
    cols = [c[1] for c in con.execute('PRAGMA table_info("chunks")')]
    for i in IDS:
        row = con.execute('SELECT * FROM "chunks" WHERE chunk_id = ?', (i,)).fetchone()
        if not row:
            print(f"  {i[:8]}: not in chunks"); continue
        parts = []
        for c, v in zip(cols, row):
            s = str(v).replace("\n", " ")
            parts.append(f"{c}={s[:90] + '…' if len(s) > 90 else s}")
        print(f"  {i[:8]}: " + " | ".join(parts))

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    snap, lex = ro(sys.argv[1]), ro(sys.argv[2])
    scan(snap, "snapshot")
    describe(snap)
    scan(lex, "lexical FTS")
    snap.close(); lex.close()
