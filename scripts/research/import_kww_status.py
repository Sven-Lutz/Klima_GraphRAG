"""Versioned import of the KWW status-quo dataset (dena/KWW) for Bavarian municipalities.

External status information, NOT a primary decision document and NOT independent ground truth:
it must not be used as research gold for questions answered from it (leakage). Per row we keep
file SHA-256, dataset date, citation, terms, KWW's own definitions and imputation flags:

- KWW fills a missing day with the 1st of the month and a missing month with 1 June, so a
  date on the 1st is DAY_OR_MONTH_IMPUTED and 1 June is POSSIBLY_YEAR_ONLY_IMPUTED;
- "abgeschlossen" includes plans only announced as finished or available as draft
  (link note "finaler Abschlussbericht noch nicht öffentlich einsehbar");
- "Aktualität" is KWW's editing date, never an event date.

Terms (sheet 1, §3/§4): scientific and organisation-internal use permitted with citation;
copies or parallel offers of the atlas (wholly or in large parts) and commercial use are not.
Hence redistribution=LOCAL_RESEARCH_ONLY_NO_WHOLESALE_PUBLICATION.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from research.external.xlsx_reader import read

CITATION = (
    "Deutsche Energie-Agentur GmbH (dena) (Hrsg.) (dena, 2026) Datensatz zum Status quo der "
    "Kommunalen Wärmeplanung des KWW-Wärmewendeatlas. Berlin."
)
DDL = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE status(ags TEXT PRIMARY KEY, name TEXT, kww_status TEXT, association_key TEXT,
  association_name TEXT, association_type TEXT, convoy_id TEXT, convoy_member TEXT,
  nki_funding TEXT, plan_link TEXT, final_report_public INTEGER, publication_date TEXT,
  publication_date_precision TEXT, publication_year TEXT, kww_last_edit TEXT,
  in_registry INTEGER, row_sha256 TEXT, population_gvz INTEGER, wpg_size TEXT);
"""


def excel_date(value):
    if not value or not value.replace(".", "").isdigit():
        return None
    return (date(1899, 12, 30) + timedelta(days=int(float(value)))).isoformat()


def precision(iso):
    if not iso:
        return "NONE"
    if iso[5:] == "06-01":
        return "POSSIBLY_YEAR_ONLY_IMPUTED_1_JUNE"
    if iso[8:] == "01":
        return "DAY_OR_MONTH_IMPUTED_FIRST_OF_MONTH"
    return "DAY_AS_REPORTED_BY_KWW"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", type=Path, required=True)
    ap.add_argument("--registry-ledger", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--source-url", required=True)
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Store exists; imports are versioned, never overwritten")
    raw = a.xlsx.read_bytes()
    sheets = read(a.xlsx)
    cover = [" ".join(c for c in r if c) for r in sheets["Deckblatt & Nutzungsbedingungen"]]
    stand_raw = next((cover[i + 1] for i, t in enumerate(cover) if t.startswith("Stand des")), "")
    terms = next((t for t in cover if t.startswith("1. Geltungsbereich")), "")
    rows = sheets["Datensatz Status quo KWP"]
    head = rows[0]
    data = [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in rows[1:]]
    with sqlite3.connect(f"file:{a.registry_ledger}?immutable=1", uri=True) as c:
        registry = {r[0] for r in c.execute("SELECT ags FROM municipalities")}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.output.with_suffix(".building")
    out = sqlite3.connect(tmp)
    out.executescript(DDL)
    imported = 0
    for d in data:
        if d["Bundesland kurz"] != "BY":
            continue
        ags = d["Gemeindeschlüssel"].strip()
        pub = excel_date(d["Datum der Veröffentlichung"])
        link = d["Link Wärmeplan"].strip()
        out.execute(
            "INSERT INTO status VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ags,
                d["Gemeindename"],
                d["Stand in der KWP"],
                d["Verbandsschlüssel"],
                d["Verbandsname"],
                d["Verbandstyp"].strip(),
                d["Konvoi ID"],
                d["Konvoimitgliedschaft"],
                d["NKI-Förderung"],
                link if link.startswith("http") else None,
                0 if "noch nicht öffentlich" in link else (1 if link.startswith("http") else None),
                pub,
                precision(pub),
                d["Jahr der Veröffentlichung"] or None,
                excel_date(d["Aktualität"]),
                int(ags in registry),
                hashlib.sha256(
                    json.dumps(d, sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest(),
                int(d["Einwohnendenzahl nach GVZ"])
                if d["Einwohnendenzahl nach GVZ"].isdigit()
                else None,
                d["Größe nach WPG"] or None,
            ),
        )
        imported += 1
    meta = dict(
        schema="klima-external-status-kww-v2",
        population_source="KWW column Einwohnendenzahl nach GVZ (Destatis Gemeindeverzeichnis)",
        source_url=a.source_url,
        file_sha256=hashlib.sha256(raw).hexdigest(),
        file_bytes=len(raw),
        dataset_date=excel_date(stand_raw) or stand_raw,
        citation=CITATION,
        terms_excerpt=terms[:3000],
        redistribution="LOCAL_RESEARCH_ONLY_NO_WHOLESALE_PUBLICATION",
        evidence_class="EXTERNAL_STATUS_INFORMATION_NOT_PRIMARY_DECISION",
        ground_truth_use="FORBIDDEN_FOR_QUESTIONS_ANSWERED_FROM_THIS_SOURCE",
        bavaria_rows=imported,
        imported_at=date.today().isoformat(),
    )
    out.executemany("INSERT INTO metadata VALUES (?,?)", [(k, str(v)) for k, v in meta.items()])
    out.commit()
    out.close()
    tmp.rename(a.output)
    print(
        json.dumps(
            {k: v for k, v in meta.items() if k != "terms_excerpt"}, indent=1, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
