"""Remove only a new successful harness's private temporary store, never experiment evidence."""

import json
import shutil
from pathlib import Path

from .protocol import digest


def release_temporary_store(output, capability):
    output = Path(output).resolve(strict=True)
    temporary = output / "sessions"
    marker = temporary / ".ephemeral-harness.json"
    if temporary.is_symlink() or temporary.resolve().parent != output:
        raise ValueError("Exact owned temporary store required")
    if json.loads(marker.read_text()) != {
        "capability": capability,
        "use": "IN_PROCESS_HARNESS_ONLY",
    }:
        raise ValueError("Current-run temporary capability mismatch")
    report = json.loads((output / "summary.json").read_text())
    rows = (output / "results.jsonl").read_text()
    if digest(rows) != report["results_sha256"] or len(rows.splitlines()) != report["attempts"]:
        raise ValueError("Persist all exact result evidence before releasing temporary state")
    if any((temporary / "human-proposals").glob("*/*.json")):
        raise ValueError("Human proposals are never temporary harness state")
    shutil.rmtree(temporary)
    return "REMOVED_NEW_IN_PROCESS_STORE_AFTER_BOUND_RESULTS; FAILED_RUNS_RETAINED"
