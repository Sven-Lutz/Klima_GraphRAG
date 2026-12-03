"""Regression for observed launchd transitional states; never control real user jobs."""

from types import SimpleNamespace

from scripts.research import local_runtime as runtime


def result(code=0, text=""):
    return SimpleNamespace(returncode=code, stdout=text, stderr="")


def test_start_waits_through_launchd_intermediate_state(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "STATE", tmp_path)
    states = iter(
        [result(1), result(text="state = spawn scheduled\nlast exit code = (never exited)")]
    )
    monkeypatch.setattr(runtime, "registered", lambda: next(states))
    monkeypatch.setattr(runtime, "ctl", lambda *args: result())
    healthy = iter([False, True])
    monkeypatch.setattr(runtime, "health", lambda: next(healthy))
    sleeps = []
    monkeypatch.setattr(runtime.time, "sleep", sleeps.append)

    class Probe:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def connect_ex(self, address):
            return 61

    monkeypatch.setattr(runtime.socket, "socket", Probe)
    runtime.start()
    assert sleeps == [0.5]


def test_stop_waits_for_job_removal_after_port_closes(monkeypatch):
    states = iter([result(), result(), result(1)])
    monkeypatch.setattr(runtime, "registered", lambda: next(states))
    monkeypatch.setattr(runtime, "ctl", lambda *args: result())
    sleeps = []
    monkeypatch.setattr(runtime.time, "sleep", sleeps.append)

    class Probe:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def connect_ex(self, address):
            return 61

    monkeypatch.setattr(runtime.socket, "socket", Probe)
    runtime.stop()
    assert sleeps == [0.2]


def test_start_keeps_waiting_beyond_sixty_seconds_while_worker_runs(monkeypatch, tmp_path):
    # 2026-11-25: startup took 79 s under memory pressure; the old ~60 s window reported a
    # false START FAILED although the worker became ready.
    monkeypatch.setattr(runtime, "STATE", tmp_path)
    running = result(text="state = running")
    states = iter([result(1)] + [running] * 200)
    monkeypatch.setattr(runtime, "registered", lambda: next(states))
    monkeypatch.setattr(runtime, "ctl", lambda *args: result())
    clock = {"t": 0.0}
    monkeypatch.setattr(runtime.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(runtime.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    monkeypatch.setattr(runtime, "health", lambda: clock["t"] >= 80)

    class Probe:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def connect_ex(self, address):
            return 61

    monkeypatch.setattr(runtime.socket, "socket", Probe)
    runtime.start()
    assert clock["t"] >= 80
