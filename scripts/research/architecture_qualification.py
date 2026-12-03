"""Technical qualification of every retrieval architecture before any comparison is scaled.

For each arm and control case the running service is queried in an isolated conversation and
the trace is checked for: requested vs. effective method, recorded fallbacks, returned evidence,
and — for positive controls — whether the known evidence passage is returned. Positive controls
are derived deterministically from the relation store (each relation quotes a verbatim corpus
passage, so the passage provably exists); negative controls name an unknown place or ask for
information outside the corpus scope.

Verdict per arm (strict, architecture level):
  QUALIFIED        effective method == requested on all cases, no fallback, positive-control
                   hit rate >= --min-hit, no evidence returned for the unknown-place control
  FALLS_BACK       any case answered by another method (counted separately, never as success)
  NO_EVIDENCE      runs as requested but finds none of the positive controls
  NOT_QUALIFIED    otherwise
Technical receipts only; relevance of non-control evidence is NOT_EVALUATED.

  python -m scripts.research.architecture_qualification --relations <evidence.sqlite> \
      --output generated/<new-dir> [--cases 12] [--arms ...]
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from scripts.qa.conversation_e2e_suite import Client
from scripts.research.architecture_experiment import ARMS, fallback_used

TEMPLATES = {
    "COMMISSIONED_FOR": "Wer wurde in {place} mit der {topic} beauftragt?",
    "PREPARES": "Wer erstellt in {place} die {topic}?",
}
NEGATIVE = [
    dict(id="NEG_UNKNOWN_PLACE", kind="unknown_place",
         question="Wer wurde in Kleinwaldhausen am Zwergsee mit der Wärmeplanung beauftragt?"),
    dict(id="NEG_OUT_OF_SCOPE", kind="out_of_scope",
         question="Wie viele Einwohner hatte Nennslingen im Jahr 1850?"),
]


def positive_controls(relations_db: Path, n: int, seed: int, names: dict) -> list[dict]:
    with sqlite3.connect(f"file:{relations_db}?mode=ro", uri=True) as c:
        rows = c.execute(
            "SELECT r.relation_id, r.predicate, r.record_json, e.unit_id, e.source_sha256, e.text "
            "FROM relations r JOIN evidence e USING(evidence_id) ORDER BY r.relation_id"
        ).fetchall()
    cases, seen = [], set()
    for rid, pred, rec, unit, sha, text in rows:
        rec = json.loads(rec)
        ags = (rec.get("claim_scope_ags") or [None])[0]
        if not ags or ags not in names or (ags, unit) in seen:
            continue
        topic = "kommunalen Wärmeplanung" if "Wärmeplan" in text else None
        template = TEMPLATES.get(pred) or (TEMPLATES["PREPARES"] if "PREPAR" in pred else None)
        if not topic or not template:
            continue
        seen.add((ags, unit))
        cases.append(dict(id="POS_" + rid, kind="positive", relation_id=rid, predicate=pred,
                          ags=ags, expected_unit=unit, expected_sha256=sha,
                          question=template.format(place=names[ags], topic=topic)))
    random.Random(seed).shuffle(cases)
    return sorted(cases[:n], key=lambda c: c["id"])


CANDIDATE_TEMPLATES = {
    "HEAT_PLAN_STATUS": "Wie ist der Stand der kommunalen Wärmeplanung in {place}?",
    "COMMISSIONED_HEAT_PLANNING": "Wer wurde in {place} mit der Wärmeplanung beauftragt?",
}


def candidate_controls(graph_db: Path, n: int, seed: int, names: dict) -> list[dict]:
    """Controls from the rule-based heat-planning candidate graph (pilot-03 schema)."""
    with sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True) as c:
        rows = c.execute(
            "SELECT relation_id, subject_id, predicate, object_id, unit_id, source_sha256 "
            "FROM relations WHERE predicate IN ('HEAT_PLAN_STATUS','COMMISSIONED_HEAT_PLANNING')"
            " AND ambiguity IS NULL AND unit_id IS NOT NULL ORDER BY relation_id"
        ).fetchall()
    by_place = {}
    for rid, subj, pred, obj, unit, sha in rows:
        ags = subj.removeprefix("ags:") if subj.startswith("ags:") else obj.removeprefix("ags:")
        if ags in names:
            by_place.setdefault((ags, pred), []).append((rid, unit, sha))
    cases = []
    for (ags, pred), rels in sorted(by_place.items()):
        rid, _, sha = rels[0]
        cases.append(dict(id="CAND_" + rid[:12], kind="positive", origin="pilot-03",
                          predicate=pred, ags=ags,
                          expected_unit=[u for _, u, _ in rels], expected_sha256=sha,
                          question=CANDIDATE_TEMPLATES[pred].format(place=names[ags])))
    random.Random(seed).shuffle(cases)
    return sorted(cases[:n], key=lambda c: c["id"])


def relational_controls(graph_db: Path, n: int, seed: int, names: dict) -> list[dict]:
    """Shared-organisation (2-hop) controls from a topic-graph store (topic-graph-rules-v1).

    Question: which other municipalities work with the same organisation as <place>? Expected
    evidence: the edge units of the OTHER municipalities linked through that organisation. Only
    edges without ambiguity flags (no template text, municipality named in the quote).
    """
    with sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True) as c:
        rows = c.execute(
            "SELECT subject_id, object_id, unit_id FROM relations WHERE predicate IN "
            "('COMMISSIONED','PREPARES_OR_PARTNERS') AND (ambiguity IS NULL OR ambiguity='') "
            "AND unit_id IS NOT NULL ORDER BY relation_id").fetchall()
    by_org = {}
    for subj, org, unit in rows:
        ags = subj.removeprefix("ags:")
        if ags in names:
            by_org.setdefault(org, {}).setdefault(ags, set()).add(unit)
    cases = []
    for org, places in sorted(by_org.items()):
        if len(places) < 2:
            continue
        for ags in sorted(places)[:1]:  # one control per organisation (dependence)
            others = [u for a, units in places.items() if a != ags for u in units]
            cases.append(dict(id="REL_" + org[4:12] + "_" + ags[-4:], kind="positive",
                              origin="topic-graph-shared-org", ags=ags, organisation=org,
                              expected_unit=sorted(others),
                              question=f"Welche anderen Gemeinden arbeiten mit derselben "
                                       f"Organisation wie {names[ags]} zusammen?"))
    random.Random(seed).shuffle(cases)
    return sorted(cases[:n], key=lambda c: c["id"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8828")
    ap.add_argument("--relations", type=Path, required=True)
    ap.add_argument("--registry-db", type=Path, required=True,
                    help="base ledger with the official municipality frame (names)")
    ap.add_argument("--candidates", type=Path, help="pilot-03-schema candidate graph")
    ap.add_argument("--topic-graph", type=Path, help="topic-graph store for relational controls")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--cases", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--min-hit", type=float, default=0.5)
    ap.add_argument("--arms", default="B_bm25,C_dense,D_hybrid,E_graph_native,F_graphrag,"
                                       "G_structured_sql,K_auto_product")
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Output exists; runs are immutable")
    a.output.mkdir(parents=True)
    with sqlite3.connect(f"file:{a.registry_db}?mode=ro", uri=True) as c:
        names = {ags: json.loads(r)["name"] for ags, r in c.execute(
            "SELECT ags, record FROM municipalities")}
    cases = positive_controls(a.relations, a.cases, a.seed, names)
    for case in cases:
        case.update(origin="relations02", expected_unit=[case["expected_unit"]])
    if a.candidates:
        cases += candidate_controls(a.candidates, a.cases, a.seed, names)
    if a.topic_graph:
        cases += relational_controls(a.topic_graph, a.cases, a.seed, names)
    cases += NEGATIVE
    arms = a.arms.split(",")
    session = Client(a.base).call("GET", "/api/chat/session")[1]
    manifest = dict(schema="klima-architecture-qualification-v1",
                    commit=subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                          text=True).stdout.strip(),
                    snapshot=session.get("snapshot"), relations=str(a.relations),
                    arms={k: ARMS[k] for k in arms}, cases=cases, min_hit=a.min_hit,
                    params=dict(top_k=8, answer_mode="extractive"),
                    started_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    (a.output / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    rows = []
    with (a.output / "results.jsonl").open("w") as out:
        for arm in arms:
            for case in cases:
                c = Client(a.base)
                cid = c.call("POST", "/api/chat/conversations", {})[1]["id"]
                # GraphRAG is graph retrieval + generation by definition; it needs the generator.
                answer_mode = "configured" if arm == "F_graphrag" else "extractive"
                body = dict(question=case["question"], answer_mode=answer_mode, top_k=8,
                            **ARMS[arm])
                status, turn = c.call("POST", f"/api/chat/conversations/{cid}/turns", body,
                                      timeout=150)
                c.close()
                ev = [e for cl in turn.get("claims") or [] for e in cl.get("evidence", [])]
                trace = json.dumps(turn.get("trace") or {}, ensure_ascii=False)
                effective = (turn.get("query_plan") or {}).get("method")
                row = dict(
                    arm=arm, case=case["id"], kind=case["kind"], http=status,
                    requested=ARMS[arm].get("mode") or "auto", effective=effective,
                    fallback=fallback_used(turn) if status == 200 else None,
                    evidence=len(ev), answer_type=turn.get("answer_type"),
                    # Hit = expected unit among returned claims, or among retrieved trace items.
                    origin=case.get("origin"),
                    hit=(case["kind"] == "positive" and status == 200 and any(
                        u in trace or any(u in json.dumps(e) for e in ev)
                        for u in case["expected_unit"])),
                    hit_in_claims=(case["kind"] == "positive" and any(
                        u in json.dumps(e) for e in ev for u in case["expected_unit"])),
                )
                rows.append(row)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                print(json.dumps(row, ensure_ascii=False), flush=True)
    verdicts = {}
    by = defaultdict(list)
    for r in rows:
        by[r["arm"]].append(r)
    for arm, rs in by.items():
        pos = [r for r in rs if r["kind"] == "positive"]
        hits = sum(r["hit"] for r in pos)
        fallbacks = sum(bool(r["fallback"]) for r in rs)
        mismatched = sum(1 for r in rs if r["requested"] != "auto" and r["effective"]
                         and r["effective"] != r["requested"])
        unknown_ev = sum(r["evidence"] for r in rs if r["case"] == "NEG_UNKNOWN_PLACE")
        errors = sum(r["http"] != 200 for r in rs)
        if fallbacks or mismatched:
            verdict = "FALLS_BACK"
        elif pos and hits == 0:
            verdict = "NO_EVIDENCE"
        elif not errors and pos and hits / len(pos) >= a.min_hit and unknown_ev == 0:
            verdict = "QUALIFIED"
        else:
            verdict = "NOT_QUALIFIED"
        verdicts[arm] = dict(verdict=verdict, positive_hits=f"{hits}/{len(pos)}",
                             hits_in_claims=sum(r["hit_in_claims"] for r in pos),
                             fallbacks=fallbacks, method_mismatch=mismatched,
                             http_errors=errors, unknown_place_evidence=unknown_ev,
                             effective_methods=sorted({str(r["effective"]) for r in rs}),
                             # per control family: the single verdict mixes families that
                             # non-graph arms cannot structurally reach (2-hop relations)
                             hits_by_origin={
                                 o: f"{sum(r['hit'] for r in pos if r.get('origin') == o)}/"
                                    f"{sum(r.get('origin') == o for r in pos)}"
                                 for o in sorted({str(r.get('origin')) for r in pos})})
    (a.output / "VERDICTS.json").write_text(json.dumps(verdicts, indent=1))
    print(json.dumps(verdicts, indent=1))


if __name__ == "__main__":
    main()
