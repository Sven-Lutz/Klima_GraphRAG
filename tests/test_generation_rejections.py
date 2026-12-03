import json

from crawler.web.generation_rejections import classify


def ctx(quote):
    return json.dumps([{"evidence_id": "C1", "quote": quote}])


def raw(text, quote):
    return json.dumps({"claims": [{"text": text, "evidence_id": "C1", "quote": quote}]})


def test_year_change_is_time_and_amount_change_is_number():
    q = "Die Wärmeplanung soll 2027 mit 40 kWp abgeschlossen werden."
    exc = ValueError("Unsupported numeric token")
    assert classify(exc, raw("Bis 2028 geplant.", q), ctx(q))[0] == "TIME_CHANGED"
    assert classify(exc, raw("Geplant mit 41 kWp.", q), ctx(q))[0] == "NUMBER_CHANGED"
    assert classify(exc)[0] == "NUMBER_CHANGED"


def test_fixed_categories():
    assert classify(json.JSONDecodeError("x", "y", 0))[0] == "JSON_INVALID"
    assert classify(KeyError("C9"))[0] == "CLAIM_SOURCE_BINDING"
    assert classify(ValueError("Modal qualifier lost"))[0] == "MODALITY_OR_UNCERTAINTY_LOST"
    assert classify(ValueError("Claim citation does not carry the requested topic"))[0] == (
        "TOPIC_MISMATCH"
    )


def test_role_and_negation_categories():
    assert classify(ValueError("Typed actor-role mismatch or incomplete role answer"))[0] == (
        "ROLE_ACTOR_MISMATCH"
    )
    assert (
        classify(ValueError("Negative factual claim lacks explicit negative source evidence"))[0]
        == "CLAIM_SOURCE_BINDING"
    )
