import sqlite3

import pytest

from research.bavaria.coverage_funnel import build_report


def _make_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        create table metadata(key text primary key, value text);
        create table municipalities(ags text, status text);
        create table requests(ags text, status integer);
        create table associations(sha256 text, ags text, url text, authority text);
        create table units(unit_id text, sha256 text, ordinal integer, text text,
                           heading text, page_ref text, kind text);
        insert into metadata values ('schema', 'bavaria-acquisition-v1');
        insert into municipalities(ags, status) values
            ('001', 'RELEVANT_CANDIDATES_FOUND'),
            ('002', 'CHECKED_NO_RELEVANT_FOUND'),
            ('003', 'TECHNICALLY_UNREACHABLE');
        insert into requests(ags, status) values
            ('001', 200), ('002', 200), ('003', 404), ('999', 200);
        insert into associations values
            ('d1', '001', 'u', 'CANDIDATE_HOST_ONLY'),
            ('d2', '002', 'u', 'verified_official'),
            ('d3', '999', 'u', 'verified_official');
        insert into units(unit_id, sha256, text) values
            ('u1', 'd1', 'Die kommunale Wärmeplanung startet 2025.'),
            ('u2', 'd2', 'Öffnungszeiten des Rathauses'),
            ('u3', 'd3', 'Klimaschutz');
        """
    )
    conn.commit()
    conn.close()


def test_funnel_separates_stages_and_ignores_unregistered_ags(tmp_path):
    db = tmp_path / "acq.sqlite"
    _make_db(db)
    report = build_report(db)
    assert report.registered == 3
    assert report.requested == 3  # '999' is not a registered municipality
    assert report.any_http_200 == 2
    assert report.any_document == 2
    assert report.any_text_extracted == 2
    assert report.topic_signal["heat_planning"] == 1
    assert report.topic_signal["climate_protection"] == 0  # '999' excluded
    assert report.any_topic_signal == 1
    assert report.authority_beyond_candidate_host == 1
    assert report.municipality_status["TECHNICALLY_UNREACHABLE"] == 1


def test_missing_database_fails_explicitly(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_report(tmp_path / "absent.sqlite")


def test_wrong_schema_is_rejected(tmp_path):
    db = tmp_path / "other.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("create table metadata(key text, value text)")
    conn.execute("insert into metadata values ('schema', 'something-else')")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError):
        build_report(db)
