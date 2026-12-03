"""Run all tests with explicit owner-local frozen inputs, never publish or alter originals."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from research.bavaria.workspace.core import write_guard

FILES = [
    "docs/pilot/minimal_external_preview/CANDIDATE_FACTS.json",
    *[
        "research/gold_studio/static/" + n
        for n in ["index.html", "portable.js", "studio.css", "studio.js"]
    ],
    *[
        "docs/product/graph-release/" + n
        for n in [
            "FREEZE.json",
            "CATALOG.json",
            "CATALOG-v3.json",
            "CATALOG_SCOPE_CORRECTION.json",
            "RESULTS.json",
            "DEVELOPMENT_PAIRED.json",
        ]
    ],
    *[
        "generated/bavaria/completion/independent-review-final/" + n
        for n in [
            "PACKET.json",
            "questions.json",
            "source_manifest.json",
            "A/annotations.jsonl",
            "B/annotations.jsonl",
            "adjudication.jsonl",
        ]
    ],
    "generated/bavaria/completion/relations02/evidence.sqlite",
    *[
        "research/bavaria/completion/release/" + n
        for n in [
            "relations02/tasks.jsonl",
            "retrieval03/results.jsonl",
            "answer-review-round2/answers.json",
            "instruct-ie01/METHOD_FREEZE.json",
            "model-qualification/cases.jsonl",
        ]
    ],
    "research/bavaria/qualification/results/dependency_split.csv",
    *[
        "research/experiments/e0a/" + n
        for n in [
            "cases.csv",
            "tasks.csv",
            "tasks_instantiated.csv",
            "official_selection_frame_2026-06-30.csv",
        ]
    ],
]


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--apfs-clone",
        action="store_true",
        help="Optional same-volume copy-on-write staging; all reserve/hash checks unchanged",
    )
    args = parser.parse_args()
    source = args.input_root.resolve(strict=True)
    root = Path.cwd().resolve()
    if source == root or args.output.exists():
        parser.error("Distinct explicit original-input root and fresh output required")
    tracked = set(subprocess.check_output(["git", "ls-files"], text=True).splitlines())
    files = list(FILES) + ["generated/bavaria/acquisition.sqlite"]
    packet = "generated/bavaria/completion/independent-review-final"
    source_records = json.loads((source / packet / "source_manifest.json").read_text())
    for record in source_records:
        relative = Path(record["file"])
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.suffix not in {".html", ".pdf", ".txt"}
        ):
            raise ValueError("Only explicitly manifested local original fixtures are allowed")
        original = source / packet / relative
        if sha(original) != record["sha256"]:
            raise ValueError("Historical original identity mismatch")
        files.append(str(Path(packet) / relative))
    manifest = []
    for name in sorted(set(files)):
        original = source / name
        target = root / name
        if not original.is_file() or not original.resolve().is_relative_to(source):
            raise ValueError("Missing/foreign owner input: " + name)
        if name in tracked or subprocess.run(["git", "check-ignore", "-q", name]).returncode != 0:
            raise ValueError("Private input must be explicitly ignored and untracked: " + name)
        h = sha(original)
        if target.exists() and sha(target) != h:
            raise ValueError("Never overwrite pre-existing different local input: " + name)
        manifest.append(dict(path=name, sha256=h, bytes=original.stat().st_size))
    size = sum(x["bytes"] for x in manifest)
    if size > 256 * 1024**2:
        raise ValueError("Declared 256 MiB fixture-copy budget exceeded")
    write_guard(root, 64 * 1024**2 + size)
    args.output.mkdir(parents=True)
    (args.output / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")
    created = []
    exit_code = None
    try:
        for row in manifest:
            target = root / row["path"]
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            write_guard(target, row["bytes"])
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".owner-input-", delete=False
            ) as f:
                pending = Path(f.name)
            try:
                if args.apfs_clone:
                    pending.unlink()
                    subprocess.run(
                        ["cp", "-c", str(source / row["path"]), str(pending)], check=True
                    )
                    if (
                        pending.is_symlink()
                        or pending.stat().st_ino == (source / row["path"]).stat().st_ino
                    ):
                        raise ValueError("Independent regular cloned input required")
                else:
                    shutil.copyfile(source / row["path"], pending)
                if sha(pending) != row["sha256"]:
                    raise ValueError("Input changed during copy")
                pending.chmod(0o444)
                os.link(pending, target)
            finally:
                pending.unlink(missing_ok=True)
            created.append(row)
        common = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "--git-common-dir"], text=True
        ).strip()
        common = (source / common).resolve() if not Path(common).is_absolute() else Path(common)
        env = {**os.environ, "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(common / "objects")}
        with (args.output / "pytest.log").open("w") as log:
            exit_code = subprocess.run(
                [
                    ".venv/bin/python",
                    "-m",
                    "pytest",
                    "tests",
                    "-ra",
                    "-o",
                    "tmp_path_retention_policy=failed",
                    "-o",
                    "tmp_path_retention_count=1",
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
            ).returncode
    finally:
        unchanged = all(sha(source / r["path"]) == r["sha256"] for r in manifest)
        removed = []
        preserved = []
        for row in reversed(created):
            target = root / row["path"]
            if target.is_file() and not target.is_symlink() and sha(target) == row["sha256"]:
                target.unlink()
                removed.append(row["path"])
            elif target.exists():
                preserved.append(row["path"])
        receipt = dict(
            schema="owner-local-full-tests-v1",
            staging="APFS_COPY_ON_WRITE" if args.apfs_clone else "PHYSICAL_COPY",
            exit_code=exit_code,
            input_files=len(manifest),
            input_bytes=size,
            original_inputs_unchanged=unchanged,
            staged_copies_removed=len(removed),
            changed_copies_preserved=preserved,
            rights="LOCAL_ONLY_NO_REDISTRIBUTION; NO_NEW_LABELS",
            historical_git_access="READ_ONLY_ALTERNATE_OBJECT_DIRECTORY_NOT_PUBLISHED",
        )
        (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt))
    raise SystemExit(exit_code if unchanged else 1)


if __name__ == "__main__":
    main()
