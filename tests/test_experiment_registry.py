"""Registry integrity and prespecified statistical helpers (pure; no network, no labels)."""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pytest

from research.experiments.registry import sap

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "docs/paper/EXPERIMENT_REGISTRY.csv"


def test_committed_registry_is_valid():
    report = sap.validate_registry(REGISTRY, ROOT)
    assert report["errors"] == []
    assert report["rows"] >= 20
    with REGISTRY.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    covered = {rq for r in rows for rq in sap.re.findall(r"RQ\d+", r["rq"])}
    assert covered == sap.RQ_IDS
    hyps = {h for r in rows for h in sap.re.findall(r"\bH\d+\b", r["hypothesis"])}
    assert hyps == sap.H_IDS
    # every hypothesis has a confirmatory row; none of them claims to be RUN
    for h in sap.H_IDS:
        assert any(r["stage"] == "CONFIRMATORY" and h in r["hypothesis"] for r in rows), h
    assert not any(r["stage"] == "CONFIRMATORY" and r["execution_status"] == "RUN"
                   for r in rows)


def _write(tmp_path, rows):
    path = tmp_path / "r.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=sap.REGISTRY_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in sap.REGISTRY_COLUMNS})
    return path


def test_validator_rejects_bad_rows(tmp_path):
    base = dict(experiment_id="X", stage="CONFIRMATORY", rq="RQ4", hypothesis="H1",
                execution_status="RUN", artifact_path="docs/missing_artifact.json",
                label_status="AI_READING")
    bad = [base, dict(base, experiment_id="X"), dict(base, experiment_id="Y", rq="RQ9",
                                                       hypothesis="H7", stage="PILOT")]
    errors = " ".join(sap.validate_registry(_write(tmp_path, bad), ROOT)["errors"])
    for fragment in ("duplicate", "confirmatory RUN", "path not found", "rq 'RQ9'",
                     "hypothesis 'H7'", "stage 'PILOT'"):
        assert fragment in errors


def test_components_link_multi_municipality_items():
    comp = sap.connected_components({
        "t1": ["m:A"], "t2": ["m:A", "m:B"], "t3": ["m:B"], "t4": ["m:C"], "t5": ["src:9"],
        "t6": ["m:D", "src:9"]})
    assert comp["t1"] == comp["t2"] == comp["t3"]
    assert comp["t4"] != comp["t1"]
    assert comp["t5"] == comp["t6"]


def test_macro_delta_weights_municipalities_not_items():
    rows = [dict(family="T1", unit="A", a=1, b=0)] * 3 + [dict(family="T1", unit="B", a=0, b=0),
                                                          dict(family="T1", unit="B", a=None, b=1)]
    out = sap.macro_delta(rows)["T1"]
    assert out["delta"] == pytest.approx(0.5)  # item-weighted would be 0.75
    assert out["missing_pairs"] == 1 and out["macro_units"] == 2


def test_bootstrap_needs_two_clusters_and_is_seeded():
    one = [dict(family="T1", unit="A", component="c1", a=1, b=0)]
    assert sap.cluster_bootstrap(one)["status"] == "INSUFFICIENT_CLUSTERS"
    rows = [dict(family="T1", unit=u, component=u, a=a, b=0)
            for u, a in zip("ABCDEF", [1, 0, 1, 1, 0, 1])]
    first = sap.cluster_bootstrap(rows, reps=500)
    assert first == sap.cluster_bootstrap(rows, reps=500)
    lo, hi = first["percentile_95"]["T1"]
    assert lo <= first["point"]["T1"]["delta"] <= hi


def test_four_clusters_cannot_reach_five_percent():
    result = sap.sign_flip_test([0.2, 0.1, 0.3, 0.4], "greater")
    assert result["exact"] and result["p"] == pytest.approx(1 / 16)
    assert sap.min_clusters_for_alpha(0.05) == 5
    assert sap.min_clusters_for_alpha(0.05, "two-sided") == 6
    assert sap.min_clusters_for_alpha(0.05 / 6) == 7


def test_universal_refusal_is_not_success():
    rows = [dict(answerable=True, state="ABSTAINED"), dict(answerable=True, state="ABSTAINED"),
            dict(answerable=False, state="ABSTAINED")]
    m = sap.selective_metrics(rows)
    assert m["unsupported_assertion_rate_all"] == 0
    assert m["answerable_retention"] == 0 and m["false_abstention"] == 1
    assert m["selective_risk"] is None


def test_error_and_clarification_are_not_abstention():
    rows = [dict(answerable=True, state="ERROR"), dict(answerable=True, state="CLARIFICATION"),
            dict(answerable=True, state="ANSWERED", unsupported_claims=1),
            dict(answerable=True, state="PARTIAL", unsupported_claims=None)]
    m = sap.selective_metrics(rows)
    assert m["false_abstention"] == 0 and m["error"] == 1 and m["clarification"] == 1
    assert m["selective_risk"] == 1 and m["unjudged_answers"] == 1
    with pytest.raises(ValueError):
        sap.selective_metrics([dict(answerable=True, state="REFUSED")])


def test_power_reference_values():
    assert sap.t_ppf(0.975, 10) == pytest.approx(2.2281, abs=1e-3)
    assert sap.t_ppf(0.95, 3) == pytest.approx(2.3534, abs=1e-3)
    assert sap.paired_binary_pairs(0.10, 0.20) == 122
    assert sap.continuous_pairs(0.5) == 25
    assert sap.mde_paired_binary(4, 4, 0.2, 0.4) is None
    need = sap.clusters_needed(122, 4, 0.2)
    assert need["design_effect"] == pytest.approx(1.6)
    assert need["clusters"] >= math.ceil(122 * 1.6 / 4)


def test_analysis_marks_non_independent_labels_exploratory(tmp_path):
    items = tmp_path / "items.csv"
    items.write_text(
        "item_id,family,municipalities,links,label_origin,a,b\n"
        "i1,T1,A,,ai_reading,1,0\ni2,T1,B,,ai_reading,1,1\ni3,T1,A;C,,ai_reading,0,0\n",
        encoding="utf-8")
    report = sap.analyze(sap.load_items(items), "greater")
    assert report["eligibility"] == "EXPLORATORY_ONLY_NON_INDEPENDENT_LABELS"
    assert report["bootstrap"]["clusters"] == 2  # A and A;C linked
    out = tmp_path / "o.json"
    out.write_text("{}")
    with pytest.raises(SystemExit):
        sap.main(["analyze", "--items", str(items), "--alternative", "greater",
                  "--out", str(out)])


def test_holdout_overlap_with_development_sets_is_detected():
    report = sap.overlap(ROOT / "docs/research/HOLDOUT_REGISTRATION_20261118.json",
                         [ROOT / "research/frontier_comparison/dev_unseen_v1.json"])
    assert set(report["cases_with_name_overlap"]) == {"H01", "H02", "H03", "H04", "H05",
                                                      "H08", "H09"}
