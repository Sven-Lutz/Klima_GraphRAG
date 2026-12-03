"""Explicit relocation keeps snapshot identity only for byte-identical relocated artifacts."""

import json
import shutil
from pathlib import Path

import pytest
from test_pilot_release import technical_source

from crawler.web.bavaria import create_bavaria_service


def relocate(tmp_path, manifest, mapping_old=None):
    data = json.loads(manifest.read_text())
    old = data["artifacts"]["ledger"]["path"]
    target = tmp_path / "moved" / "input.sqlite"
    target.parent.mkdir()
    shutil.copyfile(old, target)
    data["artifacts"]["ledger"]["path"] = str(target)
    data["relocated_paths"] = {mapping_old or old: str(target)}
    out = tmp_path / "moved" / "workspace.json"
    out.write_text(json.dumps(data))
    return out, data["snapshot_id"], target


def test_relocated_manifest_keeps_original_snapshot_identity(tmp_path):
    manifest, _ = technical_source(tmp_path)
    original = create_bavaria_service(manifest, original_roots=[tmp_path])
    moved, snapshot, _ = relocate(tmp_path, manifest)
    service = create_bavaria_service(moved, original_roots=[tmp_path])
    assert service.workspace.snapshot_id == snapshot == original.workspace.snapshot_id


def test_wrong_relocation_mapping_is_rejected(tmp_path):
    manifest, _ = technical_source(tmp_path)
    moved, _, _ = relocate(tmp_path, manifest, mapping_old=str(tmp_path / "elsewhere.sqlite"))
    with pytest.raises(ValueError, match="manifest identity"):
        create_bavaria_service(moved, original_roots=[tmp_path])


def test_relocated_bytes_must_still_match_pins(tmp_path):
    manifest, _ = technical_source(tmp_path)
    moved, _, target = relocate(tmp_path, manifest)
    with target.open("ab") as f:
        f.write(b"\0")
    with pytest.raises(ValueError):
        create_bavaria_service(moved, original_roots=[tmp_path])


def _original_case(tmp_path, tamper=False):
    import sqlite3

    from crawler.web.bavaria import _original_bytes, relocated_record

    manifest, _ = technical_source(tmp_path)
    data = json.loads(manifest.read_text())
    with sqlite3.connect(data["artifacts"]["ledger"]["path"]) as c:
        raw_path, raw_bytes, sha = c.execute(
            "SELECT raw_path, raw_bytes, sha256 FROM documents"
        ).fetchone()
    new_root = tmp_path / "originals"
    new_root.mkdir()
    moved = new_root / Path(raw_path).name
    shutil.copyfile(raw_path, moved)
    if tamper:
        moved.write_bytes(moved.read_bytes().replace(b"Kein", b"Ein"))
    data["relocated_original_roots"] = {str(Path(raw_path).parent): str(new_root)}
    out = tmp_path / "relocated.json"
    out.write_text(json.dumps(data))
    service = create_bavaria_service(out, original_roots=[new_root])
    assert service.workspace.snapshot_id == data["snapshot_id"]
    record = relocated_record(service.workspace, dict(raw_path=raw_path, raw_bytes=raw_bytes))
    assert record["raw_path"] == str(moved)
    return _original_bytes(record, sha, [new_root]), sha


def test_relocated_original_is_read_and_hash_verified(tmp_path):
    import hashlib

    data, sha = _original_case(tmp_path)
    assert hashlib.sha256(data).hexdigest() == sha


def test_tampered_relocated_original_is_rejected(tmp_path):
    from crawler.core.retrieval import RetrievalError

    with pytest.raises(RetrievalError, match="original_integrity_failure"):
        _original_case(tmp_path, tamper=True)


def test_unmigrated_original_keeps_ledger_location(tmp_path):
    from crawler.web.bavaria import relocated_record

    class W:
        original_relocations = {str(tmp_path / "old"): str(tmp_path / "new")}

    record = dict(raw_path=str(tmp_path / "old/ab/x.gz"), raw_bytes=1)
    assert relocated_record(W(), record) is record
