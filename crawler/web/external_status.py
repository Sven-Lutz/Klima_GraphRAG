"""External status information (KWW/dena) and official legal context, kept apart from evidence.

Evidence classes are never merged:
- PRIMARY passages from municipal sources (claims with passage anchors);
- EXTERNAL_STATUS: KWW dataset row (secondary compilation, its own definitions, imputed dates);
- OFFICIAL_LEGAL_CONTEXT: Bayerischer Landtag Drs. 19/9659 (Staatsregierung answer), used to
  compute a statutory deadline from the official population (KWW column from Destatis GVZ).
A computed deadline is a reproducible calculation, not a municipal decision.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

VERSION = "external-status-v1"
LANDTAG = dict(
    document="Bayerischer Landtag, Drucksache 19/9659 (Antwort der Staatsregierung vom 23.01.2026)",
    url=(
        "https://www.bayern.landtag.de/www/ElanTextAblage_WP19/Drucksachen/"
        "Schriftliche%20Anfragen/19_0009659.pdf"
    ),
    sha256="354cfba02d1f0cb78effb712e7fcd83ea2141c710bf77825ee2895bd8e983b3c",
    passage=(
        "§ 4 Abs. 2 WPG setzt für die Erstellung der kommunalen Wärmeplanung folgende Fristen "
        "fest, die sich nach der Einwohnerzahl der einzelnen Kommune richten: 1. mehr als "
        "100 000 Einwohner: bis 30. Juni 2026 2. weniger als 100 000 Einwohner: bis 30. Juni 2028"
    ),
    notification=(
        "Gemäß § 10 AVEn haben die Gemeinden den beschlossenen und veröffentlichten Wärmeplan "
        "dem Landesamt für Maß und Gewicht (LMG) [...] innerhalb von drei Monaten nach "
        "Beschlussfassung anzuzeigen."
    ),
)
KWW_LABEL = {
    "abgeschlossen": (
        "abgeschlossen (laut KWW; umfasst auch nur angekündigte oder als Entwurf vorliegende Pläne)"
    ),
    "im Prozess": "im Prozess (laut KWW: Vorbereitung, Ausschreibung oder Durchführung)",
    "Stand unbekannt": "Stand unbekannt (laut KWW)",
}


def store(service):
    manifest = getattr(service, "manifest_path", None)
    if not manifest:
        return None
    folder = Path(manifest).resolve().parents[1] / "data" / "external"
    files = sorted(folder.glob("kww-status-*-v2.sqlite"))
    return files[-1] if files else None


def lookup(path, ids):
    with sqlite3.connect(f"file:{path}?immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        meta = dict(c.execute("SELECT key, value FROM metadata").fetchall())
        marks = ",".join("?" for _ in ids)
        rows = [dict(r) for r in c.execute(f"SELECT * FROM status WHERE ags IN ({marks})", ids)]
    return meta, {r["ags"]: r for r in rows}


def statutory_deadline(population):
    if population is None:
        return None
    return "2026-06-30" if population > 100000 else "2028-06-30"


def block(service, ids, names, want_deadline=False):
    """Structured external block for a turn, or None when no store is bound."""
    path = store(service)
    if path is None or not ids:
        return None
    meta, rows = lookup(path, list(ids))
    items, lines = [], []
    for ags in ids:
        row = rows.get(ags)
        name = names.get(ags, ags)
        if row is None:
            lines.append(f"• {name}: kein Eintrag im KWW-Datensatz.")
            continue
        status = KWW_LABEL.get(row["kww_status"], row["kww_status"])
        text = f"• {name}: Stand der Wärmeplanung {status}"
        if row["association_type"] and row["association_type"] != "verbandsfreie Gemeinde":
            text += f"; {row['association_type']} {row['association_name']}"
        if row["publication_date"]:
            precision = {
                "DAY_AS_REPORTED_BY_KWW": "",
                "DAY_OR_MONTH_IMPUTED_FIRST_OF_MONTH": ", Tag möglicherweise ergänzt",
                "POSSIBLY_YEAR_ONLY_IMPUTED_1_JUNE": ", möglicherweise nur Jahr bekannt",
            }.get(row["publication_date_precision"], "")
            text += f"; Veröffentlichung {row['publication_date']}{precision}"
        if row["final_report_public"] == 0:
            text += "; finaler Bericht laut KWW noch nicht öffentlich"
        deadline = statutory_deadline(row["population_gvz"]) if want_deadline else None
        if deadline:
            text += (
                f". Gesetzliche Frist (berechnet aus {row['population_gvz']:,} Einwohnern "
                f"und § 4 Abs. 2 WPG laut Landtagsdrucksache): {deadline}"
            ).replace(",", ".")
        lines.append(text + ".")
        items.append(
            dict(
                ags=ags,
                name=name,
                evidence_class="EXTERNAL_STATUS",
                kww_status=row["kww_status"],
                association=row["association_name"],
                association_type=row["association_type"],
                convoy_id=row["convoy_id"] or None,
                publication_date=row["publication_date"],
                publication_date_precision=row["publication_date_precision"],
                final_report_public=row["final_report_public"],
                plan_link=row["plan_link"],
                kww_last_edit=row["kww_last_edit"],
                row_sha256=row["row_sha256"],
                population_gvz=row["population_gvz"],
                computed_statutory_deadline=deadline,
                deadline_basis=LANDTAG if deadline else None,
            )
        )
    header = (
        f"Externe Statusangabe – KWW-Datensatz der dena (Stand {meta.get('dataset_date')}; "
        "Sekundärquelle, keine Beschlussunterlage):"
    )
    return dict(
        version=VERSION,
        dataset=dict(
            citation=meta.get("citation"),
            file_sha256=meta.get("file_sha256"),
            dataset_date=meta.get("dataset_date"),
            source_url=meta.get("source_url"),
            redistribution=meta.get("redistribution"),
            ground_truth_use=meta.get("ground_truth_use"),
            store=path.name,
        ),
        items=items,
        text="\n".join([header, *lines, "Quelle: " + (meta.get("citation") or "")]),
    )


_IN_PROGRESS = re.compile(
    r"derzeit|zurzeit|aktuell\s+(?:wird|läuft)|wird\s+(?:\w+\s+){0,4}erstellt|in\s+erstellung"
    r"|lässt\s+(?:\w+\s+){0,6}erstellen|hat\s+begonnen|gestartet",
    re.I,
)
_COMPLETED = re.compile(r"abgeschlossen|fertiggestellt|beschlossen|verabschiedet", re.I)


def conflicts(ext, claims):
    """Status contradictions between EXTERNAL_STATUS and PRIMARY passages (no adjudication)."""
    found = []
    for item in (ext or {}).get("items", []):
        own = [
            c
            for c in claims
            if item["ags"] in (c.get("evidence") or [{}])[0].get("municipality_ids", [])
        ]
        for c in own:
            quote = " ".join(e.get("quote", "") for e in c.get("evidence", []))
            primary_progress = bool(_IN_PROGRESS.search(quote)) and not _COMPLETED.search(quote)
            primary_done = bool(_COMPLETED.search(quote)) and not _IN_PROGRESS.search(quote)
            if (item["kww_status"] == "abgeschlossen" and primary_progress) or (
                item["kww_status"] == "im Prozess" and primary_done
            ):
                anchor = c["evidence"][0]
                found.append(
                    dict(
                        ags=item["ags"],
                        name=item["name"],
                        kind="STATUS_CONTRADICTION",
                        external=dict(
                            status=item["kww_status"],
                            kww_last_edit=item["kww_last_edit"],
                            row_sha256=item["row_sha256"],
                        ),
                        primary=dict(
                            evidence_id=anchor["evidence_id"],
                            quote=anchor["quote"][:300],
                            source_url=anchor.get("source_url"),
                            acquisition_or_snapshot=anchor.get("database_snapshot_id"),
                        ),
                        possible_explanation=(
                            "Unterschiedliche Stände: Die Gemeindeseite kann älter oder neuer sein "
                            "als die KWW-Bearbeitung; KWW zählt auch angekündigte Pläne als "
                            "abgeschlossen."
                        ),
                        adjudication="NOT_DECIDED_HUMAN_REVIEW_REQUIRED",
                    )
                )
                break
    return found


def conflict_text(found):
    parts = [
        f"{c['name']}: KWW „{c['external']['status']}“ (bearbeitet "
        f"{c['external']['kww_last_edit']}), Gemeindequelle: „{c['primary']['quote'][:140]}…“"
        for c in found
    ]
    return (
        "Widerspruch zwischen Quellen: "
        + "; ".join(parts)
        + ". Ich entscheide nicht, welche Angabe gilt; beide Belege sind angegeben."
    )
