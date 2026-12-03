"""Research verbs of ./klima (runtime verbs stay in scripts.research.local_runtime).

Every verb prints one compact JSON summary; detailed logs stay in the referenced files.

  ./klima doctor                 host, runtime, ledgers, running jobs (read-only)
  ./klima waves <name> ...       resumable adaptive acquisition (ledger-locked)
  ./klima wave-status            per-wave outcome counts
  ./klima qualify <out-dir>      architecture qualification on the running service
  ./klima arch <qs.json> <label> <out-dir> [arms]   paired architecture run (extractive)
  ./klima reports <run-dir> <out-dir>              per-architecture reports
  ./klima topic-eval             deterministic follow-up topic-state evaluation
  ./klima reviewer add <pseudonym> [reviewer|adjudicator]   local pseudonymous review profile
  ./klima reviewer list
  ./klima integrate <snapshot-name> <base-config.json> <new-config.json>
                                  after build_snapshot: derived artefacts, config, topic graph,
                                  10-topic coverage (each step skipped if its output exists)
  ./klima requalify <config.json>   re-run both bounded model qualifications after a generator
                                  code change; writes new immutable dirs and updates the config
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = Path.home() / "Library/Application Support/KlimaGraphRAG"
LEDGERS = APP / "data/ledgers"
PY = str(ROOT / ".venv/bin/python")


def emit(**summary):
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def held_lock(lock):
    """PID of a job that currently holds the flock; a leftover lock file is not a lock."""
    import fcntl

    if not lock.exists():
        return None
    with open(lock) as h:
        try:
            fcntl.flock(h, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return lock.read_text().strip() or "unknown"
        fcntl.flock(h, fcntl.LOCK_UN)
    return None


def wave_status():
    out = {}
    for d in sorted(LEDGERS.glob("adaptive-wave*")):
        db = d / "acquisition.sqlite"
        if not db.exists():
            continue
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            out[d.name] = dict(
                c.execute("SELECT status, count(*) FROM municipalities GROUP BY status")
            )
        out[d.name]["_locked_by_pid"] = held_lock(Path(str(db) + ".job.lock"))
    return out


def doctor():
    disk = shutil.disk_usage(Path.home())
    swap = subprocess.run(
        ["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True
    ).stdout.strip()
    try:
        with urllib.request.urlopen("http://127.0.0.1:8828/readyz", timeout=3) as r:
            ready = json.load(r)
        runtime = dict(
            status=ready.get("status"),
            inference=ready.get("inference_readiness"),
            models=ready.get("model_state"),
        )
    except Exception as exc:  # stopped or unhealthy runtime is a normal doctor outcome
        runtime = dict(status="DOWN", error=type(exc).__name__)
    jobs = subprocess.run(
        ["pgrep", "-fl", "adaptive_acquisition|architecture_|e2e_suite"],
        capture_output=True,
        text=True,
    ).stdout.split("\n")
    git = subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True
    ).stdout.splitlines()
    head = subprocess.run(
        ["git", "-C", str(ROOT), "log", "--oneline", "-1"], capture_output=True, text=True
    ).stdout.strip()
    emit(
        operation="doctor",
        at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        head=head,
        dirty_files=len(git),
        disk_free_gib=round(disk.free / 1024**3, 1),
        swap=swap,
        runtime=runtime,
        jobs=sorted(
            {
                f"{j.split()[0]} {m.group(1)}"
                for j in jobs
                if (m := re.search(r"-m (\S+)", j)) and "zsh" not in j and "caffeinate" not in j
            }
        ),
        waves=wave_status(),
    )


def protocol_dir():
    config = json.loads((ROOT / "generated/local-workbench-reparse-20261125.json").read_text())
    return Path(config["state_directory"]) / "review" / "independent"


def reviewer(args):
    """Pseudonymous local profiles; passphrase shown once; the pseudonym is the only identity."""
    import secrets

    from crawler.web.review_protocol import ReviewProtocol

    directory = protocol_dir()
    if not (directory / "protocol.sqlite").exists():
        raise SystemExit("Review store not initialised; start the runtime once (./klima start)")
    with sqlite3.connect(f"file:{directory / 'protocol.sqlite'}?mode=ro", uri=True) as c:
        snapshot = json.loads(
            c.execute("SELECT value FROM metadata WHERE key='config'").fetchone()[0]
        )["selection"]["snapshot"]
    proto = ReviewProtocol(directory, snapshot)
    if args[:1] == ["list"]:
        with proto.store.conn() as c:
            rows = [
                dict(r)
                for r in c.execute(
                    "SELECT username, role, active FROM protocol_accounts ORDER BY username"
                )
            ]
        return emit(operation="reviewer-list", accounts=rows)
    if args[:1] != ["add"] or len(args) < 2:
        raise SystemExit("usage: ./klima reviewer add <pseudonym> [reviewer|adjudicator]")
    name, role = args[1], (args[2] if len(args) > 2 else "reviewer")
    passphrase = "-".join(secrets.token_urlsafe(4) for _ in range(4))
    proto.create_account("owner", name, passphrase, identity="pseudonym:" + name, role=role)
    emit(
        operation="reviewer-add",
        pseudonym=name,
        role=role,
        passphrase=passphrase,
        login="http://127.0.0.1:8828/studio",
        note="Passphrase is shown once and not stored in plain text. One person per profile.",
    )


def _next_dir(prefix):
    n = max(
        [
            int(p.name.rsplit("-", 1)[1])
            for p in (ROOT / "generated").glob(prefix + "-[0-9]*")
            if p.name.rsplit("-", 1)[1].isdigit()
        ]
        or [0]
    )
    return ROOT / "generated" / f"{prefix}-{n + 1:02d}"


def requalify(args):
    """Bounded technical requalification (0.6B answer + 4B assistant). Never semantic quality."""
    import hashlib
    import socket

    if not args:
        raise SystemExit("usage: ./klima requalify <workbench-config.json>")
    config_path = ROOT / args[0]
    config = json.loads(config_path.read_text())
    general = json.loads((ROOT / config["general_model"]).read_text())
    stores = [
        (11434, (ROOT / "generated/v3-models").resolve()),
        (11435, Path(general["models_directory"]).resolve()),
    ]
    owned = []
    try:
        for port, models in stores:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise SystemExit(f"Port {port} in use; stop the runtime first (./klima stop)")
            env = {
                **os.environ,
                "OLLAMA_MODELS": str(models),
                "OLLAMA_HOST": f"127.0.0.1:{port}",
                "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_KEEP_ALIVE": "0",
                "OLLAMA_NOPRUNE": "1",
            }
            log = (ROOT / "generated" / f"ollama-requalify-{port}.log").open("a")
            owned.append(subprocess.Popen(["ollama", "serve"], env=env, stdout=log, stderr=log))
        for _ in range(60):
            if all(socket.socket().connect_ex(("127.0.0.1", p)) == 0 for p, _ in stores):
                break
            time.sleep(1)
        answer_dir = _next_dir("v3-qualification")
        subprocess.run(
            [
                PY,
                "-m",
                "scripts.qa.qualify_v3_model",
                "--models",
                str(ROOT / "generated/v3-models"),
                "--output",
                str(answer_dir),
            ],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        assistant_dir = _next_dir("master-4b-research-qualification")
        subprocess.run(
            [
                PY,
                "-m",
                "scripts.qa.qualify_recovery_model",
                "--config",
                str(ROOT / config["general_model"]),
                "--output",
                str(assistant_dir),
                "--new-prompt",
            ],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
    finally:
        for proc in owned:
            proc.terminate()
            proc.wait(timeout=30)
    answer = json.loads((answer_dir / "qualification.json").read_text())
    q_path = assistant_dir / "qualification.json"
    assistant = json.loads(q_path.read_text())
    config["answer_config"] = str((answer_dir / "answer-config.json").relative_to(ROOT))
    config["assistant_research_qualification"] = dict(
        path=str(q_path), sha256=hashlib.sha256(q_path.read_bytes()).hexdigest()
    )
    config_path.write_text(json.dumps(config, indent=1, ensure_ascii=False))
    emit(
        operation="requalify",
        answer_dir=str(answer_dir),
        answer_accepted=answer["accepted"],
        assistant_dir=str(assistant_dir),
        assistant_accepted=assistant.get("accepted"),
        config=str(config_path),
        scope="TECHNICAL_MECHANICAL_ONLY",
        next="./klima use " + args[0] + " && ./klima start",
    )


def integrate(args):
    """Deterministic post-snapshot chain; idempotent per step; one JSON summary."""
    import hashlib

    if len(args) != 3:
        raise SystemExit("usage: ./klima integrate <snapshot-name> <base-config> <new-config>")
    name, base_cfg, new_cfg = args
    manifest = APP / "config" / f"workspace-{name}.json"
    indexes = APP / "data" / f"indexes-{name}"
    if not (indexes / "semantic-v1").exists():
        raise SystemExit(f"Snapshot index incomplete: {indexes}")
    snapshot = json.loads(manifest.read_text())["snapshot_id"]
    short = snapshot.split(":")[1][:8]
    steps = {}
    coverage = APP / "data/coverage" / f"matrix-{short}.json"
    if not coverage.exists():
        subprocess.run(
            [PY, "-m", "scripts.research.publish_derived", "--app-root", str(APP), "--name", name],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        steps["derived"] = "BUILT"
    else:
        steps["derived"] = "EXISTS"
    graph = APP / "data/graph-candidates" / f"topic-graph-{short}.sqlite"
    graph_summary = ROOT / "generated" / f"graph-summary-{short}.json"
    if not graph.exists():
        subprocess.run(
            [
                PY,
                "-m",
                "scripts.research.graph_candidates_corpus",
                "--manifest",
                str(manifest),
                "--name",
                f"topic-graph-{short}",
                "--summary",
                str(graph_summary),
            ],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        steps["graph"] = "BUILT"
    else:
        steps["graph"] = "EXISTS"
    config = json.loads((ROOT / base_cfg).read_text())
    roots = [
        str(r)
        for r in json.loads((manifest.with_suffix(".PROVENANCE.json")).read_text()).get(
            "original_roots_added", []
        )
    ]
    state = APP / "state" / name
    state.mkdir(parents=True, exist_ok=True)  # explicit, named after the snapshot
    config.update(
        workspace=str(manifest),
        terms_index=str(indexes / "terms-v1.sqlite"),
        semantic_index=str(indexes / "semantic-v1"),
        state_directory=str(state),
        graph_store=str(graph),
        graph_backend="native",
        graph_store_sha256=hashlib.sha256(graph.read_bytes()).hexdigest(),
        original_roots=list(dict.fromkeys([*config.get("original_roots", []), *roots])),
        snapshot_note=f"{name} ({short}); parent config {base_cfg}",
    )
    (ROOT / new_cfg).write_text(json.dumps(config, indent=1, ensure_ascii=False))
    topic_dir = ROOT / "generated" / f"topic-coverage-{short}"
    if not topic_dir.exists():
        subprocess.run(
            [
                PY,
                "-m",
                "research.bavaria.topic_coverage",
                "--manifest",
                str(manifest),
                "--coverage-matrix",
                str(coverage),
                "--registry-db",
                str(LEDGERS / "acquisition.sqlite"),
                "--out-dir",
                str(topic_dir),
            ],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        steps["topic_coverage"] = "BUILT"
    else:
        steps["topic_coverage"] = "EXISTS"
    emit(
        operation="integrate",
        snapshot=snapshot,
        steps=steps,
        config=new_cfg,
        graph=str(graph),
        topic_coverage=str(topic_dir),
        next=f"./klima use {new_cfg} && ./klima start",
    )


def main(argv):
    verb, args = (argv[0], argv[1:]) if argv else ("doctor", [])
    if verb == "doctor":
        return doctor()
    if verb == "integrate":
        return integrate(args)
    if verb == "requalify":
        return requalify(args)
    if verb == "reviewer":
        return reviewer(args)
    if verb == "wave-status":
        return emit(operation="wave-status", waves=wave_status())
    if verb == "waves":
        return os.execv(
            "/bin/bash", ["bash", str(ROOT / "scripts/ops/run_adaptive_waves.sh"), *args]
        )
    modules = {
        "qualify": [
            "-m",
            "scripts.research.architecture_qualification",
            "--relations",
            str(LEDGERS / "completion/relations02/evidence.sqlite"),
            "--candidates",
            str(APP / "data/graph-candidates/pilot-03.sqlite"),
            "--registry-db",
            str(LEDGERS / "acquisition.sqlite"),
            "--output",
        ],
        "reports": ["-m", "scripts.research.architecture_reports", "--run"],
        "topic-eval": ["-m", "scripts.research.topic_state_eval"],
    }
    if verb == "arch":
        qs, label, out, *arms = args
        cmd = [
            "-m",
            "scripts.research.architecture_experiment",
            "--questions",
            qs,
            "--question-set-label",
            label,
            "--output",
            out,
            "--answer-mode",
            "extractive",
        ]
        if arms:
            cmd += ["--arms", arms[0]]
        return os.execv(PY, [PY, *cmd])
    if verb == "reports" and len(args) == 2:
        return os.execv(PY, [PY, *modules["reports"], args[0], "--output", args[1]])
    if verb in modules:
        return os.execv(PY, [PY, *modules[verb], *args])
    print(__doc__)
    sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
