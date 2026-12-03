#!/usr/bin/env bash
# Paired A/B over runtime experiment switches: each condition restarts the runtime with exactly the
# given switches (others unset), then runs ./klima arch on the same question set (extractive).
# Usage: scripts/ops/switch_ab.sh <questions.json> <out-prefix> <arms> "<label>=<ENV=V ...>" ...
set -euo pipefail
cd "$(dirname "$0")/../.."
Q=$1; OUT=$2; ARMS=$3; shift 3
for cond in "$@"; do
  label=${cond%%=*}; envs=${cond#*=}
  env -u KLIMA_EVIDENCE_RERANK -u KLIMA_EVIDENCE_POOL -u KLIMA_GENERATION_CLAIM_POLICY \
    $envs ./klima restart >/dev/null
  curl -sf -m 10 http://127.0.0.1:8828/readyz >/dev/null
  caffeinate -i .venv/bin/python -m scripts.research.architecture_experiment --questions "$Q" \
    --question-set-label "$(basename "$OUT")-$label" --arms "$ARMS" --answer-mode "${AB_ANSWER_MODE:-extractive}" \
    --output "$OUT-$label" > "$OUT-$label.log" 2>&1
  echo "{\"condition\": \"$label\", \"switches\": \"$envs\", \"output\": \"$OUT-$label\"}"
done
env -u KLIMA_EVIDENCE_RERANK -u KLIMA_EVIDENCE_POOL -u KLIMA_GENERATION_CLAIM_POLICY ./klima restart >/dev/null
