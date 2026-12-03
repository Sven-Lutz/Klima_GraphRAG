"""Start the existing owner-local V3 composition; never download/rebuild or alter inputs."""

import argparse
import fcntl
import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path

from research.bavaria.workspace.core import write_guard


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("generated/local-workbench-v3.json"))
    parser.add_argument(
        "--answer-config",
        type=Path,
        default=None,
        help="defaults to the workbench config's answer_config, else v3-qualification-07",
    )
    parser.add_argument("--models", type=Path, default=Path("generated/v3-models"))
    parser.add_argument("--directory", type=Path, default=Path("generated/real-workbench-v3"))
    parser.add_argument("--port", type=int, default=8828)
    args = parser.parse_args()
    if args.answer_config is None:
        import json as _json

        configured = (
            _json.loads(args.config.read_text()).get("answer_config")
            if args.config.exists()
            else None
        )
        args.answer_config = Path(configured or "generated/v3-qualification-07/answer-config.json")
    for path in [args.config, args.answer_config, args.models]:
        if not path.exists():
            parser.error(
                f"Existing local artifact missing: {path}. See docs/product/CONVERSATIONAL_V3.md"
            )
    write_guard(args.directory, 64 * 1024**2)
    # A kernel lock survives stale PID files and is released even after SIGKILL.
    lock = (args.directory / f"runtime-{args.port}.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        parser.error("This runtime is already starting/running")
    with socket.socket() as probe:
        # Same semantics as the server's own bind (uvicorn sets SO_REUSEADDR): TIME_WAIT
        # remnants of a just-stopped server do not block, an active listener still does.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError as exc:
            parser.error(f"Cannot bind port {args.port}: {exc}; no process killed")

    def shutdown(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    server = None
    ollama = None
    general_worker = None
    try:
        with socket.socket() as probe:
            available = probe.connect_ex(("127.0.0.1", 11434)) == 0
        if not available:
            env = {
                **os.environ,
                "OLLAMA_MODELS": str(args.models.resolve()),
                "OLLAMA_HOST": "127.0.0.1:11434",
                "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_MAX_QUEUE": "2",
                "OLLAMA_KEEP_ALIVE": "0",
                "OLLAMA_NOPRUNE": "1",
            }
            ollama = subprocess.Popen(["ollama", "serve"], env=env)
            print(f"Owned baseline worker pid={ollama.pid} port=11434", flush=True)
            for _ in range(50):
                if ollama.poll() is not None:
                    raise RuntimeError("Local Ollama failed to start")
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", 11434)) == 0:
                        break
                time.sleep(0.1)
            else:
                raise RuntimeError("Local Ollama startup timed out")
        local_config = json.loads(args.config.read_text())
        if local_config.get("general_model"):
            from crawler.web.local_chat_provider import load_general

            general_path = Path(local_config["general_model"])
            general_config = json.loads(general_path.read_text())
            provider = load_general(general_path)["provider"]
            with socket.socket() as probe:
                general_available = probe.connect_ex((provider.host, provider.port)) == 0
            if not general_available:
                models = Path(general_config["models_directory"]).resolve(strict=True)
                if not (models / "manifests").is_dir():
                    raise ValueError("Existing isolated general model store required")
                env = {
                    **os.environ,
                    "OLLAMA_MODELS": str(models),
                    "OLLAMA_HOST": f"127.0.0.1:{provider.port}",
                    "OLLAMA_NUM_PARALLEL": "1",
                    "OLLAMA_MAX_LOADED_MODELS": "1",
                    "OLLAMA_MAX_QUEUE": "2",
                    "OLLAMA_KEEP_ALIVE": "0",
                    "OLLAMA_NOPRUNE": "1",
                }
                general_worker = subprocess.Popen(["ollama", "serve"], env=env)
                print(
                    f"Owned general worker pid={general_worker.pid} port={provider.port}",
                    flush=True,
                )
                for _ in range(50):
                    if general_worker.poll() is not None:
                        raise RuntimeError("General local worker failed to start")
                    with socket.socket() as probe:
                        if probe.connect_ex((provider.host, provider.port)) == 0:
                            break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("General local worker startup timed out")
        print(
            f"Open http://127.0.0.1:{args.port} — local research, no human validation", flush=True
        )
        server = subprocess.Popen(
            [
                str(Path(".venv/bin/python")),
                "-m",
                "crawler.web",
                "--local-config",
                str(args.config),
                "--answer-config",
                str(args.answer_config),
                "--directory",
                str(args.directory),
                "--port",
                str(args.port),
            ],
        )
        code = server.wait()
        print(f"Webserver exited: returncode={code}", flush=True)
        raise SystemExit(128 - code if code < 0 else code)
    finally:
        # Only terminate handles created by this launcher, never port/PID lookups.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=25)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        if general_worker is not None:
            general_worker.terminate()
            try:
                general_worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                general_worker.kill()
                general_worker.wait()
        if ollama is not None:
            ollama.terminate()
            try:
                ollama.wait(timeout=10)
            except subprocess.TimeoutExpired:
                ollama.kill()
                ollama.wait()


if __name__ == "__main__":
    main()
