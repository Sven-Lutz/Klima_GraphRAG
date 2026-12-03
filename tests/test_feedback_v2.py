"""Typed feedback contracts: target binding, provenance, no corpus effect (synthetic)."""

from fastapi.testclient import TestClient

from crawler.web.conversation import create_conversation_app


def setup(tmp_path):
    app = create_conversation_app(directory=tmp_path)
    c = TestClient(app)
    c.headers["X-CSRF-Token"] = c.get("/api/chat/session").json()["csrf"]
    cid = c.post("/api/chat/conversations").json()["id"]
    turn = c.post(
        f"/api/chat/conversations/{cid}/turns",
        json={"question": "Was kannst du?"},
    ).json()
    return c, cid, turn


def test_feedback_is_bound_and_triaged_without_corpus_effect(tmp_path):
    c, cid, turn = setup(tmp_path)
    r = c.post(
        f"/api/chat/conversations/{cid}/feedback-v2/{turn['turn_id']}",
        json={"category": "UNCLEAR", "comment": "zu lang"},
    )
    assert r.status_code == 200 and r.json()["corpus_effect"] == "NONE"
    queue = c.get("/api/chat/feedback-queue").json()
    assert queue[0]["record"]["dataset_snapshot"] == turn["dataset_snapshot"]
    assert queue[0]["triage"] == "UNTRIAGED"
    t = c.post(f"/api/chat/feedback-queue/{queue[0]['id']}/triage", json={"cause": "UX"})
    assert t.json()["cause"] == "UX"
    assert c.get("/api/chat/feedback-queue?triage=UX").json()[0]["record"]["triage_history"]


def test_feedback_target_must_exist_and_category_is_typed(tmp_path):
    c, cid, turn = setup(tmp_path)
    url = f"/api/chat/conversations/{cid}/feedback-v2/{turn['turn_id']}"
    assert (
        c.post(
            url, json={"category": "WRONG_SOURCE", "target_kind": "source", "target_id": "nope"}
        ).status_code
        == 422
    )
    assert c.post(url, json={"category": "BRILLIANT"}).status_code == 422
