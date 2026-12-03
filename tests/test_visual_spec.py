"""Visual-integrity contracts for typed visualization specs (synthetic data, no labels)."""

from crawler.web.visual_spec import from_comparison, requested, validate


def parent(rows):
    return dict(
        turn_id="p1",
        dataset_snapshot="snap",
        comparison=dict(selection=dict(criterion="gleicher Landkreis"), rows=rows),
    )


def row(ags, name, eids, passages=3, statement="Aussage"):
    return dict(
        ags=ags,
        name=name,
        district="K",
        population=dict(value=1000, date="2024-12-31"),
        evidence_status="BELEGSTELLE_GEFUNDEN" if eids else "KEINE_PASSENDE_STELLE",
        first_statement=statement if eids else None,
        evidence_ids=eids,
        source_urls=["https://example.invalid/a"] if eids else [],
        topic_passages_indexed=passages,
    )


def test_request_detection():
    assert requested("Visualisiere die Unterschiede.")
    assert requested("Zeige das als Diagramm.")
    assert not requested("Wer ist dort zuständig?")


def test_spec_marks_shared_sources_gaps_and_coverage_semantics():
    spec = from_comparison(
        parent([row("1", "A", ["e1"]), row("2", "B", ["e1"]), row("3", "C", [])])
    )
    assert validate(spec) == []
    assert spec["rows"][0]["shared_source_with"] == ["B"]
    assert spec["measure"]["semantics"] == "DATA_COVERAGE_NOT_PLANNING_PROGRESS"
    joined = " ".join(spec["caveats"])
    assert "nicht unabhängig" in joined and "Lücke" in joined and "Wikidata" in joined


def test_validator_rejects_untraceable_rows_and_unknown_kinds():
    spec = from_comparison(parent([row("1", "A", ["e1"])]))
    spec["rows"][0]["evidence_ids"] = []
    spec["kind"] = "custom_js"
    errors = validate(spec)
    assert "UNKNOWN_KIND" in errors
    assert any(e.startswith("ROW_CLAIMS_EVIDENCE_WITHOUT_IDS") for e in errors)
    spec = from_comparison(parent([row("1", "A", ["e1"], statement="<script>x</script>")]))
    assert "MARKUP_IN_SPEC" in validate(spec)
