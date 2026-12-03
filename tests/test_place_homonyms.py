"""Homonymous municipality names are settled only by an explicitly named district/region."""

from types import SimpleNamespace

import pytest

from research.bavaria.workspace import core


def workspace():
    rec = lambda name, district, region: dict(  # noqa: E731
        name=name, official_name=name, district=district, region=region
    )
    return SimpleNamespace(
        municipalities={
            "09189114": rec("Bergen", "Traunstein", "Oberbayern"),
            "09577114": rec("Bergen", "Weißenburg-Gunzenhausen", "Mittelfranken"),
            "09577151": rec("Nennslingen", "Weißenburg-Gunzenhausen", "Mittelfranken"),
        }
    )


def resolve(question):
    w = workspace()
    return core.Workspace.resolve_ags(w, [], question=question)


def test_unqualified_homonym_stays_ambiguous():
    with pytest.raises(ValueError, match="Ambiguous"):
        resolve("Netzwerk für Nennslingen und Bergen")


def test_district_or_region_settles_homonym():
    assert resolve("Bergen im Landkreis Weißenburg-Gunzenhausen") == ["09577114"]
    assert resolve("Wärmeplanung in Bergen (Oberbayern)") == ["09189114"]
    assert resolve("Nennslingen und Bergen im Landkreis Traunstein") == ["09577151", "09189114"]


def test_district_name_after_landkreis_is_not_a_town_match():
    w = workspace()
    w.municipalities["09577136"] = dict(
        name="Gunzenhausen",
        official_name="Gunzenhausen",
        district="Weißenburg-Gunzenhausen",
        region="Mittelfranken",
    )
    got = core.Workspace.resolve_ags(w, [], question="Bergen im Landkreis Weißenburg-Gunzenhausen")
    assert got == ["09577114"]
    assert core.Workspace.resolve_ags(w, [], question="Gunzenhausen") == ["09577136"]


def test_homonym_does_not_qualify_itself():
    w = workspace()
    w.municipalities["09361000"] = dict(
        name="Amberg", official_name="Amberg", district="Amberg", region="Oberpfalz"
    )
    w.municipalities["09778113"] = dict(
        name="Amberg", official_name="Amberg", district="Unterallgäu", region="Schwaben"
    )
    with pytest.raises(ValueError, match="Ambiguous"):
        core.Workspace.resolve_ags(w, [], question="Wie ist der Stand in Amberg?")
    got = core.Workspace.resolve_ags(w, [], question="Amberg im Landkreis Unterallgäu")
    assert got == ["09778113"]
