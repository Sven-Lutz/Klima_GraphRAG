"""Reproducible six-arm architecture experiment over the running runtime (technical metrics only).

Arms (research mode, isolated; each question in a fresh conversation, no carried context):
  A llm_only        chat_mode=general: no Bavarian retrieval context (documented asymmetry)
  B bm25            mode=lexical
  C dense           mode=semantic
  D hybrid          mode=hybrid
  E graph_native    mode=graph   (native graph retrieval; fallback use is read from the trace)
  F graphrag        mode=graphrag (graph-assisted generation; fallback flagged from the trace)
  G structured_sql  mode=sql      (structured store / deterministic aggregation)
  K auto_product    chat_mode=auto (the complete product router = KlimaRAG candidate)

Identical snapshot, generator, top_k and evidence budget for B-F. Order is shuffled per repeat
with a fixed seed. A frozen manifest binds commit, snapshot, models, questions hash and params.
Answer quality is NOT_EVALUATED until independent human annotation (Gate I).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path

from scripts.qa.conversation_e2e_suite import Client

ARMS = {
    "A_llm_only": dict(chat_mode="general"),
    "B_bm25": dict(chat_mode="research", mode="lexical"),
    "C_dense": dict(chat_mode="research", mode="semantic"),
    "D_hybrid": dict(chat_mode="research", mode="hybrid"),
    "E_graph_native": dict(chat_mode="research", mode="graph"),
    "F_graphrag": dict(chat_mode="research", mode="graphrag"),
    "G_structured_sql": dict(chat_mode="research", mode="sql"),
    "K_auto_product": dict(chat_mode="auto"),
}
PARAMS = dict(top_k=8, evidence_characters=24000, max_tokens=256, temperature=0, seed=42)


def fallback_used(turn):
    text = json.dumps(
        {k: turn.get(k) for k in ("query_plan", "diagnostics", "trace", "warnings", "retrieval")},
        ensure_ascii=False,
    )
    # The product retriever records graph->hybrid as {"fallback": {"from_method": "graph",
    # "graph_hit": false}} plus a warning; earlier detection missed this shape (arch-01..03).
    return any(
        k in text
        for k in (
            "FALLBACK",
            'fallback_applied": true',
            "HYBRID_FALLBACK",
            '"from_method": "graph"',
            '"graph_hit": false',
            "Hybrid-Fallback",
        )
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8828")
    ap.add_argument("--questions", type=Path, required=True)
    ap.add_argument("--question-set-label", required=True)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--seed", type=int, default=20261119)
    ap.add_argument("--answer-mode", choices=["configured", "extractive"], default="configured")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--holdout-custody", help="Reference to the independent holdout custody record")
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Output exists; experiments are immutable")
    a.output.mkdir(parents=True)
    questions = json.loads(a.questions.read_text())
    splits = {q.get("split", "development") for q in questions}
    if "holdout" in splits and not a.holdout_custody:
        raise SystemExit("Holdout questions require --holdout-custody (independent custody record)")
    if any("holdout" in json.dumps(q).casefold() for q in questions) and "holdout" not in splits:
        raise SystemExit("Unlabelled holdout material must not be used")
    arms = a.arms.split(",")
    probe = Client(a.base)
    session = probe.call("GET", "/api/chat/session")[1]
    manifest = dict(
        schema="klima-architecture-experiment-v1",
        commit=subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip(),
        dirty=bool(
            subprocess.run(
                ["git", "status", "--porcelain"], capture_output=True, text=True
            ).stdout.strip()
        ),
        snapshot=session.get("snapshot"),
        assistant_model=session.get("assistant_model"),
        general_model=session.get("general_model"),
        question_set=a.question_set_label,
        splits=sorted(splits),
        holdout_custody=a.holdout_custody,
        design="PAIRED_SAME_QUESTIONS_ALL_ARMS_SHUFFLED_ORDER",
        questions_sha256=hashlib.sha256(a.questions.read_bytes()).hexdigest(),
        questions=len(questions),
        arms={k: ARMS[k] for k in arms},
        params=dict(PARAMS, answer_mode=a.answer_mode),
        repeats=a.repeats,
        seed=a.seed,
        asymmetry="A_llm_only receives no retrieval context by design; not a fairness violation",
        quality="NOT_EVALUATED_NO_INDEPENDENT_LABELS",
        started_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    )
    (a.output / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    rng = random.Random(a.seed)
    jobs = [(r, q, arm) for r in range(a.repeats) for q in questions for arm in arms]
    rng.shuffle(jobs)
    out = (a.output / "results.jsonl").open("w")
    rows = []
    for i, (rep, q, arm) in enumerate(jobs, 1):
        c = Client(a.base)
        ready = c.call("GET", "/readyz")[1]
        cid = c.call("POST", "/api/chat/conversations", {})[1]["id"]
        # GraphRAG is graph retrieval + generation by definition; never run it extractive.
        mode = "configured" if arm == "F_graphrag" else a.answer_mode
        body = dict(question=q["question"], answer_mode=mode, **ARMS[arm])
        body.update({k: v for k, v in PARAMS.items()})
        # A 504'd request keeps the single research worker busy server-side; later requests
        # then see 429. Wait (bounded) for the worker instead of recording a cascade of 429s.
        busy_wait_s = 0.0
        while True:
            t0 = time.time()
            status, turn = c.call("POST", f"/api/chat/conversations/{cid}/turns", body, timeout=150)
            if status != 429 or busy_wait_s >= 300:
                break
            time.sleep(10)
            busy_wait_s += 10 + (time.time() - t0)
        row = dict(
            i=i,
            repeat=rep,
            question_id=q["id"],
            split=q.get("split", "development"),
            arm=arm,
            http=status,
            client_ms=round((time.time() - t0) * 1000),
            server_ms=(turn.get("server_timing") or {}).get("total_ms"),
            inference_readiness=ready.get("inference_readiness"),
            answer_type=turn.get("answer_type"),
            method=(turn.get("query_plan") or {}).get("method"),
            claims=len(turn.get("claims") or []),
            generation_outcome=(turn.get("diagnostics") or {}).get("generation_outcome"),
            generation_error=(turn.get("diagnostics") or {}).get("generation_error_class"),
            generation_rejection=(turn.get("diagnostics") or {}).get("generation_rejection"),
            policy_dropped=len(
                (turn.get("diagnostics") or {}).get("policy_dropped_generated_claims") or []
            ),
            anchors=sum(len(cl.get("evidence", [])) for cl in turn.get("claims") or []),
            fallback_flagged=fallback_used(turn) if status == 200 else None,
            snapshot=turn.get("dataset_snapshot"),
            prompt=turn.get("prompt_version"),
            model=turn.get("model_version"),
            busy_wait_s=round(busy_wait_s, 1),
            requested_method=ARMS[arm].get("mode") or ARMS[arm].get("chat_mode"),
            rerank=((turn.get("diagnostics") or {}).get("evidence_rerank") or {}).get("status"),
            selected_evidence=[
                e.get("evidence_id")
                for cl in turn.get("claims") or []
                for e in cl.get("evidence", [])
            ],
            answer=(turn.get("answer") or "")[:800],
            error=None if status == 200 else turn.get("detail"),
        )
        c.close()
        rows.append(row)
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
        out.flush()
        print(
            json.dumps(
                {k: row[k] for k in ("i", "arm", "question_id", "http", "server_ms", "answer_type")}
            ),
            flush=True,
        )
    out.close()
    by = defaultdict(list)
    for r in rows:
        by[r["arm"]].append(r)
    summary = {}
    for arm, rs in by.items():
        ms = sorted(r["server_ms"] for r in rs if r["server_ms"] is not None)
        summary[arm] = dict(
            n=len(rs),
            http_errors=sum(r["http"] != 200 for r in rs),
            answer_types=Counter(r["answer_type"] for r in rs),
            with_anchors=sum(r["anchors"] > 0 for r in rs),
            fallback_flagged=sum(bool(r["fallback_flagged"]) for r in rs),
            generated_answers=sum(
                1
                for r in rs
                if r["anchors"] and not r.get("generation_outcome") and r["arm"] != "A_llm_only"
            ),
            verbatim_instead_of_generation=Counter(
                r["generation_outcome"] for r in rs if r.get("generation_outcome")
            ),
            latency_ms_p50=statistics.median(ms) if ms else None,
            latency_ms_p95=ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None,
            snapshots=sorted({r["snapshot"] for r in rs if r["snapshot"]}),
            quality="NOT_EVALUATED",
        )
    manifest["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (a.output / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    (a.output / "SUMMARY.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
