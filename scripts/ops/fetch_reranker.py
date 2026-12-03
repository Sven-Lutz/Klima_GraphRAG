"""Fetch the pinned multilingual cross-encoder (ONNX, int8 arm64) with a hash manifest.

Model: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 (Apache-2.0), pinned revision. Only public
model files are downloaded; no project data is sent. Refuses to overwrite an existing manifest
whose hashes differ.

  .venv/bin/python -m scripts.ops.fetch_reranker [--target <dir>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

REPO = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
LICENSE = "apache-2.0"
FILES = ["config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
         "onnx/model_qint8_arm64.onnx"]
DEFAULT = Path.home() / "Library/Application Support/KlimaGraphRAG/models/reranker"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=Path, default=DEFAULT)
    a = ap.parse_args()
    manifest_path = a.target / "manifest.json"
    old = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    files = {}
    for name in FILES:
        dest = a.target / name
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"
            tmp = dest.with_suffix(dest.suffix + ".part")
            with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            tmp.rename(dest)
        data = dest.read_bytes()
        files[name] = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    manifest = dict(repository=REPO, revision=REVISION, license=LICENSE, files=files)
    if old and old["files"] != files:
        raise SystemExit("Existing reranker files differ from the recorded manifest")
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
