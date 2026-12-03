"""Geographic mention tier: positive, ambiguous, non-whole-word and no-topic cases."""

import sqlite3
from contextlib import contextmanager

from crawler.web.geo_scope import mention_rows
from research.bavaria.workspace.core import roots


class FakeIndex:
    def __init__(self, path, units):
        self.path = path
        with sqlite3.connect(path) as c:
            c.execute("CREATE VIRTUAL TABLE terms USING fts5(tokens,content='')")
            c.execute("CREATE TABLE units(id INTEGER PRIMARY KEY,unit_id TEXT UNIQUE,sha256 TEXT)")
            c.execute("CREATE TABLE frames(id INTEGER,ags TEXT,PRIMARY KEY(id,ags))")
            for i, (unit_id, text, ags) in enumerate(units, 1):
                c.execute(
                    "INSERT INTO terms(rowid,tokens) VALUES (?,?)", (i, " ".join(roots(text)))
                )
                c.execute("INSERT INTO units VALUES (?,?,?)", (i, unit_id, "s" + unit_id))
                c.execute("INSERT INTO frames VALUES (?,?)", (i, ags))

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path)
        try:
            yield c
        finally:
            c.close()


class FakeWorkspace:
    def __init__(self, municipalities, units):
        self.municipalities = municipalities
        self.rows = {
            u: dict(
                unit_id=u,
                sha256="s" + u,
                text=t,
                heading=None,
                ordinal=1,
                page_ref=None,
                source_url="https://example.test/" + u,
                frame_ags=a,
            )
            for u, t, a in units
        }

    def _unit_rows(self, ags, unit_ids=None):
        for unit_id in unit_ids or []:
            yield dict(self.rows[unit_id])


UNITS = [
    ("own", "Mehring beschließt ein Klimaschutzkonzept für die Gemeinde.", "09171124"),
    ("district", "Der Landkreis fördert Klimaschutz in Mehring und Burgkirchen.", "09171000"),
    ("other", "Klimaschutz in Mehringer Straße, kein Ortsbezug.", "09162000"),
    ("unrelated", "Mehring feiert ein Volksfest.", "09171111"),
]
MUNIS = {
    "09171124": {"name": "Mehring"},
    "09171111": {"name": "Burgkirchen"},
    "09162000": {"name": "München"},
}


def setup(tmp_path, munis=MUNIS):
    return FakeWorkspace(munis, UNITS), FakeIndex(tmp_path / "terms.sqlite", UNITS)


def test_mention_outside_own_frame_is_found_and_labelled(tmp_path):
    w, index = setup(tmp_path)
    rows, diag = mention_rows(w, index, "09171124", set(roots("Klimaschutz")), 8)
    assert [r["unit_id"] for r in rows] == ["district"]  # own frame excluded, topic required
    assert rows[0]["scope_tier"] == "C_mention_only"
    assert diag["finding"] == "MENTION_EVIDENCE"
    assert diag["semantics"] == "PLACE_NAME_MENTION_NOT_CLAIM_SCOPE_VALIDATION"


def test_compound_word_is_not_a_place_mention(tmp_path):
    w, index = setup(tmp_path)
    rows, diag = mention_rows(w, index, "09171124", set(roots("Klimaschutz Straße")), 8)
    assert "other" not in [r["unit_id"] for r in rows]


def test_ambiguous_name_requires_same_district(tmp_path):
    munis = {**MUNIS, "09999001": {"name": "Mehring"}}
    w, index = setup(tmp_path, munis)
    rows, diag = mention_rows(w, index, "09999001", set(roots("Klimaschutz")), 8)
    assert rows == []
    assert diag["same_name_municipalities"] == 2
    assert diag["rejected"].get("ambiguous_name_other_district", 0) >= 1


def test_no_topic_terms_returns_explicit_empty(tmp_path):
    w, index = setup(tmp_path)
    rows, diag = mention_rows(w, index, "09171124", set(), 8)
    assert rows == [] and diag["finding"] == "NO_NAME_OR_TOPIC_TERMS"


def test_topic_without_mention_returns_no_verified_mention(tmp_path):
    w, index = setup(tmp_path)
    rows, diag = mention_rows(w, index, "09171124", set(roots("Quantenchromodynamik")), 8)
    assert rows == [] and diag["finding"] == "NO_VERIFIED_MENTION"


def test_suffixed_same_name_counts_as_ambiguous(tmp_path):
    from crawler.web.geo_scope import name_ambiguity

    w, _ = setup(tmp_path, {**MUNIS, "09181116": {"name": "Mehring a.d.Paar"}})
    assert name_ambiguity(w, "Mehring") == 2
    assert name_ambiguity(w, "Mehring a.d.Paar") == 1
    assert name_ambiguity(w, "Mehr") == 0


def test_heading_mention_is_tier_b_and_variants_match(tmp_path):
    from crawler.web.geo_scope import name_variants

    units = [("ext", "Wärmeplanung: Bericht des Landkreises für die Gemeinde.", "09171000")]
    munis = {"09171117": {"name": "Garching an der Alz", "official_name": "Garching a.d.Alz"}}
    w = FakeWorkspace(munis, units)
    w.rows["ext"]["heading"] = "Garching a.d.Alz – Wärmeplanung"
    index = FakeIndex(
        tmp_path / "t.sqlite", [("ext", w.rows["ext"]["heading"] + " " + units[0][1], "09171000")]
    )
    assert "Garching a.d.Alz" in name_variants(munis["09171117"])
    rows, diag = mention_rows(w, index, "09171117", set(roots("Wärmeplanung")), 8)
    assert [r["scope_tier"] for r in rows] == ["B_external_place_focus"]
    assert diag["tiers"] == {"B_external_place_focus": 1}


def test_no_evidence_is_tier_d(tmp_path):
    w, index = setup(tmp_path)
    rows, diag = mention_rows(w, index, "09171124", set(), 8)
    assert diag["tier"] == "D_no_suitable_evidence"
