"""Municipality x topic coverage matrix over a frozen snapshot (RQ1, read-only, deterministic).

Replaces the single heat-planning level ("L4: 1,253 without topic passage") by ten topics and
an explicit stage per municipality-topic pair:

  NO_SOURCE_IDENTIFIED      no official homepage candidate in the registry
  SOURCE_NOT_ACCESSIBLE     candidate known, acquisition blocked/unreachable/deferred
  NOT_ACQUIRED              reachable, but no document archived
  ACQUIRED_NOT_PARSED       documents archived, no text units
  TEXT_NO_TOPIC_MATCH       text units exist, none matches the topic vocabulary
  TOPIC_MENTION_ONLY        topic vocabulary only in headings/fragments
  TOPIC_STATEMENT           at least one full-sentence unit with topic vocabulary

Per pair it also records authority (best association authority of the topical units) and
temporal anchoring (a year 2000-2050 in a topical statement). Retrievability and sufficiency
for a research question are NOT computed here: they need retrieval runs and labels and are
reported as NOT_EVALUATED. A topic-vocabulary hit is not a verified answer; absence of a hit
is not absence of municipal activity.

Usage:
  python -m research.bavaria.topic_coverage --manifest <workspace.json> \
      --coverage-matrix <matrix-*.json> --out-dir <dir>
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "topic-coverage-v1"
TOPICS = {
    "heat_planning": r"wärmeplan|waermeplan|wärmenetz|fernwärm|nahwärm|wärmeversorg|wärmewende",
    "mitigation": r"klimaschutz|treibhausgasminder|co2-minder|co₂-minder|emissionsminder|"
    r"klimaschutzkonzept|klimaschutzmanage",
    "adaptation": r"klimaanpass|klimafolg|klimaresilien|starkregen|hochwasserschutz|überflutung",
    "heat_protection": r"hitzeschutz|hitzeaktionsplan|hitzewelle|hitzevorsorge|hitzetag|"
    r"trinkbrunnen|kühle orte|verschattung",
    "renewables": r"photovoltaik|solaranlage|solarpark|freiflächen-pv|windkraft|windenergie|"
    r"erneuerbare energie|biogas|wasserkraft|geothermie|wärmepumpe",
    "efficiency": r"energieeffizien|energieeinspar|energiesparen|sanierung|led-umrüst|"
    r"straßenbeleuchtung|energiemanagement|gebäudedämm",
    "emissions_indicators": r"treibhausgasbilanz|co2-bilanz|co₂-bilanz|energiebilanz|"
    r"tonnen co|t co2|t co₂|emissionen|energieverbrauch",
    "mobility": r"radverkehr|radweg|öpnv|nahverkehr|mobilitätskonzept|carsharing|ladesäul|"
    r"ladeinfrastruktur|e-mobilität|elektromobilität|verkehrswende",
    "targets": r"klimaneutral|treibhausgasneutral|klimaziel|reduktionsziel|bis (?:zum jahr )?20[3-5]\d",
    "implementation_monitoring": r"umsetzungsbericht|monitoring|controlling|sachstandsbericht|"
    r"fortschrittsbericht|maßnahmenkatalog|umgesetzt|in betrieb genommen|fertiggestellt",
}
COMPILED = {k: re.compile(v, re.I) for k, v in TOPICS.items()}
YEAR = re.compile(r"\b20[0-5]\d\b")
AUTHORITY_RANK = {
    "OFFICIAL_ADMINISTRATION_DOMAIN": 3,
    "OFFICIAL_DOMAIN_CANDIDATE_NOT_HUMAN_REVIEWED": 2,
    "CANDIDATE_HOST_ONLY": 1,
}
INACCESSIBLE = {
    "TECHNICALLY_UNREACHABLE",
    "ACCESS_RULES_BLOCKED",
    "ROBOTS_UNAVAILABLE",
    "CRAWL_DELAY_DEFERRED",
    "RESOURCE_DEFERRED",
}


def statement(text: str) -> bool:
    stripped = text.strip()
    return bool(re.search(r"[.!?…]$", stripped)) and len(stripped.split()) >= 6


def ledgers(manifest: Path) -> list[Path]:
    data = json.loads(manifest.read_text())
    paths = [Path(data["artifacts"]["ledger"]["path"])]
    paths += [Path(p) for p in data.get("source_ledger_order", [])]
    return [p for p in dict.fromkeys(paths) if p.exists()]


def scan(dbs: list[Path]):
    """Per AGS: documents, units, and per-topic (statements, mentions, dated, authority)."""
    docs: dict[str, set] = defaultdict(set)
    units: Counter = Counter()
    topic = defaultdict(lambda: defaultdict(lambda: dict(statements=0, mentions=0, dated=0,
                                                          authority=0)))
    seen: set[tuple[str, str]] = set()
    for db in dbs:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            for ags, sha in conn.execute("SELECT DISTINCT ags, sha256 FROM associations"):
                docs[ags].add(sha)
            rows = conn.execute(
                "SELECT a.ags, a.authority, u.text FROM units u JOIN associations a USING(sha256)"
            )
            for ags, authority, text in rows:
                key = (ags, hashlib.sha1(" ".join(text.split()).encode()).hexdigest())
                if key in seen:
                    continue
                seen.add(key)
                units[ags] += 1
                full = statement(text)
                for name, pattern in COMPILED.items():
                    if pattern.search(text):
                        cell = topic[ags][name]
                        cell["statements" if full else "mentions"] += 1
                        if full and YEAR.search(text):
                            cell["dated"] += 1
                        cell["authority"] = max(cell["authority"],
                                                AUTHORITY_RANK.get(authority or "", 0))
        except sqlite3.OperationalError:
            continue
        finally:
            conn.close()
    return docs, units, topic


def stage(record: dict, documents: int, units: int, cell: dict) -> str:
    if not record.get("homepage_candidate") and not documents:
        return "NO_SOURCE_IDENTIFIED"
    if not documents:
        return (
            "SOURCE_NOT_ACCESSIBLE"
            if record.get("crawl_status") in INACCESSIBLE
            else "NOT_ACQUIRED"
        )
    if not units:
        return "ACQUIRED_NOT_PARSED"
    if cell["statements"]:
        return "TOPIC_STATEMENT"
    if cell["mentions"]:
        return "TOPIC_MENTION_ONLY"
    return "TEXT_NO_TOPIC_MATCH"


def build(manifest: Path, coverage_matrix: Path, registry_db: Path | None = None) -> dict:
    frame = {r["ags"]: r for r in json.loads(coverage_matrix.read_text())}
    homepages = {}
    if registry_db:
        conn = sqlite3.connect(f"file:{registry_db}?mode=ro", uri=True)
        homepages = {
            ags: json.loads(rec).get("homepage_candidate")
            for ags, rec in conn.execute("SELECT ags, record FROM municipalities")
        }
    docs, units, topic = scan(ledgers(manifest))
    rows = []
    for ags, base in sorted(frame.items()):
        record = dict(base, homepage_candidate=homepages.get(ags, True))
        for name in TOPICS:
            cell = topic[ags][name] if ags in topic else dict(statements=0, mentions=0,
                                                              dated=0, authority=0)
            rows.append(dict(
                ags=ags, name=base["name"], region=base.get("region"),
                population=base.get("population"), topic=name,
                stage=stage(record, len(docs.get(ags, ())), units.get(ags, 0), cell),
                documents=len(docs.get(ags, ())), units=units.get(ags, 0),
                topic_statements=cell["statements"], topic_mentions=cell["mentions"],
                dated_statements=cell["dated"],
                authority={3: "OFFICIAL_DOMAIN", 2: "OFFICIAL_CANDIDATE", 1: "CANDIDATE_HOST_ONLY",
                           0: "UNRESOLVED"}[cell["authority"]] if cell["statements"] or
                cell["mentions"] else "NOT_APPLICABLE",
                temporal="DATED_STATEMENT" if cell["dated"] else (
                    "UNRESOLVED" if cell["statements"] else "NOT_APPLICABLE"),
                retrievable="NOT_EVALUATED", sufficient_for_question="NOT_EVALUATED",
            ))
    summary = dict(
        schema=VERSION, manifest=str(manifest), coverage_matrix=str(coverage_matrix),
        snapshot=json.loads(manifest.read_text()).get("snapshot_id"),
        municipalities=len(frame), topics=list(TOPICS),
        stage_by_topic={
            name: dict(Counter(r["stage"] for r in rows if r["topic"] == name)) for name in TOPICS
        },
        municipalities_with_any_topic_statement=len(
            {r["ags"] for r in rows if r["stage"] == "TOPIC_STATEMENT"}
        ),
        limits=[
            "Topic vocabulary is a category-level pattern, not a verified answer.",
            "No match is not evidence that a municipality has no activity on the topic.",
            "Retrievability and sufficiency require retrieval runs and labels: NOT_EVALUATED.",
        ],
    )
    return dict(summary=summary, rows=rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--coverage-matrix", type=Path, required=True)
    parser.add_argument("--registry-db", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.manifest, args.coverage_matrix, args.registry_db)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / "topic_matrix.csv").open("w", newline="", encoding="utf-8") as sink:
        writer = csv.DictWriter(sink, fieldnames=list(result["rows"][0]))
        writer.writeheader()
        writer.writerows(result["rows"])
    (args.out_dir / "topic_summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=1) + "\n"
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
