from research.bavaria.source_authority import classify, host_matches, self_identification


def test_states_follow_signal_strength():
    assert classify({"EMAIL_DOMAIN", "SELF_IDENTIFIED"}) == "CORROBORATED_OFFICIAL"
    assert classify({"EMAIL_DOMAIN", "WIKIDATA_SOURCE"}) == "OFFICIAL_EMAIL_DOMAIN"
    assert classify({"ADMIN_UNIT_DOMAIN", "CONFLICT"}) == "ADMIN_UNIT_SOURCE"
    assert classify({"CONFLICT", "WIKIDATA_SOURCE"}) == "CONFLICT"
    assert classify({"NAME_IN_DOMAIN", "WIKIDATA_SOURCE"}) == "WEAK_CANDIDATE"
    assert classify(set()) == "NO_SOURCE"


def test_host_and_self_identification():
    assert host_matches("www.tagmersheim.de", "tagmersheim.de")
    assert not host_matches("tagmersheim.de.evil.com", "tagmersheim.de")
    texts = ["Impressum", "Herausgeber: Gemeinde Tagmersheim, vertreten durch den Bürgermeister"]
    assert self_identification("Tagmersheim", texts)
    assert not self_identification("Tagmersheim", ["Gemeinde Tagmersheim lädt ein"])
    assert self_identification("Kempten (Allgäu)", ["Impressum der Stadt Kempten"])
