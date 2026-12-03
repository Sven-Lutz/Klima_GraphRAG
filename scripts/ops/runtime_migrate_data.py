"""Clone runtime data out of iCloud via APFS clonefile; verify sha256; never modify sources."""

import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path

OLD = Path(os.environ["KLIMA_OLD_ROOT"])  # parent dir of the old iCloud checkouts
K = OLD / "Klima_GraphRAG" / "generated"
C = OLD / "Klima_GraphRAG-conversational" / "generated"
APP = Path(
    os.environ.get("KLIMA_APP_ROOT", Path.home() / "Library/Application Support/KlimaGraphRAG")
)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dataless(p):
    return (
        "dataless"
        in subprocess.run(["stat", "-f", "%Sf", str(p)], capture_output=True, text=True).stdout
    )


log = []


def clone(src, dst, pinned=None):
    src = Path(src).resolve(strict=True)  # follows model-blob symlinks to the real file
    if dataless(src):
        raise SystemExit(f"REFUSE: source is iCloud placeholder: {src}")
    h = sha(src)
    if pinned and h != pinned:
        raise SystemExit(f"REFUSE: source sha mismatch {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if sha(dst) != h:
            raise SystemExit(f"REFUSE: different existing target {dst}")
    else:
        subprocess.run(["cp", "-c", str(src), str(dst)], check=True)
    if sha(dst) != h:
        raise SystemExit(f"copy mismatch {dst}")
    log.append(dict(source=str(src), target=str(dst), sha256=h, bytes=dst.stat().st_size))


def clone_tree(src, dst):
    for p in sorted(Path(src).rglob("*")):
        if p.is_file() or p.is_symlink():
            clone(p, dst / p.relative_to(src))


# 1) SHA-pinned source ledgers: require empty WAL, byte clone, integrity_check on clone
ws = json.loads((K / "bavaria/product-followup-20261113-network/workspace.json").read_text())
for name, a in ws["artifacts"].items():
    src = Path(a["path"])
    wal = Path(str(src) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise SystemExit(f"REFUSE: nonempty WAL {wal}")
    dst = APP / "data/ledgers" / src.relative_to(K / "bavaria")
    clone(src, dst, a["sha256"])
    c = sqlite3.connect(dst.as_uri() + "?mode=ro&immutable=1", uri=True)
    r = c.execute("pragma integrity_check").fetchone()[0]
    c.close()
    if r != "ok":
        raise SystemExit(f"integrity {dst}: {r}")
# 2) indexes and embedding model
clone(K / "local-product-v1/terms-v1.sqlite", APP / "data/indexes/terms-v1.sqlite")
clone_tree(K / "local-product-v1/semantic-v1", APP / "data/indexes/semantic-v1")
clone_tree(K / "bavaria/text-model", APP / "models/text-model")
# 3) Ollama stores: real blob files (symlinks resolved), single clone each, no duplicate bytes
clone_tree(C / "v3-models", APP / "models/ollama-qwen3-0.6b")
clone_tree(C / "master-candidate-models", APP / "models/ollama-qwen3-4b")
(APP / "MIGRATION_MANIFEST.json").write_text(json.dumps(log, indent=1))
print(len(log), "files", sum(x["bytes"] for x in log) / 1e9, "GB logical")
