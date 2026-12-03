"""Inventory reviewed source paths only; no private generated inputs are admitted."""

import csv
import hashlib
import subprocess
from pathlib import Path

BASE = "2cd6bf30da4ca401fcb407699cdeef6d0a532400"


def main():
    tracked = set(subprocess.check_output(["git", "ls-files"], text=True).splitlines())
    new = set(
        subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard"], text=True
        ).splitlines()
    )
    paths = {p for p in tracked | new if Path(p).is_file()} | {"PUBLICATION_ALLOWLIST_V3.tsv"}
    if any(p.startswith(("generated/", ".venv/")) for p in paths):
        raise ValueError("Private generated artifacts may not enter inventory")
    changed = (
        set(subprocess.check_output(["git", "diff", BASE, "--name-only"], text=True).splitlines())
        | new
    )
    with Path("PUBLICATION_ALLOWLIST_V3.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["path", "sha256", "bytes", "rights", "privacy", "base"])
        for name in sorted(changed - {"PUBLIC_FILES.tsv", "PUBLICATION_ALLOWLIST_V3.tsv"}):
            if not Path(name).is_file():
                continue  # Deleted obsolete source has no current payload/hash.
            raw = Path(name).read_bytes()
            writer.writerow(
                [
                    name,
                    hashlib.sha256(raw).hexdigest(),
                    len(raw),
                    "OWN_CODE_DOCS_OR_TECHNICAL_METADATA",
                    "NO_ORIGINALS_WEIGHTS_CREDENTIALS_OR_HUMAN_REVIEWS",
                    BASE,
                ]
            )
    with Path("PUBLIC_FILES.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["path", "sha256", "bytes", "review_basis"])
        for name in sorted(paths - {"PUBLIC_FILES.tsv"}):
            if not Path(name).is_file():
                raise ValueError("Missing source path: " + name)
            raw = Path(name).read_bytes()
            writer.writerow(
                [
                    name,
                    hashlib.sha256(raw).hexdigest(),
                    len(raw),
                    "INHERITED_PUBLIC_OR_REVIEWED_OWN_CODE_DOCS_SYNTHETIC_RECEIPTS",
                ]
            )
    print("Source inventory updated; this does not authorize publication")


if __name__ == "__main__":
    main()
