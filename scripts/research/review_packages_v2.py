"""Review packages for /review import: answer-evidence cases and relation recall cases.

1. answer_evidence: real E2E research turns (question, answer, statements with source anchors,
   evidence class, generation mode). Reviewers judge support per statement.
2. relation (recall design): sampled heat-planning passages WITH and WITHOUT extracted graph
   candidates. Shown candidates are marked automatic/unreviewed; reviewers judge them AND record
   every missing relation as a correction ("missing_relations"), so recall can be estimated.
Deterministic sampling by seed; nothing is judged here; human_gold=false throughout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

PREDICATES = [
    "COMMISSIONED_FOR",
    "AUTHORS",
    "FUNDS",
    "ADOPTED_ON",
    "IMPLEMENTS",
    "TARGETS",
    "PARTNERS_WITH",
]


def h(seed, key):
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def answer_cases(turns_path, seed, limit):
    out = []
    for line in Path(turns_path).read_text().splitlines():
        t = json.loads(line)
        if (
            not t.get("claims")
            or t.get("visualization_spec")
            or (t.get("query_plan") or {}).get("intent") == "TEMPORAL"
        ):
            continue
        anchors = [e for c in t["claims"] for e in c["evidence"] if e.get("source_sha256")]
        if not anchors:
            continue
        out.append(
            dict(
                kind="answer_evidence",
                key=f"answer:{t['turn_id']}",
                payload=dict(
                    task=(
                        "Stützt jede Aussage ihre zitierte Quelle? Stimmen Gemeinde und Zeitbezug? "
                        "Fehlt eine wesentliche belegte Information?"
                    ),
                    question=t["question"],
                    effective_question=t.get("effective_question"),
                    answer=t.get("answer", "")[:4000],
                    answer_type=t.get("answer_type"),
                    generation=t.get("generation_provider"),
                    method=(t.get("query_plan") or {}).get("method"),
                    statements=[
                        dict(
                            text=c["text"][:1500],
                            evidence_ids=[e["evidence_id"] for e in c["evidence"]],
                        )
                        for c in t["claims"][:8]
                    ],
                    external_status=(t.get("external_status") or {}).get("text"),
                    snapshot=t.get("dataset_snapshot"),
                    system_label="AUTOMATIC_ANSWER_UNREVIEWED_NOT_GOLD",
                ),
                sources=[
                    dict(
                        sha256=e["source_sha256"],
                        unit_id=e.get("segment_id"),
                        quote=e["quote"][:2000],
                    )
                    for e in anchors[:10]
                ],
                split="human_annotation_candidate",
            )
        )
    out.sort(key=lambda o: h(seed, o["key"]))
    return out[:limit]


def relation_cases(graph_db, ledgers, seed, limit):
    with sqlite3.connect(f"file:{graph_db}?immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        rels = [
            dict(r)
            for r in c.execute(
                "SELECT r.*, s.label AS subject, o.label AS object FROM relations r "
                "JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id"
            )
        ]
    by_unit = {}
    for r in rels:
        by_unit.setdefault(r["unit_id"], []).append(r)
    units = {}
    for path in ledgers:
        with sqlite3.connect(f"file:{path}?immutable=1", uri=True) as c:
            for uid, sha, text, heading in c.execute(
                "SELECT unit_id, sha256, text, heading FROM units WHERE text LIKE '%ärmeplan%' "
                "AND (text LIKE '%beauftrag%' OR text LIKE '%beschl%' "
                "OR text LIKE '%gefördert%' OR text LIKE '%erstellt%')"
            ):
                units.setdefault(uid, (sha, text, heading))
    with_c = sorted((u for u in units if u in by_unit), key=lambda u: h(seed, u))
    without = sorted((u for u in units if u not in by_unit), key=lambda u: h(seed, u))
    chosen = with_c[: limit // 2] + without[: limit - min(limit // 2, len(with_c))]
    out = []
    for uid in chosen:
        sha, text, heading = units[uid]
        cands = by_unit.get(uid, [])
        out.append(
            dict(
                kind="relation",
                key=f"relation-recall:{uid}",
                payload=dict(
                    task=(
                        "Beurteilen Sie jede angezeigte Kandidatenrelation UND tragen Sie "
                        "jede im Text "
                        "belegte, aber fehlende Relation als Korrektur 'missing_relations' ein "
                        "(Subjekt | Prädikat | Objekt | Zeit)."
                    ),
                    allowed_predicates=PREDICATES,
                    passage=text[:3000],
                    heading=heading,
                    candidates=[
                        dict(
                            subject=r["subject"],
                            predicate=r["predicate"],
                            object=r["object"],
                            valid_time=r["valid_time"],
                            modality=r["modality"],
                            status=r["status"],
                            method=r["extraction_method"],
                        )
                        for r in cands
                    ],
                    candidate_count=len(cands),
                    sampling_stratum="WITH_CANDIDATES"
                    if cands
                    else "WITHOUT_CANDIDATES_RECALL_PROBE",
                    system_label="AUTOMATIC_CANDIDATES_UNREVIEWED_NOT_GOLD",
                ),
                sources=[dict(sha256=sha, unit_id=uid, quote=text[:2000])],
                split="human_annotation_candidate",
            )
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--turns", type=Path, required=True)
    ap.add_argument("--graph-db", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--answers", type=int, default=40)
    ap.add_argument("--relations", type=int, default=60)
    ap.add_argument("--seed", default="klima-review-v2")
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Fresh output required")
    m = json.loads(a.manifest.read_text())
    ledgers = [
        v["path"] for k, v in m["artifacts"].items() if k == "ledger" or k.startswith("source_")
    ]
    objects = answer_cases(a.turns, a.seed, a.answers) + relation_cases(
        a.graph_db, ledgers, a.seed, a.relations
    )
    a.output.mkdir(parents=True)
    for i in range(0, len(objects), 200):
        (a.output / f"import-batch-{i // 200 + 1:02d}.json").write_text(
            json.dumps(dict(objects=objects[i : i + 200]), ensure_ascii=False, indent=1)
        )
    manifest = dict(
        schema="klima-review-package-v2",
        seed=a.seed,
        snapshot=m["snapshot_id"],
        answer_cases=sum(o["kind"] == "answer_evidence" for o in objects),
        relation_cases=sum(o["kind"] == "relation" for o in objects),
        relation_recall_probes=sum(
            o["kind"] == "relation" and not o["payload"]["candidates"] for o in objects
        ),
        human_gold=False,
        next_step="Admin import via /review; two independent reviewers; adjudication",
    )
    (a.output / "PACKAGE.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
