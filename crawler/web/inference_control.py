"""Owned per-inference process boundary; cancellation closes only its provider connection.

Weights remain in the existing Ollama worker. The short-lived transport process
is reaped on every path; frozen providers/prompts and qualification inputs stay intact.
"""

import json
import logging
import subprocess
import sys
import time
from contextvars import ContextVar
from dataclasses import asdict

from crawler.core.answer_generation import ProviderResponse, ProviderUnavailableError

ACTIVE = ContextVar("klima_inference_cancel", default=None)
# Monotonic time by which the enclosing HTTP request must have produced its answer. Generation
# ends early enough that the turn can still fall back to verbatim evidence instead of a 504.
REQUEST_DEADLINE = ContextVar("klima_request_deadline", default=None)
DEADLINE_RESERVE_S = 3.0


def generation_deadline(timeout_seconds, now=None):
    """Earliest of the provider budget (capped at 40 s) and the request deadline minus reserve."""
    now = time.monotonic() if now is None else now
    deadline = now + min(timeout_seconds, 40)
    request_deadline = REQUEST_DEADLINE.get()
    if request_deadline is not None:
        deadline = min(deadline, request_deadline - DEADLINE_RESERVE_S)
    return deadline


class ContextBudgetExceeded(ValueError):  # noqa: N818 - domain term, not a crash
    """The assembled request exceeds the provider's fixed budget; nothing was sent."""


def fits_budget(provider, request):
    """Mirror of LocalChatProvider's unchanged 2048-byte guard (qualified file, hash-bound).

    Checked before the isolated child starts so an oversized request is a typed, recoverable
    condition. tests/test_inference_budget.py asserts both checks agree.
    """
    from crawler.web.local_chat_provider import LocalChatProvider

    if not isinstance(provider, LocalChatProvider):
        return True
    size = len(
        (request.system_instructions + request.user_question + request.evidence_context).encode()
    )
    return size + request.parameters.max_output_tokens <= 2048


def is_budget_refusal(exc):
    """Any provider/budget guard refusing an oversized request before generation."""
    message = str(exc).casefold()
    return isinstance(exc, ContextBudgetExceeded) or (
        isinstance(exc, ValueError)
        and ("context budget exceeded" in message or "fits generation budget" in message)
    )


class InferenceCancelled(BaseException):
    """Not swallowed by provider fallback handlers; cancelled turns are never saved."""


def checkpoint():
    event = ACTIVE.get()
    if event is not None and event.is_set():
        raise InferenceCancelled()


class ProcessProvider:
    def __init__(self, provider, specification):
        self.provider, self.specification = provider, specification
        self.metrics = {}

    def __getattr__(self, key):
        return getattr(self.provider, key)

    def generate(self, request):
        checkpoint()
        if not fits_budget(self.provider, request):
            raise ContextBudgetExceeded("Evidence context exceeds the fixed model budget")
        if ACTIVE.get() is None:
            return self.provider.generate(request)
        payload = json.dumps(dict(provider=self.specification, request=asdict(request)))
        if len(payload.encode()) > 128 * 1024:
            raise ValueError("Bounded inference input required")
        child = subprocess.Popen(
            [sys.executable, "-m", "crawler.web.inference_control"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        errors = ""
        deadline = generation_deadline(request.parameters.timeout_seconds)
        if deadline <= time.monotonic():
            raise TimeoutError("Request deadline leaves no generation time; nothing was sent")
        first = True
        try:
            while True:
                checkpoint()
                if time.monotonic() >= deadline:
                    raise TimeoutError("Inference deadline; owned transport cancelled")
                try:
                    output, errors = child.communicate(payload if first else None, timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    first = False
            checkpoint()
            if child.returncode or len(output.encode()) > 128 * 1024:
                # Bounded diagnostic excerpt; never shown to users, only logged.
                tail = (errors or "").strip().splitlines()[-1:] or ["<no stderr>"]
                logging.getLogger(__name__).warning(
                    "Isolated provider exit=%s stderr_tail=%s", child.returncode, tail[0][:300]
                )
                raise ProviderUnavailableError("Isolated local provider failed")
            data = json.loads(output)
            self.metrics = {**data["metrics"], "transport": "owned_cancellable_process"}
            return ProviderResponse(**data["response"])
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            if child.returncode:
                logging.getLogger(__name__).warning(
                    "Inference transport ended pid=%s returncode=%s cancelled=%s",
                    child.pid,
                    child.returncode,
                    ACTIVE.get().is_set(),
                )
            for pipe in (child.stdin, child.stdout):
                pipe.close()


def isolate(provider):
    from crawler.web.assistant_research_prompt import ResearchPromptProvider
    from crawler.web.conversation_provider import QualifiedLocalProvider
    from crawler.web.local_chat_provider import LocalChatProvider

    if isinstance(provider, ProcessProvider):
        return provider
    if isinstance(provider, ResearchPromptProvider):
        provider.provider = isolate(provider.provider)
        return provider
    if isinstance(provider, LocalChatProvider):
        return ProcessProvider(
            provider, dict(kind="local", config=provider.config, schema=provider.output_schema)
        )
    if isinstance(provider, QualifiedLocalProvider):
        return ProcessProvider(
            provider, dict(kind="qualified", model=provider.model, digest=provider.digest)
        )
    return provider


def worker():
    from crawler.core.answer_generation import GenerationInput, GenerationParameters
    from crawler.web.conversation_provider import QualifiedLocalProvider
    from crawler.web.local_chat_provider import LocalChatProvider

    payload = sys.stdin.read(128 * 1024 + 1)
    if len(payload.encode()) > 128 * 1024:
        raise ValueError("Bounded worker input required")
    data = json.loads(payload)
    spec = data["provider"]
    provider = (
        LocalChatProvider(spec["config"], spec["schema"])
        if spec["kind"] == "local"
        else QualifiedLocalProvider(spec["model"], spec["digest"])
    )
    request = data["request"]
    request["parameters"] = GenerationParameters(**request["parameters"])
    request["allowed_citation_labels"] = tuple(request["allowed_citation_labels"])
    response = provider.generate(GenerationInput(**request))
    print(json.dumps(dict(response=asdict(response), metrics=getattr(provider, "metrics", {}))))


if __name__ == "__main__":
    worker()


def inventory_readiness(profiles):
    """Probe exact configured local model identities without loading weights or inferring."""
    import http.client

    seen = set()
    for profile in profiles:
        if not profile or "provider" not in profile:
            continue
        provider = profile["provider"]
        while hasattr(provider, "provider"):
            provider = provider.provider
        from crawler.web.conversation_provider import QualifiedLocalProvider
        from crawler.web.local_chat_provider import LocalChatProvider

        if isinstance(provider, LocalChatProvider):
            host, port = provider.host, provider.port
        elif isinstance(provider, QualifiedLocalProvider):
            host, port = "127.0.0.1", 11434
        else:
            continue
        model, digest = profile["metadata"].get("model"), profile["metadata"].get("digest")
        key = (host, port, model, digest)
        if key in seen:
            continue
        seen.add(key)
        conn = http.client.HTTPConnection(host, port, timeout=1)
        try:
            conn.request("GET", "/api/tags")
            response = conn.getresponse()
            raw = response.read(65537)
            if response.status != 200 or len(raw) > 65536:
                return False
            if not any(
                item.get("name") == model and item.get("digest") == digest
                for item in json.loads(raw).get("models", [])
            ):
                return False
        except (OSError, ValueError):
            return False
        finally:
            conn.close()
    return True


def loaded_model_state(profiles):
    """Read-only /api/ps snapshot per configured local generator; never loads weights.

    Returns a list of {model, port, loaded} or None per entry when the backend is
    unreachable. "loaded" means resident weights only, not a verified generation.
    """
    import http.client

    from crawler.web.conversation_provider import QualifiedLocalProvider
    from crawler.web.local_chat_provider import LocalChatProvider

    seen, out = set(), []
    for profile in profiles:
        if not profile or "provider" not in profile:
            continue
        provider = profile["provider"]
        while hasattr(provider, "provider"):
            provider = provider.provider
        if isinstance(provider, LocalChatProvider):
            host, port = provider.host, provider.port
        elif isinstance(provider, QualifiedLocalProvider):
            host, port = "127.0.0.1", 11434
        else:
            continue
        model = profile["metadata"].get("model")
        if (port, model) in seen:
            continue
        seen.add((port, model))
        loaded = None
        conn = http.client.HTTPConnection(host, port, timeout=1)
        try:
            conn.request("GET", "/api/ps")
            response = conn.getresponse()
            raw = response.read(65537)
            if response.status == 200 and len(raw) <= 65536:
                loaded = any(
                    item.get("name") == model for item in json.loads(raw).get("models", [])
                )
        except (OSError, ValueError):
            loaded = None
        finally:
            conn.close()
        out.append({"model": model, "port": port, "loaded": loaded})
    return out


def inference_readiness_state(models):
    """Classify without claiming verification: readyz never runs a generation."""
    if not models or any(m["loaded"] is None for m in models):
        return "backend_state_unknown"
    if all(m["loaded"] for m in models):
        return "warm_loaded_not_verified"
    if any(m["loaded"] for m in models):
        # Per-model detail is in model_state; a turn on an unloaded generator is cold.
        return "partially_loaded_not_verified"
    return "cold_first_turn_loads_model"
