"""Explicit new-snapshot incremental sidecars; original ledgers/indices are never mutated."""

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from research.bavaria.federation import source_connection
from research.bavaria.relational.build import build
from research.bavaria.relational.prepare import read_case
from research.bavaria.workspace.core import Workspace, make_manifest, read_only, write_guard


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def open_workspace(manifest):
    data = json.loads(Path(manifest).read_text())
    return Workspace(
        data["artifacts"]["ledger"]["path"],
        relations_db=data["artifacts"].get("relations", {}).get("path"),
        manifest=manifest,
        source_databases=data.get("source_ledger_order", []),
        disposition_db=data.get("disposition_ledger"),
    )


def validate_spec(spec, workspace):
    if spec.get("schema") != "v3-sidecar-delta-v1" or spec.get("tasks", []):
        raise ValueError("Versioned delta schema required; no invented evaluation tasks")
    if not 1 <= len(spec.get("relations", [])) <= 32:
        raise ValueError("Explicit 1..32 relation delta required")
    entities = {key: (e["label"], e["entity_type"]) for key, e in workspace.entities.items()}
    for key, value in spec.get("entities", {}).items():
        if len(value) != 2 or not all(isinstance(x, str) and x.strip() for x in value):
            raise ValueError("Explicit entity label/type required; unknown must remain UNKNOWN")
        if key in entities and tuple(value) != entities[key]:
            raise ValueError("Entity identity collision; no automatic merge")
        entities[key] = tuple(value)
    for relation in spec["relations"]:
        if len(relation) != 10 or relation[1] not in entities or relation[3] not in entities:
            raise ValueError("Versioned relation fields and explicit endpoints required")
        if any(ags not in workspace.municipalities for ags in relation[6]):
            raise ValueError("Municipality outside bound frame")
    return {
        "entities": entities,
        "relations": spec["relations"],
        "tasks": [],
        "extra_databases": [str(p) for p in workspace.source_databases],
        "dependency_entity_types": ["Organization", "Project", "Municipality"],
    }


def derive(manifest, specification, output, *, confirm=False):
    if not confirm:
        raise ValueError("Explicit --confirm-new-snapshot required; no implicit rebuild")
    manifest, specification, output = map(
        lambda p: Path(p).resolve(), [manifest, specification, output]
    )
    if output.exists() or specification.stat().st_size > 1024**2:
        raise ValueError("Fresh output and <=1 MiB explicit delta required")
    allowed = [Path("generated").resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(output.is_relative_to(root) for root in allowed):
        raise ValueError("Derived private artifacts must stay in generated or temporary storage")
    write_guard(output, 96 * 1024**2)
    w = open_workspace(manifest)
    before = {
        p: sha(p)
        for p in [
            manifest,
            w.db,
            *w.source_databases,
            *([w.relations_db] if w.relations_db else []),
        ]
    }
    if w.relations_db and w.relations_db.stat().st_size > 64 * 1024**2:
        raise ValueError("Bounded parent sidecar copy budget exceeded")
    spec = validate_spec(json.loads(specification.read_text()), w)
    with closing(source_connection(w.db, w.source_databases)) as conn:
        versions = set()
        for relation in spec["relations"]:
            versions.add(read_case(conn, relation[4], relation[5])["source_sha256"])
            for context in relation[9]:
                versions.add(read_case(conn, context)["source_sha256"])
        size = sum(
            conn.execute(
                "SELECT coalesce(sum(length(text)),0) FROM units WHERE sha256=?", (version,)
            ).fetchone()[0]
            for version in versions
        )
        if size > 8 * 1024**2:
            raise ValueError("Delta source text exceeds bounded 8 MiB allowance")
    output.mkdir(parents=True)
    normalized = output / "specification.json"
    normalized.write_text(json.dumps(spec, ensure_ascii=False))
    build(w.db, output / "staging", normalized)
    database = output / "staging/evidence.sqlite"
    with sqlite3.connect(database) as conn:
        # Only new relation records get the new explicitly unvalidated provenance state.
        for rid, raw in conn.execute("SELECT relation_id,record_json FROM relations").fetchall():
            record = json.loads(raw)
            record.update(
                status="UNVALIDATED_SPECIFICATION_INPUT",
                extraction_model="v3-declarative-spec-v1",
                confidence=None,
                validation_origin="OPERATOR_SUPPLIED_NOT_HUMAN_GOLD",
                scope_basis="OPERATOR_SPECIFIED_NOT_INDEPENDENTLY_VALIDATED",
            )
            conn.execute(
                "UPDATE relations SET record_json=? WHERE relation_id=?",
                (json.dumps(record, ensure_ascii=False, sort_keys=True), rid),
            )
        if w.relations_db:
            with closing(read_only(w.relations_db)) as parent:
                for table in ["sources", "evidence", "entities", "relations"]:
                    for row in parent.execute("SELECT * FROM " + table):
                        existing = conn.execute(
                            "SELECT * FROM "
                            + table
                            + " WHERE "
                            + {
                                "sources": "source_sha256",
                                "evidence": "evidence_id",
                                "entities": "entity_id",
                                "relations": "relation_id",
                            }[table]
                            + "=?",
                            (row[0],),
                        ).fetchone()
                        if existing and tuple(existing) != tuple(row):
                            raise ValueError("Immutable parent identity collision in " + table)
                        if not existing:
                            conn.execute(
                                "INSERT INTO "
                                + table
                                + " VALUES ("
                                + ",".join("?" for _ in row)
                                + ")",
                                tuple(row),
                            )
        conn.execute(
            "INSERT OR REPLACE INTO metadata VALUES (?,?)",
            ("scientific_status", "UNVALIDATED_DERIVED_GRAPH"),
        )
        inventory = [
            tuple(r)
            for r in conn.execute(
                "SELECT evidence_id,source_sha256,unit_id FROM evidence ORDER BY evidence_id"
            )
        ]
        corpus_id = hashlib.sha256(json.dumps(inventory).encode()).hexdigest()
        conn.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", ("corpus_id", corpus_id))
        conn.execute(
            "INSERT OR REPLACE INTO metadata VALUES (?,?)",
            ("manifest_id", "relational-snapshot:" + corpus_id),
        )
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Derived sidecar foreign key failure")
        records = [
            json.loads(r[0])
            for r in conn.execute("SELECT record_json FROM relations ORDER BY relation_id")
        ]
    (output / "staging/relations.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    )
    child = make_manifest(
        w.db, database, output / "workspace.pending.json", w.source_databases, w.disposition_db
    )
    if any(sha(path) != digest for path, digest in before.items()):
        raise ValueError("Parent inputs changed during derivation; child not released")
    receipt = {
        "schema": "v3-derived-sidecar-v1",
        "parent_snapshot": w.snapshot_id,
        "child_snapshot": child["snapshot_id"],
        "specification_sha256": sha(specification),
        "entity_schema": "explicit-label-type-v1",
        "relation_schema": "source-scoped-relation-v1",
        "implementation_sha256": sha(__file__),
        "parent_hashes_unchanged": True,
        "human_gold": False,
        "quality": "NOT_EVALUATED",
        "new_snapshot_requires_new_index_binding": True,
        "tasks": 0,
        "relations": len(records),
    }
    (output / "staging/FREEZE.json").write_text(json.dumps(receipt, indent=2) + "\n")
    (output / "lineage.json").write_text(json.dumps(receipt, indent=2) + "\n")
    (output / "workspace.pending.json").rename(output / "workspace.json")
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--specification", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--confirm-new-snapshot", action="store_true")
    args = parser.parse_args()
    if args.specification and args.output:
        print(
            json.dumps(
                derive(
                    args.workspace,
                    args.specification,
                    args.output,
                    confirm=args.confirm_new_snapshot,
                ),
                indent=2,
            )
        )
    else:
        w = open_workspace(args.workspace)
        print(
            json.dumps(
                {
                    "snapshot": w.snapshot_id,
                    "entities": len(w.entities),
                    "relations": len(w.relation_rows),
                    "operation": "READ_ONLY_AUDIT",
                    "quality": "NOT_EVALUATED",
                    "human_gold": False,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
