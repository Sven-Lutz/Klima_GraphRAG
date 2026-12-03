"""Review Studio: importer, interaction metrics, blinding, immutability, export, routes.

Technical (fixture) stores only; no real credentials, no model, no network.
"""

import csv
import json

import pytest
from fastapi.testclient import TestClient
from test_local_validation import product
from test_review_protocol import login

from crawler.web.review_protocol import ReviewProtocol
from scripts.research import studio_import

SHA = "b" * 64
SNAPSHOT = "studio-fixture-snapshot"
ARM_SECRETS = ["qwen3:4b", "assistant-grounded-v3-facts", "ollama", "ARM-ALPHA", "ARM-BETA"]


def resolver(source):
    if source["sha256"] != SHA or "Quelle" not in source.get("quote", ""):
        raise ValueError("Wrong synthetic source")
    return {**source, "unit_id": "u-1", "page_ref": "2", "heading": "H", "text": source["quote"]}


def turn(run, question, claims, model="qwen3:4b", method="semantic"):
    return {
        "question": question,
        "run_id": run,
        "turn_id": "t-" + run,
        "conversation_id": "c-" + run,
        "dataset_snapshot": SNAPSHOT,
        "model_version": model,
        "prompt_version": "assistant-grounded-v3-facts",
        "generation_provider": "ollama",
        "execution_controls": {"answer_mode": "configured"},
        "query_plan": {"method": method},
        "context_labels": [{"id": "09162000", "name": "Teststadt"}],
        "claims": [
            {
                "claim_id": f"generated:{i}",
                "text": text,
                "evidence": [
                    {
                        "evidence_id": eid,
                        "source_sha256": SHA,
                        "source_url": "https://example.invalid/a",
                        "quote": quote,
                        "municipality_ids": ["09162000"],
                        "citation": {"heading_context": "Titel · Einheit 1"},
                    }
                ],
            }
            for i, (text, eid, quote) in enumerate(claims)
        ],
    }


def dump(path, turns):
    path.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in turns))
    return path


@pytest.fixture
def turns(tmp_path):
    claim = ("Die Stadt plant 12 Brunnen.", "e1", "Quelle: 12 Brunnen werden geplant.")
    other = ("Die Stadt baut Dächer.", "e2", "Quelle: Dächer werden begrünt.")
    a = dump(tmp_path / "a.jsonl", [turn("run-a", "Was tut die Stadt?", [claim, other])])
    b = dump(
        tmp_path / "b.jsonl",
        [turn("run-b", "Was tut die Stadt?", [claim], model="other-model", method="graph")],
    )
    return a, b


def make_protocol(directory):
    p = ReviewProtocol(directory, SNAPSHOT, technical=True, source_resolver=resolver)
    for name, role in [("rev1", "reviewer"), ("rev2", "reviewer"), ("adj", "adjudicator")]:
        p.create_account(
            "owner", name, "separate-secret-" + name, identity="tech " + name, role=role
        )
    return p


def import_all(monkeypatch, tmp_path, turns, *extra):
    monkeypatch.setattr(studio_import, "manifest_resolver", lambda _: resolver)
    return studio_import.main(
        [
            "--protocol-dir", str(tmp_path / "proto"), "--technical", "--snapshot", SNAPSHOT,
            "--manifest", str(tmp_path / "unused.json"),
            "--input", f"{turns[0]}:ARM-ALPHA", "--input", f"{turns[1]}:ARM-BETA", *extra,
        ]
    )  # fmt: skip  # noqa: E501


def test_build_dedupes_and_keeps_arm_identity_out_of_payload(turns):
    rows, mapping, skipped = studio_import.build([(turns[0], "ARM-ALPHA"), (turns[1], "ARM-BETA")])
    assert skipped == [] and len(rows) == 2 and len(mapping) == 2
    shared = next(m for m in mapping if len(m["origins"]) == 2)
    assert {o["run_id"] for o in shared["origins"]} == {"run-a", "run-b"}
    assert {o["identity"]["arm"] for o in shared["origins"]} == {"ARM-ALPHA", "ARM-BETA"}
    blob = json.dumps(rows, ensure_ascii=False)
    for secret in [*ARM_SECRETS, "other-model", "graph", "run-a", "run-b"]:
        assert secret not in blob
    assert rows == studio_import.build([(turns[0], "ARM-ALPHA"), (turns[1], "ARM-BETA")])[0]
    assert all(r["task_id"].startswith("q-") and r["kind"] == "claim" for r in rows)


def test_import_batches_assign_dry_run_and_private_mapping(tmp_path, monkeypatch, turns):
    make_protocol(tmp_path / "proto")
    monkeypatch.setattr(studio_import, "manifest_resolver", lambda _: resolver)
    assert import_all(monkeypatch, tmp_path, turns, "--dry-run") == 0
    assert not (tmp_path / studio_import.MAPPING_NAME).exists()
    p = ReviewProtocol(tmp_path / "proto", SNAPSHOT, technical=True, source_resolver=resolver)
    assert p.objects() == {}
    assert (
        import_all(monkeypatch, tmp_path, turns, "--assign", "rev1,rev2", "--adjudicator", "adj")
        == 0
    )
    assert len(p.objects()) == 2
    assert all(p.assignment(o)["adjudicator"] == "adj" for o in p.objects())
    mapping = tmp_path / "proto" / studio_import.MAPPING_NAME
    assert mapping.exists() and oct(mapping.stat().st_mode)[-3:] == "600"
    for secret in ARM_SECRETS:
        assert secret not in json.dumps(p.objects(), ensure_ascii=False)
        assert secret in mapping.read_text()
    # re-import is idempotent and never duplicates origins
    before = mapping.read_text()
    assert import_all(monkeypatch, tmp_path, turns) == 0
    assert mapping.read_text() == before and len(p.objects()) == 2


def test_import_more_than_200_objects_uses_batches(tmp_path, monkeypatch):
    make_protocol(tmp_path / "proto")
    claims = [(f"Aussage {i}", f"e{i}", f"Quelle {i}") for i in range(201)]
    path = dump(tmp_path / "many.jsonl", [turn("run-x", "Frage?", claims)])
    monkeypatch.setattr(studio_import, "manifest_resolver", lambda _: resolver)
    studio_import.main(
        ["--protocol-dir", str(tmp_path / "proto"), "--technical", "--manifest", "m.json",
         "--input", str(path)]
    )  # fmt: skip  # noqa: E501
    p = ReviewProtocol(tmp_path / "proto", SNAPSHOT, technical=True, source_resolver=resolver)
    assert len(p.objects()) == 201


def test_unresolvable_anchor_is_reported_not_silent(tmp_path, monkeypatch):
    make_protocol(tmp_path / "proto")
    bad = dump(tmp_path / "bad.jsonl", [turn("r", "F?", [("A", "e1", "kein passender Text")])])
    monkeypatch.setattr(studio_import, "manifest_resolver", lambda _: resolver)
    with pytest.raises(SystemExit, match="Unresolved"):
        studio_import.main(
            ["--protocol-dir", str(tmp_path / "proto"), "--technical", "--manifest", "m.json",
             "--input", str(bad)]
        )  # fmt: skip  # noqa: E501


def test_missing_store_is_not_created_implicitly(tmp_path, turns):
    with pytest.raises(SystemExit, match="existing protocol store"):
        studio_import.main(
            [
                "--protocol-dir",
                str(tmp_path / "nope"),
                "--manifest",
                "m.json",
                "--input",
                str(turns[0]),
            ]
        )
    assert not (tmp_path / "nope").exists()


def form(**kw):
    base = dict(
        decision="SUPPORTED",
        comment="",
        corrections={},
        human_confirmed=True,
        evidence_inspected=True,
        independence_confirmed=True,
    )
    return {**base, **kw}


INTERACTION = dict(ms_to_decision=4200, context_opened=True, keystrokes=3, client="studio-v1")


def imported(tmp_path, monkeypatch, turns):
    make_protocol(tmp_path / "proto")
    import_all(monkeypatch, tmp_path, turns, "--assign", "rev1,rev2", "--adjudicator", "adj")
    p = ReviewProtocol(tmp_path / "proto", SNAPSHOT, technical=True, source_resolver=resolver)
    return p, sorted(p.objects())


def test_interaction_stored_validated_and_first_judgment_immutable(tmp_path, monkeypatch, turns):
    p, (o1, o2) = imported(tmp_path, monkeypatch, turns)
    p.save("rev1", o1, form(interaction=INTERACTION))
    stored = p._latest("protocol_review", o1)["rev1"]["payload"]
    assert stored["interaction"] == INTERACTION
    p.save("rev1", o2, form())
    assert "interaction" not in p._latest("protocol_review", o2)["rev1"]["payload"]
    with pytest.raises(ValueError, match="immutable"):
        p.save("rev1", o1, form(decision="UNSUPPORTED", comment="x"))
    for bad in [
        {**INTERACTION, "ms_to_decision": -1},
        {**INTERACTION, "ms_to_decision": True},
        {**INTERACTION, "ms_to_decision": 1.5},
        {**INTERACTION, "keystrokes": "3"},
        {**INTERACTION, "context_opened": 1},
        {**INTERACTION, "client": "other"},
        {**INTERACTION, "extra": 1},
        {k: v for k, v in INTERACTION.items() if k != "client"},
        None,
        [],
    ]:
        with pytest.raises(ValueError, match="Interaction metrics"):
            p.save("rev2", o1, form(interaction=bad))
    assert "rev2" not in p._latest("protocol_review", o1)
    # existing rules unchanged: comment for non-SUPPORTED, personal inspection
    with pytest.raises(ValueError, match="Explain"):
        p.save("rev2", o1, form(decision="UNSUPPORTED", interaction=INTERACTION))
    # interaction never influences consensus
    p.save("rev2", o1, form(interaction={**INTERACTION, "ms_to_decision": 1}))
    assert p.state(o1) == "CONSENSUS"


def test_export_contains_judgments_interaction_and_no_arm_identity(tmp_path, monkeypatch, turns):
    p, (o1, o2) = imported(tmp_path, monkeypatch, turns)
    p.save("rev1", o1, form(interaction=INTERACTION, metric_judgments={"supported": True}))
    p.save("rev2", o1, form(decision="PARTIALLY_SUPPORTED", comment="Gründe: Zahl/Einheit falsch"))
    prefix = tmp_path / "out" / "judgments"
    prefix.parent.mkdir()
    assert studio_import.export_reviews(p, "owner", prefix) == 2
    rows = [json.loads(x) for x in open(str(prefix) + ".jsonl", encoding="utf-8")]
    first = next(r for r in rows if r["reviewer"] == "rev1")
    assert first["interaction"] == INTERACTION and first["metric_judgments"]["supported"] is True
    assert first["snapshot"] == SNAPSHOT and first["human_gold"] is False and first["technical"]
    assert first["object_state"] == "CONFLICT"
    with open(str(prefix) + ".csv", encoding="utf-8") as f:
        table = list(csv.DictReader(f))
    assert {r["reviewer"] for r in table} == {"rev1", "rev2"}
    assert next(r for r in table if r["reviewer"] == "rev1")["ms_to_decision"] == "4200"
    assert "overall" in json.load(open(str(prefix) + ".agreement.json"))
    blob = str(prefix) + ".jsonl"
    for secret in ARM_SECRETS:
        assert secret not in open(blob).read()
    with pytest.raises(PermissionError):
        studio_import.export_reviews(p, "rev1", prefix)


def test_studio_route_and_reviewer_unit_access_is_limited_to_assigned_sources(tmp_path):
    app, index = product(tmp_path)
    p = app.state.review_protocol
    password = (
        (p.directory / "owner-credentials.txt").read_text().split("password: ")[1].splitlines()[0]
    )
    owner, alice, mallory = TestClient(app), TestClient(app), TestClient(app)
    page = owner.get("/studio")
    assert page.status_code == 200 and "Review Studio" in page.text
    for asset in ["studio.css", "studio.js"]:
        assert owner.get("/static/" + asset).status_code == 200
    login(owner, "owner", password)
    for name, role in [
        ("alice", "reviewer"),
        ("bob", "reviewer"),
        ("carol", "adjudicator"),
        ("mallory", "reviewer"),
    ]:
        assert owner.post("/api/review-protocol/accounts", json={
            "username": name, "password": "separate-secret-" + name,
            "identity": "technical " + name, "role": role}).status_code == 200  # fmt: skip  # noqa: E501
    with index.conn() as c:
        sha = c.execute("SELECT sha256 FROM sources LIMIT 1").fetchone()[0]
    oid = owner.post("/api/review-protocol/import", json={"objects": [dict(
        kind="claim", key="studio", payload={"label": "t", "claim": "c"},
        sources=[{"sha256": sha, "quote": "TECHNICAL Planung Waerme 2026"}])]}).json()["object_ids"][0]  # fmt: skip  # noqa: E501
    owner.post(
        "/api/review-protocol/assignment",
        json={"object_id": oid, "reviewers": ["alice", "bob"], "adjudicator": "carol"},
    )
    login(alice, "alice", "separate-secret-alice")
    login(mallory, "mallory", "separate-secret-mallory")
    got = alice.get(f"/api/review-protocol/units/{sha}?unit=fixture-unit")
    assert got.status_code == 200 and got.json()["items"][0]["unit_id"] == "fixture-unit"
    assert mallory.get(f"/api/review-protocol/units/{sha}").status_code == 403
    assert alice.get(f"/api/review-protocol/units/{sha}?unit=missing").status_code == 404
    form_ = form(interaction=INTERACTION)
    bad = alice.post(
        "/api/review-protocol/review",
        json={"object_id": oid, "form": {**form_, "interaction": {"client": "x"}}},
    )
    assert bad.status_code == 422 and "Interaction metrics" in bad.text
    ok = alice.post("/api/review-protocol/review", json={"object_id": oid, "form": form_})
    assert ok.status_code == 200
