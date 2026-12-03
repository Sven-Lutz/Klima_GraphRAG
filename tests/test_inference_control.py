"""Exercise termination and reaping using real owned transport subprocesses."""

import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from crawler.core.answer_generation import GenerationInput, GenerationParameters
from crawler.web import inference_control as control


def test_cancel_reaps_owned_transport_without_waiting_for_model(monkeypatch):
    real_popen = subprocess.Popen
    children = []

    def sleeping(*args, **kwargs):
        child = real_popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(control.subprocess, "Popen", sleeping)
    event = threading.Event()
    token = control.ACTIVE.set(event)
    timer = threading.Timer(0.2, event.set)
    timer.start()
    provider = control.ProcessProvider(SimpleNamespace(), {"kind": "unused"})
    request = GenerationInput(
        "", "test", "", (), "test", "test", GenerationParameters(timeout_seconds=20)
    )
    start = time.monotonic()
    try:
        with pytest.raises(control.InferenceCancelled):
            provider.generate(request)
    finally:
        control.ACTIVE.reset(token)
        timer.join()
    assert time.monotonic() - start < 3
    assert len(children) == 1 and children[0].poll() is not None


def test_cancel_checkpoint_prevents_persistence():
    event = threading.Event()
    event.set()
    token = control.ACTIVE.set(event)
    try:
        with pytest.raises(control.InferenceCancelled):
            control.checkpoint()
    finally:
        control.ACTIVE.reset(token)


def test_deadline_reaps_transport_and_next_request_is_possible(monkeypatch):
    real_popen = subprocess.Popen
    children = []

    def sleeping(*args, **kwargs):
        child = real_popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(control.subprocess, "Popen", sleeping)
    token = control.ACTIVE.set(threading.Event())
    provider = control.ProcessProvider(SimpleNamespace(), {"kind": "unused"})
    request = GenerationInput(
        "", "test", "", (), "test", "test", GenerationParameters(timeout_seconds=0.15)
    )
    try:
        for _ in range(2):
            with pytest.raises(TimeoutError):
                provider.generate(request)
    finally:
        control.ACTIVE.reset(token)
    assert len(children) == 2 and all(child.poll() is not None for child in children)


@pytest.mark.parametrize("digest,available", [("bound", True), ("foreign", False), (None, False)])
def test_readiness_rejects_dead_or_foreign_model_inventory(monkeypatch, digest, available):
    import http.client
    import json

    from crawler.web.local_chat_provider import LocalChatProvider

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args):
            if digest is None:
                raise ConnectionRefusedError("Synthetic dead backend")

        def getresponse(self):
            return SimpleNamespace(
                status=200,
                read=lambda bound: json.dumps(
                    {"models": [{"name": "model", "digest": digest}]}
                ).encode(),
            )

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    provider = LocalChatProvider(
        dict(endpoint="http://127.0.0.1:11435", model="model", digest="bound")
    )
    profile = dict(provider=control.isolate(provider), metadata=dict(model="model", digest="bound"))
    assert control.inventory_readiness([profile]) is available
