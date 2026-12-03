"""Import claim-evidence pairs from conversation turn dumps into the Review Studio store.

Inputs are JSONL turn payloads written by ``scripts/qa/conversation_e2e_suite.py --dump-turns``.
Every unique (question, claim, evidence id) triple becomes one blinded review object
(kind="claim", split "human_annotation_candidate") through ``ReviewProtocol.import_candidates``.

Blinding: the reviewer-visible payload carries no model, prompt, method, arm or run identity.
Those facts live ONLY in a private mapping file next to the protocol store; identical pairs from
several runs are deduplicated and all originating (run, turn) pairs are recorded there.

The generator-ablation outputs (generated/answer-quality-*/generator_ablation/*.jsonl) carry no
document SHA256 or anchored unit and cannot be resolved by the protocol's source resolver; they
are therefore deliberately not accepted here.

  python -m scripts.research.studio_import --protocol-dir DIR --manifest workspace.json \
      --input turns.jsonl[:label] [--dry-run] [--assign rev1,rev2 --adjudicator adj]
  python -m scripts.research.studio_import --protocol-dir DIR --export OUT_PREFIX
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from contextlib import closing
from pathlib import Path

from crawler.web.review_protocol import ReviewProtocol

BATCH = 200
MAPPING_NAME = "studio-private-mapping.jsonl"
# Fields identifying a system under test; they must never reach the reviewer payload.
IDENTITY_FIELDS = (
    "model_version",
    "prompt_version",
    "generation_provider",
    "answer_mode",
    "method",
    "implementation_file_sha256",
    "arm",
)


def _sha(*parts):
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def read_turns(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                turn = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON ({exc})") from exc
            if not isinstance(turn, dict) or "claims" not in turn or "question" not in turn:
                raise ValueError(f"{path}:{number}: not a conversational turn payload")
            rows.append((number, turn))
    return rows


def pairs_from_turns(path, label):
    """Yield (pair, origin) for each claim-evidence pair of one turn dump, in file order."""
    skipped = []
    for number, turn in read_turns(path):
        question = _text(turn["question"])
        names = {
            item.get("id"): item.get("name")
            for item in turn.get("context_labels") or []
            if isinstance(item, dict)
        }
        identity = {
            "model_version": turn.get("model_version"),
            "prompt_version": turn.get("prompt_version"),
            "generation_provider": turn.get("generation_provider"),
            "answer_mode": (turn.get("execution_controls") or {}).get("answer_mode"),
            "method": (turn.get("query_plan") or {}).get("method"),
            "implementation_file_sha256": turn.get("implementation_file_sha256"),
            "arm": label,
        }
        origin = {
            "input": str(path),
            "line": number,
            "run_id": turn.get("run_id"),
            "turn_id": turn.get("turn_id"),
            "conversation_id": turn.get("conversation_id"),
            "identity": identity,
        }
        for claim in turn.get("claims") or []:
            text = _text(claim.get("text"))
            for evidence in claim.get("evidence") or []:
                eid = evidence.get("evidence_id")
                sha = evidence.get("source_sha256")
                quote = _text(evidence.get("quote"))
                if not (text and eid and quote and isinstance(sha, str) and len(sha) == 64):
                    skipped.append((str(path), number, claim.get("claim_id"), "incomplete pair"))
                    continue
                ids = list(evidence.get("municipality_ids") or [])
                citation = evidence.get("citation") or {}
                yield (
                    dict(
                        question=question,
                        claim=text,
                        evidence_id=eid,
                        sha256=sha,
                        quote=quote,
                        snapshot=turn.get("dataset_snapshot")
                        or evidence.get("database_snapshot_id"),
                        municipalities=[{"ags": i, "name": names.get(i)} for i in ids],
                        source_url=evidence.get("source_url"),
                        source_title=citation.get("heading_context"),
                        publication_date=evidence.get("publication_date"),
                        retrieval_date=evidence.get("retrieved_at")
                        or evidence.get("acquisition_time"),
                        version_hash=sha,
                        passage_sha256=evidence.get("passage_sha256"),
                    ),
                    origin,
                )
            if not claim.get("evidence"):
                skipped.append((str(path), number, claim.get("claim_id"), "claim without evidence"))
    pairs_from_turns.skipped = skipped


def build(inputs):
    """Deduplicated, deterministically ordered import rows plus the private mapping."""
    unique, skipped = {}, []
    for path, label in inputs:
        for pair, origin in pairs_from_turns(path, label):
            key = _sha(pair["question"], pair["claim"], pair["evidence_id"])[:40]
            entry = unique.setdefault(key, dict(pair=pair, origins=[]))
            if entry["pair"]["quote"] != pair["quote"] or entry["pair"]["sha256"] != pair["sha256"]:
                raise ValueError("Same evidence id with different passage in " + str(path))
            entry["origins"].append(origin)
        skipped += pairs_from_turns.skipped
    snapshots = {e["pair"]["snapshot"] for e in unique.values()}
    if len(snapshots) > 1 or None in snapshots:
        raise ValueError("Exactly one explicit dataset snapshot required; found " + str(snapshots))
    rows, mapping = [], []
    for key in sorted(unique, key=lambda k: (unique[k]["pair"]["question"], k)):
        pair, origins = unique[key]["pair"], unique[key]["origins"]
        task = "q-" + _sha(pair["question"])[:12]
        payload = {
            "label": pair["claim"][:140],
            "question": pair["question"],
            "claim": pair["claim"],
            "municipalities": pair["municipalities"],
            "source_title": pair["source_title"],
            "source_url": pair["source_url"],
            "snapshot": pair["snapshot"],
            "publication_date": pair["publication_date"],
            "retrieval_date": pair["retrieval_date"],
            "version_hash": pair["version_hash"],
            "evidence_id": pair["evidence_id"],
        }
        payload = {k: v for k, v in payload.items() if v not in (None, "")}
        identity_values = {
            str(v)
            for origin in origins
            for v in origin["identity"].values()
            if v and str(v) not in {"None"}
        }
        serialized = json.dumps(payload, ensure_ascii=False)
        leaked = sorted(v for v in identity_values if len(v) >= 3 and v in serialized)
        if leaked:
            raise ValueError("Blinding violation: payload contains system identity " + str(leaked))
        rows.append(
            dict(
                kind="claim",
                key=key,
                payload=payload,
                sources=[{"sha256": pair["sha256"], "quote": pair["quote"]}],
                split="human_annotation_candidate",
                task_id=task,
            )
        )
        mapping.append(
            dict(
                key=key,
                task_id=task,
                origins=sorted(origins, key=lambda o: (o["input"], o["line"], str(o["turn_id"]))),
            )
        )
    return rows, mapping, skipped


def manifest_resolver(manifest):
    """Anchor resolver bound to an explicit workspace manifest (read-only source ledgers)."""
    from research.bavaria.federation import source_connection

    binding = json.loads(Path(manifest).resolve(strict=True).read_text())
    primary = binding["artifacts"]["ledger"]["path"]
    additional = binding.get("source_ledger_order", [])

    def resolve(source):
        sha, quote = source["sha256"], source.get("quote", "")
        with closing(source_connection(primary, additional)) as c:
            row = c.execute(
                "SELECT unit_id,text,heading,page_ref,ordinal FROM units "
                "WHERE sha256=? AND instr(text,?)>0 ORDER BY ordinal LIMIT 1",
                (sha, quote),
            ).fetchone()
        if not row:
            raise ValueError("Quote is absent from the immutable source")
        return dict(
            sha256=sha,
            original_url="/api/review-protocol/original/" + sha,
            source_status="NOT_INDEPENDENTLY_VALIDATED",
            quote=quote,
            **dict(row),
        )

    return resolve


def write_private(path, mapping):
    existing = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                existing[row["key"]] = row
    for row in mapping:
        old = existing.get(row["key"])
        if old:
            seen = {(o["input"], o["line"], o["turn_id"]) for o in old["origins"]}
            old["origins"] += [
                o for o in row["origins"] if (o["input"], o["line"], o["turn_id"]) not in seen
            ]
        else:
            existing[row["key"]] = row
    path.write_text(
        "".join(json.dumps(existing[k], ensure_ascii=False) + "\n" for k in sorted(existing))
    )
    path.chmod(0o600)


def export_reviews(protocol, actor, prefix):
    protocol.require(actor, "admin")
    objects = protocol.objects()
    rows = []
    for event in protocol._events("protocol_review"):
        oid, p = event["task"], event["payload"]
        obj = objects[oid]
        rows.append(
            dict(
                reviewer=event["role"],
                object_id=oid,
                object_key=obj["key"],
                object_version=p["object_version"],
                kind=obj["kind"],
                task_id=obj["task_id"],
                split=obj["split"],
                decision=p["decision"],
                comment=p["comment"],
                corrections=p["corrections"],
                metric_judgments=p["metric_judgments"],
                evidence_inspected=p["evidence_inspected"],
                independent=p["independent"],
                interaction=p.get("interaction"),
                human=p["human"],
                human_gold=False,
                timestamp=event["at"],
                snapshot=obj["snapshot_id"],
                object_state=protocol.state(oid),
                technical=protocol.technical,
            )
        )
    rows.sort(key=lambda r: (r["object_id"], r["reviewer"]))
    prefix = Path(prefix)
    with open(str(prefix) + ".jsonl", "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    columns = [
        "reviewer", "object_id", "object_key", "object_version", "kind", "task_id", "split",
        "decision", "comment", "evidence_inspected", "independent", "human", "human_gold",
        "timestamp", "snapshot", "object_state", "technical", "supported", "citation_correct",
        "scope_correct", "temporal_valid", "hallucinated", "ms_to_decision", "context_opened",
        "keystrokes", "client", "corrections",
    ]  # fmt: skip
    with open(str(prefix) + ".csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            flat = {k: row.get(k) for k in columns}
            flat.update(row["metric_judgments"])
            flat.update(row["interaction"] or {})
            flat["corrections"] = json.dumps(row["corrections"], ensure_ascii=False, sort_keys=True)
            writer.writerow(flat)
    agreement = protocol.agreement(actor)
    Path(str(prefix) + ".agreement.json").write_text(
        json.dumps(agreement, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--protocol-dir", type=Path, required=True)
    ap.add_argument("--input", action="append", default=[], help="turns.jsonl[:arm-label]")
    ap.add_argument("--manifest", type=Path, help="workspace manifest for the source resolver")
    ap.add_argument("--snapshot", help="expected dataset snapshot (must equal the turn dumps)")
    ap.add_argument("--technical", action="store_true", help="technical (fixture) store")
    ap.add_argument("--actor", default="owner")
    ap.add_argument("--mapping", type=Path, help="private mapping (default: in protocol dir)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-unresolved", action="store_true")
    ap.add_argument("--assign", help="rev1,rev2 (two distinct reviewers)")
    ap.add_argument("--adjudicator")
    ap.add_argument("--export", type=Path, help="write PREFIX.jsonl/.csv/.agreement.json")
    a = ap.parse_args(argv)

    if not (a.protocol_dir / "protocol.sqlite").is_file() and not (a.dry_run and not a.export):
        raise SystemExit("Explicit existing protocol store required: " + str(a.protocol_dir))
    if bool(a.assign) != bool(a.adjudicator):
        raise SystemExit("--assign and --adjudicator belong together")
    mapping_path = a.mapping or a.protocol_dir / MAPPING_NAME

    def snapshot_of(rows):
        return rows[0]["payload"]["snapshot"] if rows else a.snapshot

    if a.export:
        if a.input:
            raise SystemExit("--export is read-only and cannot be combined with --input")
        if not a.snapshot:
            raise SystemExit("--snapshot required to open an existing store")
        protocol = ReviewProtocol(a.protocol_dir, a.snapshot, technical=a.technical)
        print(json.dumps({"exported_reviews": export_reviews(protocol, a.actor, a.export)}))
        return 0

    if not a.input:
        raise SystemExit("--input required")
    inputs = []
    for item in a.input:
        path, _, label = item.partition(":")
        inputs.append((Path(path), label or Path(path).stem))
    rows, mapping, skipped = build(inputs)
    snapshot = snapshot_of(rows)
    if a.snapshot and a.snapshot != snapshot:
        raise SystemExit(f"Snapshot mismatch: --snapshot {a.snapshot} != input {snapshot}")
    summary = dict(
        objects=len(rows),
        pairs_with_multiple_origins=sum(len(m["origins"]) > 1 for m in mapping),
        origins=sum(len(m["origins"]) for m in mapping),
        skipped_incomplete=len(skipped),
        snapshot=snapshot,
        batches=-(-len(rows) // BATCH),
    )
    if not a.manifest:
        if not a.dry_run:
            raise SystemExit("--manifest required: anchors must be resolved against the source")
        summary["resolution"] = "NOT_CHECKED_NO_MANIFEST"
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    resolve = manifest_resolver(a.manifest)
    unresolved = []
    ok = []
    for row, mapped in zip(rows, mapping, strict=True):
        try:
            resolve(dict(row["sources"][0]))
            ok.append((row, mapped))
        except ValueError as exc:
            unresolved.append({"key": row["key"], "reason": str(exc)})
    summary.update(unresolved=len(unresolved), resolvable=len(ok))
    if unresolved:
        print(json.dumps({"unresolved": unresolved[:20]}, ensure_ascii=False), file=sys.stderr)
    if unresolved and not a.allow_unresolved:
        print(json.dumps(summary, ensure_ascii=False))
        raise SystemExit("Unresolved anchors; fix inputs or pass --allow-unresolved explicitly")
    if a.dry_run:
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    protocol = ReviewProtocol(
        a.protocol_dir, snapshot, technical=a.technical, source_resolver=resolve
    )
    ids = []
    batch_rows = [r for r, _ in ok]
    for start in range(0, len(batch_rows), BATCH):
        ids += protocol.import_candidates(a.actor, batch_rows[start : start + BATCH])
    write_private(mapping_path, [m for _, m in ok])
    summary["imported_object_ids"] = len(ids)
    summary["private_mapping"] = str(mapping_path)
    if a.assign:
        reviewers = [n.strip() for n in a.assign.split(",")]
        assigned = 0
        for oid in ids:
            if not protocol.assignment(oid):
                protocol.assign(a.actor, oid, reviewers, a.adjudicator)
                assigned += 1
        summary["newly_assigned"] = assigned
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
