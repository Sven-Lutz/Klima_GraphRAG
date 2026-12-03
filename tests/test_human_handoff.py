"""Technical review-proposal fixtures; no independent people or human labels simulated."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from crawler.web.conversation import create_conversation_app
from research.conversation_evaluation.handoff import QUOTAS, select_pilot
from research.conversation_evaluation.protocol import digest


def candidates():
    tasks = [
        dict(
            task_id=f"TECH-{kind}-{i}",
            question_type=kind,
            evidence_candidates=[{"unit_id": f"unit-{kind}-{i}"}],
        )
        for kind in QUOTAS
        for i in range(5)
    ]
    return dict(tasks=tasks, tasks_sha256=digest(tasks), snapshot="TECHNICAL")


def test_stratified_pilot_is_bound_deterministic_and_never_padded():
    dataset = candidates()
    first = select_pilot(dataset, lambda e: {"verified": e["unit_id"]})
    assert len(first["tasks"]) == 28 and first["human_gold"] is False
    assert first == select_pilot(dataset, lambda e: {"verified": e["unit_id"]})
    assert first["parent_tasks_sha256"] == dataset["tasks_sha256"]
    with pytest.raises(ValueError, match="Insufficient"):
        select_pilot(dataset, lambda e: (_ for _ in ()).throw(ValueError("bad source")))


def setup(tmp_path):
    app = create_conversation_app(directory=tmp_path / "app")
    service = app.state.research_service
    task = dict(
        task_id="TECH",
        question="Technical source fixture",
        question_type="fact",
        evidence_candidates=[{"unit_id": "u", "source_sha256": "0" * 64, "quote": "TECHNICAL"}],
        cluster_source_versions=["0" * 64],
    )
    benchmark = dict(snapshot=service.database_snapshot_id, tasks=[task])
    benchmark["tasks_sha256"] = digest(benchmark["tasks"])
    output = dict(
        ranked_ids=["u"],
        claims=[
            dict(
                claim_id="c",
                text="TECHNICAL",
                evidence=[{"evidence_id": "e", "quote": "TECHNICAL"}],
            )
        ],
        answer="TECHNICAL",
        answer_status="PARTIAL",
    )
    report = dict(
        benchmark=benchmark,
        configuration=dict(
            snapshot=service.database_snapshot_id, benchmark_sha256=digest(benchmark)
        ),
        cases=[dict(task_id="TECH", arm="hidden", output=output)],
    )
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    service.human_review_report = path
    service.human_review_report_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    a, b = TestClient(app), TestClient(app)
    for c in [a, b]:
        c.headers["X-CSRF-Token"] = c.get("/api/chat/session").json()["csrf"]
    data = dict(
        task_id="TECH",
        packet_sha256=digest(benchmark),
        slot="A",
        pseudonym="TECHNICAL_ONLY",
        kind="reference",
        origin="AUTOMATED_TECHNICAL_TEST",
        reference_answer="Technical fixture",
        aspects=["a"],
        citation_requirements=["r"],
        requirements_complete=False,
    )
    return a, b, data


def test_blinded_reference_is_immutable_isolated_and_never_gold(tmp_path):
    a, b, data = setup(tmp_path)
    assert a.get("/api/chat/human-review/TECH/answers").status_code == 409
    first = a.post("/api/chat/human-review", json=data)
    first.raise_for_status()
    assert first.json()["human_gold"] is False
    assert first.json()["origin"] == "AUTOMATED_TECHNICAL_TEST"
    assert a.post("/api/chat/human-review", json=data).status_code == 409
    answers = a.get("/api/chat/human-review/TECH/answers").json()
    assert "arm" not in json.dumps(answers) and len(answers["cases"]) == 1
    assert b.get("/api/chat/human-review/TECH/answers").status_code == 409
    assert b.get("/api/chat/human-review").json()["events"] == []
    changed = {**data, "task_id": "OTHER", "slot": "B"}
    assert a.post("/api/chat/human-review", json=changed).status_code == 422
    changed = {**data, "kind": "draft", "slot": "B"}
    assert a.post("/api/chat/human-review", json=changed).status_code == 409
    export = a.get("/api/chat/human-review/export").json()
    actual = export.pop("content_sha256")
    assert digest(export) == actual and export["human_gold"] is False


def test_answer_units_are_validated_and_source_inspection_is_not_faked(tmp_path):
    a, _, data = setup(tmp_path)
    human = {**data, "origin": "SELF_ATTESTED_HUMAN"}
    assert a.post("/api/chat/human-review", json=human).status_code == 422
    a.post("/api/chat/human-review", json=data).raise_for_status()
    case = a.get("/api/chat/human-review/TECH/answers").json()["cases"][0]
    bad = {
        **data,
        "kind": "answer",
        "case_id": case["case_id"],
        "judgments": {"faithfulness": {"foreign": True}},
    }
    assert a.post("/api/chat/human-review", json=bad).status_code == 422
    good = {**bad, "judgments": {"faithfulness": {"c": None}}}
    response = a.post("/api/chat/human-review", json=good)
    response.raise_for_status()
    assert response.json()["quality_status"] == "SCIENTIFIC_REVIEW_REQUIRED"
    assert a.post("/api/chat/human-review", json=good).status_code == 409


def test_new_temporary_state_is_removed_only_after_all_bound_results(tmp_path):
    from research.conversation_evaluation.retention import release_temporary_store

    store = tmp_path / "sessions"
    store.mkdir()
    (store / ".ephemeral-harness.json").write_text(
        json.dumps({"capability": "technical", "use": "IN_PROCESS_HARNESS_ONLY"})
    )
    rows = '{"technical":true}\n'
    (tmp_path / "results.jsonl").write_text(rows)
    (tmp_path / "summary.json").write_text(
        json.dumps({"results_sha256": digest(rows), "attempts": 2})
    )
    with pytest.raises(ValueError, match="Persist all"):
        release_temporary_store(tmp_path, "technical")
    assert store.exists()
    (tmp_path / "summary.json").write_text(
        json.dumps({"results_sha256": digest(rows), "attempts": 1})
    )
    result = release_temporary_store(tmp_path, "technical")
    assert result.startswith("REMOVED") and not store.exists()
    assert (tmp_path / "results.jsonl").read_text() == rows
