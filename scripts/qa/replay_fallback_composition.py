"""Offline replay: recorded verbatim-fallback turns vs. question-focused composition.

Technical comparison only (lengths, verbatim invariant, question-term focus). It is not a
quality evaluation; a blind pair file is written for human review.
"""

import argparse
import hashlib
import json
import random
from pathlib import Path

from crawler.web.answer_composer import METHOD, compose, is_focused_on


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--turns", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    rows = [json.loads(line) for line in open(args.turns, encoding="utf-8")]
    turns = [r for r in rows if (r.get("generation_receipt") or {}).get("fallback")]
    rng = random.Random(20261123)
    results, pairs = [], []
    for r in turns:
        names = [p["name"] for p in r.get("context_labels") or []]
        new, receipt = compose(
            r["effective_question"], r["claims"], names, user_question=r["question"]
        )
        old = r["answer"]
        results.append(
            dict(
                turn_id=r["turn_id"],
                question=r["question"],
                old_chars=len(old),
                new_chars=len(new),
                old_focus=is_focused_on(r["question"], old),
                new_focus=is_focused_on(r["question"], new) if new else None,
                composed=bool(new),
                statuses=sorted({u["status"] for u in receipt["used"]}),
            )
        )
        a, b = (old, new) if rng.random() < 0.5 else (new, old)
        pairs.append(dict(turn_id=r["turn_id"], question=r["question"], A=a, B=b))
        key = dict(turn_id=r["turn_id"], new_is="B" if b == new else "A")
        (out / "unblinding_key.jsonl").open("a").write(json.dumps(key) + "\n")
    summary = dict(
        method=METHOD,
        source_turns=args.turns,
        source_sha256=hashlib.sha256(Path(args.turns).read_bytes()).hexdigest(),
        fallback_turns=len(turns),
        composed=sum(x["composed"] for x in results),
        median_old_chars=sorted(x["old_chars"] for x in results)[len(results) // 2],
        median_new_chars=sorted(x["new_chars"] for x in results)[len(results) // 2],
        semantics="TECHNICAL_REPLAY_NOT_QUALITY_EVALUATION",
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    (out / "per_turn.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    (out / "blind_pairs.json").write_text(json.dumps(pairs, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
