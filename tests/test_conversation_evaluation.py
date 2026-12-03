"""Synthetic metric/provenance fixtures; never independent quality labels."""

import hashlib
import json
import math
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from crawler.web.conversation import create_conversation_app
from crawler.web.scientific_evaluation import load_report
from research.conversation_evaluation.protocol import digest, percentile, score, summarize


def task():
    return dict(task_id="synthetic", snapshot="fixture", question="Technical only")


def reference():
    return dict(
        annotation_status="INDEPENDENT_HUMAN_REVIEWED",
        task_sha256=digest(task()),
        snapshot="fixture",
        label_origin="independent_human",
        review_artifact_sha256="synthetic-contract-not-real-human",
        qrels={"a": 3, "b": 1, "c": 2, "d": 0},
        complete_universe=True,
        required_evidence_groups=[["a"], ["c"]],
    )


def test_no_gold_from_candidates_or_own_outputs():
    output = {"ranked_ids": ["a"], "claims": [], "answer": "a"}
    candidate = {**reference(), "annotation_status": "ANNOTATION_CANDIDATE"}
    for ref in [None, candidate]:
        metrics = score(task(), output, ref)
        assert all(m["value"] is None and m["status"] == "NOT_EVALUATED" for m in metrics.values())


def test_ir_known_ranking_and_evidence_coverage():
    output = {"ranked_ids": ["b", "a"], "claims": []}
    metrics = score(task(), output, reference(), k=2)
    assert metrics["precision_at_k"]["value"] == 1
    assert metrics["recall_at_k"]["value"] == pytest.approx(2 / 3)
    assert metrics["mrr"]["value"] == 1
    assert metrics["ndcg_at_k"]["value"] == pytest.approx(
        (1 + 7 / math.log2(3)) / (7 + 3 / math.log2(3))
    )
    assert metrics["evidence_coverage"]["value"] == 0.5
    assert metrics["factual_correctness"]["value"] is None


def test_incomplete_qrels_and_unjudged_items_are_not_zero_labels():
    ref = reference()
    ref["complete_universe"] = False
    metrics = score(task(), {"ranked_ids": ["missing"]}, ref)
    assert metrics["precision_at_k"]["value"] is None
    assert metrics["recall_at_k"]["value"] is None
    assert metrics["ndcg_at_k"]["value"] is None


def test_wrong_task_snapshot_and_stale_answer_cannot_score():
    ref = reference()
    ref["snapshot"] = "wrong"
    with pytest.raises(ValueError, match="Exact task"):
        score(task(), {"ranked_ids": []}, ref)
    ref = reference()
    output = {"ranked_ids": ["a"], "claims": [{"claim_id": "c1"}], "answer": "version1"}
    ref.update(
        answer_binding=digest(output), answer_judgments={"factual_correctness": {"c1": True}}
    )
    assert score(task(), output, ref)["factual_correctness"]["value"] == 1
    output["answer"] = "version2"
    assert score(task(), output, ref)["factual_correctness"]["value"] is None


def test_quantiles_and_failures_keep_all_attempts():
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([1, 2, 3, 4], 0.95) == pytest.approx(3.85)
    assert percentile([], 0.95) is None
    rows = [
        dict(
            arm="x",
            question_type="fact",
            seconds=i,
            status=status,
            metrics={"quality": {"value": None}},
        )
        for i, status in [(1, "COMPLETED"), (3, "ERROR")]
    ]
    summary = summarize(rows)
    aggregate = next(r for r in summary if r["question_type"] == "ALL")
    assert aggregate["attempts"] == 2 and aggregate["errors"] == 1
    assert aggregate["metrics"]["quality"]["value"] is None


def test_report_binding_rejects_wrong_snapshot(tmp_path):
    path = tmp_path / "summary.json"
    path.write_text(
        json.dumps({"configuration": {"snapshot": "other"}, "benchmark": {"snapshot": "other"}})
    )
    service = SimpleNamespace(
        evaluation_report=path,
        database_snapshot_id="fixture",
        evaluation_report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    with pytest.raises(ValueError, match="snapshot"):
        load_report(service)


def test_local_screening_is_csrf_bound_isolated_and_never_gold(tmp_path):
    app = create_conversation_app(directory=tmp_path / "app")
    service = app.state.research_service
    dataset = {"snapshot": service.database_snapshot_id, "tasks": [task()]}
    dataset["tasks_sha256"] = digest(dataset["tasks"])
    report = dict(
        configuration={
            "snapshot": service.database_snapshot_id,
            "benchmark_sha256": digest(dataset),
        },
        benchmark=dataset,
    )
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(report))
    service.evaluation_report = path
    service.evaluation_report_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    a, b = TestClient(app), TestClient(app)
    a.headers["X-CSRF-Token"] = a.get("/api/chat/session").json()["csrf"]
    b.get("/api/chat/session")
    note = dict(task_id="synthetic", dataset_sha256=dataset["tasks_sha256"], decision="suitable")
    assert b.post("/api/chat/scientific-evaluation/notes", json=note).status_code == 403
    response = a.post("/api/chat/scientific-evaluation/notes", json=note)
    response.raise_for_status()
    assert response.json()["human_gold"] is False
    assert a.get("/api/chat/scientific-evaluation").json()["notes"]
    assert b.get("/api/chat/scientific-evaluation").json()["notes"] == []
    note["dataset_sha256"] = "wrong"
    assert a.post("/api/chat/scientific-evaluation/notes", json=note).status_code == 422


@pytest.mark.parametrize("explicit", [False, True])
def test_ambiguous_place_names_clarify_or_use_explicit_ids_without_crashing(tmp_path, explicit):
    app = create_conversation_app(directory=tmp_path / "scope")
    calls = []

    class Frame:
        def resolve_ags(self, supplied, question=""):
            calls.append(supplied)
            if not supplied:
                raise ValueError("Ambiguous municipality name; supply explicit --ags")
            return supplied

    app.state.research_service.workspace = Frame()
    client = TestClient(app)
    client.headers["X-CSRF-Token"] = client.get("/api/chat/session").json()["csrf"]
    cid = client.post("/api/chat/conversations").json()["id"]
    response = client.post(
        f"/api/chat/conversations/{cid}/turns",
        json={
            "question": "Welche Solarprojekte planen die Stadtwerke in Neustadt?",
            "municipality_ids": ["09162000"] if explicit else [],
        },
    )
    assert response.status_code == 200
    turn = response.json()
    if explicit:
        assert turn["context_scope"]["municipality_ids"] == ["09162000"]
        assert turn["answer_status"] != "ERROR"
        assert calls == [[], ["09162000"]]
    else:
        assert turn["answer_status"] == "CLARIFICATION_REQUIRED"
        assert turn["claims"] == []


def test_reference_import_reuses_existing_gold_gate_and_rejects_self_declared_labels():
    from research.conversation_evaluation.protocol import references_from_export

    with pytest.raises(ValueError, match="Unsupported"):
        references_from_export({"qrels": {"a": 3}, "human_gold": True}, [task()])
    with pytest.raises(ValueError, match="checksum"):
        references_from_export({"schema": "klima-independent-review-v1"}, [task()])


def test_process_tree_rss_deduplicates_overlapping_roots():
    from research.conversation_evaluation.resources import tree_rss

    rows = [(1, 0, 10), (2, 1, 20), (3, 2, 30), (4, 0, 100)]
    assert tree_rss(rows, {1, 2}) == 60 * 1024
    assert tree_rss(rows, {99}) == 0


def test_partial_claim_judgments_cannot_be_a_complete_quality_score():
    output = {"ranked_ids": [], "claims": [{"claim_id": "a"}, {"claim_id": "b"}]}
    ref = reference()
    ref.update(
        answer_binding=digest(output),
        answer_judgments={
            "factual_correctness": {"a": True},
            "unsupported_claim_rate": {"a": False, "b": True},
        },
    )
    metrics = score(task(), output, ref)
    assert metrics["factual_correctness"]["value"] is None
    assert metrics["factual_correctness"]["denominator"] == 2
    assert metrics["factual_correctness"]["judged"] == 1
    assert metrics["unsupported_claim_rate"]["value"] == 0.5
    ref["answer_judgments"]["factual_correctness"] = {"foreign": True}
    with pytest.raises(ValueError, match="bound unit IDs"):
        score(task(), output, ref)


def test_citation_and_aspect_metrics_need_separate_complete_denominators():
    from research.conversation_evaluation.protocol import citation_unit_id

    output = {
        "ranked_ids": [],
        "claims": [{"claim_id": "c", "evidence": [{"evidence_id": "e1"}, {"evidence_id": "e2"}]}],
    }
    ref = reference()
    ref.update(
        answer_binding=digest(output),
        required_aspects=["actor", "time"],
        required_aspects_complete=True,
        required_citation_units=["support", "scope"],
        required_citation_units_complete=False,
        answer_judgments={
            "citation_precision": {
                citation_unit_id("c", "e1"): True,
                citation_unit_id("c", "e2"): False,
            },
            "citation_recall": {"support": True},
            "answer_completeness": {"actor": True, "time": False},
        },
    )
    metrics = score(task(), output, ref)
    assert metrics["citation_precision"]["value"] == 0.5
    assert metrics["citation_recall"]["value"] is None
    assert metrics["answer_completeness"]["value"] == 0.5
    ref["required_citation_units_complete"] = True
    ref["answer_judgments"]["citation_recall"]["scope"] = False
    assert score(task(), output, ref)["citation_recall"]["value"] == 0.5


@pytest.mark.parametrize(
    "status,claims,expected",
    [
        ("CLARIFICATION_REQUIRED", [], None),
        ("ERROR", [], None),
        ("INSUFFICIENT_EVIDENCE", [], 1),
        ("PARTIAL", [{"claim_id": "c"}], 0),
    ],
)
def test_clarifications_and_errors_are_not_false_abstention_labels(status, claims, expected):
    output = {"ranked_ids": [], "claims": claims, "answer_status": status}
    ref = reference()
    ref.update(answer_binding=digest(output), answerable=False)
    assert score(task(), output, ref)["abstention_accuracy"]["value"] == expected


def test_dashboard_report_tampering_fails_before_any_metrics_are_displayed(tmp_path):
    path = tmp_path / "summary.json"
    path.write_text('{"benchmark": {}, "aggregates": []}')
    service = SimpleNamespace(
        evaluation_report=path,
        database_snapshot_id="fixture",
        evaluation_report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    path.write_text('{"benchmark": {}, "aggregates": [{"accuracy":1}]}')
    with pytest.raises(ValueError, match="checksum"):
        load_report(service)


def test_permission_denied_memory_sample_is_missing_not_zero(monkeypatch):
    from research.conversation_evaluation.resources import MemorySampler

    sampler = MemorySampler()

    def denied(*args, **kwargs):
        raise PermissionError("synthetic process-inspection denial")

    monkeypatch.setattr("research.conversation_evaluation.resources.subprocess.run", denied)
    monkeypatch.setattr(sampler.stop, "wait", lambda _: sampler.stop.set())
    sampler._sample()
    result = sampler.finish()
    assert result["incomplete"] is True
    assert result["samples"] == 0
    assert result["sampled_peak_sum_rss_bytes"] is None
