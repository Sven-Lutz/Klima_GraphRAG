"""Pure-function tests for research.reference_answers (synthetic fixtures only).

All texts and places below are invented technical fixtures ("Musterhausen", "Beispielstadt");
they are not municipal sources and not gold.
"""

import csv
import hashlib
import io
import json
import sqlite3

import pytest

from research.reference_answers import LABEL_STATUS, is_private_output
from research.reference_answers import draft as d
from research.reference_answers import packet as p
from research.reference_answers import pool_audit as pa

UNIT_TEXT = (
    "Startseite. Die Gemeinde Musterhausen hat im März 2024 die kommunale Wärmeplanung "
    "beauftragt. Wir verwenden Cookies, um die Webseite für Sie zu verbessern und zu "
    "optimieren. Der Wärmeplan soll bis 2026 vom Gemeinderat beschlossen werden und alle "
    "Ortsteile umfassen."
)


def unit(text=UNIT_TEXT, unit_id="u1", sha="s1"):
    return {"unit_id": unit_id, "sha256": sha, "text": text}


def test_question_terms_exclude_place_stopwords_and_split_topic_compounds():
    terms = d.question_terms("Welche Mobilitätsvorhaben verfolgt die Stadt Musterhausen?",
                             ("Musterhausen",))
    assert "musterhausen" not in terms and "stadt" not in terms and "welche" not in terms
    assert "mobilitaet" in terms  # compound modifier from topic vocabulary
    assert d.question_terms("Wie weit ist die Wärmeplanung?") == ["waermeplanung"]


def test_modality_heuristic():
    assert d.classify_modality("Die Gemeinde plant bis 2030 ein Nahwärmenetz.")[0] == "plan"
    assert d.classify_modality("Die Anlage wurde 2023 in Betrieb genommen.")[0] == (
        "implementation")
    assert d.classify_modality("Im Jahr 2022 betrug der Verbrauch 120 MWh.")[0] == (
        "measurement")
    # measurement vocabulary without a number is not a measured value
    assert d.classify_modality("Der Verbrauch ist ein wichtiges Thema.")[0] == "unclear"
    # a future quantity is a projection, not a measurement
    assert d.classify_modality("Künftig werden jährlich 40 t CO2 eingespart.")[0] == (
        "projection")
    assert d.classify_modality("Voraussichtlich sinkt der Bedarf deutlich.")[0] == "projection"
    assert d.classify_modality("Das Rathaus liegt am Marktplatz.") == ("unclear", [])


def test_candidates_are_verbatim_spans_with_exact_offsets():
    terms = d.question_terms("Wie ist der Stand der Wärmeplanung in Musterhausen?",
                             ("Musterhausen",))
    pattern = d.topic_pattern(["heat_planning"])
    cands = d.candidates_from_unit(unit(), "Q1", terms, pattern, "T1", ("Musterhausen",))
    texts = [c["claim_text"] for c in cands]
    assert len(cands) == 2
    assert all("Cookies" not in t for t in texts)  # boilerplate excluded
    assert all(t != "Startseite." for t in texts)  # fragment excluded
    for cand in cands:
        start, end = cand["span"]["start"], cand["span"]["end"]
        assert UNIT_TEXT[start:end] == cand["claim_text"]
        assert d.claim_within_span(cand, UNIT_TEXT)
        assert cand["restatement"] == "VERBATIM_SPAN_WHITESPACE_NORMALISED"
    first = next(c for c in cands if "beauftragt" in c["claim_text"])
    assert first["features"]["municipality_named"] and first["features"]["term_match"]
    assert first["features"]["years"] == ["2024"]
    # tampering with the claim text or the unit text breaks the binding
    assert not d.claim_within_span(dict(first, claim_text=first["claim_text"] + " Neu."),
                                   UNIT_TEXT)
    assert not d.claim_within_span(first, UNIT_TEXT.replace("März", "Mai"))


def test_offsets_preserve_original_whitespace():
    text = "Die  Gemeinde\nMusterhausen baut seit 2021 ein Wärmenetz für alle Ortsteile aus."
    cands = d.candidates_from_unit(unit(text), "Q", ["waermenetz"],
                                   d.topic_pattern(["heat_planning"]), "T1")
    assert len(cands) == 1
    cand = cands[0]
    assert text[cand["span"]["start"]:cand["span"]["end"]] != cand["claim_text"]
    assert d.normalise_ws(text[cand["span"]["start"]:cand["span"]["end"]]) == cand["claim_text"]
    assert d.claim_within_span(cand, text)


def claim(cid, ags="A", doc="doc1", **feats):
    base = dict(number_unit=False, years=[], actor=False, number_and_year=False,
                measurement=False, term_match=True)
    base.update(feats)
    return {"claim_id": cid, "municipality_ags": ags, "document_sha256": doc, "features": base}


def scope(ags="A", resolution="REGISTRY_NAME_EXACT", candidates=1, units=10):
    return dict(name=ags, ags=ags if resolution != "AMBIGUOUS_NAME" else None,
                resolution=resolution, candidate_claims=candidates, units=units)


def test_components_and_answerability():
    t2 = d.required_components("T2")
    comps = d.assess_components(t2, [claim("c1", number_unit=True)], ["A"])
    assert [c["status"] for c in comps] == ["MET", "NOT_MET"]
    assert d.judge_answerability("T2", [scope()], [claim("c1")], comps)[0] == "PARTIAL"
    comps = d.assess_components(t2, [claim("c1", number_unit=True, number_and_year=True,
                                           years=["2022"])], ["A"])
    assert d.judge_answerability("T2", [scope()], [claim("c1")], comps)[0] == "ANSWERABLE"
    # reviewer-only components never yield ANSWERABLE
    t7 = d.assess_components(d.required_components("T7"),
                             [claim("c1", doc="x"), claim("c2", doc="y")], ["A"])
    assert {c["status"] for c in t7} == {"MET", "REVIEWER_ONLY"}
    assert d.judge_answerability("T7", [scope()], [claim("c1")], t7)[0] == "PARTIAL"
    # comparison requires every municipality
    t4 = d.assess_components(d.required_components("T4"), [claim("c1", ags="A")], ["A", "B"])
    assert t4[0]["status"] == "NOT_MET"
    assert d.judge_answerability("T4", [scope("A"), scope("B", candidates=0)],
                                 [claim("c1")], t4)[0] == "PARTIAL"
    # temporal needs two distinct years
    t3 = d.assess_components(d.required_components("T3"),
                             [claim("c1", years=["2020"]), claim("c2", years=["2020"])], ["A"])
    assert t3[0]["status"] == "NOT_MET"
    # target questions add a year/value component
    assert d.required_components("T1", "target")[-1][0] == "target_year_or_value"


def test_answerability_bounds():
    assert d.judge_answerability(None, [], [], [])[0] == "NOT_EVALUATED"
    assert d.judge_answerability("T1", [], [], [])[0] == "NOT_EVALUATED"
    amb = scope(resolution="AMBIGUOUS_NAME", candidates=0)
    assert d.judge_answerability("T1", [amb], [], [])[0] == "NOT_EVALUATED"
    value, reason = d.judge_answerability("T1", [scope(candidates=0)], [], [])
    assert value == "NOT_ANSWERABLE_IN_CORPUS" and "not evidence of absence" in reason
    # one unresolved municipality keeps the search space incomplete
    assert d.judge_answerability("T4", [scope(candidates=0), amb], [], [])[0] == "NOT_EVALUATED"


def test_missing_information_lists_scope_and_components():
    comps = [dict(id="x", description="Zahlenwert", status="NOT_MET"),
             dict(id="y", description="Rolle", status="REVIEWER_ONLY")]
    out = d.missing_information([scope(units=0, candidates=0),
                                 scope("B", resolution="AMBIGUOUS_NAME")], comps)
    assert any("keine archivierten" in m for m in out)
    assert any("nicht eindeutig" in m for m in out)
    assert any("Zahlenwert" in m for m in out) and any("Rolle" in m for m in out)


def test_select_claims_caps_per_document_deterministically():
    cands = [dict(_score=s, document_sha256=doc, unit_id=f"u{i}", span={"start": i})
             for i, (s, doc) in enumerate([(5, "a"), (5, "a"), (5, "a"), (4, "b"), (9, "a")])]
    first = d.select_claims(cands, max_claims=3, max_per_document=2)
    assert [(c["_score"], c["document_sha256"]) for c in first] == [(9, "a"), (5, "a"),
                                                                    (4, "b")]
    assert d.select_claims(list(reversed(cands)), 3, 2) == first


def test_date_hint_and_variants():
    assert d.detect_date_hint("Stand: 12.03.2024 – Amtsblatt")["value"] == "12.03.2024"
    assert d.detect_date_hint("Veröffentlicht am März 2023")["value"] == "März 2023"
    assert d.detect_date_hint("Ohne Datum.") is None
    variants = d.formulation_variants("Rund 8.000 Einwohner, 12,5 % und CO2.")
    assert {"from": "8.000", "to": "8000"} in variants
    assert {"from": "12,5", "to": "12.5"} in variants
    assert {"from": "%", "to": "Prozent"} in variants
    assert {"from": "CO2", "to": "CO₂"} in variants


def test_task_families_cover_local_types():
    assert d.task_family("numeric") == "T2" and d.task_family("insufficient_causal") == "T8"
    assert d.task_family("aggregation_statewide") is None
    assert set(d.TASK_FAMILIES.values()) <= set(d.FAMILY_NAMES)


def test_authority_lookup(tmp_path):
    path = tmp_path / "authority.csv"
    path.write_text("ags,name,host,state,signals,archived_units_on_host,method\n"
                    "A,Musterhausen,www.musterhausen.de,OFFICIAL_EMAIL_DOMAIN,EMAIL_DOMAIN,3,v\n")
    table = d.AuthorityTable(path)
    assert table.lookup("A", "https://www.musterhausen.de/x", None)["state"] == (
        "OFFICIAL_EMAIL_DOMAIN")
    assert table.lookup("A", "https://rathaus.www.musterhausen.de/", None)["state"] == (
        "OFFICIAL_EMAIL_DOMAIN")
    assert table.lookup("A", "https://example.org/", None)["state"] == "OTHER_HOST_NOT_ASSESSED"
    assert table.lookup("B", "https://example.org/", None)["state"] == "NO_AUTHORITY_ROW"
    assert table.lookup("A", None, None)["status"] == "EVIDENCE_STATE_NOT_HUMAN_VERIFIED"


def test_holdout_overlap_reads_questions_only(tmp_path):
    path = tmp_path / "holdout.json"
    path.write_text(json.dumps({"reference_labels": None, "cases": [
        {"id": "H1", "question": "Was plant Beispielstadt?"},
        {"id": "H2", "question": "Was plant Musterdorf?"}]}))
    assert d.holdout_overlap(path, ["Beispielstadt (Land)"]) == ["H1"]
    assert d.holdout_overlap(tmp_path / "missing.json", ["Beispielstadt"]) == []


def test_private_output_guard(tmp_path):
    assert is_private_output(tmp_path / "generated/reference-drafts/run", tmp_path)
    assert not is_private_output(tmp_path / "generated/other", tmp_path)
    assert not is_private_output(tmp_path / "docs/x.md", tmp_path)
    assert not is_private_output(tmp_path / "generated/reference-drafts/../x", tmp_path)


def make_ledger(path, text=UNIT_TEXT):
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE municipalities(ags TEXT PRIMARY KEY, record TEXT NOT NULL);"
        "CREATE TABLE associations(sha256 TEXT, ags TEXT, url TEXT, authority TEXT);"
        "CREATE TABLE units(unit_id TEXT PRIMARY KEY, sha256 TEXT, ordinal INTEGER, "
        "text TEXT NOT NULL, heading TEXT, page_ref TEXT, kind TEXT);"
        "CREATE TABLE requests(id INTEGER PRIMARY KEY, sha256 TEXT, at TEXT);")
    conn.execute("INSERT INTO municipalities VALUES ('A', ?)",
                 (json.dumps({"name": "Musterhausen", "population": 1500, "region": "R"}),))
    conn.execute("INSERT INTO associations VALUES ('s1', 'A', 'https://www.musterhausen.de/w',"
                 " 'CANDIDATE_HOST_ONLY')")
    conn.execute("INSERT INTO units VALUES ('u1', 's1', 0, ?, 'Wärme', NULL, 'paragraph')",
                 (text,))
    conn.execute("INSERT INTO units VALUES ('u2', 's1', 1, ?, NULL, NULL, 'paragraph')", (text,))
    conn.commit()
    conn.close()


def make_manifest(tmp_path, tamper=False):
    ledger = tmp_path / "ledger.sqlite"
    make_ledger(ledger)
    digest = hashlib.sha256(ledger.read_bytes()).hexdigest()
    manifest = tmp_path / "workspace.json"
    manifest.write_text(json.dumps({
        "schema": "bavaria-workspace-manifest-v1", "snapshot_id": "test:synthetic",
        "artifacts": {"ledger": {"path": str(ledger), "sha256": "0" * 64 if tamper else digest}},
        "source_ledger_order": []}))
    return manifest


def test_workspace_streaming_and_dedup(tmp_path):
    ws = d.open_workspace(make_manifest(tmp_path))
    assert ws.ledger_checks[0]["status"] == "VERIFIED"
    assert ws.by_name["Musterhausen"] == ["A"]
    units = list(d.stream_units(ws, "A"))
    assert [u["unit_id"] for u in units] == ["u1"]  # identical text deduplicated
    assert units[0]["url"] == "https://www.musterhausen.de/w"
    assert d.resolve("Musterhausen", ws, None, 0)["resolution"] == "REGISTRY_NAME_EXACT"
    assert d.resolve("Nirgendwo", ws, None, 0)["resolution"] == "NAME_NOT_IN_REGISTRY"
    assert d.resolve("X", ws, ["A"], 0)["resolution"] == "POOL_TASK"


def test_workspace_refuses_hash_mismatch_and_missing_manifest(tmp_path):
    with pytest.raises(SystemExit):
        d.open_workspace(make_manifest(tmp_path, tamper=True))
    missing = tmp_path / "nope.json"
    with pytest.raises(SystemExit):
        d.open_workspace(missing)
    assert not missing.exists()


def test_draft_question_end_to_end_synthetic(tmp_path):
    ws = d.open_workspace(make_manifest(tmp_path))
    auth = tmp_path / "a.csv"
    auth.write_text("ags,name,host,state,signals,archived_units_on_host,method\n"
                    "A,Musterhausen,www.musterhausen.de,WEAK_CANDIDATE,NAME_IN_DOMAIN,1,v\n")
    q = {"id": "Q9", "type": "status", "topic": "heat_planning",
         "municipalities": ["Musterhausen"],
         "natural_question": "Hat Musterhausen schon einen Wärmeplan?"}
    rec = d.draft_question(q, ws, d.AuthorityTable(auth), d.DocumentInfo(ws), {}, None, 8, 3,
                           60)
    assert rec["label_status"] == LABEL_STATUS and rec["human_gold"] is False
    assert rec["answerability"] == "ANSWERABLE"
    assert {c["authority"]["state"] for c in rec["claims"]} == {"WEAK_CANDIDATE"}
    assert all(d.claim_within_span(c, UNIT_TEXT) for c in rec["claims"])
    assert all("_score" not in c and "_association" not in c for c in rec["claims"])
    failures = p.verify_claims([rec], tmp_path / "workspace.json")
    assert failures == []
    rec["claims"][0]["quote_sha256"] = "0" * 64
    assert len(p.verify_claims([rec], tmp_path / "workspace.json")) == 1


def synthetic_record(qid="Q1", n=4):
    claims = []
    for i in range(n):
        text = f"Musterhausen plant Maßnahme Nummer {i} für das Jahr 2030 im Ortskern."
        claims.append(dict(
            claim_id=f"C-{qid}-{i}", claim_text=text, context_before="", context_after="",
            municipality_name="Musterhausen", municipality_ags="A", url="https://x.invalid/",
            document_sha256="d" * 64, unit_id=f"u{i}", unit_text_sha256="e" * 64,
            quote_sha256="f" * 64, span={"start": 0, "end": len(text)}, page_ref=None,
            heading=None, archived_at={"value": None}, source_date=None,
            authority={"state": "WEAK_CANDIDATE", "host": "x.invalid", "registered_host": None,
                       "signals": None},
            features={"modality": "plan"}, supports_components=[], draft_rank_score=99 - i))
    return dict(question_id=qid, question="Was plant Musterhausen?", question_set="secret_set",
                pool_task_id=None, task_family="T1", task_family_name="direkte Faktenabfrage",
                municipalities=[dict(name="Musterhausen", ags="A", units=3, documents=1)],
                required_components=[dict(id="topical_statement", description="Satz")],
                claims=claims, answerability="ANSWERABLE", answerability_reason="r",
                missing_information=[])


def test_shuffle_and_opaque_ids_are_deterministic():
    items = list(range(20))
    assert p.shuffled(items, 1, "A") == p.shuffled(items, 1, "A")
    assert sorted(p.shuffled(items, 1, "A")) == items
    assert p.shuffled(items, 1, "A") != p.shuffled(items, 1, "B")
    assert p.opaque(1, "Q", "X01") == p.opaque(1, "Q", "X01") != p.opaque(2, "Q", "X01")


def test_packet_build_is_blinded_and_hashed(tmp_path):
    records = [synthetic_record("X01"), synthetic_record("D02", n=0)]
    hashes = p.build(records, tmp_path, seed=7, reveal=False)
    assert set(hashes) >= {"reviewer_A/README.md", "reviewer_B/review_template.csv",
                           "coordinator/key.json"}
    for name, digest in hashes.items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
    reviewer_text = "".join((tmp_path / n).read_text() for n in hashes
                            if n.startswith("reviewer_"))
    for leak in ("X01", "D02", "secret_set", "draft_rank", "99", "ANSWERABLE —"):
        assert leak not in reviewer_text
    assert LABEL_STATUS in reviewer_text
    rows = list(csv.DictReader(io.StringIO((tmp_path / "reviewer_A/review_template.csv")
                                           .read_text())))
    assert [r["row_type"] for r in rows].count("claim") == 4
    assert [r["row_type"] for r in rows].count("question") == 2
    assert all(not r["support"] and not r["answerability"] for r in rows)
    key = json.loads((tmp_path / "coordinator/key.json").read_text())
    assert {v["question_id"] for v in key["items"].values()} == {"X01", "D02"}
    item = p.opaque(7, "Q", "X01")
    order_a = [ln for ln in (tmp_path / f"reviewer_A/{item}.md").read_text().splitlines()
               if ln.startswith("### Aussage")]
    order_b = [ln for ln in (tmp_path / f"reviewer_B/{item}.md").read_text().splitlines()
               if ln.startswith("### Aussage")]
    assert sorted(order_a) == sorted(order_b) and len(order_a) == 4


def test_packet_reveal_flag_shows_draft_judgement(tmp_path):
    p.build([synthetic_record()], tmp_path, seed=1, reveal=True)
    text = (tmp_path / f"reviewer_A/{p.opaque(1, 'Q', 'Q1')}.md").read_text()
    assert "Entwurfsurteil" in text and "ANSWERABLE" in text


def test_pool_audit_helpers():
    tasks = [{"task_id": "t1", "k": ["a"]}, {"task_id": "t2", "k": ["a", "b"]},
             {"task_id": "t3", "k": ["b"]}, {"task_id": "t4", "k": ["c"]}]
    assert pa.components(tasks, lambda t: set(t["k"])) == [["t1", "t2", "t3"], ["t4"]]
    assert pa.size_class(1999) == "<2,000" and pa.size_class(20000) == ">=20,000"
    assert pa.size_class(None) == "unknown"
    assert pa.question_topic(
        "Welche Akteure sind in Musterhausen für die dokumentierten Vorhaben zu Mobilität "
        "zuständig?") == "Mobilität"
    assert pa.question_topic("Welche Kennzahlen zu Klimaschutz in Musterhausen?") == "Klimaschutz"
