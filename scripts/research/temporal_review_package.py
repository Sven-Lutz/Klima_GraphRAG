"""Stratified, deterministic review package of temporal event candidates for /review import.

Sampling: per (event_type, region) stratum, ordered by sha256(seed + event id), so the sample is
reproducible and frozen with its selection parameters. Output batches (<=200 objects) match
``POST /api/review-protocol/import``. Nothing is imported or judged here: importing requires an
admin account; judgments require two independent human reviewers.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sqlite3
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--per-stratum", type=int, default=6)
    ap.add_argument("--seed", default="klima-temporal-review-v1")
    a = ap.parse_args()
    m = json.loads(a.manifest.read_text())
    ledger = m["artifacts"]["ledger"]["path"]
    with sqlite3.connect(f"file:{ledger}?immutable=1", uri=True) as c:
        reg = {k: json.loads(v) for k, v in c.execute("SELECT ags, record FROM municipalities")}
    with sqlite3.connect(f"file:{a.events}?immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute("SELECT * FROM events")]
        meta = dict(c.execute("SELECT key, value FROM metadata"))
    strata = collections.defaultdict(list)
    for r in rows:
        strata[(r["event_type"], reg.get(r["ags"], {}).get("region", "?"))].append(r)
    chosen = []
    for key in sorted(strata):
        group = sorted(
            strata[key], key=lambda r: hashlib.sha256(f"{a.seed}:{r['id']}".encode()).hexdigest()
        )
        chosen += group[: a.per_stratum]
    objects = []
    for r in chosen:
        name = reg.get(r["ags"], {}).get("name", r["ags"])
        objects.append(
            dict(
                kind="temporal",
                key=f"temporal-event:{r['unit_id']}:{r['start_char']}:{r['ags']}",
                payload=dict(
                    task="Ist das Ereignis mit Art, Datum, Modalität und Gemeinde korrekt aus dem "
                    "Satz abgeleitet?",
                    municipality=name,
                    ags=r["ags"],
                    event_type=r["event_type"],
                    event_time=r["event_time"],
                    granularity=r["granularity"],
                    modality=r["modality"],
                    sentence=r["sentence"],
                    acquisition_time=r["acquisition_time"],
                    extractor=meta.get("extractor"),
                    candidate_status="CANDIDATE_UNREVIEWED_AUTOMATIC_NOT_GOLD",
                ),
                sources=[dict(sha256=r["sha256"], unit_id=r["unit_id"], quote=r["sentence"])],
                split="human_annotation_candidate",
            )
        )
    a.output.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(objects), 200):
        (a.output / f"import-batch-{i // 200 + 1:02d}.json").write_text(
            json.dumps(dict(objects=objects[i : i + 200]), ensure_ascii=False, indent=1)
        )
    manifest = dict(
        schema="klima-temporal-review-package-v1",
        events_store=str(a.events),
        events_snapshot=meta.get("snapshot_id"),
        seed=a.seed,
        per_stratum=a.per_stratum,
        strata=len(strata),
        objects=len(objects),
        by_type=collections.Counter(o["payload"]["event_type"] for o in objects),
        human_gold=False,
        next_step="Admin import via /review; assign two independent reviewers",
    )
    (a.output / "PACKAGE.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(json.dumps(manifest, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
