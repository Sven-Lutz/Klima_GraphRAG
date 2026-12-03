"""Conservative reference admission and measured summaries; reuse existing IR definitions."""

import hashlib
import json
import math
from collections import defaultdict
from statistics import mean

from research.product_evaluation.metrics import evaluate_case

ANSWER_METRIC_CONTRACT = "v3-answer-metric-units-v2"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def score(task, output, reference=None, k=8):
    missing = {"value": None, "status": "NOT_EVALUATED", "denominator": 0}
    names = [
        "factual_correctness",
        "answer_completeness",
        "faithfulness",
        "citation_precision",
        "citation_recall",
        "abstention_accuracy",
        "unsupported_claim_rate",
        "evidence_coverage",
    ]
    result = {name: dict(missing) for name in names}
    admitted = reference and reference.get("annotation_status") == "INDEPENDENT_HUMAN_REVIEWED"
    if admitted:
        if (
            reference.get("task_sha256") != digest(task)
            or reference.get("snapshot") != task["snapshot"]
            or reference.get("label_origin") != "independent_human"
            or not reference.get("review_artifact_sha256")
        ):
            raise ValueError("Exact task/snapshot and independent review artifact required")
    else:
        reference = None
    ir_reference = (
        {
            key: reference[key]
            for key in ("label_origin", "qrels", "complete_universe")
            if key in reference
        }
        if reference
        else None
    )
    ir = evaluate_case(output, ir_reference, k=k)
    for name in ["precision_at_k", "recall_at_k", "mrr", "ndcg_at_k"]:
        result[name] = {
            **ir[name],
            "status": "RETRIEVAL_EVALUATED" if ir[name]["value"] is not None else "NOT_EVALUATED",
        }
    if not reference:
        return result
    groups = reference.get("required_evidence_groups")
    if groups:
        if not isinstance(groups, list) or any(
            not isinstance(g, list) or not g or any(not isinstance(x, str) for x in g)
            for g in groups
        ):
            raise ValueError("Nonempty alternative evidence-unit groups required")
        result["evidence_coverage"] = dict(
            value=mean(bool(set(g) & set(output["ranked_ids"][:k])) for g in groups),
            denominator=len(groups),
            status="RETRIEVAL_EVALUATED",
        )
    if reference.get("answer_binding") == digest(output):
        result.update(answer_metrics(output, reference))

    return result


def citation_unit_id(claim_id, evidence_id):
    return "citation:" + digest([claim_id, evidence_id])


def answer_metrics(output, reference):
    """Complete, identity-bound denominators; missing judgments cannot inflate scores."""
    judgments = reference.get("answer_judgments", {})
    if not isinstance(judgments, dict):
        raise ValueError("Metric-to-unit judgment mapping required")
    claims = output.get("claims", [])
    ids = [c.get("claim_id") or c.get("id") for c in claims]
    if any(not isinstance(cid, str) or not cid for cid in ids) or len(ids) != len(set(ids)):
        raise ValueError("Unique explicit claim identities required")
    pairs = [
        citation_unit_id(cid, e["evidence_id"])
        for cid, claim in zip(ids, claims)
        for e in claim.get("evidence", [])
    ]
    if len(pairs) != len(set(pairs)):
        raise ValueError("Duplicate cited pair; normalize rather than inflate denominator")
    result = {}
    for name in [
        "factual_correctness",
        "faithfulness",
        "unsupported_claim_rate",
        "citation_precision",
        "citation_recall",
        "answer_completeness",
    ]:
        values = judgments.get(name)
        if values is None:
            continue
        expected = pairs if name == "citation_precision" else ids
        if name in {"citation_recall", "answer_completeness"}:
            key = "required_citation_units" if name == "citation_recall" else "required_aspects"
            expected = reference.get(key)
            if reference.get(key + "_complete") is not True:
                result[name] = dict(
                    value=None,
                    denominator=None,
                    judged=0,
                    status="NOT_EVALUATED",
                    reason="INCOMPLETE_REQUIREMENT_UNIVERSE",
                )
                continue
        if (
            not isinstance(expected, list)
            or any(not isinstance(x, str) or not x for x in expected)
            or len(expected) != len(set(expected))
        ):
            raise ValueError("Explicit unique metric-unit universe required")
        if (
            not isinstance(values, dict)
            or set(values) - set(expected)
            or any(v is not None and type(v) is not bool for v in values.values())
        ):
            raise ValueError("Only bound unit IDs with boolean or missing judgments are allowed")
        known = [values.get(unit) for unit in expected if values.get(unit) is not None]
        complete = bool(expected) and len(known) == len(expected)
        result[name] = dict(
            value=mean(known) if complete else None,
            denominator=len(expected),
            judged=len(known),
            status="ANSWER_QUALITY_EVALUATED" if complete else "NOT_EVALUATED",
            reason=None if complete else "UNJUDGED_UNITS_OR_EMPTY_DENOMINATOR",
        )
    if "answerable" in reference:
        if type(reference["answerable"]) is not bool:
            raise ValueError("Independent boolean answerability required")
        status = output.get("answer_status")
        decision = status == "INSUFFICIENT_EVIDENCE" or (status in {"ANSWERED", "PARTIAL"} and ids)
        result["abstention_accuracy"] = dict(
            value=int((status == "INSUFFICIENT_EVIDENCE") != reference["answerable"])
            if decision
            else None,
            denominator=1 if decision else 0,
            status="ANSWER_QUALITY_EVALUATED" if decision else "NOT_EVALUATED",
            reason=None if decision else "NO_ANSWER_OR_ABSTENTION_DECISION",
        )
    return result


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    return ordered[lower] + (ordered[math.ceil(position)] - ordered[lower]) * (position - lower)


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["arm"], row["question_type"])].append(row)
        groups[(row["arm"], "ALL")].append(row)
    summary = []
    for (arm, kind), cases in sorted(groups.items()):
        latencies = [r["seconds"] for r in cases]
        metrics = {}
        for name in cases[0]["metrics"]:
            values = [
                r["metrics"][name]["value"]
                for r in cases
                if r["metrics"][name]["value"] is not None
            ]
            metrics[name] = dict(
                value=mean(values) if values else None,
                evaluated=len(values),
                total=len(cases),
                status=(
                    "RETRIEVAL_EVALUATED"
                    if name
                    in {"precision_at_k", "recall_at_k", "mrr", "ndcg_at_k", "evidence_coverage"}
                    else "ANSWER_QUALITY_EVALUATED"
                )
                if values
                else "NOT_EVALUATED",
            )
        summary.append(
            dict(
                arm=arm,
                question_type=kind,
                attempts=len(cases),
                errors=sum(r["status"] == "ERROR" for r in cases),
                p50_seconds=percentile(latencies, 0.5),
                p95_seconds=percentile(latencies, 0.95),
                metrics=metrics,
            )
        )
    return summary


def references_from_export(export, tasks):
    """Reuse the existing blinded double-review export; never accept self-declared qrels."""
    from research.product_evaluation.review_bridge import reference_from_review_export

    questions = [
        dict(
            question_id=t["task_id"],
            question=t["question"],
            snapshot_id=t["snapshot"],
            split="development",
        )
        for t in tasks
    ]
    admitted = reference_from_review_export(export, questions)
    by_id = {t["task_id"]: t for t in tasks}
    # Existing bridge supplies partial qrels; do not invent a complete reference universe.
    return {
        key: {
            **ref,
            "annotation_status": "INDEPENDENT_HUMAN_REVIEWED",
            "task_sha256": digest(by_id[key]),
            "snapshot": by_id[key]["snapshot"],
            "review_artifact_sha256": export["content_sha256"],
        }
        for key, ref in admitted.items()
    }
