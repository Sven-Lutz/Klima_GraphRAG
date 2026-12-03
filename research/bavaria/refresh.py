"""Versioned refresh cycle (PRD R4): change detection into a NEW refresh ledger, never in place.

Per source URL: robots.txt check, conditional GET (If-None-Match / If-Modified-Since when known),
SHA-256 comparison with the latest known version. Outcomes:

- UNCHANGED: HTTP 304 or identical hash (only the check is recorded);
- CHANGED: new body archived as a new document version linked to the previous hash;
- GONE: 404/410; earlier archived evidence stays valid as historical evidence, marked unavailable;
- ERROR: network/server failure; bounded exponential backoff; earlier evidence untouched.

"Last successful check" is recorded separately from any factual update date.
Intervals are configurable calibration assumptions, not legal or scientific requirements.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = "refresh-cycle-v1"
DEFAULT_INTERVALS_DAYS = {"html": 14, "pdf": 90, "other": 30}
MAX_BACKOFF_DAYS = 30
DDL = """
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sources(url TEXT PRIMARY KEY, ags TEXT, kind TEXT,
  current_sha256 TEXT, etag TEXT, last_modified TEXT, last_checked_at TEXT,
  last_success_at TEXT, last_changed_at TEXT, availability TEXT, failures INTEGER DEFAULT 0,
  next_due_at TEXT);
CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY, url TEXT, checked_at TEXT,
  http_status INTEGER, outcome TEXT, previous_sha256 TEXT, new_sha256 TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS versions(sha256 TEXT PRIMARY KEY, url TEXT, previous_sha256 TEXT,
  raw_path TEXT, bytes INTEGER, media_type TEXT, acquired_at TEXT);
"""


def now():
    return datetime.now(timezone.utc)


def iso(t):
    return t.isoformat(timespec="seconds")


class RefreshLedger:
    def __init__(self, path: Path, archive: Path, intervals=None):
        self.path, self.archive = Path(path), Path(archive)
        self.intervals = {**DEFAULT_INTERVALS_DAYS, **(intervals or {})}
        self.archive.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(DDL)
            c.execute("INSERT OR IGNORE INTO metadata VALUES ('schema', ?)", (VERSION,))
            c.execute(
                "INSERT OR IGNORE INTO metadata VALUES ('intervals_days', ?)",
                (json.dumps(self.intervals),),
            )

    def conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def register(self, url, ags, kind, current_sha256):
        """Seed a source from an archived version (e.g. a frozen snapshot); due immediately."""
        with self.conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO sources(url, ags, kind, current_sha256, availability, "
                "next_due_at) VALUES (?,?,?,?, 'ARCHIVED_NOT_RECHECKED', ?)",
                (url, ags, kind, current_sha256, iso(now())),
            )

    def due(self, at=None, limit=50):
        at = iso(at or now())
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM sources WHERE next_due_at <= ? "
                    "ORDER BY next_due_at, url LIMIT ?",
                    (at, limit),
                )
            ]

    def _schedule(self, kind, failures, at):
        if failures:
            return at + timedelta(days=min(MAX_BACKOFF_DAYS, 2 ** (failures - 1)))
        return at + timedelta(days=self.intervals.get(kind, self.intervals["other"]))

    def check(self, source, fetch, robots_allowed=lambda url: True, at=None):
        """``fetch(url, headers) -> (status, headers, body)``; raises on network errors."""
        at = at or now()
        url, previous = source["url"], source["current_sha256"]
        record = dict(url=url, checked_at=iso(at), previous_sha256=previous)
        if not robots_allowed(url):
            outcome, status, new, error = "SKIPPED_ROBOTS", None, None, "robots.txt disallows"
        else:
            headers = {}
            if source.get("etag"):
                headers["If-None-Match"] = source["etag"]
            if source.get("last_modified"):
                headers["If-Modified-Since"] = source["last_modified"]
            try:
                status, response_headers, body = fetch(url, headers)
                error = None
            except Exception as exc:  # network failure: never touches archived evidence
                status, response_headers, body, error = None, {}, b"", type(exc).__name__
            new = None
            if status == 304:
                outcome = "UNCHANGED"
            elif status == 200:
                new = hashlib.sha256(body).hexdigest()
                outcome = "UNCHANGED" if new == previous else "CHANGED"
                if outcome == "CHANGED":
                    self._archive(url, previous, new, body, response_headers, at)
            elif status in (404, 410):
                outcome = "GONE"
            else:
                outcome = "ERROR"
                error = error or f"HTTP {status}"
        failures = (source.get("failures") or 0) + 1 if outcome == "ERROR" else 0
        with self.conn() as c:
            c.execute(
                "INSERT INTO checks(url, checked_at, http_status, outcome, previous_sha256, "
                "new_sha256, error) VALUES (?,?,?,?,?,?,?)",
                (url, iso(at), status, outcome, previous, new, error),
            )
            sets = dict(
                last_checked_at=iso(at),
                failures=failures,
                next_due_at=iso(self._schedule(source["kind"], failures, at)),
                availability={
                    "UNCHANGED": "AVAILABLE",
                    "CHANGED": "AVAILABLE",
                    "GONE": "UNAVAILABLE_KEEP_HISTORICAL_EVIDENCE",
                    "ERROR": "UNKNOWN_CHECK_FAILED_KEEP_EVIDENCE",
                    "SKIPPED_ROBOTS": "NOT_CHECKED_ROBOTS",
                }[outcome],
            )
            if outcome in ("UNCHANGED", "CHANGED"):
                sets["last_success_at"] = iso(at)
                if status == 200:
                    sets["etag"] = response_headers.get("ETag")
                    sets["last_modified"] = response_headers.get("Last-Modified")
            if outcome == "CHANGED":
                sets.update(current_sha256=new, last_changed_at=iso(at))
            c.execute(
                "UPDATE sources SET " + ", ".join(f"{k}=?" for k in sets) + " WHERE url=?",
                (*sets.values(), url),
            )
        return dict(record, outcome=outcome, http_status=status, new_sha256=new, error=error)

    def _archive(self, url, previous, new, body, headers, at):
        import gzip

        path = self.archive / new[:2] / (new + ".gz")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(body))
            tmp.rename(path)
        with self.conn() as c:
            c.execute(
                "INSERT OR IGNORE INTO versions VALUES (?,?,?,?,?,?,?)",
                (new, url, previous, str(path), len(body), headers.get("Content-Type"), iso(at)),
            )


def run_cycle(ledger: RefreshLedger, fetch, robots_allowed=lambda u: True, limit=50, pace=0.0):
    results = []
    for source in ledger.due(limit=limit):
        results.append(ledger.check(source, fetch, robots_allowed))
        if pace:
            time.sleep(pace)
    return results
