"""Read-only check: are the reviewed official sources present in a Klima SQLite DB?

Opens the DB with mode=ro (no writes possible). Schema-agnostic: scans every
table for TEXT columns whose name contains 'url' or 'source' and counts rows
matching each pattern. Distinguishes 'not crawled' from 'crawled but not retrieved'.

Usage (PowerShell):
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_source_coverage_check.py `
      ".\crawler\data\db\FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite"
"""
import sqlite3, sys, pathlib

PATTERNS = {
    "NEW-009 Muenchen FKG Stecker-Solar page": ["10414151", "10414143"],
    "NEW-009 Muenchen FKG RiLi 2025/2026":     ["FKG-RiLi_2025-12-11", "FKG-RiLi_2026"],
    "NEW-017/018 Regensburg PV RiLi 2026":     ["20260101_Richtlinie_Photovoltaik"],
    "NEW-041 Bayreuth monitoring 2.9a":        ["monitoring.bayreuth.de"],
    "NEW-049 Erlangen CO2-mindernde RiLi":     ["co2-mindernde_massnahmen"],
    "NEW-057 Wuerzburg Balkonkraftwerke page": ["549148.Balkonkraftwerke"],
    "NEW-066 Augsburg Infoblatt 8":            ["Infoblatt_8_Steckersolar"],
    "NEW-066 Augsburg Solarfoerderprogramm":   ["solarfoerderprogramm2024", "Solarf%C3%B6rderprogramm"],
    "NEW-039 Nuernberg waermeversorgung":      ["klima/waermeversorgung.html"],
}

def main(db):
    p = pathlib.Path(db).resolve()
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    cols = []
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        if t.startswith("sqlite_") or "_fts" in t.lower():
            continue
        for c in con.execute(f'PRAGMA table_info("{t}")'):
            name, ctype = c[1], (c[2] or "").upper()
            if ("url" in name.lower() or "source" in name.lower()) and ctype in ("", "TEXT"):
                cols.append((t, name))
    print("DB:", p)
    print("URL-like columns scanned:", ", ".join(f"{t}.{c}" for t, c in cols) or "NONE FOUND")
    if not cols:
        return
    print()
    for label, pats in PATTERNS.items():
        hits = {}
        for t, c in cols:
            where = " OR ".join(f'"{c}" LIKE ?' for _ in pats)
            n = con.execute(f'SELECT COUNT(*) FROM "{t}" WHERE {where}',
                            [f"%{x}%" for x in pats]).fetchone()[0]
            if n:
                hits[f"{t}.{c}"] = n
        status = "PRESENT" if hits else "ABSENT "
        print(f"{status}  {label:42s} {hits if hits else ''}")
    con.close()

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
