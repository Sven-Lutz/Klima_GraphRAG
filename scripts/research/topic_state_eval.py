"""Deterministic evaluation of follow-up topic state (plan_turn) on prospective case sets.

  python -m scripts.research.topic_state_eval [--cases tests/e2e/topic_state_cases.json]
Prints a per-class confusion summary; labels are development expectations, not human labels.
"""

import argparse
import json
from collections import Counter

from crawler.web.conversation_aspects import VERSION, plan_turn


def classify(plan):
    if plan.get("topic_refined"):
        return "REFINE"
    return "INHERIT" if plan["topic_inherited"] else "NEW"


def evaluate(path):
    d = json.load(open(path))
    rows = []
    for c in d["cases"]:
        parent = dict(turn_id="p", question=c["parent"], conversation_state={})
        plan = plan_turn(c["question"], parent, c["places"])
        got = classify(plan)
        rows.append(dict(id=c["id"], cls=c["class"], expect=c["expect"], got=got,
                         ok=got == c["expect"], query=plan["retrieval_query"]))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="tests/e2e/topic_state_cases.json")
    a = ap.parse_args()
    rows = evaluate(a.cases)
    for r in rows:
        print(("OK  " if r["ok"] else "MISS"), r["id"], r["cls"], r["expect"], "->", r["got"],
              "|", r["query"][:90])
    print(VERSION, "correct", sum(r["ok"] for r in rows), "/", len(rows),
          dict(Counter((r["expect"], r["got"]) for r in rows if not r["ok"])))
