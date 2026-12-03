"""Finish an interrupted dense index of a snapshot build and publish it like build_snapshot.py.

Resumes `<app>/data/indexes-<name>.building/semantic-v1` (already seeded; only unencoded units
are processed), then renames the directory atomically and records the dense status in the
snapshot PROVENANCE. Refuses if the published index directory already exists.

  python -m scripts.research.resume_snapshot_dense --app-root <app> --name <snapshot-name>
"""

import argparse
import json
import os
import time
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-root", type=Path, required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    manifest = a.app_root / "config" / f"workspace-{a.name}.json"
    idx = a.app_root / "data" / f"indexes-{a.name}"
    tmp = idx.with_name(idx.name + ".building")
    if idx.exists() or not tmp.exists() or not (tmp / "terms-v1.sqlite").exists():
        raise SystemExit("Nothing to resume (published index exists or building dir incomplete)")
    from crawler.web.bavaria import create_bavaria_service
    from crawler.web.semantic_index import SemanticIndex

    service = create_bavaria_service(manifest)
    t = time.time()
    sem = SemanticIndex(service.workspace, tmp / "semantic-v1",
                        model_path=a.app_root / "models/text-model")
    sem.build()
    status = sem.status()
    sem.close()
    if not status.get("complete"):
        raise SystemExit("Dense index still incomplete: " + json.dumps(status)[:300])
    print("dense_resume_seconds", round(time.time() - t, 1), flush=True)
    os.rename(tmp, idx)
    prov_path = manifest.with_suffix(".PROVENANCE.json")
    prov = json.loads(prov_path.read_text())
    prov.update(indexes=str(idx), dense_status=status, dense_resumed=True)
    prov_path.write_text(json.dumps(prov, indent=2) + "\n")
    print(json.dumps(dict(published=str(idx), units=status.get("units"))))


if __name__ == "__main__":
    main()
