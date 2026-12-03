"""One sequential streaming transport probe; UI remains nonstreaming until validated."""

import argparse
import json
import subprocess
import time
import urllib.request
from pathlib import Path

from research.conversation_evaluation.resources import MemorySampler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if a.output.exists():
        p.error("Fresh output required")
    sampler = MemorySampler().start()
    roots = subprocess.check_output(["lsof", "-tiTCP:11435", "-sTCP:LISTEN"], text=True).split()
    sampler.roots.update(int(x) for x in roots)
    before = subprocess.check_output(["sysctl", "vm.swapusage"], text=True).strip()
    request = dict(
        model="qwen3:4b",
        messages=[
            dict(
                role="user",
                content=(
                    "Erkläre in einem Satz, warum Quellenprüfung nicht automatisch "
                    "fachliche Wahrheit beweist."
                ),
            )
        ],
        stream=True,
        think=False,
        keep_alive=0,
        options=dict(temperature=0, seed=42, num_ctx=2048, num_predict=128, num_thread=2),
    )
    started = time.perf_counter()
    first = None
    last = {}
    text = []
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:11435/api/chat",
            data=json.dumps(request).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            for line in response:
                row = json.loads(line)
                chunk = row.get("message", {}).get("content", "")
                if chunk and first is None:
                    first = time.perf_counter() - started
                text.append(chunk)
                if sum(len(t) for t in text) > 16000:
                    raise ValueError("Profile output budget exceeded")
                if row.get("done"):
                    last = row
                    break
        elapsed = time.perf_counter() - started
    finally:
        memory = sampler.finish()
    after = subprocess.check_output(["sysctl", "vm.swapusage"], text=True).strip()
    duration = last.get("eval_duration", 0)
    out = dict(
        scope="ONE_EXPOSED_LOCAL_TRANSPORT_PROFILE_NOT_QUALITY_OR_CAPACITY_STUDY",
        question=request["messages"][0]["content"],
        response="".join(text),
        wall_seconds=elapsed,
        time_to_first_content_chunk_seconds=first,
        first_content_definition="First nonempty native content chunk, not verified UI answer",
        decode_tokens_per_second=last["eval_count"] / (duration / 1e9) if duration else None,
        native_metrics={
            k: last.get(k)
            for k in [
                "eval_count",
                "eval_duration",
                "prompt_eval_count",
                "prompt_eval_duration",
                "load_duration",
                "total_duration",
                "done_reason",
            ]
        },
        memory=memory,
        memory_scope="HARNESS_PLUS_11434_AND_11435_PROCESS_TREES_SUM_RSS_NOT_METAL_PHYSICAL_PEAK",
        swap_before=before,
        swap_after=after,
        ui_streaming=False,
        human_gold=False,
    )
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: out[k]
                for k in [
                    "wall_seconds",
                    "time_to_first_content_chunk_seconds",
                    "decode_tokens_per_second",
                    "memory",
                    "swap_before",
                    "swap_after",
                ]
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
