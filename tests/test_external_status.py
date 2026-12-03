"""External status block: separate evidence class, imputation flags, computed deadline."""

import json
import sqlite3

from crawler.web.external_status import block, statutory_deadline


def service(tmp_path, rows):
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config" / "w.json"
    manifest.write_text(json.dumps({"snapshot_id": "x:abc"}))
    (tmp_path / "data" / "external").mkdir(parents=True)
    c = sqlite3.connect(tmp_path / "data" / "external" / "kww-status-2026-10-x-v2.sqlite")
    c.executescript(
        "CREATE TABLE metadata(key TEXT, value TEXT); CREATE TABLE status(ags TEXT, name TEXT,"
        " kww_status TEXT, association_key TEXT, association_name TEXT, association_type TEXT,"
        " convoy_id TEXT, convoy_member TEXT, nki_funding TEXT, plan_link TEXT,"
        " final_report_public INTEGER, publication_date TEXT, publication_date_precision TEXT,"
        " publication_year TEXT, kww_last_edit TEXT, in_registry INTEGER, row_sha256 TEXT,"
        " population_gvz INTEGER, wpg_size TEXT)"
    )
    c.executemany(
        "INSERT INTO metadata VALUES (?,?)",
        [("dataset_date", "2026-10-30"), ("citation", "dena 2026")],
    )
    for r in rows:
        c.execute("INSERT INTO status VALUES (" + ",".join("?" * 19) + ")", r)
    c.commit()

    class S:
        manifest_path = manifest

    return S()


ROW = (
    "1",
    "A",
    "abgeschlossen",
    "",
    "VG X",
    "Verwaltungsgemeinschaft",
    "",
    "",
    "",
    None,
    0,
    "2025-06-01",
    "POSSIBLY_YEAR_ONLY_IMPUTED_1_JUNE",
    "2025",
    "2026-10-01",
    1,
    "h",
    1200,
    "klein",
)


def test_block_marks_class_imputation_draft_and_computed_deadline(tmp_path):
    b = block(service(tmp_path, [ROW]), ["1", "2"], {"1": "A", "2": "B"}, want_deadline=True)
    assert b["items"][0]["evidence_class"] == "EXTERNAL_STATUS"
    assert "möglicherweise nur Jahr bekannt" in b["text"]
    assert "noch nicht öffentlich" in b["text"] and "Sekundärquelle" in b["text"]
    assert b["items"][0]["computed_statutory_deadline"] == "2028-06-30"
    assert "B: kein Eintrag" in b["text"]


def test_statutory_deadline_threshold():
    assert statutory_deadline(100001) == "2026-06-30"
    assert statutory_deadline(100000) == "2028-06-30"
    assert statutory_deadline(None) is None


def test_status_contradiction_is_reported_not_adjudicated():
    from crawler.web.external_status import conflicts

    ext = dict(
        items=[
            dict(
                ags="1",
                name="A",
                kww_status="abgeschlossen",
                kww_last_edit="2026-10-01",
                row_sha256="h",
            )
        ]
    )
    claim = dict(
        evidence=[
            dict(
                evidence_id="e",
                municipality_ids=["1"],
                quote="Die Gemeinde lässt derzeit eine Wärmeplanung erstellen.",
            )
        ]
    )
    found = conflicts(ext, [claim])
    assert found and found[0]["adjudication"] == "NOT_DECIDED_HUMAN_REVIEW_REQUIRED"
    done = dict(
        evidence=[
            dict(
                evidence_id="e", municipality_ids=["1"], quote="Der Wärmeplan wurde abgeschlossen."
            )
        ]
    )
    assert conflicts(ext, [done]) == []
