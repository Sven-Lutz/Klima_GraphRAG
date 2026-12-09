r"""Read-only: does German inflection break lexical matching? Runs raw FTS5 MATCH queries
against the lexical index (no project code) and reports whether the target München chunks
match and their bm25 rank within München. Optionally counts chunks per city in another DB.

Usage (PowerShell):
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_fts_morphology_check.py `
     ".\crawler\data\db\FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite" `
     ".\crawler\data\db\KLIMA_CONSOLIDATED_V1_20261204_182053.sqlite"
"""
import pathlib, sqlite3, sys

TARGETS = ("44585cb3", "af31bfba", "a7752678")   # München FKG Stecker-Solar chunks
MUN = "09162000"
QUERIES = [
    ("inflected form used in question", "balkonkraftwerke"),
    ("form used on page (heading)",     "balkonkraftwerken"),
    ("prefix match",                    "balkonkraftwerk*"),
    ("AND, question form",              "stecker AND solar AND geräte AND förderung"),
    ("AND, page form",                  "stecker AND solar AND geräten AND förderung"),
    ("AND, prefix",                     "stecker* AND solar* AND gerät* AND förder*"),
    ("OR, question form",               "stecker OR solar OR geräte OR förderung"),
]
CITIES = {"09161000": "Ingolstadt", "09162000": "München", "09362000": "Regensburg",
          "09462000": "Bayreuth", "09562000": "Erlangen", "09563000": "Fürth",
          "09564000": "Nürnberg", "09663000": "Würzburg", "09761000": "Augsburg"}

def ro(p):
    return sqlite3.connect(f"file:{pathlib.Path(p).resolve().as_posix()}?mode=ro", uri=True)

def fts(lex_path):
    con = ro(lex_path)
    print("== Raw FTS5 MATCH within München (bm25 order) ==")
    for label, q in QUERIES:
        try:
            rows = con.execute(
                "SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH ? AND municipality_id = ? "
                "ORDER BY bm25(chunks_fts)", (q, MUN)).fetchall()
        except sqlite3.OperationalError as e:
            print(f"  {label:34s} ERROR {e}"); continue
        ranks = [i + 1 for i, (c,) in enumerate(rows) if c.startswith(TARGETS)]
        status = f"target ranks {ranks}" if ranks else "targets NOT matched"
        print(f"  {label:34s} {len(rows):6d} matches; {status}   [{q}]")
    con.close()

def city_counts(db_path):
    con = ro(db_path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "chunks" not in tables:
        print(f"\n(no 'chunks' table in {db_path})"); return
    print(f"\n== Chunks per city in {pathlib.Path(db_path).name} ==")
    for mun, n in con.execute("SELECT municipality_id, COUNT(*) FROM chunks GROUP BY municipality_id"):
        print(f"  {CITIES.get(mun, mun):12s} {n:8d}")
    con.close()

if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    fts(sys.argv[1])
    if len(sys.argv) == 3:
        city_counts(sys.argv[2])
