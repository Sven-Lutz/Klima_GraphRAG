"""Refresh cycle against a controlled in-memory source (tests block live sockets)."""

import hashlib
from datetime import timedelta

from research.bavaria.refresh import RefreshLedger, now, run_cycle

STATE = {"body": b"<html>Version 1</html>", "status": 200, "etag": '"v1"'}


class DownError(Exception):
    pass


def fetch(url, headers):
    """In-memory controlled source with HTTP semantics (ETag, 304, 410, outage)."""
    if STATE.get("down"):
        raise DownError("connection refused")
    if STATE["status"] != 200:
        return STATE["status"], {}, b""
    if headers.get("If-None-Match") == STATE["etag"]:
        return 304, {}, b""
    return 200, {"Content-Type": "text/html", "ETag": STATE["etag"]}, STATE["body"]


def test_full_cycle_unchanged_changed_gone_error_keeps_history(tmp_path):
    url = "https://example.invalid/kwp"
    v1 = hashlib.sha256(STATE["body"]).hexdigest()
    ledger = RefreshLedger(tmp_path / "refresh.sqlite", tmp_path / "archive")
    ledger.register(url, "09577151", "html", v1)

    assert run_cycle(ledger, fetch)[0]["outcome"] == "UNCHANGED"  # same hash, ETag learned
    src = ledger.due(at=now() + timedelta(days=15))[0]
    assert ledger.check(src, fetch)["http_status"] == 304  # conditional request

    STATE.update(body=b"<html>Version 2</html>", etag='"v2"')
    r = ledger.check(ledger.due(at=now() + timedelta(days=15))[0], fetch)
    assert r["outcome"] == "CHANGED" and r["new_sha256"] != v1
    with ledger.conn() as c:
        version = c.execute("SELECT * FROM versions").fetchone()
        assert version["previous_sha256"] == v1  # linked to the old version, old one kept

    STATE["status"] = 410
    r = ledger.check(ledger.due(at=now() + timedelta(days=15))[0], fetch)
    assert r["outcome"] == "GONE"
    with ledger.conn() as c:
        row = c.execute("SELECT * FROM sources").fetchone()
        assert row["availability"] == "UNAVAILABLE_KEEP_HISTORICAL_EVIDENCE"
        assert row["current_sha256"] == version["sha256"]  # evidence not deleted

    STATE["down"] = True
    later = now() + timedelta(days=60)
    r = ledger.check(ledger.due(at=later)[0], fetch, at=later)
    assert r["outcome"] == "ERROR"
    with ledger.conn() as c:
        row = c.execute("SELECT * FROM sources").fetchone()
        assert row["failures"] == 1 and row["availability"].startswith("UNKNOWN")
        assert row["last_success_at"] < row["last_checked_at"]


def test_robots_disallow_is_recorded_not_fetched(tmp_path):
    ledger = RefreshLedger(tmp_path / "r.sqlite", tmp_path / "a")
    ledger.register("http://127.0.0.1:9/x", "1", "pdf", "0" * 64)
    called = []
    r = run_cycle(ledger, lambda u, h: called.append(u), robots_allowed=lambda u: False)
    assert r[0]["outcome"] == "SKIPPED_ROBOTS" and called == []
