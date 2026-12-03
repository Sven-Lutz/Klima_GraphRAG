"""Read-only audit of the 96 source-linked V3 candidate tasks (provenance, exposure, bias,
strata, dependency components, split eligibility).

Inputs are explicit: the private pool JSON, run configurations that list executed task IDs,
the exploratory selection (task_id_suffix binding), the holdout registration (question text
only; it carries no labels) and the workspace manifest (municipality metadata and seed-unit
continuity). Output is an aggregate JSON written below ``generated/reference-drafts/``.

Eligibility is a rule-based DESIGN PROPOSAL for the owner, not a frozen split.

Usage:
  python -m research.reference_answers.pool_audit --pool <v3-scientific-benchmark-01.json> \
      --run-config <run>/configuration.json [...] --selection <exploratory_v1.json> \
      --manifest <workspace.json> --out generated/reference-drafts/pool-audit/<file>.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from research.reference_answers import require_private_output
from research.reference_answers.draft import (
    TASK_FAMILIES,
    connect_ro,
    file_sha256,
    open_workspace,
    sha256_text,
)

# AGENTS.md / HUMAN_REVIEW_PROTOCOL.md: these cases remain development regardless of freezes.
EXPOSED_NAMES = ("Nennslingen", "Vorra", "Brunn", "Laaber", "Günzburg", "Affing", "Stammbach",
                 "Pottenstein", "Amberg")
SIZE_CLASSES = ((2000, "<2,000"), (5000, "2,000-5,000"), (20000, "5,000-20,000"),
                (10**9, ">=20,000"))


def size_class(population: int | None) -> str:
    if population is None:
        return "unknown"
    return next(label for bound, label in SIZE_CLASSES if population < bound)


class UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def components(tasks: list[dict], keys_of) -> list[list[str]]:
    """Connected components of tasks sharing any key returned by ``keys_of(task)``."""
    uf = UnionFind([t["task_id"] for t in tasks])
    owner: dict[str, str] = {}
    for task in tasks:
        for key in keys_of(task):
            if key in owner:
                uf.union(owner[key], task["task_id"])
            else:
                owner[key] = task["task_id"]
    groups = defaultdict(list)
    for task in tasks:
        groups[uf.find(task["task_id"])].append(task["task_id"])
    return sorted((sorted(g) for g in groups.values()), key=lambda g: (-len(g), g[0]))


def question_topic(question: str) -> str | None:
    match = re.search(r"\bzu (.+?) (?:in|dokumentiert|lassen|sind|zuständig)\b", question)
    return match.group(1) if match else None


def seed_hosts(ws, tasks: list[dict]) -> dict[str, set[str]]:
    """Source SHA -> registrable hosts of its associations in the current manifest ledgers."""
    shas = {c["source_sha256"] for t in tasks for c in t["evidence_candidates"]}
    hosts: dict[str, set[str]] = defaultdict(set)
    for path in ws.ledgers:
        conn = connect_ro(path)
        try:
            for sha in shas:
                for row in conn.execute("SELECT url FROM associations WHERE sha256 = ?", (sha,)):
                    host = (urlsplit(row["url"] or "").hostname or "").lower()
                    if host:
                        hosts[sha].add(".".join(host.split(".")[-2:]))
        finally:
            conn.close()
    return hosts


def seed_continuity(ws, tasks: list[dict]) -> Counter:
    """Do seed units still exist with identical text in the current manifest ledgers?"""
    result = Counter()
    for task in tasks:
        for cand in task["evidence_candidates"]:
            state = "MISSING_IN_CURRENT_LEDGERS"
            for path in ws.ledgers:
                conn = connect_ro(path)
                try:
                    row = conn.execute("SELECT text, sha256 FROM units WHERE unit_id = ?",
                                       (cand["unit_id"],)).fetchone()
                finally:
                    conn.close()
                if row:
                    same = (sha256_text(row["text"]) == cand.get("text_sha256")
                            and row["sha256"] == cand["source_sha256"])
                    state = "PRESENT_IDENTICAL" if same else "PRESENT_TEXT_OR_SOURCE_DIFFERS"
                    break
            result[state] += 1
    return result


def audit(pool: dict, runs: dict[str, list[str]], selection: dict | None, holdout: dict | None,
          ws) -> dict:
    tasks = pool["tasks"]
    ids = {t["task_id"] for t in tasks}
    exposure: dict[str, set[str]] = defaultdict(set)
    for run_name, task_ids in runs.items():
        for tid in task_ids:
            if tid in ids:
                exposure[tid].add(run_name)
    if selection:
        for q in selection.get("questions", []):
            hits = [t for t in ids if q.get("task_id_suffix") and t.endswith(q["task_id_suffix"])]
            for tid in hits:
                exposure[tid].add("frontier_exploratory_v1:" + q["id"])
    hosts = seed_hosts(ws, tasks)

    def muni(task):
        return {"ags:" + a for a in task["municipality_ids"]}

    def family(task):
        keys = {"src:" + s for s in task.get("cluster_source_versions") or []}
        keys |= {"src:" + c["source_sha256"] for c in task["evidence_candidates"]}
        keys |= {"txt:" + c["text_sha256"] for c in task["evidence_candidates"]}
        keys |= {"host:" + h for c in task["evidence_candidates"]
                 for h in hosts.get(c["source_sha256"], ())}
        return keys

    comp_muni = components(tasks, muni)
    comp_doc = components(tasks, family)
    comp_all = components(tasks, lambda t: muni(t) | family(t))
    comp_of = {tid: i for i, comp in enumerate(comp_all) for tid in comp}
    exposed_comps = {comp_of[t] for t in exposure}

    holdout_names = set()
    for case in (holdout or {}).get("cases", []):
        for rec in ws.municipalities.values():
            if rec["name"] and re.search(rf"\b{re.escape(rec['name'])}\b", case["question"]):
                holdout_names.add(rec["ags"])

    rows = []
    for task in tasks:
        recs = [ws.municipalities.get(a, {}) for a in task["municipality_ids"]]
        topic = question_topic(task["question"])
        seed_topics = [c.get("topic") for c in task["evidence_candidates"]]
        direct = sorted(exposure.get(task["task_id"], ()))
        tier = ("RUN_EXPOSED" if direct else
                "COMPONENT_EXPOSED" if comp_of[task["task_id"]] in exposed_comps else
                "POOL_INSPECTED_ONLY")
        rows.append(dict(
            task_id=task["task_id"], question_type=task["question_type"],
            family=TASK_FAMILIES.get(task["question_type"]),
            municipalities=task["municipality_ids"],
            size_classes=[size_class(r.get("population")) for r in recs],
            regions=[r.get("region") for r in recs],
            topic=topic, seed_topic_match=topic in seed_topics,
            seeds=len(task["evidence_candidates"]),
            seeds_off_topic=sum(1 for st in seed_topics if st != topic),
            exposure=direct, exposure_tier=tier, component=comp_of[task["task_id"]],
            holdout_municipality_overlap=sorted(set(task["municipality_ids"]) & holdout_names),
            agents_exposed_name=[r.get("name") for r in recs
                                 if any(n in (r.get("name") or "") for n in EXPOSED_NAMES)],
            file_exposure_label=task.get("exposure"),
            suitability=task.get("suitability"), reference_answer_present=bool(
                task.get("reference_answer")), qrels_present=bool(task.get("qrels")),
        ))

    def dist(key, multi=False):
        counter = Counter()
        for row in rows:
            values = row[key] if multi else [row[key]]
            counter.update(values)
        return dict(sorted(counter.items(), key=lambda kv: str(kv[0])))

    tiers = Counter(r["exposure_tier"] for r in rows)
    return dict(
        schema="klima-question-pool-audit-v1",
        pool=dict(schema=pool.get("schema"), snapshot=pool.get("snapshot"),
                  tasks=len(tasks), tasks_sha256=pool.get("tasks_sha256"),
                  human_gold=pool.get("human_gold"), annotation_status=pool.get(
                      "annotation_status"), rights=pool.get("rights")),
        current_snapshot=ws.snapshot_id,
        file_exposure_labels=dist("file_exposure_label"),
        reference_answers_present=sum(r["reference_answer_present"] for r in rows),
        qrels_present=sum(r["qrels_present"] for r in rows),
        question_types=dist("question_type"),
        families=dist("family"),
        size_classes=dist("size_classes", multi=True),
        regions=dist("regions", multi=True),
        multi_municipality_tasks=sum(len(r["municipalities"]) > 1 for r in rows),
        distinct_municipalities=len({a for r in rows for a in r["municipalities"]}),
        topics=dist("topic"),
        seed_topic_mismatch=sum(not r["seed_topic_match"] for r in rows),
        seeds_total=sum(r["seeds"] for r in rows),
        seeds_off_topic=sum(r["seeds_off_topic"] for r in rows),
        tasks_with_off_topic_seed=sum(r["seeds_off_topic"] > 0 for r in rows),
        seed_continuity=dict(seed_continuity(ws, tasks)),
        exposure_runs={**{name: len([t for t in ids_ if t in ids]) for name, ids_ in runs.items()},
                       "frontier_exploratory_v1": sum(
                           any(e.startswith("frontier_") for e in v) for v in exposure.values())},
        exposure_tiers=dict(tiers),
        exposure_by_type={t: dict(Counter(r["exposure_tier"] for r in rows
                                          if r["question_type"] == t))
                          for t in sorted({r["question_type"] for r in rows})},
        components=dict(
            municipality=dict(n=len(comp_muni), sizes=dict(Counter(len(c) for c in comp_muni))),
            document_family=dict(n=len(comp_doc), sizes=dict(Counter(len(c) for c in comp_doc))),
            combined=dict(n=len(comp_all), sizes=dict(Counter(len(c) for c in comp_all)),
                          largest=len(comp_all[0]) if comp_all else 0),
        ),
        holdout_municipality_overlap=sorted({a for r in rows
                                             for a in r["holdout_municipality_overlap"]}),
        agents_exposed_municipalities=sorted({n for r in rows for n in r["agents_exposed_name"]}),
        eligibility=dict(
            holdout=0, validation_confirmatory=0, development=len(rows),
            development_unrun_components=tiers.get("POOL_INSPECTED_ONLY", 0),
            rule="All 96 carry DEVELOPMENT_EXPOSED_*_NOT_HELD_OUT and were inspectable in the "
                 "Workbench during V3 development; no pool task can become validation or "
                 "holdout by a later freeze. POOL_INSPECTED_ONLY tasks (component never run) "
                 "are the least exposed subset, usable for reviewer calibration and internal "
                 "development checks only.",
        ),
        tasks=rows,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the V3 candidate question pool")
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--run-config", type=Path, action="append", default=[])
    parser.add_argument("--selection", type=Path, default=None)
    parser.add_argument("--holdout", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = require_private_output(args.out)
    pool = json.loads(args.pool.read_text())
    runs = {}
    for path in args.run_config:
        runs[path.parent.name] = json.loads(path.read_text()).get("task_ids") or []
    selection = json.loads(args.selection.read_text()) if args.selection else None
    holdout = json.loads(args.holdout.read_text()) if args.holdout else None
    ws = open_workspace(args.manifest)
    report = audit(pool, runs, selection, holdout, ws)
    report["inputs"] = dict(
        pool=dict(path=str(args.pool), sha256=file_sha256(args.pool)),
        run_configs=[dict(path=str(p), sha256=file_sha256(p)) for p in args.run_config],
        selection=dict(path=str(args.selection), sha256=file_sha256(args.selection))
        if args.selection else None,
        holdout=dict(path=str(args.holdout), sha256=file_sha256(args.holdout))
        if args.holdout else None,
        manifest=dict(path=str(ws.manifest), sha256=ws.manifest_sha256))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "tasks"}, ensure_ascii=False,
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
