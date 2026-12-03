"""Generated/metamorphic technical contracts, no independent municipal labels."""

import hashlib
import json
import random
import sqlite3
from types import SimpleNamespace

import pytest

from crawler.core.answer_generation import ProviderResponse
from crawler.core.retrieval import RetrievalMode, RetrievalRequest, RetrievalResult
from crawler.web.assistant_research_prompt import ResearchPromptProvider, resolve_span
from crawler.web.conversation_generation import synthesize
from crawler.web.conversation_state import resolve
from crawler.web.conversational_v3 import V3Retriever, decompose


def test_seeded_clause_decomposition_never_drops_original_or_exceeds_bound():
    rng = random.Random(83)
    for _ in range(300):
        parts = ["".join(rng.choices("äöüßabc123 </>!?", k=rng.randint(1, 120))) for _ in range(5)]
        question = ";".join(parts)
        queries = decompose(question)
        assert queries[0] == question and 1 <= len(queries) <= 3
        assert len(set(queries)) == len(queries)
        assert decompose(question) == queries


def test_generated_context_changes_clear_previous_evidence_and_time():
    rng = random.Random(84)
    for i in range(100):
        parent = {
            "turn_id": str(i),
            "question": "Dokumentierte Energieprojekte",
            "context_scope": {
                "municipality_ids": [f"{rng.randint(10000000, 19999999)}"],
                "reference_year": rng.randint(1990, 2025),
                "source_ids": [f"prior-{i}"],
            },
        }
        new_id = f"{rng.randint(20000000, 29999999)}"
        state, _ = resolve("Und in einer anderen Gemeinde?", parent, [new_id], None)
        assert state["scope"]["municipality_ids"] == [new_id]
        assert state["scope"]["reference_year"] is None
        assert state["referenced_evidence_ids"] == []


def test_generated_alias_numeric_and_offset_contracts():
    rng = random.Random(85)
    for _ in range(50):
        amount = rng.randint(10, 90)
        sentence = f"Die Stadtwerke Test planen eine Anlage mit {amount} kWp."
        full = "Intro. " + sentence
        anchor = {
            "evidence_id": "long-original-id",
            "quote": full,
            "offset_start": 0,
            "passage_sha256": hashlib.sha256(full.encode()).hexdigest(),
            "municipality_ids": ["SYNTHETIC"],
        }

        class Provider:
            compact_evidence_labels = True

            def generate(self, request):
                assert request.allowed_citation_labels == ("C1",)
                return ProviderResponse(
                    json.dumps(
                        {"claims": [{"text": sentence, "evidence_id": "C1", "quote": sentence}]}
                    ),
                    model="synthetic",
                )

        claims, receipt = synthesize(
            Provider(),
            "synthetic",
            "Was ist geplant?",
            [{"evidence_kind": "PLAN", "evidence": [anchor]}],
        )
        a = claims[0]["evidence"][0]
        assert a["evidence_id"] == anchor["evidence_id"]
        assert full[a["offset_start"] : a["offset_end"]] == sentence
        assert receipt["semantic_entailment"] == "NOT_EVALUATED"

        class Wrong(Provider):
            def generate(self, request):
                return ProviderResponse(
                    json.dumps(
                        {
                            "claims": [
                                {
                                    "text": sentence.replace(str(amount), str(amount + 1)),
                                    "evidence_id": "C1",
                                    "quote": sentence,
                                }
                            ]
                        }
                    ),
                    model="synthetic",
                )

        with pytest.raises(ValueError, match="numeric"):
            synthesize(
                Wrong(),
                "synthetic",
                "Was ist geplant?",
                [{"evidence_kind": "PLAN", "evidence": [anchor]}],
            )


def test_sql_selection_is_read_only_parameterized_and_preserves_identity(tmp_path):
    path = tmp_path / "relations.sqlite"
    hostile = "x'); DROP TABLE relations; --"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE relations(relation_id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO relations VALUES(?)", (hostile,))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    calls = []

    class Base:
        def check_identity(self):
            pass

        def retrieve(self, request, *, relation_ids):
            calls.append(relation_ids)
            assert request.mode is RetrievalMode.GRAPH
            return RetrievalResult(request.query, "graph", "snapshot", "projection", ())

    w = SimpleNamespace(
        relations_db=path,
        snapshot_id="snapshot",
        relation_rows=[],
        resolve_ags=lambda ids, question: [],
        relation_retrieval=lambda *args: (None, {"selected_relations": [{"relation_id": hostile}]}),
    )
    native = SimpleNamespace(workspace=w, baseline=Base(), supported_modes=["graph"])
    wrapper = V3Retriever(native, "projection")
    result = wrapper.retrieve(
        RetrievalRequest(
            query="Unknown arbitrary SQL text", manifest_path="unused", mode=RetrievalMode.SQL
        )
    )
    assert result.mode == "sql" and calls == [frozenset([hostile])]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM relations").fetchone()[0] == 1


def test_valid_quote_does_not_authorize_wrong_institutional_actor():
    from crawler.web.role_verification import verify_roles

    w = SimpleNamespace(
        relation_rows=[
            {
                "predicate": "COMMISSIONED_FOR",
                "subject_id": "company",
                "object_id": "project",
                "evidence_id": "source",
            }
        ],
        evidence_rows={"source": {"unit_id": "unit"}},
        entities={"company": {"label": "Institut Test GmbH"}},
    )
    anchor = {
        "source_id": "unit",
        "quote": "Beauftragt wurde Institut Test GmbH an der Hochschule Test.",
    }
    with pytest.raises(ValueError, match="actor-role"):
        verify_roles(
            "Wer wurde beauftragt?",
            [{"text": "Die Hochschule Test wurde beauftragt.", "evidence": [anchor]}],
            w,
        )
    receipt = verify_roles(
        "Wer wurde beauftragt?",
        [{"text": "Institut Test GmbH wurde beauftragt.", "evidence": [anchor]}],
        w,
    )
    assert receipt["typed_checks"] == 1 and receipt["semantic_entailment"] == "NOT_EVALUATED"


@pytest.mark.parametrize("modal", ["soll", "prüft", "plant", "vorgesehen"])
def test_metamorphic_future_modalities_cannot_become_implementation(modal):
    source = f"Die Stadt {modal} eine Solaranlage mit 20 kWp."
    anchor = {
        "evidence_id": "e",
        "quote": source,
        "offset_start": 0,
        "passage_sha256": "synthetic",
        "municipality_ids": [],
    }

    class Provider:
        def generate(self, request):
            return ProviderResponse(
                json.dumps(
                    {
                        "claims": [
                            {
                                "text": "Die Stadt hat eine Solaranlage mit 20 kWp umgesetzt.",
                                "evidence_id": "e",
                                "quote": source,
                            }
                        ]
                    }
                ),
                model="synthetic",
            )

    with pytest.raises(ValueError, match="Modal"):
        synthesize(
            Provider(),
            "synthetic",
            "Was ist geplant?",
            [{"evidence_kind": "PLAN", "evidence": [anchor]}],
        )


def test_incremental_pipeline_creates_new_bound_sidecar_without_parent_mutation(tmp_path):
    import gc

    from research.bavaria.acquisition import initialize
    from research.bavaria.workspace.core import make_manifest
    from scripts.research.v3_pipeline import derive, open_workspace

    registry = tmp_path / "frame.jsonl"
    registry.write_text(
        json.dumps(
            {
                "ags": "09162111",
                "name": "TECHNICAL Teststadt",
                "official_name": "TECHNICAL Teststadt",
                "region": "TECHNICAL",
                "district": "TECHNICAL",
            }
        )
        + "\n"
    )
    ledger = tmp_path / "source.sqlite"
    initialize(ledger, registry)
    gc.collect()
    quote = "TECHNICAL Testwerk plant TECHNICAL Projekt."
    body = ("<html><body><p>" + quote + "</p></body></html>").encode()
    digest = hashlib.sha256(body).hexdigest()
    raw = tmp_path / "original.html"
    raw.write_bytes(body)
    with sqlite3.connect(ledger) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute(
            "INSERT INTO documents VALUES(?,?,?,?,?)",
            (digest, str(raw), len(body), len(body), "PARSED"),
        )
        conn.execute(
            "INSERT INTO associations VALUES(?,?,?,?)",
            (digest, "09162111", "https://example.test/source", "UNKNOWN"),
        )
        conn.execute(
            "INSERT INTO units VALUES(?,?,?,?,?,?,?)",
            ("unit", digest, 1, quote, None, None, "html"),
        )
        conn.execute("CREATE TABLE private_gold(secret TEXT)")
        conn.execute("INSERT INTO private_gold VALUES('synthetic-not-exportable')")
    manifest = tmp_path / "parent.json"
    make_manifest(ledger, None, manifest)
    before = hashlib.sha256(ledger.read_bytes()).hexdigest()
    spec = {
        "schema": "v3-sidecar-delta-v1",
        "entities": {
            "org": ["TECHNICAL Testwerk", "Organization"],
            "project": ["TECHNICAL Projekt", "Project"],
        },
        "relations": [
            ["relation", "org", "PLANS", "project", "unit", quote, ["09162111"], "PLAN", None, []]
        ],
        "tasks": [],
    }
    specification = tmp_path / "delta.json"
    specification.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="confirm-new-snapshot"):
        derive(manifest, specification, tmp_path / "forbidden")
    receipt = derive(manifest, specification, tmp_path / "child", confirm=True)
    assert receipt["parent_hashes_unchanged"] and not receipt["human_gold"]
    assert hashlib.sha256(ledger.read_bytes()).hexdigest() == before
    child = open_workspace(tmp_path / "child/workspace.json")
    assert len(child.relation_rows) == 1
    assert child.relation_rows[0]["record"]["status"] == "UNVALIDATED_SPECIFICATION_INPUT"
    assert child.relation_rows[0]["record"]["confidence"] is None
    with sqlite3.connect(child.relations_db) as conn:
        assert not conn.execute(
            "SELECT name FROM sqlite_master WHERE name='private_gold'"
        ).fetchall()
    # Reapplying the same delta into a fresh derived snapshot keeps immutable identity.
    second = derive(
        tmp_path / "child/workspace.json", specification, tmp_path / "child2", confirm=True
    )
    assert second["relations"] == 1


def test_paraphrased_quote_binds_to_supplied_whole_span_and_keeps_checks():
    sentence = "Die Gemeinde Test plant eine Wärmeplanung bis 2028."
    anchor = {
        "evidence_id": "orig",
        "quote": sentence,
        "offset_start": 10,
        "passage_sha256": hashlib.sha256(sentence.encode()).hexdigest(),
        "municipality_ids": ["SYNTHETIC"],
    }

    def run(text):
        class Provider:
            compact_evidence_labels = True
            metrics = {}

            def generate(self, request):
                return ProviderResponse(
                    json.dumps(
                        {"claims": [{"text": text, "evidence_id": "C1", "quote": "paraphrase x y"}]}
                    ),
                    model="synthetic",
                )

        wrapped = ResearchPromptProvider(Provider())
        claims, receipt = synthesize(
            wrapped, "synthetic", "Stand?", [{"evidence_kind": "PLAN", "evidence": [anchor]}]
        )
        return claims, wrapped.bind_receipt(receipt)

    claims, receipt = run("Test plant die Wärmeplanung bis 2028.")
    assert receipt["quote_bindings"] == ["SUPPLIED_WHOLE_SPAN"]
    bound = claims[0]["evidence"][0]
    assert (bound["offset_start"], bound["offset_end"]) == (10, 10 + len(sentence))
    with pytest.raises(ValueError, match="numeric"):
        run("Test plant die Wärmeplanung bis 2030.")
    with pytest.raises(ValueError, match="Modal"):
        run("Test hat die Wärmeplanung bis 2028 abgeschlossen.")


def test_typography_only_quote_resolves_to_exact_original():
    src = "Die Wärme-\nplanung wird „vorläufig“ 2027 beschlossen."
    expected = src[: src.index(" 2027") + 5]
    assert resolve_span('Die Wärmeplanung wird "vorläufig" 2027', src) == expected
    assert resolve_span("Die Kälteplanung wird", src) is None


def test_source_facts_are_verbatim_and_context_first_line_unchanged():
    from crawler.web.assistant_research_prompt import source_facts

    q = "Mit der Erstellung wurde das Beispielbüro Nord GmbH"
    q += " am 12.03.2024 beauftragt."
    ctx = json.dumps([{"evidence_id": "C1", "quote": q, "modality": "PLAN"}])
    facts = source_facts(ctx + "\nPROVISIONAL_GRAPH_PATHS=[]")
    assert facts[0]["id"] == "C1" and facts[0]["dates"] == ["12.03.2024"]
    assert all(a in q for a in facts[0]["actors"]) and facts[0]["actors"]
    seen = {}

    class Inner:
        metrics = {}

        def generate(self, request):
            seen["ctx"] = request.evidence_context
            return ProviderResponse('{"claims": []}', model="x")

    from crawler.core.answer_generation import GenerationInput, GenerationParameters

    ResearchPromptProvider(Inner()).generate(
        GenerationInput(
            system_instructions="x",
            user_question="Wer?",
            evidence_context=ctx,
            allowed_citation_labels=("C1",),
            prompt_version="p",
            model="m",
            parameters=GenerationParameters(),
        )
    )
    first, rest = seen["ctx"].split("\n", 1)
    assert first == ctx and rest.startswith("SOURCE_FACTS=")


def test_per_claim_policy_keeps_passing_claims_and_records_rejections():
    from types import SimpleNamespace

    from crawler.web.conversation_generation import synthesize

    quote = "Die Gemeinde hat 2024 einen Hitzeaktionsplan beschlossen und plant Trinkbrunnen."
    claims = [dict(evidence_kind="DECIDED", evidence=[dict(
        evidence_id="e1", quote=quote, municipality_ids=["09162000"], passage_sha256="x")])]
    rows = {"claims": [
        dict(text="Die Gemeinde hat 2024 einen Hitzeaktionsplan beschlossen.", evidence_id="e1",
             quote="Die Gemeinde hat 2024 einen Hitzeaktionsplan beschlossen"),
        dict(text="Die Gemeinde hat 2025 Trinkbrunnen gebaut.", evidence_id="e1",
             quote="plant Trinkbrunnen"),
    ]}

    class Provider:
        def generate(self, request):
            return SimpleNamespace(text=json.dumps(rows), model="m", input_tokens=1,
                                   output_tokens=1, finish_reason="stop")

    import pytest

    with pytest.raises(ValueError):
        synthesize(Provider(), "m", "Was tut die Gemeinde gegen Hitze?", claims)
    generated, receipt = synthesize(Provider(), "m", "Was tut die Gemeinde gegen Hitze?", claims,
                                    options={"claim_policy": "per_claim"})
    assert [c["text"] for c in generated] == [rows["claims"][0]["text"]]
    assert len(receipt["rejected_claims"]) == 1 and receipt["claim_policy"] == "per_claim"


def test_shared_entity_relation_routes_to_graph():
    from crawler.web.conversation_planning import plan

    class R:
        supported_modes = ["semantic", "hybrid", "graph", "lexical"]
        graph_backend = object()

    for q in ("Welche anderen Gemeinden arbeiten mit derselben Organisation wie Karlshuld zusammen?",  # noqa: E501
              "Welche Kommunen arbeiten mit demselben Büro wie Karlshuld?"):
        assert plan(q, None, R())[1]["intent"] == "RELATION"
    assert plan("Was macht Passau gegen Lärm?", None, R())[1]["intent"] == "FACT_LOOKUP"
