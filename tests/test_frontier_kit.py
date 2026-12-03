import json

from research.frontier_comparison.kit import evidence_items, packets

ROW = {
    "diagnostics": {
        "excluded_evidence": [{"evidence_id": "e2", "reason": "NO_QUERY_TERM_OVERLAP"}]
    },
    "trace": {
        "evidence": [
            {
                "rank": 1,
                "evidence_id": "e1",
                "evidence_text": "Der Gemeinderat beschloss 2025 die Wärmeplanung.",
                "document": {"source_url": "https://example.org/a", "heading_context": "Wärme"},
                "source_metadata": {
                    "publication_date": None,
                    "retrieved_at": "2026-11-05T20:28:24",
                },
            },
            {
                "rank": 2,
                "evidence_id": "e2",
                "evidence_text": "Text",
                "document": {},
                "source_metadata": {"publication_date": "2024-03-01"},
            },
        ]
    },
}


def test_evidence_items_keep_rank_exclusion_and_honest_dates():
    items = evidence_items(ROW)
    assert [i["rank"] for i in items] == [1, 2]
    assert items[0]["kept_by_product"] and not items[1]["kept_by_product"]
    assert items[0]["url"] == "https://example.org/a"
    assert "unbekannt" in items[0]["date"] and "2026-11-05" in items[0]["date"]
    assert items[1]["date"] == "veröffentlicht 2024-03-01"


def test_packets_contain_question_evidence_and_template(tmp_path):
    selection = {
        "questions": [{"id": "X01", "natural_question": "Frage eins?"}],
        "owner_exemplars": {"questions": []},
    }
    run = tmp_path / "run.jsonl"
    run.write_text(json.dumps({"id": "X01", "evidence": evidence_items(ROW)}) + "\n")
    packets(selection, run, tmp_path / "out", 6000)
    c_text = (tmp_path / "out" / "condition_C_evidence.md").read_text()
    a_text = (tmp_path / "out" / "condition_A_web.md").read_text()
    assert "Frage eins?" in a_text and "Websuche" in a_text
    assert "[1]" in c_text and "https://example.org/a" in c_text
    template = [
        json.loads(x)
        for x in (tmp_path / "out" / "responses_template.jsonl").read_text().splitlines()
    ]
    assert {t["condition"] for t in template} == {"A", "C"}
    assert all(t["response_text"] == "" for t in template)
