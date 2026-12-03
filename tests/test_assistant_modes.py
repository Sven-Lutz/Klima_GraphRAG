"""Synthetic routing/provider contracts; no independent human quality labels."""

import json

import pytest
from fastapi.testclient import TestClient

from crawler.core.answer_generation import ProviderResponse
from crawler.web.assistant_policy import route
from crawler.web.conversation import create_conversation_app


@pytest.mark.parametrize(
    "q,expected",
    [
        ("Hallo!", "general"),
        ("Erkläre Anpassung an den Klimawandel", "general"),
        ("Was ist kommunale Wärmeplanung?", "general"),
        ("Was kannst du mir denn sagen?", "product"),
        ("Welche Informationen sind in deinem Datenbestand enthalten?", "product"),
        ("Wie viele E-Ladesäulen gibt es in Günzburg?", "research"),
        ("Wie werden Photovoltaikanlagen in München gefördert?", "research"),
        ("Vergleiche BM25, Dense, Hybrid und GraphRAG.", "general"),
        ("Vergleiche lokale Experimentmessungen von BM25 und Dense.", "research"),
        # R2: definition-shaped questions about local facts must not reach the general arm.
        ("Was ist der Stand der Wärmeplanung in Bayern?", "research"),
        ("Was ist in der Gemeinde zur Wärmeplanung beschlossen?", "research"),
        ("Was bedeutet Wärmenetz?", "general"),
    ],
)
def test_intent_boundaries(q, expected):
    assert route(q)[0] == expected
    assert route(q, "research")[0] == "research"


def client(tmp_path):
    app = create_conversation_app(directory=tmp_path)
    c = TestClient(app)
    s = c.get("/api/chat/session").json()
    c.headers["X-CSRF-Token"] = s["csrf"]
    cid = c.post("/api/chat/conversations").json()["id"]
    return app, c, cid


def test_product_meta_clears_scope_and_general_failure_is_not_evidence_gap(tmp_path):
    app, c, cid = client(tmp_path)
    product = c.post(
        f"/api/chat/conversations/{cid}/turns", json={"question": "Was kannst du?"}
    ).json()
    assert product["query_plan"]["method"] == "NONE" and product["claims"] == []
    assert product["context_scope"]["municipality_ids"] == []
    general = c.post(
        f"/api/chat/conversations/{cid}/turns",
        json={"question": "Hallo!", "parent_turn_id": product["turn_id"]},
    ).json()
    assert general["answer_status"] == "ERROR" and "Sprachmodell" in general["answer"]
    assert general["diagnostics"]["retrieval"] == "NOT_REQUESTED"
    assert len(c.get(f"/api/chat/conversations/{cid}").json()) == 2


def test_real_general_interface_is_separate_from_research_claim_schema(tmp_path, monkeypatch):
    app, c, cid = client(tmp_path)
    app.state.chat_engine.generation = {
        "metadata": {"model": "TECHNICAL_MODEL", "digest": "0" * 64}
    }
    calls = []

    def generate(self, req):
        calls.append(req)
        return ProviderResponse(
            text=json.dumps(
                {"response": "Technical fixture response, not human knowledge validation."}
            ),
            model="TECHNICAL_MODEL",
            input_tokens=10,
            output_tokens=12,
            finish_reason="stop",
        )

    monkeypatch.setattr(
        "crawler.web.conversation_provider.QualifiedLocalProvider.generate", generate
    )
    t = c.post(f"/api/chat/conversations/{cid}/turns", json={"question": "Erkläre RAG."}).json()
    assert t["answer_status"] == "GENERAL_ANSWER" and t["claims"] == []
    assert t["generation_receipt"]["output_tokens"] == 12
    assert calls[0].allowed_citation_labels == () and calls[0].evidence_context == ""
    assert t["human_gold"] is False


def test_diagnostics_do_not_capture_raw_content_by_default():
    from types import SimpleNamespace

    from crawler.web.generation_diagnostics import ObservedProvider

    p = SimpleNamespace(
        generate=lambda q: ProviderResponse(text="PRIVATE_RESPONSE", model="fixture")
    )
    request = SimpleNamespace(evidence_context="PRIVATE_SOURCE", prompt_version="fixture")
    observed = ObservedProvider(p)
    observed.generate(request)
    assert "PRIVATE" not in json.dumps(observed.receipt)
    capture = ObservedProvider(p, True)
    capture.generate(request)
    assert capture.receipt["raw_response"] == "PRIVATE_RESPONSE"


def test_place_word_and_unrelated_opening_sentence_do_not_support_pv():
    from crawler.web.assistant_evidence import assemble, topic_missing, verify_claim_topics

    assert topic_missing("Photovoltaikanlagen Förderung", "In Beispielstadt sind die Sommer warm.")
    source = (
        "Die Sommer sind warm. Photovoltaikanlagen werden laut dieser Quelle im Programm gefördert."
    )
    claims = [
        dict(text=source, evidence=[dict(quote=source, offset_start=0, evidence_id="technical")])
    ]
    selected = assemble(
        "Wie werden Photovoltaikanlagen in Beispielstadt gefördert?", claims, ["Beispielstadt"]
    )
    assert selected[0]["evidence"][0]["quote"].startswith("Photovoltaik")
    with pytest.raises(ValueError):
        verify_claim_topics(
            "Photovoltaikanlagen Förderung",
            [
                dict(
                    text="Photovoltaik wird nicht gefördert.",
                    evidence=[dict(quote="Die Sommer sind warm.")],
                )
            ],
        )
    with pytest.raises(ValueError):
        verify_claim_topics(
            "Photovoltaik",
            [
                dict(
                    text="Photovoltaik wird nicht gefördert.",
                    evidence=[dict(quote="Photovoltaik ist ein Thema.")],
                )
            ],
        )


def test_organization_scope_clarification_and_global_resolution_are_versioned():
    from crawler.web.conversation_state import resolve

    parent = dict(
        turn_id="t",
        question="Who was commissioned?",
        context_scope=dict(municipality_ids=["1"], reference_year=None),
        graph=dict(
            nodes=[dict(id="o", entity_type="Organization", label="Technical Institute")],
            edges=[dict(source="o", target="p", evidence_ids=["e"])],
        ),
        claims=[dict(text="technical", evidence=[dict(evidence_id="e")])],
    )
    state, question = resolve("Was macht dieses Institut sonst noch?", parent, [], None)
    assert question and "gesamten" in question
    follow = dict(
        turn_id="f",
        question="Was macht dieses Institut sonst noch?",
        answer_status="CLARIFICATION_REQUIRED",
        context_scope=state["scope"],
        conversation_state=state,
        claims=[],
    )
    next_state, clarification = resolve("Im gesamten Bestand", follow, [], None)
    assert not clarification and next_state["scope"]["municipality_ids"] == []
    assert "Technical Institute" in next_state["effective_question"]
    assert next_state["entities"][0]["evidence_ids"] == ["e"]


def test_bound_graph_view_is_provenance_not_a_new_model_fact():
    from types import SimpleNamespace

    from crawler.web.conversation import TurnInput
    from crawler.web.graph_conversation import present

    captured = []
    engine = SimpleNamespace(
        service=SimpleNamespace(),
        store=SimpleNamespace(snapshot="TECHNICAL", save=lambda *x: captured.append(x)),
        generation=None,
    )
    parent = dict(
        turn_id="p",
        context_scope=dict(municipality_ids=["1"], reference_year=None, source_ids=["e"]),
        conversation_state={},
        claims=[dict(evidence=[dict(evidence_id="e", quote="TECHNICAL SOURCE")])],
        graph=dict(
            nodes=[dict(id="o", entity_type="Organization", label="Technical Organization")],
            edges=[dict(source="o", target="project", evidence_ids=["e"])],
        ),
    )
    result = present(
        engine,
        "owner",
        "chat",
        TurnInput(question="Zeige die beteiligten Organisationen", parent_turn_id="p"),
        parent,
        dict(scope=parent["context_scope"]),
    )
    assert result["claims"][0]["evidence"][0]["evidence_id"] == "e"
    assert result["diagnostics"]["new_evidence"] is False
    assert result["generation_provider"] == "deterministic_graph_projection"
    assert result["human_gold"] is False and len(captured) == 1


def test_institution_address_is_not_an_additional_activity_answer():
    from crawler.web.assistant_evidence import assemble

    quote = "Technical Institute an der Universität Beispiel, Hauptstraße 1, Beispielstadt."
    claims = [
        dict(text=quote, evidence=[dict(quote=quote, offset_start=0, evidence_id="technical")])
    ]
    assert (
        assemble("Was macht Technical Institute sonst noch?", claims, activity_required=True) == []
    )


def test_native_comparison_keeps_baseline_generator_and_forces_research(tmp_path):
    app, c, cid = client(tmp_path)
    calls = []

    class Provider:
        compact_evidence_labels = False

        def __init__(self, name):
            self.name = name

        def generate(self, request):
            calls.append(self.name)
            return ProviderResponse(text='{"claims":[]}', model=self.name)

    def generation(name):
        return dict(provider=Provider(name), metadata=dict(provider="fixture", model=name))

    app.state.chat_engine.generation = generation("BASELINE_FIXTURE")
    app.state.research_service.assistant_generation = generation("ASSISTANT_FIXTURE")
    normal = c.post(
        f"/api/chat/conversations/{cid}/turns", json=dict(question="Wer plant die Solaranlage?")
    ).json()
    assert normal["model_version"] == "ASSISTANT_FIXTURE"
    calls.clear()
    compared = c.post(
        f"/api/chat/conversations/{cid}/compare",
        json=dict(question="Wer plant die Solaranlage?", methods=["semantic", "graph"]),
    ).json()
    assert calls and set(calls) == {"BASELINE_FIXTURE"}
    assert all(r["turn"]["model_version"] == "BASELINE_FIXTURE" for r in compared["results"])


def test_resource_failure_is_explicit_and_precedes_generation(tmp_path, monkeypatch):
    from crawler.web.conversation import ChatResourceUnavailableError

    app, c, cid = client(tmp_path)

    def unavailable():
        raise ChatResourceUnavailableError("technical fixture reserve unavailable")

    monkeypatch.setattr(app.state.chat_store, "budget", unavailable)
    r = c.post(f"/api/chat/conversations/{cid}/turns", json=dict(question="Hallo!"))
    assert r.status_code == 507 and r.json()["error"] == "local_resource_reserve"
    assert c.get(f"/api/chat/conversations/{cid}").json() == []


def test_readyz_507_reports_measured_disk_and_unchanged_threshold(tmp_path, monkeypatch):
    import collections

    import crawler.web.conversation as conv

    usage = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(conv.shutil, "disk_usage", lambda _p: usage(1, 0, 10**12))
    _app, c, _cid = client(tmp_path)
    low = conv.RESERVE + conv.LIMIT - 1
    monkeypatch.setattr(conv.shutil, "disk_usage", lambda _p: usage(1, 0, low))
    r = c.get("/readyz")
    body = r.json()
    assert r.status_code == 507 and body["error"] == "local_resource_reserve"
    assert body["resource"] == "disk_free_bytes"
    assert body["measured"] == low and body["required"] == 15 * 1024**3 + 64 * 1024**2


def test_readyz_separates_liveness_resources_and_unverified_inference(tmp_path, monkeypatch):
    import collections

    import crawler.web.conversation as conv

    usage = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(conv.shutil, "disk_usage", lambda _p: usage(1, 0, 10**12))
    _app, c, _cid = client(tmp_path)
    monkeypatch.setattr(conv.shutil, "disk_usage", lambda _p: usage(1, 0, 1))
    body = c.get("/readyz").json()
    assert body["liveness"] == "alive" and body["resource_readiness"] == "blocked"
    assert body["inference_readiness"] == "not_verified"
    assert body["host"]["disk_free_bytes"] == 1


def test_inference_readiness_state_never_claims_verified():
    from crawler.web.inference_control import inference_readiness_state

    assert inference_readiness_state([]) == "backend_state_unknown"
    assert inference_readiness_state([{"loaded": None}]) == "backend_state_unknown"
    assert inference_readiness_state([{"loaded": False}]) == "cold_first_turn_loads_model"
    assert (
        inference_readiness_state([{"loaded": True}, {"loaded": False}])
        == "partially_loaded_not_verified"
    )
    assert inference_readiness_state([{"loaded": True}]) == "warm_loaded_not_verified"


def test_registered_place_overrides_conceptual_form():
    q = "Was ist der Stand der Wärmeplanung in Nennslingen?"
    assert route(q, names_place=True) == ("research", "REGISTERED_MUNICIPALITY_NAMED")
    assert route("Hallo!", names_place=True)[0] == "general"
