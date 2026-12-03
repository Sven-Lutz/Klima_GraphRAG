"""Deterministic development question set from the frontier selections (exposed, never holdout).

exploratory_v1: 12 pool questions (X01-X12) + 3 owner exemplars (E01-E03); dev_unseen_v1: 16
(D01-D16) = 31. Every question is development-exposed (see the source files' `exposure`).
  python -m scripts.research.dev_question_set --output generated/<dir>/dev31.json
"""

import argparse
import json
from pathlib import Path

SOURCES = ["research/frontier_comparison/exploratory_v1.json",
           "research/frontier_comparison/dev_unseen_v1.json"]


def build():
    out = []
    for f in SOURCES:
        d = json.loads(Path(f).read_text())
        qs = d["questions"] + (d.get("owner_exemplars") or {}).get("questions", [])
        for q in qs:
            out.append(dict(id=q["id"], question=q["natural_question"], split="development",
                            type=q.get("type"), municipalities=q.get("municipalities"), source=f))
    return sorted(out, key=lambda q: q["id"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    qs = build()
    a.output.write_text(json.dumps(qs, ensure_ascii=False, indent=1))
    print(len(qs))
