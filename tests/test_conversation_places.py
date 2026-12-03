"""Registry-backed place recognition (synthetic registry, no quality labels)."""

from crawler.web import conversation_places as places
from crawler.web.conversation_state import resolve


class W:
    municipalities = {
        "1": {"name": "Nennslingen"},
        "2": {"name": "Nittenau"},
        "3": {"name": "Neustadt an der Donau"},
    }


def test_topic_after_fuer_is_not_a_place():
    parent = dict(
        turn_id="p", question="Stand in Nittenau?", context_scope=dict(municipality_ids=["2"])
    )
    state, clar = resolve(
        "Gibt es dort Förderung für Photovoltaik?", parent, [], None, is_place=places.is_place(W())
    )
    assert clar is None and state["scope"]["municipality_ids"] == ["2"]


def test_unknown_place_and_typo_get_registry_clarification():
    name, sugg = places.unknown_place(W(), "Wie ist der Stand in Atlantis?")
    assert name == "Atlantis" and sugg == []
    assert "keine Gemeinde" in places.clarification(name, sugg)
    name, sugg = places.unknown_place(W(), "Wie ist der Stand in Nenslingen?")
    assert sugg[0] == "Nennslingen"
    assert places.unknown_place(W(), "Wie ist der Stand in Bayern?") is None
    assert places.unknown_place(W(), "Stand in Neustadt an der Donau?") is None
