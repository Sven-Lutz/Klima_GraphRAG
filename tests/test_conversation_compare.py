"""Declared peer-selection rule for comparisons (synthetic registry; no quality labels)."""

import sqlite3

from crawler.web.conversation_compare import describe, requested_peers, select_peers


def test_requested_peer_count():
    assert requested_peers("Vergleiche das mit drei ähnlichen Gemeinden.") == 3
    assert requested_peers("Vergleiche mit 2 benachbarten Kommunen") == 2
    assert requested_peers("Vergleiche mit 9 ähnlichen Gemeinden") == 5  # bounded
    assert requested_peers("Vergleiche BM25 und Dense") is None


class Index:
    def __init__(self, rows):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE terms USING fts5(body)")
        self.db.execute("CREATE TABLE frames(id INTEGER, ags TEXT)")
        for i, (ags, body) in enumerate(rows, 1):
            self.db.execute("INSERT INTO terms(rowid, body) VALUES(?,?)", (i, body))
            self.db.execute("INSERT INTO frames VALUES(?,?)", (i, ags))

    def conn(self):
        return self.db  # sqlite3 connection is its own context manager


class Workspace:
    municipalities = {
        "A": dict(name="Anker", district="K1", population=1000),
        "B": dict(name="Bach", district="K1", population=1100),
        "C": dict(name="Cham", district="K1", population=50000),
        "D": dict(name="Dorf", district="K1", population=990),  # no topic passage
        "E": dict(name="Eck", district="K2", population=1000),  # other district
    }


def test_peers_follow_declared_rule_and_never_fill_without_evidence():
    index = Index(
        [
            ("A", "warmeplan"),
            ("B", "warmeplan"),
            ("C", "warmeplan"),
            ("D", "sonst"),
            ("E", "warmeplan"),
        ]
    )
    sel = select_peers(Workspace(), index, "A", {"warmeplan"}, 3)
    assert sel["peers"] == ["B", "C"]  # D lacks topic evidence, E other district
    assert sel["shortfall"] == 1
    assert sel["population_source"].startswith("REGISTRY_WIKIDATA")
    text = describe(sel, Workspace.municipalities)
    assert "Bach, Cham" in text and "Nur 2 von 3" in text and "K1" in text
