"""Local entry is safe to navigate to, never safe to write to cross-origin."""

import pytest
from fastapi.testclient import TestClient

from crawler.web.conversation import create_conversation_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_conversation_app(directory=tmp_path))


@pytest.mark.parametrize(
    "path", ["/?utm_source=external", "/compare", "/corpus-graph", "/human-review"]
)
def test_external_top_level_html_navigation_is_allowed(client, path):
    response = client.get(
        path,
        headers={
            "sec-fetch-site": "cross-site",
            "sec-fetch-mode": "navigate",
            "sec-fetch-dest": "document",
            "accept": "text/html",
            "referer": "https://example.org/",
        },
    )
    assert response.status_code == 200, response.text
    assert "text/html" in response.headers["content-type"]


@pytest.mark.parametrize(
    "path", ["/api/chat/session", "/api/chat/conversations", "/static/conversation.js"]
)
def test_external_subresource_and_api_remain_blocked(client, path):
    assert (
        client.get(
            path,
            headers={
                "sec-fetch-site": "cross-site",
                "sec-fetch-mode": "no-cors",
                "sec-fetch-dest": "script",
            },
        ).status_code
        == 403
    )


def test_cross_origin_navigation_does_not_allow_mutations_or_foreign_host(client):
    headers = {
        "sec-fetch-site": "cross-site",
        "sec-fetch-mode": "navigate",
        "sec-fetch-dest": "document",
        "accept": "text/html",
    }
    assert client.post("/api/chat/conversations", headers=headers).status_code == 403
    assert client.get("/", headers={**headers, "host": "evil.example"}).status_code == 403
    assert client.get("/", headers={**headers, "origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/chat/session", headers=headers).status_code == 403


def test_same_origin_reload_and_csrf_are_preserved(client):
    assert client.get("/settings?utm_source=external").status_code == 200
    s = client.get("/api/chat/session").json()
    assert client.post("/api/chat/conversations").status_code == 403
    assert (
        client.post("/api/chat/conversations", headers={"x-csrf-token": s["csrf"]}).status_code
        == 200
    )


def test_typed_organization_reference_is_bound_to_one_evidenced_entity():
    from crawler.web.conversation_state import resolve

    parent = dict(
        turn_id="t",
        question="Who commissioned the project?",
        context_scope={"municipality_ids": ["09577151"]},
        graph={
            "nodes": [
                {
                    "id": "o",
                    "kind": "entity",
                    "entity_type": "Organization",
                    "label": "TECHNICAL ORGANIZATION",
                }
            ],
            "edges": [{"source": "o", "target": "p", "evidence_ids": ["e"]}],
        },
        claims=[{"text": "Technical claim", "evidence": [{"evidence_id": "e"}]}],
    )
    state, clarification = resolve(
        "Welche Projekte hat diese Organisation dort durchgeführt?", parent, [], None
    )
    assert clarification is None
    assert "TECHNICAL ORGANIZATION" in state["effective_question"]
    assert state["scope"]["municipality_ids"] == ["09577151"]
    assert state["entities"][0]["evidence_ids"] == ["e"]
    parent["graph"]["nodes"].append(
        {"id": "o2", "kind": "entity", "entity_type": "Organization", "label": "OTHER"}
    )
    parent["graph"]["edges"].append({"source": "o2", "target": "p", "evidence_ids": ["e"]})
    _, clarification = resolve("Was hat diese Organisation gemacht?", parent, [], None)
    assert "Welche Organisation" in clarification
    _, clarification = resolve("Was hat diese Organisation gemacht?", None, [], None)
    assert clarification
    # A place switch must not silently reuse a prior actor.
    state, clarification = resolve(
        "Was hat diese Organisation gemacht?", parent, ["09162000"], None
    )
    assert clarification and not state["entities"]


def test_commissioning_is_not_completed_project_evidence():
    from crawler.web.conversation import qualify
    q = 'Welche Projekte hat das Institut durchgeführt?'
    assert not qualify(q, 'Das Institut wurde mit dem Projekt beauftragt.')
    assert qualify(q, 'Das Institut hat das Projekt durchgeführt und abgeschlossen.')
