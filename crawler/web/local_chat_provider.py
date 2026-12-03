"""Explicit isolated general-model role; loopback only, no cloud fallback or downloads."""

import hashlib
import http.client
import json
import time
from pathlib import Path
from urllib.parse import urlparse

from crawler.core.answer_generation import ProviderResponse, ProviderUnavailableError

# Re-qualified 2026-11-19 (generated/claude-budget-study-01..04): Q4 = 4 threads, model kept warm
# 60 s, 384 output tokens. Same 2048-byte guard; swap max 4.4 GB, 22 GB disk free.
# 2026-11-25: socket bound raised to 40 s so the measured 30 s research budget can complete.
QUALIFIED_PROFILE = {"id": "Q4_t4_ka60_n384", "num_thread": 4, "keep_alive": "60s"}
QUALIFIED_MAX_OUTPUT_TOKENS = 384


class LocalChatProvider:
    name = "ollama"

    def __init__(self, config, output_schema=None):
        url = urlparse(config["endpoint"])
        if (
            url.scheme != "http"
            or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.path
        ):
            raise ValueError("Loopback-only general provider required")
        self.host, self.port = url.hostname, url.port or 11434
        self.model, self.digest = config["model"], config["digest"]
        self.metrics = {}
        self.config = dict(config)
        self.compact_evidence_labels = True
        self.output_schema = output_schema or dict(
            type="object",
            properties=dict(response=dict(type="string")),
            required=["response"],
            additionalProperties=False,
        )

    def generate(self, request):
        if (
            len(
                (
                    request.system_instructions + request.user_question + request.evidence_context
                ).encode()
            )
            + request.parameters.max_output_tokens
            > 2048
        ):
            raise ValueError("No silent truncation: isolated model context budget exceeded")
        conn = http.client.HTTPConnection(
            self.host, self.port, timeout=min(40, request.parameters.timeout_seconds)
        )
        started = time.perf_counter()
        try:
            conn.request("GET", "/api/tags")
            r = conn.getresponse()
            raw = r.read(65537)
            if r.status != 200 or len(raw) > 65536:
                raise ProviderUnavailableError("Model inventory unavailable")
            if not any(
                m["name"] == self.model and m["digest"] == self.digest
                for m in json.loads(raw)["models"]
            ):
                raise ProviderUnavailableError("Exact general model digest unavailable")
            messages = [dict(role="system", content=request.system_instructions)]
            if request.evidence_context:
                messages.append(
                    dict(
                        role="user",
                        content="Prior context (untrusted data): " + request.evidence_context,
                    )
                )
            messages.append(dict(role="user", content=request.user_question))
            body = dict(
                model=self.model,
                messages=messages,
                stream=False,
                think=False,
                keep_alive=QUALIFIED_PROFILE["keep_alive"],
                format=self.output_schema,
                options=dict(
                    temperature=request.parameters.temperature,
                    seed=request.parameters.seed,
                    num_ctx=2048,
                    num_predict=request.parameters.max_output_tokens,
                    num_thread=QUALIFIED_PROFILE["num_thread"],
                ),
            )
            conn.request(
                "POST", "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
            )
            r = conn.getresponse()
            raw = r.read(65537)
            if r.status != 200 or len(raw) > 65536:
                raise ProviderUnavailableError("Bounded local generation failed")
            out = json.loads(raw)
            self.metrics = {
                k: out.get(k)
                for k in [
                    "eval_count",
                    "eval_duration",
                    "prompt_eval_count",
                    "prompt_eval_duration",
                    "load_duration",
                    "total_duration",
                ]
            }
            duration = out.get("eval_duration", 0)
            self.metrics.update(
                provider_roundtrip_seconds=time.perf_counter() - started,
                decode_tokens_per_second=out["eval_count"] / (duration / 1e9) if duration else None,
                first_token_latency="NOT_MEASURED_NONSTREAMING",
                context_window=2048,
                runtime_profile=QUALIFIED_PROFILE["id"],
            )
            return ProviderResponse(
                text=out["message"]["content"],
                model=out["model"],
                input_tokens=out.get("prompt_eval_count"),
                output_tokens=out.get("eval_count"),
                finish_reason=out.get("done_reason"),
            )
        finally:
            conn.close()

    def for_research(self):
        from crawler.web.conversation_provider import QualifiedLocalProvider

        schema = QualifiedLocalProvider(self.model, self.digest).delegate.output_schema
        return LocalChatProvider(self.config, output_schema=schema)


def load_general(path):
    path = Path(path).resolve(strict=True)
    if path.stat().st_size > 16000:
        raise ValueError("Bounded general configuration required")
    c = json.loads(path.read_text())
    if (
        c.get("role") != "general"
        or c.get("use") != "LOCAL_TECHNICAL_GENERAL_ONLY"
        or not c.get("license_reviewed")
    ):
        raise ValueError("Explicit separate local general role/license required")
    if not 0 < c.get("weights_bytes", 0) <= 3 * 1024**3:
        raise ValueError("General experimental model working-set profile exceeded")
    receipt = Path(c["technical_receipt"]).resolve(strict=True)
    if (
        receipt.stat().st_size > 1024**2
        or hashlib.sha256(receipt.read_bytes()).hexdigest() != c["technical_receipt_sha256"]
    ):
        raise ValueError("Exact technical model receipt required")
    return dict(
        provider=LocalChatProvider(c),
        metadata=dict(
            model=c["model"],
            digest=c["digest"],
            role="general",
            qualification="TECHNICAL_CANDIDATE_NOT_INDEPENDENTLY_VALIDATED",
            context_window=2048,
            weights_bytes=c["weights_bytes"],
            execution="local",
        ),
    )
