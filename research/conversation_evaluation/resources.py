"""Optional sampled RSS of this harness and local Ollama tree; not physical GPU memory."""

import os
import subprocess
import threading


def tree_rss(rows, roots):
    descendants = set(roots)
    while True:
        following = descendants | {pid for pid, parent, _ in rows if parent in descendants}
        if following == descendants:
            break
        descendants = following
    return sum(rss * 1024 for pid, _, rss in rows if pid in descendants)


class MemorySampler:
    def __init__(self):
        self.roots = {os.getpid()}
        self.peak = None
        self.samples = 0
        self.failed = False
        self.ollama_detected = False
        self.stop = threading.Event()
        self.thread = None

    def start(self):
        try:
            query = subprocess.run(
                ["lsof", "-tiTCP:11434", "-sTCP:LISTEN"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            model_roots = {int(x) for x in query.stdout.split() if x.isdigit()}
            self.ollama_detected = bool(model_roots)
            self.roots.update(model_roots)
            if not self.ollama_detected:
                self.failed = True
        except (OSError, subprocess.TimeoutExpired):
            self.failed = True
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def _sample(self):
        while not self.stop.is_set():
            try:
                result = subprocess.run(
                    ["ps", "-axo", "pid=,ppid=,rss="],
                    capture_output=True,
                    text=True,
                    timeout=2,
                    check=True,
                )
                rows = [
                    tuple(map(int, line.split()))
                    for line in result.stdout.splitlines()
                    if len(line.split()) == 3
                ]
                value = tree_rss(rows, self.roots)
                self.peak = max(self.peak or 0, value)
                self.samples += 1
            except (OSError, ValueError, subprocess.SubprocessError):
                self.failed = True
            self.stop.wait(0.2)

    def finish(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=3)
        return dict(
            sampled_peak_sum_rss_bytes=self.peak,
            samples=self.samples,
            incomplete=self.failed or self.samples == 0,
            ollama_process_detected=self.ollama_detected,
            sampling_interval_seconds=0.2,
            scope="HARNESS_AND_LOCAL_OLLAMA_PROCESS_TREES_SUM_RSS",
            limitations="Sampled only; shared pages may double count; excludes Metal accounting",
        )
