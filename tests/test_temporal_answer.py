"""Temporal path contracts: periods, filtering, no interpolation (synthetic event store)."""

import sqlite3

from crawler.web.temporal_answer import REQUEST, events_for, period, window_label
from scripts.research.build_temporal_events import DDL


def store(tmp_path, rows):
    p = tmp_path / "events-x.sqlite"
    c = sqlite3.connect(p)
    c.executescript(DDL)
    for i, (ags, t, typ) in enumerate(rows):
        c.execute(
            "INSERT INTO events(unit_id,sha256,ags,event_type,event_time,granularity,modality,"
            "sentence,start_char,end_char) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"u{i}", "a" * 64, ags, typ, t, "DAY", "REPORTED_AS_HAPPENED", f"Satz {i}", 0, 6),
        )
    c.commit()
    c.close()
    return p


def test_period_parsing():
    assert period("Was hat sich seit 2023 verändert?") == ("2023", None, "SINCE")
    assert period("zwischen 2024 und 2026") == ("2024", "2026-12-31", "BETWEEN")
    assert period("Wie war der Stand am 1.6.2025?") == (None, "2025-06-01", "AS_OF")
    assert period("Zeige die Zeitleiste")[2] == "ALL"
    assert REQUEST.search("Zeige die zeitliche Entwicklung")
    assert not REQUEST.search("Wer ist dort zuständig?")


def test_filtering_is_by_event_time_and_scope_only(tmp_path):
    p = store(
        tmp_path,
        [
            ("1", "2022-05-01", "COMMISSIONING"),
            ("1", "2024-03-01", "PLAN_ADOPTED"),
            ("2", "2024-04-01", "COMMISSIONING"),
        ],
    )
    since = events_for(p, ["1"], "2023", None)
    assert [e["event_time"] for e in since] == ["2024-03-01"]
    as_of = events_for(p, ["1"], None, "2023-12-31")
    assert [e["event_type"] for e in as_of] == ["COMMISSIONING"]
    assert events_for(p, ["3"], None, None) == []  # no events -> nothing, never interpolated


def test_window_labels_for_every_period_kind():
    for q in ("seit 2023", "zwischen 2024 und 2026", "Stand am 1.6.2025", "Zeitleiste"):
        assert window_label(*period(q))
