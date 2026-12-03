"""Reference-bound three-class comparison; missing judgments never become correct labels."""

import math
from collections import Counter
from statistics import median

LABELS = ("YES", "NO", "UNKNOWN")


def ratio(numerator, denominator):
    return {
        "value": numerator / denominator if denominator else None,
        "numerator": numerator,
        "denominator": denominator,
    }


def evaluate_policy(rows):
    """One already bound system/config/snapshot cell. Errors are a fourth prediction column.

    Rows require case_id, prediction, expected (or None), label_origin, latency_seconds.
    Optional positive_supported is an explicit reviewer boolean; evidence_groups are
    complete reference alternatives, selected_evidence are canonical passage identities.
    """
    ids = [r["case_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate benchmark case")
    cells = {
        (r.get("system_commit"), r.get("snapshot_id"), r.get("configuration_sha256")) for r in rows
    }
    if len(cells) > 1:
        raise ValueError("Evaluate distinct configurations/snapshots separately")
    if rows and any(not value for value in next(iter(cells))):
        raise ValueError("Commit, snapshot and configuration binding required")
    matrix = {gold: {prediction: 0 for prediction in (*LABELS, "ERROR")} for gold in LABELS}
    known = []
    for row in rows:
        if row["prediction"] not in (*LABELS, "ERROR"):
            raise ValueError("Unknown prediction; no silent conversion to UNKNOWN")
        if type(row.get("positive_supported")) is bool and row.get("label_origin") not in {
            "independent_human",
            "exposed_human",
            "synthetic",
        }:
            raise ValueError("Positive support judgments require explicit origin")
        if row.get("expected") is None:
            continue
        if row["expected"] not in LABELS or row.get("label_origin") not in {
            "independent_human",
            "exposed_human",
            "synthetic",
        }:
            raise ValueError("Explicit reference label and origin required")
        matrix[row["expected"]][row["prediction"]] += 1
        known.append(row)
    per_class = {}
    for label in LABELS:
        support = sum(matrix[label].values())
        predicted = sum(matrix[gold][label] for gold in LABELS)
        tp = matrix[label][label]
        recall = ratio(tp, support)
        precision = ratio(tp, predicted)
        # F1 = 2TP/(2TP+FP+FN); no reference support => unmeasured class.
        f1_denominator = predicted + support
        f1 = 2 * tp / f1_denominator if support and f1_denominator else None
        per_class[label] = dict(recall=recall, precision=precision, f1=f1, support=support)
    all_f1 = [per_class[label]["f1"] for label in LABELS]
    answerable = [r for r in known if r["expected"] in {"YES", "NO"}]
    reviewed_positive = [
        r for r in rows if r["prediction"] == "YES" and type(r.get("positive_supported")) is bool
    ]
    recall_numerator = recall_denominator = 0
    reviewed_evidence_cases = 0
    for row in rows:
        groups = row.get("evidence_groups")
        if groups is None:
            continue
        if not isinstance(groups, list) or not groups or any(not group for group in groups):
            raise ValueError("Complete nonempty reference evidence groups required")
        if row.get("label_origin") not in {"independent_human", "exposed_human", "synthetic"}:
            raise ValueError("Evidence reference origin required")
        selected = set(row.get("selected_evidence", []))
        recall_numerator += sum(bool(selected.intersection(group)) for group in groups)
        recall_denominator += len(groups)
        reviewed_evidence_cases += 1
    latency = [r["latency_seconds"] for r in rows if r.get("latency_seconds") is not None]
    if any(
        type(value) not in (int, float) or not math.isfinite(value) or value < 0
        for value in latency
    ):
        raise ValueError("Nonnegative measured latencies required")
    latency.sort()
    return dict(
        cases=len(rows),
        labeled=len(known),
        missing_labels=len(rows) - len(known),
        origins=dict(Counter(r["label_origin"] for r in known)),
        confusion_matrix=matrix,
        per_class=per_class,
        macro_f1=(sum(all_f1) / 3 if all(v is not None for v in all_f1) else None),
        accuracy=ratio(sum(matrix[label][label] for label in LABELS), len(known)),
        false_abstention_rate=ratio(
            sum(r["prediction"] == "UNKNOWN" for r in answerable), len(answerable)
        ),
        technical_error_rate=ratio(sum(r["prediction"] == "ERROR" for r in rows), len(rows)),
        unsupported_positive_rate=ratio(
            sum(not r["positive_supported"] for r in reviewed_positive), len(reviewed_positive)
        ),
        policy_evidence_recall=ratio(recall_numerator, recall_denominator),
        evidence_reviewed_cases=reviewed_evidence_cases,
        latency=dict(
            n=len(latency),
            p50_seconds=median(latency) if latency else None,
            p95_seconds=latency[max(0, (95 * len(latency) + 99) // 100 - 1)] if latency else None,
        ),
        independent_quality=(
            "ELIGIBLE_FOR_REVIEW"
            if known and all(r["label_origin"] == "independent_human" for r in known)
            else "NOT_EVALUATED"
        ),
    )


def main():
    """Evaluate explicitly normalized cells; original branch artifacts remain immutable."""
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Fresh result path required")
    if args.records.stat().st_size > 16 * 1024**2:
        parser.error("Bounded normalized records required")
    rows = [json.loads(line) for line in args.records.read_text().splitlines() if line.strip()]
    report = evaluate_policy(rows)
    report["input_sha256"] = __import__("hashlib").sha256(args.records.read_bytes()).hexdigest()
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
