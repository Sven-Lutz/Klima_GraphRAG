"""Corpus-scale candidate graph, native graph retrieval, GraphRAG gate and structured SQL.

Synthetic fixtures only: tiny ledgers, a synthetic KWW table, no corpus, no network, no runtime.
"""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from crawler.core.retrieval import RetrievalMode, RetrievalRequest
from crawler.web.native_graph import NativeGraph, question_topic
from crawler.web.product_retrieval import ProductRetriever
from crawler.web.research_workbench import capabilities
from crawler.web.structured_sql import UNSUPPORTED, classify, run_structured
from research.graph_candidates import corpus
from research.graph_candidates.extract import (
    EXTRACTOR,
    TOPIC_EXTRACTOR,
    extract_unit,
    extract_unit_topics,
    org_id,
)
from research.graph_candidates.native import traverse
from research.graph_candidates.store import CandidateStore

AGS_A, AGS_B, AGS_C = "09171117", "09171118", "09162000"
REG = {
    AGS_A: dict(
        name="Garching", official_name="Garching", region="Oberbayern", district="Altötting"
    ),
    AGS_B: dict(name="Kastl", official_name="Kastl", region="Oberbayern", district="Altötting"),
    AGS_C: dict(name="Münchberg", official_name="Münchberg", region="Oberfranken", district="Hof"),
}
ORG = "Muster Energie GmbH"
TEXTS = {
    "sA": [
        ("uA1", f"Die Gemeinde Garching hat die {ORG} mit der Wärmeplanung beauftragt."),
        ("uA2", f"Garching baut Photovoltaik gemeinsam mit der {ORG} aus. Kein Bezug hier."),
        ("uA3", "Der Gemeinderat hat den Wärmeplan beschlossen. Wetter war schön."),
    ],
    "sB": [
        ("uB1", f"Kastl nennt die {ORG} im Klimaschutzkonzept und bei der Wärmeplanung."),
        ("uB2", "Kastl feiert ein Fest ohne Thema."),
    ],
    "sC": [("uC1", "Münchberg hat die Nord Netz AG im Klimaschutz erwähnt.")],
    "sM": [("uM1", f"Garching und Kastl arbeiten mit der {ORG} an der Wärmeplanung.")],
}
FRAMES = {"sA": [AGS_A], "sB": [AGS_B], "sC": [AGS_C], "sM": [AGS_A, AGS_B]}


def make_ledger(path):
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE municipalities(ags TEXT, record TEXT, status TEXT);"
        "CREATE TABLE associations(sha256 TEXT, ags TEXT, url TEXT);"
        "CREATE TABLE units(unit_id TEXT, sha256 TEXT, text TEXT, heading TEXT, page_ref TEXT,"
        " ordinal INTEGER);"
    )
    for ags, record in REG.items():
        c.execute("INSERT INTO municipalities VALUES (?,?,?)", (ags, json.dumps(record), "x"))
    for sha, units in TEXTS.items():
        for ags in FRAMES[sha]:
            c.execute("INSERT INTO associations VALUES (?,?,?)", (sha, ags, f"https://x/{sha}"))
        for i, (uid, text) in enumerate(units):
            c.execute(
                "INSERT INTO units VALUES (?,?,?,?,?,?)", (uid, sha, text, "Kapitel", None, i)
            )
    c.commit()
    c.close()


@pytest.fixture
def built(tmp_path):
    ledger = tmp_path / "ledger.sqlite"
    make_ledger(ledger)
    manifest = tmp_path / "workspace.json"
    manifest.write_text(json.dumps({"artifacts": {"ledger": {"path": str(ledger)}}}))
    store = tmp_path / "graph.sqlite"
    summary = corpus.build(manifest, store, batch=2)
    return SimpleNamespace(ledger=ledger, manifest=manifest, store=store, summary=summary)


class FakeWorkspace:
    snapshot_id = "snap"
    municipalities = REG

    def __init__(self, ledger):
        self.ledger = ledger

    def resolve_ags(self, supplied, question=""):
        if supplied:
            return list(supplied)
        return [a for a, r in REG.items() if r["name"].casefold() in question.casefold()]

    def _unit_rows(self, ags, unit_ids=None):
        c = sqlite3.connect(self.ledger)
        c.row_factory = sqlite3.Row
        marks = ",".join("?" for _ in unit_ids)
        for r in c.execute(
            "SELECT u.*, min(a.url) source_url, group_concat(DISTINCT a.ags) frame_ags FROM units u "  # noqa: E501
            f"JOIN associations a USING(sha256) WHERE u.unit_id IN ({marks}) GROUP BY u.unit_id",
            unit_ids,
        ):
            yield dict(r)


def unit(uid, sha, text):
    return dict(unit_id=uid, sha256=sha, text=text, heading=None, page_ref=None)


def test_v3_extractor_unchanged_and_new_version_distinct():
    assert EXTRACTOR == "heat-planning-rules-v3" and TOPIC_EXTRACTOR != EXTRACTOR
    text = f"Die Gemeinde hat die {ORG} mit der Wärmeplanung beauftragt."
    old = list(extract_unit(unit("u", "s", text), [AGS_A], REG))
    assert {r["predicate"] for r in old} == {"COMMISSIONED_HEAT_PLANNING"}
    assert all(r["extraction_method"] == EXTRACTOR for r in old)


def test_topic_extractor_roles_topics_and_provenance():
    rels = list(extract_unit_topics(unit("u1", "sha", TEXTS["sA"][0][1]), [AGS_A], REG))
    role = [r for r in rels if r["predicate"] == "COMMISSIONED"]
    assert len(role) == 1
    r = role[0]
    assert r["subject_id"] == "ags:" + AGS_A and r["object"] == ("Organization", org_id(ORG), ORG)
    assert "|heat_planning|" in r["topic"]
    assert r["quote"] in TEXTS["sA"][0][1] and r["checks"]["quote_verbatim"]
    assert r["unit_id"] == "u1" and r["source_sha256"] == "sha"
    assert r["extraction_method"] == TOPIC_EXTRACTOR and r["ambiguity"] is None
    other = list(extract_unit_topics(unit("u2", "sha", TEXTS["sA"][1][1]), [AGS_A], REG))
    assert [x["predicate"] for x in other] == ["PREPARES_OR_PARTNERS"]
    assert other[0]["topic"] == "|renewables|"
    mention = list(extract_unit_topics(unit("u3", "sha", TEXTS["sB"][0][1]), [AGS_B], REG))
    assert [x["predicate"] for x in mention] == ["MENTIONED_WITH"]


def test_no_topic_no_org_and_multi_frame_produce_no_municipality_edge():
    assert not list(
        extract_unit_topics(unit("u", "s", f"Das Fest der {ORG} war schön."), [AGS_A], REG)
    )
    assert not list(
        extract_unit_topics(unit("u", "s", "Der Klimaschutz ist wichtig für alle."), [AGS_A], REG)
    )
    assert not list(extract_unit_topics(unit("u", "s", TEXTS["sM"][0][1]), [AGS_A, AGS_B], REG))
    status = list(extract_unit_topics(unit("u", "s", TEXTS["sA"][2][1]), [AGS_A], REG))
    assert [x["predicate"] for x in status] == ["HEAT_PLAN_STATUS"]
    assert status[0]["object"][2] == "PLAN_ADOPTED"


def test_different_legal_forms_are_never_merged():
    assert org_id("Muster Energie GmbH") != org_id("Muster Energie AG")


def test_corpus_build_summary_incremental_and_resumable(built, tmp_path):
    s = built.summary
    assert s["units_scanned"] == 7 and s["status"] == "COMPLETE"
    assert s["edges_by_predicate"]["COMMISSIONED"] == 1
    assert s["edges_by_predicate"]["HEAT_PLAN_STATUS"] == 1
    assert s["edges_by_topic"]["heat_planning"] >= 2 and s["edges_by_topic"]["renewables"] == 1
    assert s["municipalities_with_edge"] == 3 and s["organizations"] == 2
    assert s["run"]["units_without_single_source_frame"] == 1  # the two-frame unit
    again = corpus.build(built.manifest, built.store)
    assert again["units_scanned"] == 0 and again["run"]["documents_skipped_done"] == 4
    assert again["edges"] == s["edges"]
    # Partial run stops at a document boundary and a later run completes the remainder.
    partial_store = tmp_path / "partial.sqlite"
    part = corpus.build(built.manifest, partial_store, limit_units=1)
    assert part["status"] == "PARTIAL" and part["units_scanned"] < 7
    rest = corpus.build(built.manifest, partial_store)
    assert rest["edges"] == s["edges"] and rest["status"] == "COMPLETE"


def test_every_edge_has_verbatim_quote_unit_and_hash(built):
    c = sqlite3.connect(built.store)
    c.row_factory = sqlite3.Row
    texts = {u: t for units in TEXTS.values() for u, t in units}
    rows = c.execute(
        "SELECT * FROM relations WHERE extraction_method=?", (TOPIC_EXTRACTOR,)
    ).fetchall()
    assert rows
    for r in rows:
        assert (
            r["quote"] in texts[r["unit_id"]]
            and r["source_sha256"]
            and r["status"] != "HUMAN_VERIFIED"
        )
        assert json.loads(r["checks"])["quote_verbatim"] and r["topic"]


def test_store_without_human_status_and_old_store_gets_topic_column(tmp_path):
    path = tmp_path / "old.sqlite"
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE entities(entity_id TEXT PRIMARY KEY, entity_type TEXT, label TEXT, "
        "identity_basis TEXT);"
        "CREATE TABLE relations(relation_id TEXT PRIMARY KEY, subject_id TEXT, predicate TEXT, "
        "object_id TEXT, source_sha256 TEXT, unit_id TEXT, quote TEXT, heading TEXT, page_ref TEXT, "  # noqa: E501
        "valid_time TEXT, modality TEXT, extraction_method TEXT, status TEXT, checks TEXT, "
        "ambiguity TEXT, reviewer TEXT, review_note TEXT);"
        "CREATE TABLE extraction_runs(source_sha256 TEXT, extractor TEXT, relations INTEGER, "
        "PRIMARY KEY(source_sha256, extractor));"
    )
    c.close()
    store = CandidateStore(path)
    with store.conn() as c:
        assert "topic" in {r["name"] for r in c.execute("PRAGMA table_info(relations)")}


def test_traversal_two_hops_trace_and_topic_filter(built):
    found = traverse(built.store, [AGS_A], topic="heat_planning", question="Wer berät Garching?")
    assert found["finding"] == "GRAPH_EVIDENCE"
    hops = {e["hop"] for e in found["edges"]}
    assert hops == {1, 2}
    second = [e for e in found["edges"] if e["hop"] == 2]
    assert {e["subject_id"] for e in second} <= {"ags:" + AGS_B}
    assert all(e["subject_id"] != "ags:" + AGS_A for e in second)
    trace = found["trace"]
    assert trace["hops"] == 2 and trace["method"].startswith("native-graph")
    assert [o["op"] for o in trace["operations"]] == ["ANCHOR", "EXPAND", "EXPAND"]
    assert {n["type"] for n in trace["nodes"]} >= {"Municipality", "Organization"}
    assert all(e["unit_id"] and e["relation_id"] for e in trace["edges"])
    # Topic never silently relaxed: Garching has no mobility edge.
    none = traverse(built.store, [AGS_A], topic="mobility", question="Radverkehr in Garching")
    assert (
        none["finding"] == "NO_GRAPH_EVIDENCE" and none["reason"] == "NO_EDGE_FOR_ANCHOR_AND_TOPIC"
    )
    assert traverse(built.store, [], topic=None, question="x")["reason"] == "NO_ANCHOR"


def test_traversal_one_hop_limit_and_organization_anchor(built):
    one = traverse(built.store, [AGS_A], hops=1)
    assert {e["hop"] for e in one["edges"]} == {1}
    by_org = traverse(built.store, [], question=f"Welche Gemeinden berät die {ORG}?")
    assert {e["subject_id"] for e in by_org["edges"]} == {"ags:" + AGS_A, "ags:" + AGS_B}


def test_question_topic_uses_coverage_topics_only():
    assert question_topic("Wie steht es um die Wärmeplanung?") == "heat_planning"
    assert question_topic("Radwege und Photovoltaik") in {"mobility", "renewables"}
    assert question_topic("Wie ist das Wetter?") is None
    assert question_topic("egal", "mitigation") == "mitigation"


def retriever(built, *, fallback=True):
    ws = FakeWorkspace(built.ledger)
    graph = NativeGraph(ws, built.store)
    called = []

    class Base:
        workspace = ws

        def check_identity(self):
            pass

    r = ProductRetriever(Base(), None, graph_fallback=fallback, graph_native=graph)

    def hybrid(request):
        called.append(request.mode)
        from crawler.core.retrieval import RetrievalResult

        return RetrievalResult(request.query, request.mode.value, "snap", None, (), diagnostics={})

    r._retrieve = lambda request: hybrid(request)
    return r, graph, called


def request(query, mode=RetrievalMode.GRAPH, **kw):
    return RetrievalRequest(
        query=query, manifest_path="unused", mode=mode, projection_id="proj", **kw
    )


def test_native_graph_returns_edge_units_with_trace_and_no_fallback(built):
    r, graph, called = retriever(built)
    result = r.retrieve(request("Wer unterstützt Garching bei der Wärmeplanung?"))
    assert result.items and called == []
    assert {i.source_id for i in result.items} >= {"uA1", "uM1"} or {"uA1", "uB1"} & {
        i.source_id for i in result.items
    }
    d = result.diagnostics
    assert d["graph_hit"] is True and d["fallback"] is False
    assert d["graph"]["trace"]["hops"] >= 1 and d["graph"]["store"]["sha256"]
    assert all(
        i.evidence_text and i.document.document_id.startswith("source-version:")
        for i in result.items
    )
    assert d["graph"]["evidence_relations"]


def test_empty_graph_is_explicit_and_fallback_is_recorded_never_graph_success(built):
    r, _, called = retriever(built)
    result = r.retrieve(request("Radverkehr in Garching"))
    assert called == [RetrievalMode.HYBRID]
    fb = result.diagnostics["fallback"]
    assert fb["graph_hit"] is False and fb["to_method"] == "hybrid"
    assert (
        fb["graph_backend"] == "native"
        and fb["graph_empty_reason"] == "NO_EDGE_FOR_ANCHOR_AND_TOPIC"
    )
    strict, _, called2 = retriever(built, fallback=False)
    empty = strict.retrieve(request("Radverkehr in Garching"))
    assert not empty.items and called2 == []
    assert empty.diagnostics["graph_hit"] is False and empty.diagnostics["empty_reason"]
    unknown = strict.retrieve(request("Wärmeplanung in Nirgendwo"))
    assert unknown.diagnostics["empty_reason"] == "NO_ANCHOR"


def test_edge_with_tampered_quote_is_dropped_not_returned(built, tmp_path):
    c = sqlite3.connect(built.ledger)
    c.execute("UPDATE units SET text='Etwas ganz anderes.' WHERE unit_id='uA1'")
    c.commit()
    c.close()
    r, graph, _ = retriever(built, fallback=False)
    result = r.retrieve(request("Wer beauftragt Garching Wärmeplanung?", municipality_ids=(AGS_A,)))
    assert "uA1" not in {i.source_id for i in result.items}
    dropped = result.diagnostics["graph"]["dropped"]
    assert any(d["reason"] == "quote_not_in_unit" for d in dropped)


def test_native_graph_rejects_store_without_role_edges_and_wrong_hash(built, tmp_path):
    empty = tmp_path / "empty.sqlite"
    CandidateStore(empty)
    with pytest.raises(ValueError, match="no topic-graph role edges"):
        NativeGraph(FakeWorkspace(built.ledger), empty)
    with pytest.raises(FileNotFoundError):
        NativeGraph(FakeWorkspace(built.ledger), tmp_path / "missing.sqlite")
    with pytest.raises(ValueError, match="hash"):
        NativeGraph(FakeWorkspace(built.ledger), built.store, expected_sha256="0" * 64)


def test_legacy_path_is_kept_without_graph_store():
    class Base:
        workspace = SimpleNamespace()

    r = ProductRetriever(Base(), None)
    assert r.graph_native is None


# ---- structured SQL ---------------------------------------------------------------------------


@pytest.fixture
def kww(tmp_path):
    path = tmp_path / "kww-status-test-v2.sqlite"
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE status(ags TEXT PRIMARY KEY, name TEXT, kww_status TEXT, association_key TEXT,"  # noqa: E501
        " association_name TEXT, association_type TEXT, convoy_id TEXT, convoy_member TEXT,"
        " nki_funding TEXT, plan_link TEXT, final_report_public INTEGER, publication_date TEXT,"
        " publication_date_precision TEXT, publication_year TEXT, kww_last_edit TEXT,"
        " in_registry INTEGER, row_sha256 TEXT, population_gvz INTEGER, wpg_size TEXT);"
    )
    c.executemany(
        "INSERT INTO metadata VALUES (?,?)",
        [("dataset_date", "2026-10"), ("file_sha256", "abc"), ("citation", "dena")],
    )
    rows = [
        (AGS_A, "Garching", "abgeschlossen", "2026-03-01", "k1", "klein"),
        (AGS_B, "Kastl", "im Prozess", None, "k2", "klein"),
        (AGS_C, "Münchberg", "abgeschlossen", None, "k3", "mittel"),
    ]
    for ags, name, status, date, sha, size in rows:
        c.execute(
            "INSERT INTO status(ags,name,kww_status,publication_date,in_registry,row_sha256,wpg_size)"  # noqa: E501
            " VALUES (?,?,?,?,1,?,?)",
            (ags, name, status, date, sha, size),
        )
    c.commit()
    c.close()
    return path


def sql_run(question, targets, kww, graph=None):
    return run_structured(question, registry=REG, targets=targets, kww_path=kww, graph_path=graph)


def test_sql_status_counts_by_region_district_size_and_total(kww):
    by_region = sql_run("Wie viele Gemeinden je Regierungsbezirk haben abgeschlossen?", [], kww)
    assert by_region["shape"] == "STATUS_COUNTS"
    q = by_region["queries"][0]
    assert (
        q["table"] == "kww.status"
        and "GROUP BY" in q["query"]
        and q["parameters"] == ["abgeschlossen"]
    )
    assert {(r["grp"], r["status"], r["n"]) for r in q["rows"]} == {
        ("Oberbayern", "abgeschlossen", 1),
        ("Oberfranken", "abgeschlossen", 1),
    }
    assert by_region["provenance"]["kww"]["source_class"] == "SECONDARY_EXTERNAL_STATUS"
    assert by_region["provenance"]["kww"]["dataset_date"] == "2026-10"
    assert "Sekundärquelle" in by_region["text"]
    district = sql_run("Wie viele Gemeinden pro Landkreis haben einen Wärmeplan?", [], kww)
    assert {r["grp"] for r in district["queries"][0]["rows"]} == {"Altötting", "Hof"}
    size = sql_run("Anzahl der Gemeinden nach Größe mit Wärmeplan", [], kww)
    assert {(r["grp"], r["status"]) for r in size["queries"][0]["rows"]} >= {
        ("klein", "im Prozess")
    }
    total = sql_run("Wie viele Gemeinden in Oberbayern haben abgeschlossen?", [], kww)
    assert [(r["grp"], r["n"]) for r in total["queries"][0]["rows"]] == [("gesamt", 1)]


def test_sql_list_and_municipality_status_with_edge_evidence(kww, built):
    listed = sql_run("Welche Gemeinden haben den Status im Prozess?", [], kww)
    assert [r["ags"] for r in listed["queries"][0]["rows"]] == [AGS_B]
    one = sql_run("Wie ist der Stand der Wärmeplanung in Garching?", [AGS_A], kww, built.store)
    assert one["shape"] == "MUNICIPALITY_STATUS"
    tables = {q["table"]: q for q in one["queries"]}
    assert tables["kww.status"]["rows"][0]["kww_status"] == "abgeschlossen"
    edge = tables["graph.relations"]["rows"][0]
    assert edge["modality"] == "PLAN_ADOPTED" and edge["unit_id"] == "uA3" and edge["source_sha256"]
    adopted = sql_run("Welche Gemeinden haben den Wärmeplan beschlossen?", [], kww, built.store)
    assert {q["table"] for q in adopted["queries"]} == {"graph.relations"}
    assert adopted["queries"][0]["rows"][0]["subject_id"] == "ags:" + AGS_A


def test_sql_unsupported_is_explicit_and_never_delegates(kww):
    for question in (
        "Warum hat Garching so lange gebraucht?",
        "Erkläre die Vorteile von Photovoltaik",
        "Wer hat den Wärmeplan erstellt?",
    ):
        out = sql_run(question, [AGS_A] if "Garching" in question else [], kww)
        assert out["finding"] == UNSUPPORTED and out["queries"] == []
    assert classify("Wie ist das Wetter?", [], REG)[0] is None
    no_table = run_structured(
        "Wie viele Gemeinden haben abgeschlossen?", registry=REG, targets=[], kww_path=None
    )
    assert (
        no_table["finding"] == UNSUPPORTED
        and no_table["reason"] == "NO_STRUCTURED_TABLE_CONFIGURED"
    )


def test_sql_is_read_only_and_parameterised(kww):
    import hashlib

    before = hashlib.sha256(kww.read_bytes()).hexdigest()
    out = sql_run("Welche Gemeinden haben den Status abgeschlossen?", [], kww)
    assert out["queries"][0]["parameters"][0] == "abgeschlossen"
    assert "?" in out["queries"][0]["query"] and "abgeschlossen" not in out["queries"][0]["query"]
    assert hashlib.sha256(kww.read_bytes()).hexdigest() == before


def test_retrieve_structured_returns_edge_passage_and_unsupported_result(kww, built):
    from crawler.web.structured_sql import retrieve_structured

    ws = FakeWorkspace(built.ledger)
    ok = retrieve_structured(
        ws,
        request("Stand der Wärmeplanung in Garching", RetrievalMode.SQL),
        kww_path=kww,
        graph_path=built.store,
    )
    assert ok.mode == "sql" and [i.source_id for i in ok.items] == ["uA3"]
    assert ok.diagnostics["structured_sql"]["queries"] and ok.diagnostics["reason"] is None
    bad = retrieve_structured(
        ws, request("Was ist Klimaschutz?", RetrievalMode.SQL), kww_path=kww, graph_path=built.store
    )
    assert not bad.items and bad.diagnostics["reason"] == UNSUPPORTED


# ---- capabilities gate ----------------------------------------------------------------------


def service(retriever_attrs, generation):
    retr = SimpleNamespace(
        supported_modes=["hybrid", "graph", "sql", "graphrag"], **retriever_attrs
    )
    return SimpleNamespace(retriever=retr, answer_generation_enabled=generation, demo_mode=False)


def available(svc):
    return {m["id"]: m for m in capabilities(svc)}


def test_graphrag_requires_graph_store_and_generator_and_states_qualification():
    store = object()
    assert available(service({"graph_native": store, "method_notes": {"graphrag": "NOTE"}}, True))[
        "graphrag"
    ]["available"]
    no_store = available(service({"graph_native": None}, True))["graphrag"]
    assert not no_store["available"] and "graph_store" in no_store["reason"]
    assert not available(service({"graph_native": store}, False))["graphrag"]["available"]
    note = available(service({"graph_native": store, "method_notes": {"graphrag": "NOTE"}}, True))
    assert (
        note["graphrag"]["reason"] == "NOTE" and note["graphrag"]["qualification"] == "UNVALIDATED"
    )
    # Retrievers without the attribute (older compositions) keep the generation-only gate.
    assert available(service({}, True))["graphrag"]["available"]


# ---- composition ------------------------------------------------------------------------------


def test_v3_dispatch_native_graphrag_sql_and_legacy_unchanged(built, kww):
    from crawler.web.conversational_v3 import V3Retriever

    r, graph, _ = retriever(built)
    v3 = V3Retriever(r, "proj", kww_path=kww)
    assert v3.graph_native is graph
    assert {"graph", "graphrag", "sql"} <= set(v3.method_notes)
    gr = v3.retrieve(
        request("Wer unterstützt Garching bei der Wärmeplanung?", RetrievalMode.GRAPH_RAG)
    )
    assert gr.mode == "graphrag" and gr.items and gr.diagnostics["graph_hit"] is True
    empty = v3.retrieve(request("Radverkehr in Garching", RetrievalMode.GRAPH_RAG))
    assert not empty.items and empty.diagnostics["empty_reason"]  # no fallback for graphrag
    sql = v3.retrieve(request("Welche Gemeinden haben den Status im Prozess?", RetrievalMode.SQL))
    assert sql.mode == "sql" and sql.diagnostics["structured_sql"]["finding"] == "STRUCTURED_RESULT"
    unsupported = v3.retrieve(request("Was ist Klimaschutz?", RetrievalMode.SQL))
    assert unsupported.diagnostics["reason"] == UNSUPPORTED
    legacy = V3Retriever(
        SimpleNamespace(
            workspace=SimpleNamespace(), baseline=SimpleNamespace(), supported_modes=[]
        ),
        "proj",
    )
    assert legacy.graph_native is None and legacy.method_notes == {}
