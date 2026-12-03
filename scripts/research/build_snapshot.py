"""Publish a NEW workspace snapshot = parent snapshot + added ledger(s); parents stay unchanged.

Steps (idempotent, each refuses to overwrite): checkpoint/verify added ledgers, write the new
manifest with parent link and provenance, build BM25 for the new snapshot, build the dense
index seeded from the parent's vectors (only new units are embedded). Index directories are
built under a temporary name and renamed at the end, so a half-built index is never visible.
Afterwards run scripts/research/publish_derived.py (coverage matrix + temporal events).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

from research.bavaria.workspace.core import make_manifest


def checkpoint(path: Path) -> str:
    with sqlite3.connect(path) as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("PRAGMA journal_mode=DELETE")
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit(f"integrity_check failed: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-root", type=Path, required=True)
    ap.add_argument("--parent", type=Path, required=True, help="parent workspace manifest")
    ap.add_argument("--parent-indexes", type=Path, required=True)
    ap.add_argument("--add-ledger", type=Path, action="append", required=True)
    ap.add_argument("--add-original-root", type=Path, action="append", default=[])
    ap.add_argument("--name", required=True, help="e.g. recovery-20261119-zero")
    ap.add_argument("--reason", required=True)
    a = ap.parse_args()
    app = a.app_root
    out = app / "config" / f"workspace-{a.name}.json"
    idx = app / "data" / f"indexes-{a.name}"
    if out.exists() or idx.exists():
        raise SystemExit("Snapshot or index directory already exists; refusing to overwrite")
    parent = json.loads(a.parent.read_text())
    added = {str(p): checkpoint(p) for p in a.add_ledger}
    make_manifest(
        parent["artifacts"]["ledger"]["path"],
        parent["artifacts"]["relations"]["path"],
        out,
        source_databases=[*parent["source_ledger_order"], *added],
        disposition_db=parent.get("disposition_ledger"),
    )
    m = json.loads(out.read_text())
    m["relocated_original_roots"] = parent.get("relocated_original_roots", {})
    # The parent link lives in PROVENANCE only: manifest fields enter the snapshot identity.
    out.write_text(json.dumps(m, indent=2) + "\n")
    provenance = dict(
        snapshot_id=m["snapshot_id"],
        parent_snapshot_id=parent["snapshot_id"],
        parent_manifest=str(a.parent),
        added_ledgers=added,
        original_roots_added=[str(p) for p in a.add_original_root],
        reason=a.reason,
        parent_unchanged=True,
        created_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    )
    out.with_suffix(".PROVENANCE.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print("snapshot", m["snapshot_id"], flush=True)

    from crawler.web.bavaria import create_bavaria_service
    from crawler.web.local_index import LocalIndex
    from crawler.web.semantic_index import SemanticIndex

    tmp = idx.with_name(idx.name + ".building")
    tmp.mkdir(parents=True)
    service = create_bavaria_service(out)
    t = time.time()
    LocalIndex(service.workspace, tmp / "terms-v1.sqlite")
    print("bm25_seconds", round(time.time() - t, 1), flush=True)
    t = time.time()
    sem = SemanticIndex(
        service.workspace, tmp / "semantic-v1", model_path=app / "models/text-model"
    )
    sem.seed_from(a.parent_indexes / "semantic-v1")
    sem.build()
    status = sem.status()
    print("dense_seconds", round(time.time() - t, 1), json.dumps(status)[:300], flush=True)
    os.rename(tmp, idx)  # atomic publication of the index directory
    provenance["indexes"] = str(idx)
    provenance["dense_status"] = status
    out.with_suffix(".PROVENANCE.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print("published", idx)


if __name__ == "__main__":
    main()
