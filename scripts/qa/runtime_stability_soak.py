"""Repeatable local 4B stability soak with 1 Hz resource sampling; private receipts only.

Each cycle: cold load -> cancel during loaded generation (expect 499, not persisted) while a
parallel turn is refused (expect 429) -> multi-turn conversation (two 4B turns in one chat)
-> wait for unload. Every --restart-every cycles: ./klima restart and readiness check.

Harness-only safety stop (NOT a product gate, unchanged product reserves): the soak ends early
if free disk drops below reserve + --safety-margin-gib, memory-free level falls below
--min-memory-free, or readyz returns non-200. It never kills foreign processes.
"""

import argparse
import concurrent.futures
import csv
import http.client
import json
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from http.cookies import SimpleCookie
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESERVE = 15 * 1024**3 + 64 * 1024**2  # unchanged product gate, for the harness stop only
PORT_4B = 11435


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout


def snapshot():
    swap = sh("/usr/sbin/sysctl", "-n", "vm.swapusage").replace(",", ".").split()
    level = sh("/usr/sbin/sysctl", "-n", "kern.memorystatus_level").strip()
    rss, procs = {}, {}
    for line in sh("/bin/ps", "-axo", "pid=,rss=,command=").splitlines():
        pid, kb, cmd = line.split(None, 2)
        for key, pat in (
            ("server", "scripts.research.start_v3"),
            ("supervisor", "scripts.research.local_runtime worker"),
            ("ollama", "ollama serve"),
            ("runner", "ollama runner"),
        ):
            if pat in cmd:
                rss[key] = rss.get(key, 0) + int(kb) * 1024
                procs.setdefault(key, []).append(int(pid))
    loaded = None
    try:
        c = http.client.HTTPConnection("127.0.0.1", PORT_4B, timeout=1)
        c.request("GET", "/api/ps")
        loaded = bool(json.loads(c.getresponse().read())["models"])
        c.close()
    except (OSError, ValueError, KeyError):
        pass
    vm = sh("/usr/bin/vm_stat")
    page = 16384
    pages = {
        k.strip(): int(v.strip().rstrip("."))
        for k, v in (ln.split(":") for ln in vm.splitlines()[1:] if ":" in ln)
        if v.strip().rstrip(".").isdigit()
    }
    return dict(
        t=time.time(),
        disk_free=shutil.disk_usage(ROOT).free,
        swap_total_mib=float(swap[2].rstrip("M")) if len(swap) > 5 else None,
        swap_used_mib=float(swap[5].rstrip("M")) if len(swap) > 5 else None,
        swapfiles=len(list(Path("/System/Volumes/VM").glob("swapfile*"))),
        memory_free_level=int(level) if level.isdigit() else None,
        compressed_bytes=pages.get("Pages occupied by compressor", 0) * page,
        rss_server=rss.get("server", 0),
        rss_ollama=rss.get("ollama", 0) + rss.get("runner", 0),
        pids=json.dumps(procs, sort_keys=True),
        model_loaded=loaded,
    )


class Client:
    def __init__(self):
        self.cookie = self.csrf = ""

    def call(self, path, data=None, timeout=90):
        conn = http.client.HTTPConnection("127.0.0.1", 8828, timeout=timeout)
        headers = {"Content-Type": "application/json", "Cookie": self.cookie}
        headers["X-CSRF-Token"] = self.csrf
        started = time.perf_counter()
        try:
            body = json.dumps(data) if data is not None else None
            conn.request("POST" if data is not None else "GET", path, body, headers)
            r = conn.getresponse()
            raw = r.read()
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {}
            return r.status, payload, r.getheader("set-cookie"), time.perf_counter() - started
        except OSError as exc:
            return 0, {"transport_error": type(exc).__name__}, None, time.perf_counter() - started
        finally:
            conn.close()

    def login(self):
        status, session, raw, _ = self.call("/api/chat/session")
        assert status == 200, status
        self.cookie = "klima_chat=" + SimpleCookie(raw)["klima_chat"].value
        self.csrf = session["csrf"]


def wait_unloaded(limit=30):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if snapshot()["model_loaded"] is False:
            return True
        time.sleep(0.25)
    return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--cycles", type=int, default=10)
    p.add_argument("--restart-every", type=int, default=5)
    p.add_argument("--safety-margin-gib", type=float, default=4.0)
    p.add_argument("--min-memory-free", type=int, default=5)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    stop = threading.Event()
    samples = []

    def sampler():
        with (args.output / "samples.csv").open("w", newline="") as f:
            w = None
            while not stop.is_set():
                s = snapshot()
                samples.append(s)
                if w is None:
                    w = csv.DictWriter(f, fieldnames=list(s))
                    w.writeheader()
                w.writerow(s)
                f.flush()
                stop.wait(1)

    thread = threading.Thread(target=sampler, daemon=True)
    thread.start()
    requests_log = (args.output / "requests.jsonl").open("w")

    def record(cycle, kind, status, seconds, extra=None):
        row = dict(t=time.time(), cycle=cycle, kind=kind, http=status, seconds=round(seconds, 3))
        row.update(extra or {})
        requests_log.write(json.dumps(row, ensure_ascii=False) + "\n")
        requests_log.flush()
        return row

    def safety(cycle):
        s = snapshot()
        reasons = []
        if s["disk_free"] < RESERVE + args.safety_margin_gib * 1024**3:
            reasons.append("disk_below_reserve_plus_margin")
        if s["memory_free_level"] is not None and s["memory_free_level"] < args.min_memory_free:
            reasons.append("memory_free_level_low")
        status = Client().call("/readyz", timeout=10)[0]
        if status != 200:
            reasons.append(f"readyz_{status}")
        return reasons

    cycles, stopped = [], None
    try:
        for cycle in range(1, args.cycles + 1):
            if args.restart_every and cycle > 1 and (cycle - 1) % args.restart_every == 0:
                started = time.perf_counter()
                out = subprocess.run(
                    [str(ROOT / "klima"), "restart"], capture_output=True, text=True, timeout=180
                )
                health = Client().call("/healthz", timeout=10)[0]
                ready = Client().call("/readyz", timeout=10)[0]
                record(
                    cycle,
                    "restart",
                    health,
                    time.perf_counter() - started,
                    dict(readyz=ready, exit=out.returncode, out=out.stdout.strip()[-120:]),
                )
            reasons = safety(cycle)
            if reasons:
                stopped = dict(cycle=cycle, reasons=reasons)
                break
            c = Client()
            c.login()
            cid = c.call("/api/chat/conversations", {})[1]["id"]
            base = f"/api/chat/conversations/{cid}"
            result = dict(cycle=cycle)
            rid = str(uuid.uuid4())
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(
                    c.call,
                    base + "/turns",
                    dict(
                        question="Erkläre kommunale Wärmeplanung.",
                        chat_mode="general",
                        request_id=rid,
                    ),
                )
                # /api/ps lists a model while it is still LOADING; only the runner-started
                # log line marks a loaded model, so cancel after it (+1 s) = during generation.
                log = ROOT / "generated/local-runtime/runtime.log"
                offset = log.stat().st_size
                loaded_at = None
                for _ in range(1200):
                    with log.open("rb") as f:
                        f.seek(offset)
                        if b"llama runner started" in f.read():
                            loaded_at = time.monotonic()
                            break
                    if pending.done():
                        break
                    time.sleep(0.1)
                busy = c.call(
                    base + "/turns", dict(question="Erkläre RAG.", chat_mode="general"), timeout=30
                )
                record(cycle, "parallel_turn", busy[0], busy[3], dict(detail=busy[1].get("detail")))
                time.sleep(1)
                generating = not pending.done()
                cancel = c.call(base + "/cancel/" + rid, {}, timeout=10)
                first = pending.result(timeout=120)
                persisted = len(c.call(base)[1] or [])
                record(
                    cycle,
                    "cancelled_turn",
                    first[0],
                    first[3],
                    dict(
                        cancel_http=cancel[0],
                        loaded_before_cancel=loaded_at is not None,
                        generating_at_cancel=generating,
                        persisted_turns=persisted,
                    ),
                )
                result.update(
                    cancel=first[0],
                    busy=busy[0],
                    persisted_after_cancel=persisted,
                    generating=generating,
                )
            parent = None
            turns = []
            for q in (
                "Was ist kommunale Wärmeplanung?",
                "Und welche Rolle spielen Kommunen dabei?",
            ):
                payload = dict(question=q, chat_mode="general")
                if parent:
                    payload["parent_turn_id"] = parent
                status, data, _, seconds = c.call(base + "/turns", payload, timeout=120)
                parent = data.get("turn_id") or parent
                record(
                    cycle,
                    "turn",
                    status,
                    seconds,
                    dict(answer_status=data.get("answer_status"), model=data.get("model_version")),
                )
                turns.append((status, data.get("answer_status"), round(seconds, 2)))
            result["turns"] = turns
            result["persisted_turns_final"] = len(c.call(base)[1] or [])
            result["unloaded"] = wait_unloaded()
            cycles.append(result)
            (args.output / "cycles.json").write_text(json.dumps(cycles, indent=2))
    finally:
        time.sleep(2)
        stop.set()
        thread.join(5)
        requests_log.close()

    db = ROOT / "generated/real-workbench-v3/conversations.sqlite"
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    integrity = con.execute("pragma integrity_check").fetchone()[0]
    con.close()
    logs = sorted(
        (p.name, p.stat().st_size) for p in (ROOT / "generated/local-runtime").glob("runtime.log*")
    )

    def peak(key, fn=max):
        values = [s[key] for s in samples if s.get(key) is not None]
        return fn(values) if values else None

    expected = all(
        r["cancel"] == 499
        and r["busy"] == 429
        and r["persisted_after_cancel"] == 0
        and all(t[0] == 200 and t[1] == "GENERAL_ANSWER" for t in r["turns"])
        and r["persisted_turns_final"] == 2
        and r["unloaded"]
        for r in cycles
    )
    summary = dict(
        status=(
            "PASS_DEFINED_TECHNICAL_SCOPE"
            if expected and not stopped and len(cycles) == args.cycles
            else "INCOMPLETE_OR_FAILED"
        ),
        cycles_completed=len(cycles),
        cycles_requested=args.cycles,
        safety_stop=stopped,
        samples=len(samples),
        disk_free_min=peak("disk_free", min),
        disk_free_max=peak("disk_free"),
        swap_used_mib_max=peak("swap_used_mib"),
        swap_total_mib_max=peak("swap_total_mib"),
        swapfiles_max=peak("swapfiles"),
        memory_free_level_min=peak("memory_free_level", min),
        compressed_bytes_max=peak("compressed_bytes"),
        rss_server_max=peak("rss_server"),
        rss_ollama_max=peak("rss_ollama"),
        chat_db_integrity=integrity,
        chat_db_bytes=db.resolve().stat().st_size,
        runtime_logs=logs,
        quality="NOT_EVALUATED",
    )
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
