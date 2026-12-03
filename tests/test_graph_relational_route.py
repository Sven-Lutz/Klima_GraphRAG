from crawler.web.graph_relational import intent
from crawler.web.visual_spec import validate


def test_relational_intents():
    assert intent("Welche Organisation betreut mehrere Gemeinden?") == (
        "ORGANIZATIONS_SERVING_MULTIPLE"
    )
    assert intent("Welche Gemeinden teilen sich ein Planungsbüro mit Nennslingen?") == (
        "SHARED_ORGANIZATION"
    )
    assert intent("Wie haben sich die Zuständigkeiten in Mainaschaff verändert?") == (
        "RESPONSIBILITY_CHANGE"
    )
    assert intent("Welche Beziehungen ergeben sich erst über mehrere Quellen?") == (
        "MULTI_SOURCE_RELATIONS"
    )
    assert intent("Welche Beschlüsse betreffen das Projekt Nahwärme Nord?") == (
        "DECISIONS_FOR_PROJECT"
    )
    assert intent("Wie ist der Stand der Wärmeplanung in Nennslingen?") is None


def test_candidate_edge_requires_provenance():
    spec = dict(
        schema="klima-visual-spec-v1",
        kind="network",
        caveats=["x"],
        rows=[],
        edges=[dict(target="1", evidence_class="CANDIDATE_RELATION", provenance={})],
    )
    assert any(e.startswith("EDGE_WITHOUT_PROVENANCE") for e in validate(spec))
