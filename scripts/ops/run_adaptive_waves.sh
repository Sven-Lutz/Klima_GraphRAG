#!/usr/bin/env bash
# Resume adaptive acquisition waves sequentially (idempotent: only NOT_CHECKED rows run;
# NETWORK_DEFERRED rows are retried). Usage: scripts/ops/run_adaptive_waves.sh wave1a wave1b ...
set -euo pipefail
cd "$(dirname "$0")/../.."
L="$HOME/Library/Application Support/KlimaGraphRAG/data/ledgers"
for w in "$@"; do
  d="$L/adaptive-$w"; [ -d "$d" ] || d="$L/adaptive-$w-20261125"
  [ -f "$d/acquisition.sqlite" ] || { echo "missing ledger $d" >&2; exit 2; }
  echo "{\"wave\": \"$w\", \"started\": \"$(date -u +%FT%TZ)\"}" >> "$d/crawl.log"
  caffeinate -i .venv/bin/python -m research.bavaria.adaptive_acquisition \
    --db "$d/acquisition.sqlite" --root "$d" --workers 4 --retry-deferred >> "$d/crawl.log" 2>&1
  sqlite3 "$d/acquisition.sqlite" "select status,count(*) from municipalities group by 1" \
    | sed "s/^/$w /"
done
