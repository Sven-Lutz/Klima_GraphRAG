"""Stage private owner-suite inputs from the original research checkout, verified and local-only.

The public tree deliberately omits private research inputs (PUBLICATION_SCOPE.md); 41 owner
tests need them. This script copies exactly the listed paths from an explicit source checkout
into this checkout, never overwrites an existing file, verifies every copy by SHA-256, marks
copies read-only, records a manifest, and adds the staged paths to `.git/info/exclude`
(local to this clone, never pushed) so they cannot be committed by accident.

Nothing is synthesised: a missing or unreadable source file is reported and the run fails.

Usage:
  python -m scripts.ops.stage_owner_inputs --source <original checkout> [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

# Paths (files or directories) required by the owner suite but absent from the public tree.
REQUIRED = (
    "docs/pilot/minimal_external_preview",
    "docs/product/graph-release",
    "research/experiments/e0a",
    "research/bavaria/qualification/results",
    "research/bavaria/completion/release",
    "generated/bavaria/completion/independent-review-final",
    "generated/bavaria/completion/relations02",
    "generated/bavaria/acquisition.sqlite",
)
MANIFEST = Path("generated/owner-inputs/MANIFEST.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def files_under(root: Path, relative: str) -> list[Path]:
    base = root / relative
    if base.is_file():
        return [base]
    if not base.is_dir():
        raise FileNotFoundError(f"Required source path missing: {base}")
    return sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def stage(source: Path, target: Path, dry_run: bool = False) -> dict:
    copied, present, failed = [], [], []
    for relative in REQUIRED:
        for src in files_under(source, relative):
            rel = src.relative_to(source)
            dst = target / rel
            if dst.exists():
                present.append(dict(path=str(rel), sha256=sha256(dst)))
                continue
            if dry_run:
                copied.append(dict(path=str(rel), sha256=None))
                continue
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                src_hash, dst_hash = sha256(src), sha256(dst)
                if src_hash != dst_hash:
                    dst.unlink()
                    raise OSError("hash mismatch after copy")
                dst.chmod(dst.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
                copied.append(dict(path=str(rel), sha256=dst_hash, bytes=dst.stat().st_size))
            except OSError as exc:  # iCloud/file-provider timeouts are reported, never hidden
                failed.append(dict(path=str(rel), error=f"{type(exc).__name__}: {exc}"[:200]))
    report = dict(
        schema="owner-input-staging-v1",
        at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        source=str(source),
        required=list(REQUIRED),
        copied=copied,
        already_present=present,
        failed=failed,
        scope="LOCAL_OWNER_ONLY_NOT_FOR_PUBLICATION",
    )
    if not dry_run:
        exclude = target / ".git/info/exclude"
        lines = exclude.read_text().splitlines() if exclude.exists() else []
        marker = "# staged private owner inputs (scripts/ops/stage_owner_inputs.py)"
        wanted = [marker, *[f"/{r}" for r in REQUIRED if not r.startswith("generated/")]]
        new = [line for line in wanted if line not in lines]
        if new:
            exclude.write_text("\n".join([*lines, *new]) + "\n")
        (target / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        (target / MANIFEST).write_text(json.dumps(report, indent=1) + "\n")
    return report


def verify(target: Path) -> list[str]:
    """Re-hash staged copies against the manifest; returns mismatching paths."""
    report = json.loads((target / MANIFEST).read_text())
    return [
        item["path"]
        for item in report["copied"]
        if not (target / item["path"]).is_file() or sha256(target / item["path"]) != item["sha256"]
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path)
    parser.add_argument("--target", type=Path, default=Path("."))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    target = args.target.resolve()
    if args.verify:
        bad = verify(target)
        print(json.dumps(dict(mismatches=bad)))
        sys.exit(1 if bad else 0)
    if args.source is None or args.source.resolve() == target:
        parser.error("Explicit --source checkout different from the target is required")
    if not (target / ".git").exists():
        parser.error("Target must be a git checkout")
    report = stage(args.source.resolve(), target, args.dry_run)
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items()}))
    if report["failed"]:
        sys.exit(2)


if __name__ == "__main__":
    os.umask(0o022)
    main()
