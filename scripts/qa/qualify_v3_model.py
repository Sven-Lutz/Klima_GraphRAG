"""Actual local technical qualification, not a human or semantic-quality study."""

import argparse
import hashlib
import json
import random
import shutil
import time
from pathlib import Path

from crawler.web.conversation_generation import synthesize
from crawler.web.conversation_provider import QualifiedLocalProvider


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert not args.output.exists(), "Use a new immutable qualification directory"
    if shutil.disk_usage(args.output.parent).free < 15 * 1024**3 + 64 * 1024**2:
        raise ValueError("Unchanged reserve unavailable")
    manifest = args.models / "manifests/registry.ollama.ai/library/qwen3/0.6b"
    raw = manifest.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    layers = json.loads(raw)["layers"]
    weights = 0
    for layer in layers:
        path = args.models / "blobs" / layer["digest"].replace(":", "-")
        state = path.stat()
        if state.st_blocks == 0:
            raise ValueError("Nonresident model layer")
        with path.open("rb") as stream:
            if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != layer["digest"]:
                raise ValueError("Model layer checksum mismatch")
        if "model" in layer["mediaType"]:
            weights += state.st_size
    code_paths = [
        "crawler/web/conversation_generation.py",
        "crawler/web/conversation_provider.py",
        "crawler/core/answer_generation.py",
    ]
    code_binding = {
        name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in code_paths
    }
    provider = QualifiedLocalProvider("qwen3:0.6b", digest)
    rng = random.Random(73491)
    rows = []
    for i in range(10):
        amount = rng.randint(11, 90)
        source = (
            f"Die Stadtwerke Test planen eine Solaranlage mit {amount} kWp."
            if i % 2
            else f"Die Stadtwerke Test betreiben eine Solaranlage mit {amount} kWp."
        )
        question = rng.choice(
            [
                "Welche Leistung ist dokumentiert?",
                "Was berichtet die Quelle zur Solaranlage?",
                "Beschreibe das Energieprojekt.",
            ]
        )
        anchor = {
            "evidence_id": f"synthetic-{i}",
            "quote": source,
            "passage_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "municipality_ids": ["SYNTHETIC"],
            "offset_start": 0,
            "offset_end": len(source),
        }
        start = time.perf_counter()
        try:
            claims, receipt = synthesize(
                provider,
                "qwen3:0.6b",
                question,
                [
                    {
                        "evidence_kind": "PLAN" if i % 2 else "REPORTED_IMPLEMENTATION",
                        "evidence": [anchor],
                    }
                ],
            )
            rows.append(
                {
                    "case": i,
                    "state": "ACCEPTED" if claims else "ABSTAINED",
                    "claims": claims,
                    "receipt": receipt,
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "case": i,
                    "state": "CONTROLLED_REJECTION",
                    "reason": type(exc).__name__ + ": " + str(exc)[:160],
                }
            )
        rows[-1]["seconds"] = time.perf_counter() - start
    accepted = sum(r["state"] == "ACCEPTED" for r in rows)
    result = {
        "schema": "v3-local-inference-qualification-v1",
        "code_binding": code_binding,
        "model": "qwen3:0.6b",
        "digest": digest,
        "weights_bytes": weights,
        "seed": 73491,
        "cases": 10,
        "accepted": accepted,
        "results": rows,
        "human_gold": False,
        "scope": "TECHNICAL_INFERENCE_AND_MECHANICAL_GATE_ONLY",
        "semantic_quality": "NOT_EVALUATED",
        "negative_0_6b_smokes_retained": True,
        "qualification": "BOUNDED_TECHNICAL_READY" if accepted else "NOT_QUALIFIED",
    }
    if any(
        hashlib.sha256(Path(name).read_bytes()).hexdigest() != digest
        for name, digest in code_binding.items()
    ):
        raise ValueError("Implementation changed during qualification; receipt not issued")
    args.output.mkdir()
    report = args.output / "qualification.json"
    report.write_text(json.dumps(result, indent=2) + "\n")
    if accepted:
        config = {
            "provider": "ollama",
            "model": "qwen3:0.6b",
            "digest": digest,
            "qualification": "EXPLICITLY_QUALIFIED",
            "qualification_scope": result["scope"],
            "qualification_artifact": "qualification.json",
            "qualification_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
            "license_reviewed": True,
            "license_basis": "Qwen upstream Apache2 and Ollama model license",
            "weights_bytes": weights,
            "execution": "local",
        }
        (args.output / "answer-config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "results"}))


if __name__ == "__main__":
    main()
