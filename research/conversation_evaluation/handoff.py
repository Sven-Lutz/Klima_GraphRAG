"""Deterministic stratified human pilot, original binding only; no human judgments created."""

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from research.bavaria.federation import source_connection
from research.bavaria.relational.prepare import read_case
from research.bavaria.workspace.core import write_guard
from scripts.research.v3_pipeline import open_workspace

from .protocol import digest

QUOTAS = dict(
    fact=4,
    actor=4,
    numeric=4,
    temporal=4,
    multi_document=3,
    comparison=3,
    conflict_search=3,
    insufficient_evidence_probe=3,
)


def select_pilot(dataset, verify, *, seed=42018):
    if digest(dataset["tasks"]) != dataset["tasks_sha256"]:
        raise ValueError("Frozen candidate hash mismatch")
    selected, rejected = [], []
    for kind, count in QUOTAS.items():
        pool = sorted(
            (t for t in dataset["tasks"] if t["question_type"] == kind),
            key=lambda t: digest([seed, t["task_id"]]),
        )
        accepted = []
        for task in pool:
            try:
                bindings = [verify(e) for e in task["evidence_candidates"]]
            except (ValueError, FileNotFoundError, OSError) as exc:
                rejected.append(dict(task_id=task["task_id"], reason=type(exc).__name__))
                continue
            accepted.append(
                {
                    **task,
                    "technical_original_binding": bindings,
                    "suitability": "HUMAN_REVIEW_REQUIRED_NOT_AUTOMATICALLY_SUITABLE",
                }
            )
            if len(accepted) == count:
                break
        if len(accepted) < count:
            raise ValueError(f"Insufficient source-bound candidates for {kind}; do not pad")
        selected.extend(accepted)
    pilot = {
        **dataset,
        "tasks": selected,
        "tasks_sha256": digest(selected),
        "schema": "v3-evaluation-benchmark-v1",
        "parent_tasks_sha256": dataset["tasks_sha256"],
        "selection_seed": seed,
        "selection_quotas": QUOTAS,
        "technical_exclusions": rejected,
        "human_gold": False,
        "annotation_status": "STRATIFIED_HUMAN_CANDIDATES_NOT_GOLD",
    }
    return pilot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Fresh private pilot path required")
    write_guard(args.output, 16 * 1024**2)
    config = json.loads(args.config.read_text())
    workspace = open_workspace(config["workspace"])
    dataset = json.loads(args.benchmark.read_text())
    if dataset["snapshot"] != workspace.snapshot_id:
        raise ValueError("Candidate/workspace snapshot mismatch")
    with closing(source_connection(workspace.db, workspace.source_databases)) as connection:

        def verify(evidence):
            result = read_case(connection, evidence["unit_id"], evidence["quote"])
            if result["source_sha256"] != evidence["source_sha256"]:
                raise ValueError("Original version mismatch")
            return dict(
                unit_id=result["unit_id"],
                source_sha256=result["source_sha256"],
                status="ORIGINAL_VERSION_AND_VISIBLE_PASSAGE_VERIFIED_NOT_AUTHORITY",
            )

        pilot = select_pilot(dataset, verify)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(pilot, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "tasks": len(pilot["tasks"]),
                "types": dict(Counter(t["question_type"] for t in pilot["tasks"])),
                "exclusions": len(pilot["technical_exclusions"]),
                "human_gold": False,
            }
        )
    )


if __name__ == "__main__":
    main()
