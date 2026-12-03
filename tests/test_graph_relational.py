from research.graph_candidates.query import (
    organizations_serving_multiple,
    responsibility_timeline,
    shared_organization_paths,
)
from research.graph_candidates.store import CandidateStore


def store(tmp_path):
    s = CandidateStore(tmp_path / "g.sqlite")
    with s.conn() as c:
        for eid, t, label in [
            ("ags:1", "Municipality", "A"),
            ("ags:2", "Municipality", "B"),
            ("ags:3", "Municipality", "C"),
            ("org:x", "Organization", "Büro X GmbH"),
            ("org:y", "Organization", "Büro Y GmbH"),
        ]:
            s.entity(c, eid, t, label, "test")
        rels = [
            ("ags:1", "COMMISSIONED_HEAT_PLANNING", "org:x", "s1", "2024-01"),
            ("org:x", "PREPARES_HEAT_PLAN_FOR", "ags:2", "s2", None),
            ("ags:1", "COMMISSIONED_HEAT_PLANNING", "org:y", "s3", "2025-03"),
            ("org:y", "PREPARES_HEAT_PLAN_FOR", "ags:3", "s3", None),
        ]
        for subj, pred, obj, sha, when in rels:
            s.add_relation(
                c,
                dict(
                    subject_id=subj,
                    predicate=pred,
                    object_id=obj,
                    source_sha256=sha,
                    quote="q " + sha,
                    valid_time=when,
                    extraction_method="test",
                    status="CANDIDATE",
                    checks={},
                ),
            )
    return s


def test_multi_municipality_organizations_keep_per_link_provenance(tmp_path):
    s = store(tmp_path)
    found = organizations_serving_multiple(s)
    assert [f["organization"] for f in found] == ["Büro X GmbH", "Büro Y GmbH"]
    x = found[0]
    assert set(x["municipalities"]) == {"ags:1", "ags:2"} and x["multi_source"] is True
    assert found[1]["multi_source"] is False
    assert organizations_serving_multiple(s, verified_only=True) == []


def test_shared_paths_and_responsibility_change(tmp_path):
    s = store(tmp_path)
    assert {p["to"] for p in shared_organization_paths(s, "1")} == {"ags:2", "ags:3"}
    t = responsibility_timeline(s, "1")
    assert [r["organization"] for r in t["relations"]] == ["Büro X GmbH", "Büro Y GmbH"]
    assert t["observed_changes"] == [
        dict(before="orgcanon:büro x gmbh", after="orgcanon:büro y gmbh")
    ]


def test_alias_linking_is_deterministic_and_conservative():
    from research.graph_candidates.query import link_organizations

    links = link_organizations(
        [
            "Institut für Energietechnik IfE GmbH",
            "Institut für Energietechnik",
            "IfE GmbH",
            "Ausblick\n\nDas Institut für Energietechnik IfE GmbH",
            "Energieagentur Nordbayern",
            "Bayernwerk Netz GmbH",
        ]
    )
    canon = {k: v[0] for k, v in links.items()}
    ife = [
        "Institut für Energietechnik IfE GmbH",
        "Institut für Energietechnik",
        "IfE GmbH",
        "Ausblick\n\nDas Institut für Energietechnik IfE GmbH",
    ]
    assert len({canon[k] for k in ife}) == 1
    assert canon["Energieagentur Nordbayern"] != canon["Bayernwerk Netz GmbH"]
    assert links["IfE GmbH"][1] == "ALIAS_RULE_LEGAL_FORM_SUBSET_OR_ACRONYM"
