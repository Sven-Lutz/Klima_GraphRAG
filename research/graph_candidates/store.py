"""Candidate graph store: every relation is bound to a verbatim passage of a sha256 source.

Status lifecycle (never skipped by code):
  CANDIDATE -> AUTOMATICALLY_CHECKED -> HUMAN_REVIEW_PENDING -> HUMAN_VERIFIED | REJECTED
Only ``apply_review`` with an explicit reviewer id and decision may set HUMAN_VERIFIED or
REJECTED. Extraction code can never produce a human status.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

STATUSES = (
    "CANDIDATE",
    "AUTOMATICALLY_CHECKED",
    "HUMAN_REVIEW_PENDING",
    "HUMAN_VERIFIED",
    "REJECTED",
)
HUMAN = {"HUMAN_VERIFIED", "REJECTED"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities(
  entity_id TEXT PRIMARY KEY, entity_type TEXT NOT NULL, label TEXT NOT NULL,
  identity_basis TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS relations(
  relation_id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES entities,
  predicate TEXT NOT NULL, object_id TEXT NOT NULL REFERENCES entities,
  source_sha256 TEXT, unit_id TEXT, quote TEXT NOT NULL, heading TEXT, page_ref TEXT,
  valid_time TEXT, modality TEXT, extraction_method TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('CANDIDATE','AUTOMATICALLY_CHECKED',
    'HUMAN_REVIEW_PENDING','HUMAN_VERIFIED','REJECTED')),
  checks TEXT NOT NULL, ambiguity TEXT, reviewer TEXT, review_note TEXT, topic TEXT);
CREATE INDEX IF NOT EXISTS rel_subject ON relations(subject_id);
CREATE INDEX IF NOT EXISTS rel_object ON relations(object_id);
CREATE INDEX IF NOT EXISTS rel_source ON relations(source_sha256);
CREATE TABLE IF NOT EXISTS extraction_runs(
  source_sha256 TEXT NOT NULL, extractor TEXT NOT NULL, relations INTEGER NOT NULL,
  PRIMARY KEY(source_sha256, extractor));
"""


def stable_id(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:24]


class CandidateStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)
            # Stores written by heat-planning-rules-v3 predate the topic column.
            columns = {r["name"] for r in c.execute("PRAGMA table_info(relations)")}
            if "topic" not in columns:
                c.execute("ALTER TABLE relations ADD COLUMN topic TEXT")

    def conn(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def done(self, sha: str, extractor: str) -> bool:
        with self.conn() as c:
            return bool(
                c.execute(
                    "SELECT 1 FROM extraction_runs WHERE source_sha256=? AND extractor=?",
                    (sha, extractor),
                ).fetchone()
            )

    def entity(self, c, entity_id, entity_type, label, basis):
        c.execute(
            "INSERT OR IGNORE INTO entities VALUES (?,?,?,?)",
            (entity_id, entity_type, label, basis),
        )
        return entity_id

    def add_relation(self, c, rel: dict) -> str:
        if rel["status"] in HUMAN:
            raise ValueError("Extraction may not set a human review status")
        if rel["status"] not in STATUSES:
            raise ValueError("Unknown status")
        rid = stable_id(
            rel["subject_id"],
            rel["predicate"],
            rel["object_id"],
            rel.get("unit_id") or "",
            rel["quote"],
        )
        existing = c.execute("SELECT status FROM relations WHERE relation_id=?", (rid,)).fetchone()
        if existing and existing["status"] in HUMAN:
            return rid  # never overwrite a human decision on re-extraction
        c.execute(
            "INSERT OR REPLACE INTO relations(relation_id,subject_id,predicate,object_id,"
            "source_sha256,unit_id,quote,heading,page_ref,valid_time,modality,extraction_method,"
            "status,checks,ambiguity,reviewer,review_note,topic) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rid,
                rel["subject_id"],
                rel["predicate"],
                rel["object_id"],
                rel.get("source_sha256"),
                rel.get("unit_id"),
                rel["quote"],
                rel.get("heading"),
                rel.get("page_ref"),
                rel.get("valid_time"),
                rel.get("modality"),
                rel["extraction_method"],
                rel["status"],
                json.dumps(rel["checks"], sort_keys=True),
                rel.get("ambiguity"),
                None,
                None,
                rel.get("topic"),
            ),
        )
        return rid

    def mark_run(self, c, sha, extractor, n):
        c.execute("INSERT OR REPLACE INTO extraction_runs VALUES (?,?,?)", (sha, extractor, n))

    def export_review_queue(self, out: Path) -> int:
        """Move AUTOMATICALLY_CHECKED relations to HUMAN_REVIEW_PENDING and export them."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT r.*, s.label AS subject_label, o.label AS object_label "
                "FROM relations r JOIN entities s ON s.entity_id=r.subject_id "
                "JOIN entities o ON o.entity_id=r.object_id "
                "WHERE r.status IN ('AUTOMATICALLY_CHECKED','HUMAN_REVIEW_PENDING') "
                "AND r.source_sha256 IS NOT NULL ORDER BY r.relation_id"
            ).fetchall()
            c.execute(
                "UPDATE relations SET status='HUMAN_REVIEW_PENDING' "
                "WHERE status='AUTOMATICALLY_CHECKED' AND source_sha256 IS NOT NULL"
            )
        with Path(out).open("w") as f:
            for r in rows:
                item = {k: r[k] for k in r.keys() if k not in ("reviewer", "review_note")}
                item.update(decision=None, reviewer=None, note=None)
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        return len(rows)

    def apply_review(self, decisions_path: Path) -> dict:
        """Apply explicit human decisions; each needs reviewer id and VERIFIED/REJECTED."""
        applied = skipped = 0
        with self.conn() as c:
            for line in Path(decisions_path).read_text().splitlines():
                d = json.loads(line)
                decision, reviewer = d.get("decision"), (d.get("reviewer") or "").strip()
                if decision not in ("HUMAN_VERIFIED", "REJECTED") or not reviewer:
                    skipped += 1
                    continue
                cur = c.execute(
                    "UPDATE relations SET status=?, reviewer=?, review_note=? "
                    "WHERE relation_id=? AND status='HUMAN_REVIEW_PENDING'",
                    (decision, reviewer, d.get("note"), d["relation_id"]),
                )
                applied += cur.rowcount
                skipped += 1 - cur.rowcount
        return dict(applied=applied, skipped=skipped)
