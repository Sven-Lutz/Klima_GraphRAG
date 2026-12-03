"""Build the corpus-scale evidence-bound candidate graph (topic-graph-rules-v1).

Incremental per (source sha256, extractor) and resumable; read-only on ledgers; writes only the
explicit store. Prints a compact JSON summary. Example:

  .venv/bin/python scripts/research/graph_candidates_corpus.py \
      --manifest <workspace.json> --name topic-graph-fa318438
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from research.graph_candidates.corpus import build, default_store_path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--store", type=Path, help="explicit store path")
    target.add_argument(
        "--name",
        help="store stem under ~/Library/Application Support/KlimaGraphRAG/data/graph-candidates",
    )
    p.add_argument("--batch", type=int, default=200, help="documents per commit")
    p.add_argument("--limit-units", type=int, help="stop at a document boundary (partial run)")
    p.add_argument("--summary", type=Path, help="optional path for the JSON summary")
    args = p.parse_args(argv)
    if not args.manifest.is_file():
        print(f"Manifest not found: {args.manifest}", file=sys.stderr)
        return 2
    store = args.store or default_store_path(args.name)
    summary = build(args.manifest, store, batch=args.batch, limit_units=args.limit_units)
    text = json.dumps(summary, ensure_ascii=False, indent=1)
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
