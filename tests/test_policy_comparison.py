"""Synthetic denominator and missing-reference tests, no municipal gold."""

import pytest

from research.product_evaluation.policy_comparison import evaluate_policy


def row(id, expected, prediction):
    return dict(
        case_id=id,
        expected=expected,
        prediction=prediction,
        label_origin="synthetic",
        latency_seconds=1,
        system_commit="a" * 40,
        snapshot_id="synthetic",
        configuration_sha256="b" * 64,
    )


def test_missing_labels_and_evidence_never_score_one_hundred_percent():
    report = evaluate_policy([row("unjudged", None, "UNKNOWN")])
    assert report["accuracy"]["value"] is None
    assert report["macro_f1"] is None
    assert report["policy_evidence_recall"]["value"] is None
    assert report["unsupported_positive_rate"]["value"] is None


def test_errors_remain_errors_and_fixed_class_denominators_are_explicit():
    report = evaluate_policy(
        [row("a", "YES", "ERROR"), row("b", "NO", "UNKNOWN"), row("c", "UNKNOWN", "UNKNOWN")]
    )
    assert report["confusion_matrix"]["YES"]["ERROR"] == 1
    assert report["false_abstention_rate"]["value"] == 0.5
    assert report["per_class"]["YES"]["recall"]["value"] == 0
    assert report["macro_f1"] == pytest.approx(2 / 9)
    assert report["technical_error_rate"]["value"] == pytest.approx(1 / 3)


def test_mixed_snapshots_and_duplicate_cases_are_rejected():
    a, b = row("a", "YES", "YES"), row("b", "NO", "NO")
    b["snapshot_id"] = "other"
    with pytest.raises(ValueError, match="separately"):
        evaluate_policy([a, b])
    with pytest.raises(ValueError, match="Duplicate"):
        evaluate_policy([a, a])
