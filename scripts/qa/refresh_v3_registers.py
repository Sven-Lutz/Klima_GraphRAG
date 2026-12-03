"""Freeze V2 claims at their actual source and bind only the separate V3 intervention."""

import argparse
import csv
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "2cd6bf30da4ca401fcb407699cdeef6d0a532400"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-commit", required=True)
    args = parser.parse_args()
    commit = subprocess.check_output(["git", "rev-parse", args.code_commit], text=True).strip()
    for filename, delimiter, key in [
        ("ARTIFACT_MANIFEST.tsv", "\t", "path"),
        ("CLAIM_EVIDENCE_REGISTER.csv", ",", "source"),
    ]:
        path = ROOT / "docs/paper" / filename
        with path.open() as stream:
            reader = csv.DictReader(stream, delimiter=delimiter)
            fields, rows = list(reader.fieldnames), list(reader)
        rows = [
            r
            for r in rows
            if not r.get("claim_id", "").startswith("V3-")
            and not r.get("corpus_binding", "").startswith("V3_")
        ]
        for row in rows:
            if row.get("source_commit") == "CURRENT_TREE":
                raw = subprocess.check_output(["git", "show", BASE + ":" + row[key]])
                if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                    raise ValueError("V2 original hash mismatch; do not silently relabel")
                row["source_commit"] = BASE
        if key == "path":
            for name in [
                "crawler/web/conversational_v3.py",
                "crawler/web/role_verification.py",
                "crawler/web/corpus_graph.py",
                "crawler/web/conversation_generation.py",
                "scripts/research/v3_pipeline.py",
                "scripts/research/start_v3.py",
                "scripts/qa/conversation_v3_browser.py",
                "tests/test_conversation_v3.py",
                "docs/product/CONVERSATIONAL_V3.md",
                "docs/product/V3_CHECKS.json",
                "docs/product/V3_MODEL_QUALIFICATION.json",
            ]:
                raw = subprocess.check_output(["git", "show", commit + ":" + name])
                rows.append(
                    dict(
                        path=name,
                        sha256=hashlib.sha256(raw).hexdigest(),
                        source_bytes=len(raw),
                        access_rights="PUBLIC_OWN_CODE_TECHNICAL",
                        code_commit=commit,
                        corpus_binding="V3_PRIVATE_INPUTS_NOT_DISTRIBUTED",
                        prompt_model="conversational-claims-v3_qwen3_0.6b_TECHNICAL_ONLY",
                        tokenizer="ACTUAL_OLLAMA_TOKEN_COUNTS_IN_PRIVATE_RECEIPTS",
                        source_commit=commit,
                        restore="git show source_commit:path",
                    )
                )
        else:
            for cid, sentence, name, span in [
                (
                    "V3-P01",
                    "V3 adds bounded query decomposition and parameterized relation selection.",
                    "crawler/web/conversational_v3.py",
                    "decompose; V3Retriever.structured",
                ),
                (
                    "V3-P02",
                    "Inference qualification is mechanical; quality remains unevaluated.",
                    "docs/product/V3_MODEL_QUALIFICATION.json",
                    "cases; accepted; semantic_quality",
                ),
                (
                    "V3-P03",
                    "The public V3 technical run reports 641 passes and six explicit skips.",
                    "docs/product/V3_CHECKS.json",
                    "public_tests",
                ),
            ]:
                raw = subprocess.check_output(["git", "show", commit + ":" + name])
                rows.append(
                    dict(
                        claim_id=cid,
                        sentence=sentence,
                        source=name,
                        sha256=hashlib.sha256(raw).hexdigest(),
                        original_span=span,
                        study="Conversational-v3-technical",
                        exposure="SYNTHETIC_OR_DEVELOPMENT_EXPOSED",
                        confidence_basis="Technical receipts; no independent quality labels",
                        status="VERIFIED",
                        rights="OWN_CODE_OR_TECHNICAL_METADATA",
                        independent_human_validation="false",
                        source_commit=commit,
                    )
                )
        with path.open("w") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=fields, delimiter=delimiter, lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
    print("Preserved V2 original bindings; added separate frozen V3 technical records")


if __name__ == "__main__":
    main()
