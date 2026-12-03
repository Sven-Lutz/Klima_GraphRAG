"""Real-corpus multi-turn E2E suite against the running runtime (technical checks only).

Checks per turn: HTTP success, answer type, resolved scope, inherited scope, evidence anchors
retrievable via the API with an identical passage hash, visualization spec validity, feedback
binding, and an anti-fabrication invariant: every year or date in the answer text must occur
in at least one cited passage (gap explanations and clarifications carry none). Results are
technical receipts, never answer-quality labels.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from crawler.web.visual_spec import validate

DATE = re.compile(r"\b(?:19|20)\d{2}\b|\b\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}\b")


class Client:
    def __init__(self, base):
        self.base = base
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.csrf = self.call("GET", "/api/chat/session")[1]["csrf"]

    def close(self):
        """Logical logout; the runtime bounds active sessions (256)."""
        self.call("DELETE", "/api/chat/session")

    busy_wait_s = 0.0  # cumulative bounded waits on 429 (single research worker busy)

    def call(self, method, path, body=None, timeout=120):
        # A request that hit its deadline keeps the single research worker busy server-side;
        # the following request then gets 429. Wait (bounded, recorded) instead of failing.
        for _ in range(30):
            status, payload = self._call(method, path, body, timeout)
            if status != 429:
                return status, payload
            time.sleep(10)
            self.busy_wait_s += 10
        return status, payload

    def _call(self, method, path, body=None, timeout=120):
        req = urllib.request.Request(
            self.base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "content-type": "application/json",
                "x-csrf-token": getattr(self, "csrf", ""),
                "origin": self.base,
            },
        )
        try:
            with self.op.open(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, {"detail": e.read().decode()[:300]}


def check_turn(c, cid, spec, turn, defaults, scenario_parent):
    checks = {}
    ok_types = spec.get("types", defaults)
    checks["answer_type"] = turn.get("answer_type") in ok_types
    scope = turn.get("context_scope", {}).get("municipality_ids", [])
    if spec.get("ags"):
        checks["scope_contains"] = set(spec["ags"]) <= set(scope)
    if spec.get("not_ags"):
        checks["scope_excludes"] = not set(spec["not_ags"]) & set(scope)
    if spec.get("min_scope"):
        checks["scope_size"] = len(scope) >= spec["min_scope"] + 1
    if spec.get("inherited"):
        checks["topic_or_scope_inherited"] = bool(
            turn.get("inherited_scope")
            or (turn.get("conversation_state", {}).get("aspect") or {}).get("topic_inherited")
        )
    if spec.get("event"):
        kinds = [e.get("kind") for e in turn.get("conversation_state", {}).get("events", [])]
        checks["event_" + spec["event"]] = spec["event"] in kinds
    if spec.get("no_claims_without_scope"):
        checks["no_unscoped_claims"] = not (turn.get("claims") and not scope)
    anchors = [e for cl in turn.get("claims", []) for e in cl.get("evidence", [])]
    if spec.get("evidence"):
        checks["has_evidence"] = bool(anchors)
    if anchors:
        a = anchors[0]
        st, body = c.call(
            "GET", f"/api/chat/conversations/{cid}/evidence/{turn['turn_id']}/{a['evidence_id']}"
        )
        checks["evidence_roundtrip_hash"] = st == 200 and body.get("passage_sha256") == a.get(
            "passage_sha256"
        )
    if anchors and scope:
        # Cross-municipality guard: every cited passage must be framed in the turn scope.
        checks["anchors_within_scope"] = all(
            set(a.get("municipality_ids") or []) & set(scope) for a in anchors
        )
    if anchors and not scope and turn.get("answer_type") in ("ANSWERED", "PARTIALLY_ANSWERED"):
        checks["no_municipal_answer_without_scope"] = False
    if spec.get("text"):
        checks["expected_text"] = spec["text"].casefold() in (turn.get("answer") or "").casefold()
    quotes = " ".join(a.get("quote", "") for a in anchors)
    if turn.get("answer_type") in ("ANSWERED", "PARTIALLY_ANSWERED"):
        dates = set(DATE.findall(turn.get("answer", "")))
        iso = {
            f"{m[2]}-{int(m[1]):02d}-{int(m[0]):02d}"
            for m in re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", spec["question"])
        }
        allowed = set(DATE.findall(spec["question"])) | iso
        ext = turn.get("external_status") or {}
        # Dates from the provenance-bearing external block (dataset date, KWW publication date,
        # computed statutory deadline) are sourced, but not passage quotes.
        allowed |= set(DATE.findall(json.dumps(ext, ensure_ascii=False)))
        allowed |= {
            v
            for item in ext.get("items", [])
            for v in (item.get("publication_date"), item.get("computed_statutory_deadline"))
            if v
        } | {ext.get("dataset", {}).get("dataset_date") or ""}
        vis_ds = (turn.get("visualization_spec") or {}).get("external_dataset") or {}
        allowed |= {vis_ds.get("dataset_date") or ""} - {""}
        allowed |= {
            ((cl.get("facts") or {}).get("acquisition_time") or "")[:10]
            for cl in turn.get("claims", [])
        }
        checks["no_date_absent_from_sources"] = all(
            d in quotes or d in allowed or any(d in a for a in allowed) for d in dates
        )
    if spec.get("external"):
        # External aggregate status stays a separate, labelled evidence class.
        ext = turn.get("external_status") or {}
        items = ext.get("items") or []
        checks["external_status_separate"] = (
            bool(items)
            and all(i.get("evidence_class") == "EXTERNAL_STATUS" for i in items)
            and "Sekundärquelle" in (turn.get("answer") or "")
            and bool((ext.get("dataset") or {}).get("dataset_date"))
            and not any(
                "kww" in str(e.get("evidence_id", "")).casefold()
                for c in turn.get("claims", [])
                for e in c.get("evidence", [])
            )
        )
    if spec.get("visual"):
        vs = turn.get("visualization_spec")
        checks["visual_spec_valid"] = bool(vs) and validate(vs) == []
    if spec.get("feedback"):
        target = anchors[0]["evidence_id"] if anchors else None
        body = {
            "category": spec["feedback"],
            "target_kind": "source" if target else "answer",
            "target_id": target,
            "comment": "E2E-Suite: technischer Feedbacktest",
        }
        st, fb = c.call(
            "POST", f"/api/chat/conversations/{cid}/feedback-v2/{turn['turn_id']}", body
        )
        _, queue = c.call("GET", "/api/chat/feedback-queue")
        checks["feedback_saved_bound"] = st == 200 and any(
            q["id"] == fb.get("feedback_id")
            and q["record"]["dataset_snapshot"] == turn.get("dataset_snapshot")
            for q in queue
        )
    return checks


def run(base, scenarios, mode, out, dump=None, capture=False):
    data = json.loads(Path(scenarios).read_text())
    results = []
    for sc in data["scenarios"]:
        modes = sc.get("research_modes") or [None]
        for rmode in modes:
            c = Client(base)
            cid = c.call("POST", "/api/chat/conversations", {})[1]["id"]
            parent, turns = None, []
            for spec in sc["turns"]:
                body = {"question": spec["question"], "parent_turn_id": parent, "answer_mode": mode}
                if capture:
                    body["diagnostic_capture"] = True
                if rmode:
                    body.update(mode=rmode, chat_mode="research")
                t0 = time.time()
                st, turn = c.call("POST", f"/api/chat/conversations/{cid}/turns", body)
                ms = round((time.time() - t0) * 1000)
                checks = {"http_200": st == 200}
                if dump and st == 200:
                    with open(dump, "a") as f:
                        f.write(json.dumps(turn, ensure_ascii=False) + "\n")
                if st == 200:
                    checks.update(check_turn(c, cid, spec, turn, data["default_types"], parent))
                    if rmode:
                        checks["method_recorded"] = (turn.get("query_plan") or {}).get(
                            "method"
                        ) == rmode
                    parent = turn["turn_id"]
                turns.append(
                    dict(
                        question=spec["question"],
                        http=st,
                        client_ms=ms,
                        server_ms=(turn.get("server_timing") or {}).get("total_ms")
                        if st == 200
                        else None,
                        answer_type=turn.get("answer_type"),
                        scope=(turn.get("context_scope") or {}).get("municipality_ids"),
                        method=(turn.get("query_plan") or {}).get("method"),
                        snapshot=turn.get("dataset_snapshot"),
                        answer=(turn.get("answer") or turn.get("detail") or "")[:600],
                        claims=len(turn.get("claims") or []),
                        generation_rejection=(turn.get("diagnostics") or {}).get(
                            "generation_rejection"
                        ),
                        generation_outcome=(turn.get("diagnostics") or {}).get(
                            "generation_outcome"
                        ),
                        generation_error=(turn.get("diagnostics") or {}).get(
                            "generation_error_class"
                        ),
                        checks=checks,
                        passed=all(checks.values()),
                    )
                )
            c.close()
            results.append(
                dict(
                    id=sc["id"] + (f"[{rmode}]" if rmode else ""),
                    region=sc["region"],
                    turns=turns,
                    passed=all(t["passed"] for t in turns),
                )
            )
            print(
                json.dumps(
                    dict(
                        id=results[-1]["id"],
                        passed=results[-1]["passed"],
                        failed=[
                            (t["question"][:50], [k for k, v in t["checks"].items() if not v])
                            for t in turns
                            if not t["passed"]
                        ],
                    ),
                    ensure_ascii=False,
                ),
                flush=True,
            )
    if any(r["id"].startswith("S18") for r in results):
        snaps = {t["snapshot"] for r in results if r["id"].startswith("S18") for t in r["turns"]}
        cross = dict(same_snapshot_across_modes=len(snaps) == 1)
    else:
        cross = {}
    summary = dict(
        schema="klima-conversation-e2e-result-v1",
        mode=mode,
        base=base,
        scenarios=len(results),
        passed=sum(r["passed"] for r in results),
        turns=sum(len(r["turns"]) for r in results),
        turns_passed=sum(t["passed"] for r in results for t in r["turns"]),
        cross_checks=cross,
        semantics=data["semantics"],
        results=results,
    )
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / f"e2e-{mode}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8828")
    ap.add_argument("--scenarios", default="tests/e2e/conversation_scenarios_real.json")
    ap.add_argument("--mode", choices=["extractive", "configured"], default="extractive")
    ap.add_argument("--output", required=True)
    ap.add_argument("--dump-turns", help="Append full turn payloads (JSONL) for offline studies")
    ap.add_argument(
        "--diagnostic-capture",
        action="store_true",
        help="Request local raw context/response capture (traces go to --dump-turns only)",
    )
    a = ap.parse_args()
    run(a.base, a.scenarios, a.mode, a.output, a.dump_turns, a.diagnostic_capture)
