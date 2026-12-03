"""Targeted recovery of municipalities WITHOUT archived documents, into a NEW ledger.

Inputs: the read-only zero-document diagnosis (scripts/coverage/zero_document_diagnosis.py)
and the frozen base ledger. Selection is deterministic and frozen before network access.
Retried: unverified redirects (now checked against official administration e-mail domains),
broken Wikidata homepage candidates (4xx / network / no target) via the official
administration domain, and resource/crawl-delay deferrals. NOT retried: robots.txt blocks
and access-rule (401/403) blocks. Crawl policy is ``acquisition.crawl_one`` unchanged
(robots, pacing, body/storage limits), sequential.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from research.bavaria import acquisition as crawl

RETRY_ERRORS = (
    "UNVERIFIED_REDIRECT_DOMAIN",
    "AUTO_REVIEW_STORAGE_RESERVE_BLOCKED",
    "CRAWL_DELAY_DEFERRED",
    "DEFER_RETRY_AFTER",
    "REDIRECT_LIMIT",
    "BODY_LIMIT",
)
NO_RETRY = ("ROBOTS", "ACCESS_RULES")
OWN = ("gemeinde", "markt", "stadt")


def own_domain(record):
    contacts = record.get("official_contacts") or []
    ranked = sorted(
        (c for c in contacts if "@" in (c.get("email") or "")),
        key=lambda c: (
            not c.get("administration", "").casefold().startswith(OWN),
            c.get("administration", ""),
        ),
    )
    if not ranked:
        return None, None
    c = ranked[0]
    return c["email"].rsplit("@", 1)[1].lower(), c.get("administration")


def select(diagnosis, base):
    entries = []
    with sqlite3.connect(base.as_uri() + "?mode=ro", uri=True) as c:
        for row in diagnosis:
            err, cause = row["crawl_error"] or "", row["primary_cause"]
            if (
                any(err.startswith(x) for x in NO_RETRY)
                or row["crawl_status"] in ("ROBOTS_UNAVAILABLE", "ACCESS_RULES_BLOCKED")
                or cause == "ROBOTS_DISALLOWED"
            ):
                continue
            record = json.loads(
                c.execute(
                    "SELECT record FROM municipalities WHERE ags=?", (row["ags"],)
                ).fetchone()[0]
            )
            domain, admin = own_domain(record)
            homepage, basis = record.get("homepage_candidate"), "WIKIDATA_CANDIDATE"
            if (cause in ("HTTP_4XX", "NETWORK_ERROR") or not homepage) and domain:
                homepage, basis = f"https://www.{domain}/", "OFFICIAL_ADMINISTRATION_EMAIL_DOMAIN"
            elif not err.startswith(RETRY_ERRORS) and cause not in ("HTTP_4XX", "NETWORK_ERROR"):
                continue
            if not homepage:
                continue
            record = {
                **record,
                "homepage_candidate": homepage,
                "wikidata_homepage_candidate": record.get("homepage_candidate"),
                "homepage_basis": basis,
                "homepage_administration": admin,
            }
            entries.append(
                dict(
                    ags=row["ags"],
                    name=row["name"],
                    url=homepage,
                    basis=basis,
                    prior_error=err,
                    prior_cause=cause,
                    record=record,
                )
            )
    return entries


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-db", type=Path, required=True)
    p.add_argument("--diagnosis", type=Path, required=True)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--max-docs", type=int, default=4)
    p.add_argument("--plan-only", action="store_true")
    a = p.parse_args()
    base = a.base_db.resolve(strict=True)
    if base == a.db.resolve():
        raise SystemExit("Recovery ledger must differ from the frozen base")
    a.root.mkdir(parents=True, exist_ok=True)
    plan_path = a.root / "RECOVERY_PLAN.json"
    entries = select(json.loads(a.diagnosis.read_text()), base)
    plan = dict(
        schema="zero-document-recovery-plan-v1",
        base_db=str(base),
        base_db_sha256=hashlib.sha256(base.read_bytes()).hexdigest(),
        diagnosis=str(a.diagnosis),
        diagnosis_sha256=hashlib.sha256(a.diagnosis.read_bytes()).hexdigest(),
        retry_errors=RETRY_ERRORS,
        excluded=NO_RETRY,
        entries=[{k: v for k, v in e.items() if k != "record"} for e in entries],
    )
    if plan_path.exists():
        if json.loads(plan_path.read_text())["entries"] != plan["entries"]:
            raise SystemExit("Frozen plan differs from selection; refusing to continue")
    else:
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                planned=len(entries),
                by_basis={
                    b: sum(e["basis"] == b for e in entries) for b in {e["basis"] for e in entries}
                },
            )
        )
    )
    if a.plan_only:
        return
    if not a.db.exists():
        registry = a.root / "registry.jsonl"
        registry.write_text(
            "".join(json.dumps(e["record"], ensure_ascii=False) + "\n" for e in entries)
        )
        crawl.initialize(a.db, registry)
        with crawl.connect(a.db) as conn:
            for k, v in (
                ("base_database_sha256", plan["base_db_sha256"]),
                ("recovery_plan_sha256", hashlib.sha256(plan_path.read_bytes()).hexdigest()),
                ("redirect_policy", "official-administration-email-domain-v1"),
            ):
                conn.execute("INSERT INTO metadata VALUES (?,?)", (k, v))
    with crawl.connect(a.db) as conn:
        pending = conn.execute(
            "SELECT * FROM municipalities WHERE status='NOT_CHECKED' ORDER BY ags"
        ).fetchall()
    for row in pending:
        print(json.dumps(dict(result=crawl.crawl_one(a.db, a.root, row, a.max_docs))), flush=True)


if __name__ == "__main__":
    main()
