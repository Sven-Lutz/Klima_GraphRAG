"""Failure-chain diagnosis: is better evidence in the corpus than what the product retrieved?

For each question of a condition-B run, all units associated with the scoped municipalities
are scanned across every ledger of the workspace manifest (read-only) with a broad *topic
category* pattern. This is a diagnostic availability oracle, not a retriever and not a
relevance label: a pattern hit says the topic vocabulary occurs, not that the passage answers
the question. Output classifies each (question, municipality) pair:

  NO_UNITS                    municipality has no text units in the snapshot
  TOPIC_ABSENT                units exist, none matches the topic category
  TOPIC_PRESENT_NOT_RETRIEVED topical units exist, none of them among retrieved evidence
  TOPIC_RETRIEVED             at least one topical unit was retrieved

Usage:
  python -m research.frontier_comparison.evidence_availability \
      --run generated/.../B_x.jsonl --manifest <workspace.json> --out <report.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

# Topic categories of the exploratory selection; deliberately broad, category-level patterns.
TOPICS = {
    "heat_planning": r"wärmeplan|wärmenetz|fernwärme|nahwärme|wärmeversorgung|wärmewende",
    "heat_adaptation": r"hitze|klimaanpassung|hitzeschutz|überhitz|kühl|verschattung|trinkbrunnen",
    "climate_protection": r"klimaschutz|treibhausgas|co2|co₂|klimaneutral|energiewende|"
    r"photovoltaik|erneuerbar|energieeinspar",
    "climate_targets": r"klimaneutral|klimaziel|reduktionsziel|bis (?:zum jahr )?20[3-5]\d|"
    r"treibhausgasneutral|klimaschutzziel",
    "mobility": r"radverkehr|radweg|öpnv|mobilität|verkehrswende|carsharing|ladesäul|ladeinfra",
    "indicators": r"\d[\d.,]*\s*(?:t|tonnen|kwh|mwh|gwh|kwp|mw|%|prozent)\b.*?(?:co|emission|"
    r"energie|strom|wärme)|(?:co|emission|energie|strom|wärme).*?\d[\d.,]*\s*(?:t|tonnen|kwh|mwh|"
    r"gwh|kwp|mw|%)",
}
QUESTION_TOPICS = {
    "X01": ["mobility"],
    "X02": ["heat_planning"],
    "X03": ["heat_planning"],
    "X04": ["indicators", "climate_protection"],
    "X05": ["heat_planning"],
    "X06": ["heat_planning"],
    "X07": ["climate_protection"],
    "X08": ["climate_targets"],
    "X09": ["heat_planning"],
    "X10": ["climate_protection"],
    "X11": ["climate_protection", "climate_targets"],
    "X12": ["heat_planning"],
    "E01": ["heat_adaptation"],
    "E03": ["climate_protection"],
}


def ledgers(manifest: Path) -> list[Path]:
    data = json.loads(manifest.read_text())
    paths = [Path(data["artifacts"]["ledger"]["path"])]
    paths += [Path(p) for p in data.get("source_ledger_order", [])]
    return [p for p in dict.fromkeys(paths) if p.exists()]


def units_for(ags: str, dbs: list[Path]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for db in dbs:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT u.unit_id, u.text, u.heading, min(a.url) url FROM units u "
                "JOIN associations a USING(sha256) WHERE a.ags=? GROUP BY u.unit_id",
                (ags,),
            )
            for row in rows:
                key = hashlib.sha256(" ".join(row["text"].split()).encode()).hexdigest()
                out.setdefault(key, dict(row, ledger=db.parent.name))
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    return out


def sentence_like(text: str) -> bool:
    return bool(re.search(r"[.!?]\s*$", text.strip())) and len(text.split()) >= 8


def diagnose(run: Path, manifest: Path, selection: Path | None = None) -> list[dict]:
    dbs = ledgers(manifest)
    extra = {}
    if selection:
        extra = {
            q["id"]: [q["topic"]]
            for q in json.loads(selection.read_text())["questions"]
            if q.get("topic")
        }
    report = []
    for record in map(json.loads, run.open()):
        topics = QUESTION_TOPICS.get(record["id"]) or extra.get(record["id"])
        if not topics:
            continue
        pattern = re.compile("|".join(TOPICS[t] for t in topics), re.I)
        evidence = record.get("evidence") or []
        retrieved = {" ".join((e.get("text") or "").split())[:200] for e in evidence}
        # Proxy only: share of retrieved items that are full statements carrying topic vocabulary.
        statement_topical = sum(
            1 for e in evidence if sentence_like(e.get("text") or "") and pattern.search(e["text"])
        )
        for scope in record.get("scope") or []:
            ags = scope.get("ags") or scope.get("id")
            units = units_for(ags, dbs)
            topical = [u for u in units.values() if pattern.search(u["text"])]
            sentences = [u for u in topical if sentence_like(u["text"])]
            hit_retrieved = [
                u for u in topical if " ".join(u["text"].split())[:200] in retrieved
            ]
            state = (
                "NO_UNITS"
                if not units
                else "TOPIC_ABSENT"
                if not topical
                else "TOPIC_RETRIEVED"
                if hit_retrieved
                else "TOPIC_PRESENT_NOT_RETRIEVED"
            )
            sentences.sort(key=lambda u: -len(pattern.findall(u["text"])))
            report.append(
                dict(
                    id=record["id"],
                    municipality=scope.get("name"),
                    ags=ags,
                    units=len(units),
                    topical_units=len(topical),
                    topical_sentence_units=len(sentences),
                    retrieved_evidence=len(record.get("evidence") or []),
                    retrieved_topical=len(hit_retrieved),
                    retrieved_statement_topical=statement_topical,
                    state=state,
                    examples_not_retrieved=[
                        dict(url=u["url"], text=u["text"][:300])
                        for u in sentences
                        if " ".join(u["text"].split())[:200] not in retrieved
                    ][:3],
                )
            )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--selection", type=Path, default=None)
    args = parser.parse_args()
    report = diagnose(args.run, args.manifest, args.selection)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    for row in report:
        print(
            row["id"], row["municipality"], row["state"], "units", row["units"], "topical",
            row["topical_units"], "sentences", row["topical_sentence_units"], "retrieved_topical",
            row["retrieved_topical"], "statement_topical", row["retrieved_statement_topical"], "/",
            row["retrieved_evidence"],
        )


if __name__ == "__main__":
    main()
