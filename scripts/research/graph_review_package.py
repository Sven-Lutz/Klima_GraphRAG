"""Self-contained review package for candidate graph relations (no decisions are filled in).

Each item carries the full source unit text, neighbouring units as context, source URL,
document and unit hashes, AGS/district, extraction rule, a machine-generated rationale and
alternative readings. Reviewers (human or an independent model, recorded as such) judge from
the original wording, not from summaries. Status is never changed by this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

RATIONALE = {
    "COMMISSIONED_HEAT_PLANNING": "Satz nennt eine Beauftragung im Zusammenhang mit Wärmeplanung "
    "und eine Organisation mit Rechtsform/Institutionsbezeichnung; Auftraggeber = Gemeinde des "
    "Quellrahmens, im Satz oder in der Überschrift namentlich genannt.",
    "PREPARES_HEAT_PLAN_FOR": "Satz nennt Erstellung/Erarbeitung einer Wärmeplanung und eine "
    "Organisation; Begünstigte = Gemeinde des Quellrahmens, namentlich genannt.",
    "HEAT_PLAN_STATUS": "Satz enthält ein Statussignal (Beschluss, Abschluss, Frist/Absicht) zur "
    "Wärmeplanung der namentlich genannten Gemeinde.",
}
ALTERNATIVES = {
    "COMMISSIONED_HEAT_PLANNING": [
        "Auftraggeber ist ein Verbund, Landkreis oder Stadtwerk, nicht die Gemeinde selbst",
        "Organisation ist Fördermittelgeber oder Projektträger, nicht Auftragnehmer",
        "Auftrag betrifft ein anderes Planwerk (z. B. Energienutzungsplan)",
    ],
    "PREPARES_HEAT_PLAN_FOR": [
        "Organisation unterstützt nur (Beratung, Netzdaten), erstellt nicht",
        "Plan gilt für einen Verbund oder Teilgebiet, nicht für die ganze Gemeinde",
    ],
    "DECIDED_TO_PREPARE": [
        "Beschluss betrifft Förderantrag oder Teilnahme, nicht die Erstellung selbst",
        "Satz zitiert einen Mustertext (z. B. Textbaustein eines Dienstleisters)",
    ],
    "PLAN_ADOPTED": [
        "Beschluss betrifft Entwurf, Auslegung oder Zwischenstand, nicht den finalen Wärmeplan",
    ],
    "COMPLETED_REPORTED": [
        "Nur ein Link/Titel 'Abschlussbericht' ohne Beleg, dass der Plan abgeschlossen ist",
        "Abschluss eines Teilschritts (Bestandsanalyse, Umfrage), nicht der Planung",
    ],
    "DEADLINE_OR_INTENDED": [
        "Gesetzliche Frist allgemein, nicht gemeindespezifischer Plan",
    ],
}


def ro(path):
    c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--include-candidates",
        action="store_true",
        help="also package CANDIDATE relations (needed for unbiased per-type error rates)",
    )
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    m = json.loads(args.manifest.read_text())
    ledgers = [m["artifacts"]["ledger"]["path"], *m.get("source_ledger_order", [])]
    units, urls, munis = {}, {}, {}
    for ledger in ledgers:
        with ro(ledger) as c:
            for r in c.execute("SELECT ags, record FROM municipalities"):
                munis.setdefault(r["ags"], json.loads(r["record"]))
            for r in c.execute("SELECT sha256, url FROM associations"):
                urls.setdefault(r["sha256"], r["url"])
    with ro(args.store) as g:
        rows = [
            dict(r)
            for r in g.execute(
                "SELECT r.*, s.label subject_label, s.entity_type subject_type, "
                "o.label object_label, o.entity_type object_type FROM relations r "
                "JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id "
                "WHERE r.source_sha256 IS NOT NULL AND r.status IN ("
                + (
                    "'HUMAN_REVIEW_PENDING','CANDIDATE'"
                    if args.include_candidates
                    else "'HUMAN_REVIEW_PENDING'"
                )
                + ") ORDER BY r.predicate, r.relation_id"
            )
        ]
    needed = {r["source_sha256"] for r in rows}
    for ledger in ledgers:
        with ro(ledger) as c:
            for sha in needed:
                for u in c.execute(
                    "SELECT unit_id, sha256, ordinal, text, heading, page_ref FROM units "
                    "WHERE sha256=? ORDER BY ordinal",
                    (sha,),
                ):
                    units.setdefault(sha, {})[u["unit_id"]] = dict(u)
    items, md = [], ["# Graph-Review-Paket (Kandidaten, nicht verifiziert)\n"]
    for n, r in enumerate(rows, 1):
        doc_units = sorted(units.get(r["source_sha256"], {}).values(), key=lambda u: u["ordinal"])
        idx = next(i for i, u in enumerate(doc_units) if u["unit_id"] == r["unit_id"])
        unit = doc_units[idx]
        ags = next((x[4:] for x in (r["subject_id"], r["object_id"]) if x.startswith("ags:")), None)
        muni = munis.get(ags, {})
        modality_key = r["object_label"] if r["predicate"] == "HEAT_PLAN_STATUS" else r["predicate"]
        item = dict(
            review_id=f"R{n:03d}",
            relation_id=r["relation_id"],
            status=r["status"],
            relation=dict(
                subject=dict(id=r["subject_id"], type=r["subject_type"], label=r["subject_label"]),
                predicate=r["predicate"],
                object=dict(id=r["object_id"], type=r["object_type"], label=r["object_label"]),
            ),
            municipality=dict(
                ags=ags,
                name=muni.get("name"),
                official_name=muni.get("official_name"),
                district=muni.get("district"),
                district_key=ags[:5] if ags else None,
            ),
            source=dict(
                document_sha256=r["source_sha256"],
                url=urls.get(r["source_sha256"]),
                unit_id=r["unit_id"],
                unit_text_sha256=hashlib.sha256(unit["text"].encode()).hexdigest(),
                heading=unit["heading"],
                section_ordinal=unit["ordinal"],
                page_ref=unit["page_ref"],
            ),
            quote=r["quote"],
            unit_full_text=unit["text"],
            context_before=[u["text"] for u in doc_units[max(0, idx - 2) : idx]],
            context_after=[u["text"] for u in doc_units[idx + 1 : idx + 3]],
            valid_time=r["valid_time"],
            modality=r["modality"],
            extraction=dict(method=r["extraction_method"], checks=json.loads(r["checks"])),
            ambiguity=r["ambiguity"],
            machine_rationale=RATIONALE.get(r["predicate"]),
            alternative_readings=ALTERNATIVES.get(modality_key, [])
            + ALTERNATIVES.get(r["predicate"], []),
            decision=None,
            corrected_relation=None,
            reviewer=None,
            reviewer_kind=None,
            note=None,
        )
        items.append(item)
        md += [
            f"## {item['review_id']} · {r['predicate']}",
            f"**{r['subject_label']}** → `{r['predicate']}` → **{r['object_label']}**  ",
            f"Gemeinde: {muni.get('name')} (AGS {ags}, Landkreis {muni.get('district')})  ",
            f"Quelle: {item['source']['url']}  ",
            f"Dokument-SHA-256: `{r['source_sha256']}` · Abschnitt {unit['ordinal']}"
            + (f" · Seite {unit['page_ref']}" if unit["page_ref"] else "")
            + f" · Überschrift: {unit['heading'] or '—'}  ",
            f"Zeit: {r['valid_time'] or '—'} · Modalität: {r['modality']} · Regel: "
            f"{r['extraction_method']}\n",
            "**Zitat (wörtlich):**\n",
            "> " + r["quote"].replace("\n", " ") + "\n",
            "**Kontext davor:**\n",
            *["> " + t.replace("\n", " ") for t in item["context_before"]],
            "",
            "**Vollständiger Abschnitt:**\n",
            "> " + unit["text"].replace("\n", " ") + "\n",
            "**Kontext danach:**\n",
            *["> " + t.replace("\n", " ") for t in item["context_after"]],
            "",
            f"Maschinelle Begründung: {item['machine_rationale']}  ",
            "Alternative Lesarten: " + "; ".join(item["alternative_readings"]) + "\n",
            "Entscheidung: ☐ korrekt ☐ korrekt mit Korrektur ☐ falsch ☐ nicht entscheidbar\n",
        ]
    (args.output / "REVIEW_ITEMS.jsonl").write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items)
    )
    (args.output / "REVIEW_PACKAGE.md").write_text("\n".join(md))
    (args.output / "INSTRUCTIONS.md").write_text(
        "# Anleitung\n\nJede Relation am wörtlichen Zitat und Kontext prüfen. `decision`: "
        "`CORRECT`, `CORRECT_WITH_FIX` (dann `corrected_relation`), `WRONG`, `UNDECIDABLE`. "
        "`reviewer_kind`: `human` oder `independent_model:<name>`. Eine Modellprüfung ist "
        "**keine** menschliche Verifikation; nur `human`-Entscheidungen mit Kürzel dürfen über "
        "`apply_review` zu HUMAN_VERIFIED/REJECTED führen. Modelle dürfen nur als zusätzliche, "
        "getrennt berichtete Prüfung dienen.\n"
    )
    print(len(items), "items")


if __name__ == "__main__":
    main()
