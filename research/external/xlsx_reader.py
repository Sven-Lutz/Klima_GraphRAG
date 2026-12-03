"""Minimal read-only XLSX reader (stdlib zipfile + XML); no formulas evaluated, no macros.

Returns sheets as lists of rows (cell values as strings, shared strings resolved). Bounded:
refuses archives with oversized members (zip-bomb guard).
"""

from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
MAX_MEMBER = 200 * 1024 * 1024


def _col(ref):
    letters = re.match(r"[A-Z]+", ref).group()
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read(path):
    with zipfile.ZipFile(path) as z:
        if any(i.file_size > MAX_MEMBER for i in z.infolist()):
            raise ValueError("XLSX member exceeds bounded size")
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        sheets = {}
        for s in wb.find("m:sheets", NS):
            rid = s.get(f"{{{NS['r']}}}id")
            p = target[rid].lstrip("/")
            p = p if p.startswith("xl/") else "xl/" + p
            root = ET.fromstring(z.read(p))
            rows = []
            for row in root.iter(f"{{{NS['m']}}}row"):
                values = {}
                for c in row.findall("m:c", NS):
                    v = c.find("m:v", NS)
                    t = c.get("t")
                    if t == "inlineStr":
                        text = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                    elif v is None:
                        continue
                    elif t == "s":
                        text = shared[int(v.text)]
                    else:
                        text = v.text
                    values[_col(c.get("r"))] = text
                if values:
                    rows.append([values.get(i, "") for i in range(max(values) + 1)])
            sheets[s.get("name")] = rows
        return sheets
