"""Area analytics: area resolution and visual integrity of map/line/aggregate specs."""

from crawler.web.analytics import area, requested
from crawler.web.visual_spec import validate

REG = {
    "1": dict(name="A", region="Oberbayern", district="Ebersberg"),
    "2": dict(name="B", region="Oberbayern", district="Erding"),
    "3": dict(name="C", region="Schwaben", district="Augsburg"),
}


def test_area_resolution_and_request():
    assert area("Zeige eine Karte für Oberbayern", REG, [])[1] == ["1", "2"]
    assert area("Wärmeplanung im Landkreis Erding auf einer Karte", REG, [])[1] == ["2"]
    assert area("Stelle es auf einer Karte dar", REG, ["3"]) == ("Auswahl", ["3"])
    assert len(area("Karte für ganz Bayern", REG, ["3"])[1]) == 3
    assert requested("Stelle es auf einer Karte dar") and not requested("Wer ist zuständig?")


def base(kind, rows, **kw):
    return dict(schema="klima-visual-spec-v1", kind=kind, caveats=["x"], rows=rows, **kw)


def test_map_rejects_points_outside_bavaria_and_undeclared_categories():
    ok = base(
        "map",
        [dict(ags="1", lon=11.5, lat=48.1, category="im Prozess", evidence_ids=[])],
        categories=["im Prozess"],
    )
    assert validate(ok) == []
    bad = base(
        "map",
        [dict(ags="1", lon=2.3, lat=48.8, category="erfunden", evidence_ids=[])],
        categories=["im Prozess"],
    )
    errors = validate(bad)
    assert any(e.startswith("POINT_OUTSIDE") for e in errors)
    assert any(e.startswith("UNDECLARED_CATEGORY") for e in errors)


def test_aggregates_need_a_computation_rule():
    spec = base("line", [], measure=dict(field="y", semantics="COUNT"))
    assert "AGGREGATE_WITHOUT_COMPUTATION_RULE" in validate(spec)
    spec["computation"] = "Zählung je Jahr"
    assert validate(spec) == []


def test_named_area_is_not_rendered_as_parent_comparison():
    from types import SimpleNamespace

    from crawler.web.visual_spec import present

    parent = {"comparison": {"rows": []}}
    data = SimpleNamespace(question="Zeige den Stand im Landkreis Roth auf einer Karte.")
    assert present(None, "o", "c", data, parent) is None
