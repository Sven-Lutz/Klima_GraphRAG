"""Explicit per-login launchd runtime. No KeepAlive, downloads or foreign PID killing."""

import argparse
import fcntl
import http.client
import json
import logging
import logging.handlers
import os
import plistlib
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "generated/local-runtime"
LABEL = "local.klima.graphrag.8828"
DOMAIN = f"gui/{os.getuid()}"
TARGET = f"{DOMAIN}/{LABEL}"


def health():
    conn = http.client.HTTPConnection("127.0.0.1", 8828, timeout=3)
    try:
        conn.request("GET", "/readyz")
        response = conn.getresponse()
        payload = json.loads(response.read(65536))
        identity = STATE / "instance.id"
        return (
            response.status == 200
            and identity.exists()
            and payload.get("runtime_id") == identity.read_text().strip()
        )
    except (OSError, ValueError):
        return False
    finally:
        conn.close()


def ctl(*args):
    return subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True)


def registered():
    return ctl("print", TARGET)


def stop():
    if registered().returncode == 0:
        result = ctl("bootout", TARGET)
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        for _ in range(150):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", 8828)) != 0 and registered().returncode != 0:
                    return
            time.sleep(0.2)
        raise RuntimeError("Stop timed out; inspect status/logs. No foreign process killed.")


START_TIMEOUT_S = 300


def start():
    if registered().returncode == 0:
        if health():
            print("RUNNING (managed): http://127.0.0.1:8828")
            return
        raise RuntimeError(
            "Registered but unhealthy/exited. Inspect logs, then restart explicitly."
        )
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8828)) == 0:
            raise RuntimeError("Port 8828 occupied by unmanaged process; no process was killed.")
    STATE.mkdir(parents=True, exist_ok=True)
    identity = secrets.token_hex(16)
    (STATE / "instance.id").write_text(identity)
    spec = dict(
        Label=LABEL,
        ProgramArguments=[
            str(ROOT / ".venv/bin/python"),
            "-m",
            "scripts.research.local_runtime",
            "worker",
        ],
        WorkingDirectory=str(ROOT),
        RunAtLoad=True,
        KeepAlive=False,
        ExitTimeOut=40,
        ProcessType="Background",
        EnvironmentVariables={
            "PATH": "/opt/homebrew/bin:/usr/bin:/bin",
            "PYTHONUNBUFFERED": "1",
            "KLIMA_RUNTIME_ID": identity,
            # Explicit experiment switches are passed through from the invoking shell only.
            **{
                k: os.environ[k]
                for k in ("KLIMA_EVIDENCE_RERANK", "KLIMA_GENERATION_CLAIM_POLICY", "KLIMA_EVIDENCE_POOL")
                if k in os.environ
            },
        },
    )
    path = STATE / "agent.plist"
    path.write_bytes(plistlib.dumps(spec))
    result = ctl("bootstrap", DOMAIN, str(path))
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    # Measured 2026-11-25: workspace/index/encoder loading took 79 s under memory pressure,
    # longer than the former ~60 s poll window (false "START FAILED"). Wait on a deadline and
    # fail early only when launchd reports that the worker actually exited.
    started = time.monotonic()
    while time.monotonic() - started < START_TIMEOUT_S:
        if health():
            print(
                "RUNNING (managed, HTTP 200): http://127.0.0.1:8828 "
                f"after {time.monotonic() - started:.0f} s"
            )
            return
        if "state = exited" in registered().stdout:
            raise RuntimeError(
                "START FAILED: worker exited; inspect status/logs. No automatic restart."
            )
        time.sleep(0.5)
    raise RuntimeError(
        f"START NOT CONFIRMED within {START_TIMEOUT_S} s; worker still registered. "
        "Check `./klima status` before restarting."
    )


def worker():
    STATE.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("runtime")
    log.setLevel(logging.INFO)
    handler = logging.handlers.RotatingFileHandler(
        STATE / "runtime.log", maxBytes=1024 * 1024, backupCount=3
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    with (STATE / "worker.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        child = subprocess.Popen(
            [
                str(ROOT / ".venv/bin/python"),
                "-u",
                "-m",
                "scripts.research.start_v3",
                "--config",
                active_config(),
                *state_directory_args(),
            ],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        def terminate(_sig, _frame):
            if child.poll() is None:
                child.terminate()

        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGINT, terminate)
        log.info("START supervisor=%s launcher=%s", os.getpid(), child.pid)
        try:
            # Bound every record too: a provider cannot emit an unbounded log line.
            while chunk := child.stdout.readline(8192):
                log.info("%s", chunk.rstrip())
            code = child.wait()
            log.info("EXIT launcher=%s code=%s; explicit restart required", child.pid, code)
            return 128 - code if code < 0 else code
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=35)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


DEFAULT_CONFIG = "generated/local-workbench-v3-evaluation.json"
POINTER = STATE / "active-config.json"


def active_config():
    """Explicit snapshot pointer; absent pointer = the frozen default configuration."""
    if POINTER.exists():
        return json.loads(POINTER.read_text())["config"]
    return DEFAULT_CONFIG


def state_directory_args():
    """A snapshot-bound state directory (chats, review stores) declared by the config."""
    config = json.loads((ROOT / active_config()).read_text())
    directory = config.get("state_directory")
    return ["--directory", directory] if directory else []


def use(target):
    """Point the runtime at another workbench config (new snapshot) or back to default."""
    if target == "default":
        if POINTER.exists():
            POINTER.unlink()  # rollback = remove pointer; the default config was never changed
        print("ACTIVE CONFIG: default", DEFAULT_CONFIG)
        return
    config = json.loads((ROOT / target).read_text())
    for key in ("workspace", "terms_index", "semantic_index"):
        if not Path(config[key]).exists():
            raise RuntimeError(f"{key} missing: {config[key]}")
    workspace = json.loads(Path(config["workspace"]).read_text())
    previous = active_config()
    POINTER.write_text(
        json.dumps(
            dict(
                config=target,
                snapshot_id=workspace["snapshot_id"],
                previous=previous,
                at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            ),
            indent=2,
        )
    )
    print("ACTIVE CONFIG:", target, workspace["snapshot_id"], "(previous:", previous + ")")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["start", "stop", "restart", "status", "logs", "worker", "use"]
    )
    parser.add_argument("target", nargs="?")
    args = parser.parse_args()
    if args.action == "worker":
        return worker()
    if args.action == "use":
        STATE.mkdir(parents=True, exist_ok=True)
        use(args.target or "default")
        print("Takes effect on the next explicit start/restart.")
        return 0
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "control.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action in {"stop", "restart"}:
            stop()
            if args.action == "stop":
                print("STOPPED managed runtime; unmanaged processes untouched")
        if args.action in {"start", "restart"}:
            start()
        if args.action == "status":
            info = registered()
            print("MANAGED" if info.returncode == 0 else "NOT MANAGED")
            for line in info.stdout.splitlines():
                if re.match(r"\s*(state|pid|last exit code|runs) =", line):
                    print(line.strip())
            free = shutil.disk_usage(ROOT).free
            print(f"Disk free: {free / 1024**3:.2f} GiB; reserve + chat budget: 15.0625 GiB")
            print(f"Logs: {STATE / 'runtime.log'} (4 x 1 MiB maximum)")
            print(f"Config: {active_config()}")
            ok = health()
            print("READINESS HTTP 200" if ok else "NOT READY: curl /readyz and inspect logs")
            return 0 if ok and info.returncode == 0 else 1
        if args.action == "logs":
            path = STATE / "runtime.log"
            print(path.read_text()[-16000:] if path.exists() else "No runtime log yet")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
