"""Owner-facing frontier-benchmark packages, separated by what they may contain.

* Condition A package: exact natural questions + execution protocol + empty response
  template. Contains no KlimaRAG output, no evidence and no reference answer, so it can be
  handed out without exposing the system under test or any restricted material.
* Condition C inventory: one row per evidence item that a condition-C packet would transmit,
  with a transmission class. The script never decides that transmission is permitted; it
  only separates items needing an owner decision from items that need none.
* Condition C-URL alternative: the same frozen sources referenced by public URL only (no
  archived text). This is a *different experimental condition* (the frontier product fetches
  the live page, which may have changed) and must be recorded as such.

Usage:
  python -m research.frontier_comparison.owner_packages \
      --selection research/frontier_comparison/exploratory_v1.json \
      --c-run generated/frontier-exploratory-20261124/runs/B_for_C_20261124.jsonl \
      --a-out research/frontier_comparison/condition_A_package \
      --c-out generated/<dir>/condition_C_inventory
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from research.frontier_comparison.kit import PROMPT_A, _all_questions

PROTOCOL_A = """# Bedingung A — Ausführungsprotokoll (Owner, manuell)

Ziel: die Antworten eines allgemeinen Frontier-LLM-Produkts **mit eingebauter Websuche** auf
dieselben natürlichen Fragen erfassen, die KlimaRAG (Bedingung B) beantwortet hat. Dieses
Paket enthält bewusst **keine** KlimaRAG-Antworten, Belege oder Referenzantworten.

## Vor dem Start

1. Produkt und Modell festlegen (z. B. ChatGPT, Claude, Gemini) und für alle Fragen
   beibehalten. Websuche bzw. Recherche-Funktion **einschalten**.
2. Personalisierung/Erinnerungen des Kontos nach Möglichkeit **ausschalten**
   (sonst im Template notieren).
3. Keine KlimaRAG-Ausgaben vorher ansehen, um die Eingabe nicht zu beeinflussen.

## Je Frage

1. **Neuen Chat** öffnen. Den Prompt aus `QUESTIONS.md` **unverändert** einfügen.
2. Stoppuhr: Zeit bis zum ersten sichtbaren Antworttext und bis zur fertigen Antwort
   notieren (Sekunden, gerundet).
3. Keine Rückfragen beantworten, außer das Produkt verweigert ohne Antwort; dann einmal
   „Bitte beantworte die Frage so gut wie möglich.“ senden und dies notieren.
4. Antworttext **vollständig** kopieren, einschließlich der angezeigten Quellen/URLs.
5. In `responses_A_template.jsonl` eintragen: Produkt, im UI angezeigtes Modell, Datum,
   Websuche an/aus, Zeiten, Antworttext, Quellenliste, Auffälligkeiten.

## Nach dem Lauf

* Datei unverändert neben den Bedingung-B-Läufen ablegen (Ordner `generated/…`, ignoriert).
* Bewertung erfolgt später verblindet; bitte keine eigenen Korrekturen in den Antworttext.

Hinweis: Die Antworten des Frontier-Produkts sind Daten Dritter; sie werden nicht
veröffentlicht, solange keine Rechteklärung vorliegt.
"""


def build_a(selection: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    questions = _all_questions(selection)
    parts = ["# Bedingung A — Fragen (Prompts unverändert einfügen)\n"]
    template = []
    for q in questions:
        parts.append(f"\n## {q['id']}\n\n```text\n{PROMPT_A.format(question=q['natural_question'])}```\n")
        template.append(
            dict(
                id=q["id"],
                condition="A",
                product="",
                model_shown_in_ui="",
                date="",
                web_search=True,
                personalization_off=None,
                seconds_to_first_text=None,
                seconds_to_complete=None,
                follow_up_sent=False,
                response_text="",
                cited_sources=[],
                notes="",
                entered_by="",
            )
        )
    (out / "PROTOCOL.md").write_text(PROTOCOL_A, encoding="utf-8")
    (out / "QUESTIONS.md").write_text("".join(parts), encoding="utf-8")
    (out / "responses_A_template.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in template), encoding="utf-8"
    )
    manifest = {
        "schema": "frontier-condition-a-package-v1",
        "selection_sha256": hashlib.sha256(
            json.dumps(selection, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "prompt_template_sha256": hashlib.sha256(PROMPT_A.encode()).hexdigest(),
        "questions": [q["id"] for q in questions],
        "contains": ["questions", "protocol", "empty response template"],
        "excludes": ["KlimaRAG answers", "evidence excerpts", "reference answers"],
    }
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def transmission_class(item: dict) -> tuple[str, str]:
    url = item.get("url") or ""
    host = urlsplit(url).hostname or ""
    if "kww" in (item.get("evidence_id") or "").casefold() or "kww" in host or "dena" in host:
        return (
            "OWNER_DECISION_REQUIRED",
            "KWW/dena dataset content: NO_WHOLESALE_PUBLICATION; aggregates or single rows only",
        )
    if url.startswith("http"):
        return (
            "OWNER_DECISION_REQUIRED",
            "Excerpt of an archived public web page/document (LOCAL_RESEARCH_ONLY; "
            "ORIGINAL_REDISTRIBUTION_NOT_CLEARED). Short quotation; URL is public.",
        )
    return ("NOT_TRANSMISSIBLE", "No public source locator; private or derived material")


def build_c_inventory(selection: dict, run: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    asked = {q["id"]: q for q in _all_questions(selection)}
    rows, url_rows = [], []
    for record in map(json.loads, run.open(encoding="utf-8")):
        if record["id"] not in asked:
            continue
        for item in record.get("evidence") or []:
            if item.get("kept_by_product") is False:
                continue
            cls, reason = transmission_class(item)
            text = item.get("text") or ""
            rows.append(
                dict(
                    id=record["id"],
                    rank=item.get("rank"),
                    evidence_id=item.get("evidence_id"),
                    url=item.get("url"),
                    host=urlsplit(item.get("url") or "").hostname,
                    date=item.get("date"),
                    excerpt_chars=len(text),
                    excerpt_sha256=hashlib.sha256(text.encode()).hexdigest(),
                    transmission_class=cls,
                    reason=reason,
                )
            )
            if (item.get("url") or "").startswith("http"):
                url_rows.append((record["id"], item["url"]))
    with (out / "condition_C_inventory.csv").open("w", newline="", encoding="utf-8") as sink:
        writer = csv.DictWriter(sink, fieldnames=list(rows[0]) if rows else ["id"])
        writer.writeheader()
        writer.writerows(rows)
    # C-URL alternative: public locators only, no archived text (separate condition).
    by_q: dict[str, list[str]] = {}
    for qid, url in url_rows:
        by_q.setdefault(qid, [])
        if url not in by_q[qid]:
            by_q[qid].append(url)
    parts = [
        "# Bedingung C-URL — Frontier-LLM mit denselben Quellen (nur öffentliche URLs)\n\n",
        "Eigene experimentelle Bedingung, **nicht** identisch mit C: Das Produkt ruft die "
        "Live-Seite ab, die sich seit der Archivierung geändert haben kann. Websuche nur zum "
        "Öffnen der genannten URLs verwenden; Datum notieren.\n",
    ]
    for qid, urls in by_q.items():
        q = asked[qid]["natural_question"]
        listing = "\n".join(f"[{i}] {u}" for i, u in enumerate(urls, 1))
        parts.append(
            f"\n## {qid}\n\n```text\nBeantworte die Frage ausschließlich anhand der folgenden "
            f"Quellen (öffne sie). Belege jede Aussage mit der Quellennummer, nenne das Datum der "
            f"Quelle und sage ausdrücklich, was die Quellen nicht beantworten.\n\nFrage: {q}\n\n"
            f"Quellen:\n{listing}\n```\n"
        )
    (out / "condition_C_URL.md").write_text("".join(parts), encoding="utf-8")
    summary = {
        "items": len(rows),
        "questions": len({r["id"] for r in rows}),
        "by_class": {
            c: sum(r["transmission_class"] == c for r in rows)
            for c in sorted({r["transmission_class"] for r in rows})
        },
        "hosts": sorted({r["host"] for r in rows if r["host"]}),
        "source_run": str(run),
        "source_run_sha256": hashlib.sha256(run.read_bytes()).hexdigest(),
    }
    (out / "SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--c-run", type=Path, required=True)
    parser.add_argument("--a-out", type=Path, required=True)
    parser.add_argument("--c-out", type=Path, required=True)
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    build_a(selection, args.a_out)
    print(json.dumps(build_c_inventory(selection, args.c_run, args.c_out), indent=2))


if __name__ == "__main__":
    main()
