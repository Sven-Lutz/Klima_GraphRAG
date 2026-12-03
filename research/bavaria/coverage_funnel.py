"""Deterministic municipal coverage funnel for the Bavarian acquisition database.

Separates the stages that are routinely conflated ("crawled" vs. "covered"):

1. registered municipality (official AGS frame)
2. at least one request attempted
3. at least one HTTP 200 response
4. at least one document associated
5. at least one document with extracted text
6. at least one text unit matching a topic signal (lexical proxy only)
7. at least one associated document whose authority is more than a candidate host

Stage 6 is a *lexical proxy*: a keyword hit is neither relevance, answerability
nor evidence of a municipal policy. Absence of a hit is absent evidence, not a
negative finding. Stage 7 counts only associations whose ``authority`` value is
not ``CANDIDATE_HOST_ONLY``. This is not independent verification.

The database is opened read-only and immutable; it is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

EXPECTED_SCHEMA = "bavaria-acquisition-v1"
UNVERIFIED_AUTHORITY = "CANDIDATE_HOST_ONLY"

# Lexical topic signals (case-sensitive German stems as they occur in source text).
TOPIC_SIGNALS: dict[str, tuple[str, ...]] = {
    "climate_protection": ("Klimaschutz",),
    "climate_adaptation": ("Klimaanpassung", "Hitzeaktionsplan", "Hitzeschutz"),
    "heat_planning": ("Wärmeplan", "Wärmeplanung"),
    "energy": ("Energienutzungsplan", "Photovoltaik", "Energiekonzept"),
    "mobility": ("Radverkehr", "Mobilitätskonzept"),
}


@dataclass(frozen=True)
class FunnelReport:
    schema: str
    database_sha256_prefix: str
    database_path: str
    registered: int
    municipality_status: dict[str, int]
    requested: int
    any_http_200: int
    any_document: int
    any_text_extracted: int
    topic_signal: dict[str, int]
    any_topic_signal: int
    authority_beyond_candidate_host: int
    notes: list[str] = field(default_factory=list)


def _sha256_prefix(path: Path, limit_bytes: int = 1 << 20) -> str:
    """Hash the first MiB as a cheap snapshot fingerprint (labelled as a prefix hash)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        digest.update(handle.read(limit_bytes))
    return digest.hexdigest()


def _connect(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"Acquisition database not found: {path}")
    return sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def build_report(db_path: Path) -> FunnelReport:
    conn = _connect(db_path)
    try:
        meta = dict(conn.execute("select key, value from metadata").fetchall())
        schema = meta.get("schema")
        if schema != EXPECTED_SCHEMA:
            raise ValueError(f"Unsupported schema {schema!r}; expected {EXPECTED_SCHEMA!r}")

        status = dict(
            conn.execute(
                "select status, count(*) from municipalities group by status order by status"
            ).fetchall()
        )
        topic_counts: dict[str, int] = {}
        any_clauses: list[str] = []
        any_params: list[str] = []
        for topic, terms in TOPIC_SIGNALS.items():
            clause = " or ".join("instr(u.text, ?) > 0" for _ in terms)
            any_clauses.append(clause)
            any_params.extend(terms)
            topic_counts[topic] = _scalar(
                conn,
                "select count(distinct a.ags) from associations a "
                "join units u on u.sha256 = a.sha256 "
                f"join municipalities m on m.ags = a.ags where {clause}",
                tuple(terms),
            )
        any_topic = _scalar(
            conn,
            "select count(distinct a.ags) from associations a "
            "join units u on u.sha256 = a.sha256 "
            "join municipalities m on m.ags = a.ags where "
            + " or ".join(f"({c})" for c in any_clauses),
            tuple(any_params),
        )
        return FunnelReport(
            schema=schema,
            database_sha256_prefix=_sha256_prefix(db_path),
            database_path=str(db_path),
            registered=_scalar(conn, "select count(*) from municipalities"),
            municipality_status=status,
            requested=_scalar(
                conn,
                "select count(distinct r.ags) from requests r "
                "join municipalities m on m.ags = r.ags",
            ),
            any_http_200=_scalar(
                conn,
                "select count(distinct r.ags) from requests r "
                "join municipalities m on m.ags = r.ags where r.status = 200",
            ),
            any_document=_scalar(
                conn,
                "select count(distinct a.ags) from associations a "
                "join municipalities m on m.ags = a.ags",
            ),
            any_text_extracted=_scalar(
                conn,
                "select count(distinct a.ags) from associations a "
                "join municipalities m on m.ags = a.ags "
                "where exists (select 1 from units u where u.sha256 = a.sha256)",
            ),
            topic_signal=topic_counts,
            any_topic_signal=any_topic,
            authority_beyond_candidate_host=_scalar(
                conn,
                "select count(distinct a.ags) from associations a "
                "join municipalities m on m.ags = a.ags where a.authority != ?",
                (UNVERIFIED_AUTHORITY,),
            ),
            notes=[
                "topic_signal is a lexical proxy, not relevance or answerability",
                "absence of a topic signal is absent evidence, not a negative finding",
                f"authority_beyond_candidate_host excludes authority={UNVERIFIED_AUTHORITY}; "
                "it is not independent verification",
                "database_sha256_prefix hashes only the first MiB",
            ],
        )
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, type=Path, help="acquisition SQLite database")
    parser.add_argument("--output", type=Path, help="write JSON report here (default: stdout)")
    args = parser.parse_args(argv)
    report = json.dumps(asdict(build_report(args.db)), ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        sys.stdout.write(report + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
