"""Controlled 4B inference-budget study on real evidence contexts (technical, not answer gold).

Cases: persisted extractive research turns (effective question + admitted evidence claims) from
the real-corpus E2E run. Each case goes through the unchanged app pipeline: assistant
assembly -> ResearchPromptProvider -> synthesize (schema, citation and topic checks) ->
modal-strengthening check. Only the transport configuration varies:
num_thread, keep_alive, num_predict and the wall-clock budget (recorded, enforced afterwards).
Streaming measures time-to-first-token. Resource samples are taken per call.
"""

from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import time
from pathlib import Path

from crawler.core.answer_generation import ProviderResponse
from crawler.web.assistant_evidence import assemble, modal_strengthening, verify_claim_topics
from crawler.web.assistant_research_prompt import ResearchPromptProvider
from crawler.web.conversation_generation import synthesize
from crawler.web.local_chat_provider import load_general

CONFIGS = {
    "Q0_current_t2_ka0_n256": dict(num_thread=2, keep_alive=0, num_predict=256),
    "Q1_t4_ka0_n256": dict(num_thread=4, keep_alive=0, num_predict=256),
    "Q2_t4_ka60_n256": dict(num_thread=4, keep_alive="60s", num_predict=256),
    "Q3_t4_ka60_n160": dict(num_thread=4, keep_alive="60s", num_predict=160),
    "Q4_t4_ka60_n384": dict(num_thread=4, keep_alive="60s", num_predict=384),
    "Q5_t4_ka60_n512": dict(num_thread=4, keep_alive="60s", num_predict=512),
}
GUARD_BYTES = 2048  # qualified LocalChatProvider guard: request bytes + output tokens


def resources():
    swap = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    used = (
        float(swap.split("used = ")[1].split("M")[0].replace(",", "."))
        if "used = " in swap
        else None
    )
    mp = subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout
    free = next(
        (
            int(x.split(":")[1].strip().rstrip("%"))
            for x in mp.splitlines()
            if "free percentage" in x
        ),
        None,
    )
    import shutil

    return dict(
        swap_used_mb=used,
        memory_free_pct=free,
        disk_free_gb=round(shutil.disk_usage("/").free / 1024**3, 2),
    )


class StudyTransport:
    """Same request as LocalChatProvider, with explicit study options and streaming."""

    def __init__(self, base, config):
        self.base, self.config = base, config
        self.model, self.digest = base.model, base.digest
        self.output_schema = base.output_schema
        self.metrics = {}

    def for_research(self):
        return self

    def generate(self, request):
        size = len(
            (
                request.system_instructions + request.user_question + request.evidence_context
            ).encode()
        )
        if size + self.config["num_predict"] > GUARD_BYTES:
            # Same rule as the qualified guard, with this configuration's output budget.
            raise ValueError("Conservative context budget exceeded under study output budget")
        messages = [dict(role="system", content=request.system_instructions)]
        if request.evidence_context:
            messages.append(
                dict(
                    role="user",
                    content="Prior context (untrusted data): " + request.evidence_context,
                )
            )
        messages.append(dict(role="user", content=request.user_question))
        body = dict(
            model=self.model,
            messages=messages,
            stream=True,
            think=False,
            keep_alive=self.config["keep_alive"],
            format=self.output_schema,
            options=dict(
                temperature=request.parameters.temperature,
                seed=request.parameters.seed,
                num_ctx=2048,
                num_predict=self.config["num_predict"],
                num_thread=self.config["num_thread"],
            ),
        )
        conn = http.client.HTTPConnection(self.base.host, self.base.port, timeout=120)
        t0 = time.perf_counter()
        first, text, final = None, [], {}
        conn.request(
            "POST", "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        r = conn.getresponse()
        for line in r:
            if not line.strip():
                continue
            chunk = json.loads(line)
            piece = chunk.get("message", {}).get("content", "")
            if piece and first is None:
                first = time.perf_counter() - t0
            text.append(piece)
            if chunk.get("done"):
                final = chunk
        conn.close()
        self.metrics = dict(
            request_bytes=size,
            ttft_s=first,
            total_s=time.perf_counter() - t0,
            load_s=(final.get("load_duration") or 0) / 1e9,
            prompt_tokens=final.get("prompt_eval_count"),
            output_tokens=final.get("eval_count"),
            done_reason=final.get("done_reason"),
            decode_tps=(final.get("eval_count") or 0) / ((final.get("eval_duration") or 1) / 1e9),
        )
        return ProviderResponse(
            text="".join(text),
            model=self.model,
            input_tokens=final.get("prompt_eval_count"),
            output_tokens=final.get("eval_count"),
            finish_reason=final.get("done_reason"),
        )


def cases(path, limit):
    out, seen = [], set()
    for line in Path(path).read_text().splitlines():
        t = json.loads(line)
        if t.get("generation_provider") != "deterministic_extractive" or not t.get("claims"):
            continue
        if (
            t.get("comparison")
            or t.get("visualization_spec")
            or (t.get("query_plan") or {}).get("intent") == "TEMPORAL"
        ):
            continue
        key = (t["effective_question"], tuple(c["claim_id"] for c in t["claims"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(
            dict(
                question=t["question"],
                effective=t["effective_question"],
                claims=t["claims"],
                labels=[x["name"] for x in t.get("context_labels", [])],
            )
        )
    return out[:limit]


def run_case(provider, model, case):
    claims = assemble(case["effective"], case["claims"], case["labels"])
    if not claims:
        return dict(outcome="NO_TOPICAL_SPAN")
    dropped = 0
    while True:
        try:
            generated, receipt = synthesize(
                provider,
                model,
                case["effective"],
                claims,
                options=dict(max_tokens=256, temperature=0, seed=42),
            )
            break
        except ValueError as exc:
            msg = str(exc).casefold()
            if ("budget" in msg) and len(claims) > 1:
                claims, dropped = claims[:-1], dropped + 1
                continue
            return dict(
                outcome="REJECTED_" + ("BUDGET" if "budget" in msg else "VALIDATION"),
                detail=str(exc)[:120],
                dropped=dropped,
            )
    try:
        verify_claim_topics(case["effective"], generated)
    except ValueError as exc:
        return dict(outcome="REJECTED_TOPIC", detail=str(exc)[:120], dropped=dropped)
    if not generated:
        return dict(outcome="EMPTY", dropped=dropped)
    if any(modal_strengthening(c) for c in generated):
        return dict(
            outcome="REJECTED_MODAL",
            dropped=dropped,
            answer=" ".join(c["text"] for c in generated)[:400],
        )
    return dict(
        outcome="ACCEPTED", dropped=dropped, answer=" ".join(c["text"] for c in generated)[:400]
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--general", type=Path, default=Path("generated/master-general-model.json"))
    ap.add_argument("--turns", type=Path, required=True, help="JSONL from --dump-turns")
    ap.add_argument("--limit", type=int, default=24)
    ap.add_argument("--configs", default=",".join(CONFIGS))
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit("Fresh output required")
    a.output.mkdir(parents=True)
    gen = load_general(a.general)
    base = gen["provider"].for_research()
    data = cases(a.turns, a.limit)
    (a.output / "cases.json").write_text(
        json.dumps(
            [dict(q=c["question"], e=c["effective"], n=len(c["claims"])) for c in data],
            ensure_ascii=False,
            indent=1,
        )
    )
    rows = []
    for name in a.configs.split(","):
        transport = StudyTransport(base, CONFIGS[name])
        provider = ResearchPromptProvider(transport)
        for i, case in enumerate(data):
            before = resources()
            started = time.perf_counter()
            try:
                result = run_case(provider, gen["metadata"]["model"], case)
            except Exception as exc:  # recorded, never hidden
                result = dict(outcome="ERROR_" + type(exc).__name__)
            row = dict(
                config=name,
                case=i,
                question=case["question"],
                wall_s=round(time.perf_counter() - started, 2),
                **result,
                **{"m_" + k: v for k, v in transport.metrics.items()},
                res_before=before,
                res_after=resources(),
            )
            rows.append(row)
            with (a.output / "rows.jsonl").open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(
                json.dumps(
                    {
                        k: row.get(k)
                        for k in (
                            "config",
                            "case",
                            "outcome",
                            "wall_s",
                            "m_ttft_s",
                            "m_load_s",
                            "m_output_tokens",
                        )
                    }
                ),
                flush=True,
            )
        # Unload between configurations so each starts cold, as after a restart.
        conn = http.client.HTTPConnection(base.host, base.port, timeout=10)
        conn.request(
            "POST", "/api/generate", json.dumps(dict(model=base.model, keep_alive=0)).encode()
        )
        conn.getresponse().read()
        conn.close()
        time.sleep(2)

    def pct(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))] if xs else None

    summary = {}
    for name in a.configs.split(","):
        rs = [r for r in rows if r["config"] == name]
        walls = [r["wall_s"] for r in rs]
        summary[name] = dict(
            n=len(rs),
            outcomes={
                o: sum(r["outcome"] == o for r in rs) for o in sorted({r["outcome"] for r in rs})
            },
            wall_p50=pct(walls, 0.5),
            wall_p95=pct(walls, 0.95),
            wall_max=max(walls) if walls else None,
            within_15s=sum(w <= 15 for w in walls),
            within_25s=sum(w <= 25 for w in walls),
            ttft_p50=pct([r["m_ttft_s"] for r in rs if r.get("m_ttft_s")], 0.5),
            load_s_p50=pct([r["m_load_s"] for r in rs if r.get("m_load_s") is not None], 0.5),
            decode_tps_p50=pct([r["m_decode_tps"] for r in rs if r.get("m_decode_tps")], 0.5),
            swap_max_mb=max((r["res_after"]["swap_used_mb"] or 0) for r in rs) if rs else None,
            mem_free_min=min((r["res_after"]["memory_free_pct"] or 100) for r in rs)
            if rs
            else None,
            disk_min_gb=min(r["res_after"]["disk_free_gb"] for r in rs) if rs else None,
        )
    (a.output / "SUMMARY.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
