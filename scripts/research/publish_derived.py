"""Build the snapshot-keyed derived artefacts after build_snapshot.py (refuses to overwrite).

Coverage matrix (data/coverage/matrix-<short>.json) and temporal event candidates
(data/temporal/events-<short>.sqlite) are looked up by snapshot id at runtime. Without them
the coverage page returns 404 and temporal questions lose their event store, so a new
snapshot is only complete after this step.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-root", type=Path, required=True)
    ap.add_argument("--name", required=True, help="snapshot name used with build_snapshot.py")
    a = ap.parse_args()
    manifest = a.app_root / "config" / f"workspace-{a.name}.json"
    index = a.app_root / "data" / f"indexes-{a.name}" / "terms-v1.sqlite"
    short = json.loads(manifest.read_text())["snapshot_id"].split(":")[-1][:8]
    matrix = a.app_root / "data" / "coverage" / f"matrix-{short}.json"
    build = a.app_root / "data" / "coverage" / f"build-{short}"
    events = a.app_root / "data" / "temporal" / f"events-{short}.sqlite"
    if matrix.exists() or build.exists() or events.exists():
        raise SystemExit("Derived artefacts already exist for this snapshot; refusing to overwrite")
    py = sys.executable
    subprocess.run(
        [
            py,
            "-m",
            "scripts.coverage.coverage_matrix",
            "--manifest",
            str(manifest),
            "--index",
            str(index),
            "--output",
            str(build),
        ],
        check=True,
    )
    shutil.copyfile(build / "coverage_matrix.json", matrix)
    subprocess.run(
        [
            py,
            "-m",
            "scripts.research.build_temporal_events",
            "--manifest",
            str(manifest),
            "--output",
            str(events),
        ],
        check=True,
    )
    print(json.dumps(dict(snapshot=short, coverage=str(matrix), temporal=str(events))))


if __name__ == "__main__":
    main()
