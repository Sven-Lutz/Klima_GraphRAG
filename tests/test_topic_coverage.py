from research.bavaria.topic_coverage import COMPILED, stage, statement


def test_stage_ladder():
    empty = dict(statements=0, mentions=0, dated=0, authority=0)
    assert stage({"homepage_candidate": None}, 0, 0, empty) == "NO_SOURCE_IDENTIFIED"
    assert stage({"homepage_candidate": "x", "crawl_status": "ACCESS_RULES_BLOCKED"}, 0, 0,
                 empty) == "SOURCE_NOT_ACCESSIBLE"
    assert stage({"homepage_candidate": "x"}, 0, 0, empty) == "NOT_ACQUIRED"
    assert stage({"homepage_candidate": "x"}, 2, 0, empty) == "ACQUIRED_NOT_PARSED"
    assert stage({"homepage_candidate": "x"}, 2, 9, empty) == "TEXT_NO_TOPIC_MATCH"
    assert stage({"homepage_candidate": "x"}, 2, 9, dict(empty, mentions=1)) == "TOPIC_MENTION_ONLY"
    assert stage({"homepage_candidate": "x"}, 2, 9, dict(empty, statements=1)) == "TOPIC_STATEMENT"


def test_statements_and_topics():
    assert statement("Die Gemeinde hat 2024 die kommunale Wärmeplanung beauftragt.")
    assert not statement("Kommunale Wärmeplanung")
    assert COMPILED["heat_planning"].search("Kommunale Wärmeplanung")
    assert COMPILED["targets"].search("klimaneutral bis 2040")
    assert not COMPILED["heat_protection"].search("Wärmeplanung")
