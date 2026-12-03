"""Write iCloud-free runtime configs; copy runtime state; originals and frozen configs untouched."""

import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path

OLDP = Path(os.environ["KLIMA_OLD_ROOT"])  # parent dir of the old iCloud checkouts
KG, OC = OLDP / "Klima_GraphRAG/generated", OLDP / "Klima_GraphRAG-conversational/generated"
NEW = Path.home() / "Developer/Klima_GraphRAG-conversational"
NG = NEW / "generated"
APP = Path(
    os.environ.get("KLIMA_APP_ROOT", Path.home() / "Library/Application Support/KlimaGraphRAG")
)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def put(rel, src=None, data=None):
    dst = NG / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        dst.write_text(json.dumps(data, indent=2) + "\n")
    else:
        subprocess.run(["cp", "-c", str(src), str(dst)], check=True)
        assert sha(src) == sha(dst)
    return dst


# frozen, hash-pinned artifacts: byte copies
for rel in [
    "v3-qualification-04/answer-config.json",
    "v3-qualification-04/qualification.json",
    "master-4b-probe.json",
    "master-4b-research-qualification-02/qualification.json",
    "v3-scientific-run-02/summary.json",
    "v3-human-pilot-run-01/summary.json",
]:
    put(rel, OC / rel)
# workspace manifest: same sha pins, paths moved to local ledgers
ws = json.loads((KG / "bavaria/product-followup-20261113-network/workspace.json").read_text())


def mv(p):
    return str(APP / "data/ledgers" / Path(p).relative_to(KG / "bavaria"))


text = json.dumps(ws)
for name, a in ws["artifacts"].items():
    text = text.replace(json.dumps(a["path"])[1:-1], json.dumps(mv(a["path"]))[1:-1])
ws2 = json.loads(text)
# Explicit relocation (research/bavaria/workspace/core.py): snapshot_id stays the original;
# identity is re-derived over the original paths, bytes verified via the unchanged pins.
ws2["snapshot_id"] = ws["snapshot_id"]
ws2["relocated_paths"] = {a["path"]: mv(a["path"]) for a in ws["artifacts"].values()}
for a in ws2["artifacts"].values():
    assert sha(a["path"]) == a["sha256"], a
leftover = [s for s in text.split('"') if "/Documents/" in s]
(APP / "config").mkdir(parents=True, exist_ok=True)
wsp = APP / "config/workspace.json"
wsp.write_text(json.dumps(ws2, indent=2) + "\n")
# general 4B model config
g = json.loads((OC / "master-general-model.json").read_text())
g["models_directory"] = str(APP / "models/ollama-qwen3-4b")
g["technical_receipt"] = str(NG / "master-4b-probe.json")
put("master-general-model.json", data=g)
# evaluation (runtime) config
e = json.loads((OC / "local-workbench-v3-evaluation.json").read_text())
e.update(
    workspace=str(wsp),
    terms_index=str(APP / "data/indexes/terms-v1.sqlite"),
    semantic_index=str(APP / "data/indexes/semantic-v1"),
    embedding_model=str(APP / "models/text-model"),
)
e["assistant_research_qualification"]["path"] = str(
    NG / "master-4b-research-qualification-02/qualification.json"
)
put("local-workbench-v3-evaluation.json", data=e)
# 0.6B store and chat state via symlinks into App Support
(NG / "v3-models").symlink_to(APP / "models/ollama-qwen3-0.6b")
state = APP / "state/real-workbench-v3"
src = OC / "real-workbench-v3"
for p in sorted(src.rglob("*")):
    if p.is_dir() or p.name.endswith((".lock", "-wal", "-shm")):
        continue
    d = state / p.relative_to(src)
    d.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix in (".sqlite", ".db"):
        s = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
        t = sqlite3.connect(d)
        s.backup(t)
        assert t.execute("pragma integrity_check").fetchone()[0] == "ok"
        s.close()
        t.close()
        os.chmod(d, 0o600)
    else:
        subprocess.run(["cp", "-c", str(p), str(d)], check=True)
(NG / "real-workbench-v3").symlink_to(state)
print("workspace leftover iCloud paths:", leftover)
print("original_roots kept (on-demand):", e["original_roots"])
