"""Create an adaptive-acquisition wave ledger from the official registry (deterministic).

Writes <ledgers>/adaptive-<name>/{registry.jsonl, WAVE.json, acquisition.sqlite}. Never touches
an existing ledger. Selection is recorded verbatim in WAVE.json together with the registry hash.
Run the wave afterwards with scripts/ops/run_adaptive_waves.sh <name>.

  python -m research.bavaria.adaptive_wave --registry <registry.jsonl> --ledgers <dir> \
      --name wave2-cities-20261130 --min-population 50000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def select(records, min_population=0, max_population=None, ags=None):
    out = []
    for r in records:
        pop = r.get("population") or 0
        if ags is not None and r["ags"] not in ags:
            continue
        if pop < min_population or (max_population is not None and pop >= max_population):
            continue
        out.append(r)
    return sorted(out, key=lambda r: r["ags"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", type=Path, required=True)
    ap.add_argument("--ledgers", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--min-population", type=int, default=0)
    ap.add_argument("--max-population", type=int)
    ap.add_argument("--ags", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.registry.suffix == ".sqlite":  # base ledger: full official frame in `municipalities`
        import sqlite3

        with sqlite3.connect(f"file:{a.registry}?mode=ro", uri=True) as conn:
            records = [json.loads(r) for (r,) in conn.execute("SELECT record FROM municipalities")]
    else:
        records = [json.loads(x) for x in a.registry.read_text().splitlines() if x.strip()]
    rows = select(records, a.min_population, a.max_population, set(a.ags) if a.ags else None)
    desc = dict(min_population=a.min_population, max_population=a.max_population, ags=a.ags)
    print(json.dumps(dict(selected=len(rows), selection=desc,
                          names=[r.get("name") for r in rows][:40]), ensure_ascii=False))
    if a.dry_run or not rows:
        return
    d = a.ledgers / f"adaptive-{a.name}"
    if d.exists():
        raise SystemExit(f"{d} exists; waves are immutable")
    d.mkdir(parents=True)
    reg = d / "registry.jsonl"
    reg.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    wave = dict(schema="adaptive-wave-v1", selection=desc,
                source_registry=str(a.registry),
                source_registry_sha256=hashlib.sha256(a.registry.read_bytes()).hexdigest(),
                ags=[r["ags"] for r in rows],
                registry_sha256=hashlib.sha256(reg.read_bytes()).hexdigest())
    (d / "WAVE.json").write_text(json.dumps(wave, indent=1, ensure_ascii=False))
    subprocess.run([sys.executable, "-m", "research.bavaria", "init", "--db",
                    str(d / "acquisition.sqlite"), "--registry", str(reg)], check=True)
    print(d)


if __name__ == "__main__":
    main()
