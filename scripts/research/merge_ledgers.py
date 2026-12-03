"""Merge several acquisition ledgers into ONE ledger database (SQLite tables only).

Why: a workspace attaches every source ledger and SQLite allows at most 10 attached databases.
Originals are not copied: `documents.raw_path` stays absolute and points into the source ledger
directories, which remain the authoritative per-wave records (unchanged, opened read-only).

Rules: identical schema required; documents/units/associations/links merge by content key
(INSERT OR IGNORE; a conflicting row with the same key but different content aborts);
overlapping municipalities: the later input's row wins and the earlier row is
appended to municipality_attempts; requests are appended with new row ids; attempt history is
appended. Table `merged_ledgers` records every input (path, sha256, row counts).

  python -m scripts.research.merge_ledgers --output <ledger-dir>/acquisition.sqlite <in.sqlite>...
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path

KEYED = {"documents": "sha256", "units": "unit_id"}
APPEND = ["associations", "links"]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def columns(c, table):
    return [r[1] for r in c.execute(f"PRAGMA table_info({table})")]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("inputs", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.output.exists():
        raise SystemExit("Output exists; merged ledgers are immutable")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    base_schema = None
    out = sqlite3.connect(a.output)
    out.execute("CREATE TABLE merged_ledgers(path TEXT, sha256 TEXT, counts TEXT, merged_at TEXT)")
    out.execute("CREATE TABLE municipality_attempts(ags TEXT NOT NULL, status TEXT NOT NULL, "
                "error TEXT, checked_at TEXT, archived_at TEXT NOT NULL, reason TEXT NOT NULL, "
                "provenance TEXT NOT NULL DEFAULT 'ledger_row')")
    for path in a.inputs:
        src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        schema = [r[0] for r in src.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE "
            "'municipality_attempts%' ORDER BY name")]
        if base_schema is None:
            base_schema = schema
            for stmt in schema:
                out.execute(stmt)
            for k, v in src.execute("SELECT key, value FROM metadata"):
                out.execute("INSERT INTO metadata VALUES (?,?)", (k, v))
            out.execute("INSERT OR REPLACE INTO metadata VALUES ('merged', 'see merged_ledgers')")
        elif schema != base_schema:
            raise SystemExit(f"Schema differs: {path}")
        counts = {}
        rows = src.execute("SELECT * FROM municipalities").fetchall()
        superseded = 0
        for r in rows:
            old = out.execute("SELECT ags,status,error,checked_at FROM municipalities WHERE ags=?",
                              (r[0],)).fetchone()
            if old:  # later input wins; the earlier outcome is kept in the attempt history
                out.execute("INSERT INTO municipality_attempts VALUES (?,?,?,?,?,?,?)",
                            (*old, time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                             "superseded_by_later_input:" + path.parent.name, "merge"))
                out.execute("DELETE FROM municipalities WHERE ags=?", (r[0],))
                superseded += 1
        out.executemany(f"INSERT INTO municipalities VALUES ({','.join('?' * len(rows[0]))})",
                        rows) if rows else None
        counts["municipalities"] = len(rows)
        counts["superseded_municipalities"] = superseded
        for table, key in KEYED.items():
            cols = columns(src, table)
            n = 0
            for r in src.execute(f"SELECT {','.join(cols)} FROM {table}"):
                old = out.execute(f"SELECT {','.join(cols)} FROM {table} WHERE {key}=?",
                                  (r[cols.index(key)],)).fetchone()
                if old is None:
                    out.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES "
                                f"({','.join('?' * len(cols))})", r)
                    n += 1
                elif table == "units" and tuple(old) != tuple(r):
                    raise SystemExit(f"Conflicting {table} row for key {r[cols.index(key)]}")
            counts[table] = n
        for table in APPEND:
            cols = columns(src, table)
            data = src.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()
            out.executemany(f"INSERT OR IGNORE INTO {table}({','.join(cols)}) VALUES "
                            f"({','.join('?' * len(cols))})", data)
            counts[table] = len(data)
        cols = [c for c in columns(src, "requests") if c != "id"]
        data = src.execute(f"SELECT {','.join(cols)} FROM requests ORDER BY id").fetchall()
        out.executemany(f"INSERT INTO requests({','.join(cols)}) VALUES "
                        f"({','.join('?' * len(cols))})", data)
        counts["requests"] = len(data)
        if src.execute("SELECT 1 FROM sqlite_master WHERE name='municipality_attempts'").fetchone():
            data = src.execute("SELECT * FROM municipality_attempts").fetchall()
            out.executemany("INSERT INTO municipality_attempts VALUES (?,?,?,?,?,?,?)", data)
            counts["municipality_attempts"] = len(data)
        out.execute("INSERT INTO merged_ledgers VALUES (?,?,?,?)",
                    (str(path), sha(path), json.dumps(counts),
                     time.strftime("%Y-%m-%dT%H:%M:%S%z")))
        src.close()
        print(json.dumps(dict(input=path.parent.name, **counts)), flush=True)
    out.commit()
    if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("integrity_check failed")
    out.close()
    print(json.dumps(dict(output=str(a.output), sha256=sha(a.output))))


if __name__ == "__main__":
    main()
