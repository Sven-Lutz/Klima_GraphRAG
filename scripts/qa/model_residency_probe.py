"""Sequential cold/warm latency probe for the isolated local generator (loopback only).

Measures, per request: wall time, time to first streamed token, Ollama load/prefill/decode
durations, and host swap/memory level before and after. Requests run strictly one at a
time; a circuit breaker stops the series after two consecutive failures. No retries.

Usage:
    .venv/bin/python -m scripts.qa.model_residency_probe --out generated/<dir>/probe.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

ENDPOINT = "http://127.0.0.1:11435"
FILLER = (
    "Die Gemeinde hat im Jahr 2023 ein integriertes Klimaschutzkonzept beschlossen. "
    "Es umfasst Maßnahmen zur Gebäudesanierung, zur kommunalen Wärmeplanung und zum Radverkehr. "
)


def host_state() -> dict:
    swap = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    used = re.search(r"used = ([\d,\.]+)M", swap)
    level = subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout
    free = re.search(r"free percentage: (\d+)%", level)
    return {
        "swap_used_mib": float(used.group(1).replace(",", ".")) if used else None,
        "memory_free_percent": int(free.group(1)) if free else None,
    }


def call(model: str, prompt_chars: int, keep_alive, threads: int, timeout: float) -> dict:
    prompt = (FILLER * (prompt_chars // len(FILLER) + 1))[:prompt_chars]
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": "Antworte knapp auf Deutsch."},
                {"role": "user", "content": prompt + "\nFasse in zwei Sätzen zusammen."},
            ],
            "stream": True,
            "think": False,
            "keep_alive": keep_alive,
            "options": {"temperature": 0, "seed": 42, "num_predict": 96, "num_ctx": 4096,
                        "num_thread": threads},
        }
    ).encode()
    request = urllib.request.Request(
        f"{ENDPOINT}/api/chat", data=body, headers={"Content-Type": "application/json"}
    )
    before = host_state()
    start = time.monotonic()
    first = None
    final: dict = {}
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for line in response:
                chunk = json.loads(line)
                if first is None and chunk.get("message", {}).get("content"):
                    first = time.monotonic() - start
                if chunk.get("done"):
                    final = chunk
        status = "ok"
    except Exception as exc:  # noqa: BLE001 - recorded, not retried
        status = f"error:{type(exc).__name__}"
    wall = time.monotonic() - start
    ns = 1e9
    return {
        "status": status,
        "keep_alive": keep_alive,
        "num_thread": threads,
        "prompt_chars": prompt_chars,
        "wall_s": round(wall, 2),
        "ttft_s": round(first, 2) if first is not None else None,
        "load_s": round(final.get("load_duration", 0) / ns, 2) if final else None,
        "prefill_s": round(final.get("prompt_eval_duration", 0) / ns, 2) if final else None,
        "prompt_tokens": final.get("prompt_eval_count"),
        "decode_s": round(final.get("eval_duration", 0) / ns, 2) if final else None,
        "decode_tokens": final.get("eval_count"),
        "host_before": before,
        "host_after": host_state(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3:4b")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--prompt-chars", type=int, default=6000)
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args()
    plan = [
        ("cold_ka0_t2", 0, 2),
        ("cold_ka0_t4", 0, 4),
        ("cold_resident_t4", "10m", 4),
        ("warm_resident_t4_1", "10m", 4),
        ("warm_resident_t4_2", "10m", 4),
        ("warm_resident_t2", "10m", 2),
        ("unload", 0, 4),
    ]
    results, failures = [], 0
    for label, keep_alive, threads in plan:
        row = {"label": label, **call(args.model, args.prompt_chars, keep_alive, threads,
                                       args.timeout)}
        results.append(row)
        print(json.dumps(row), flush=True)
        failures = failures + 1 if row["status"] != "ok" else 0
        if failures >= 2:
            results.append({"label": "circuit_breaker_open"})
            break
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "endpoint": ENDPOINT, "model": args.model, "results": results}, indent=2))


if __name__ == "__main__":
    main()
