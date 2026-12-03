"""Per-call diagnostics: no global logs, raw text only with explicit local opt-in."""

import hashlib
import time


class ObservedProvider:
    def __init__(self, provider, capture=False):
        self.provider = provider
        self.capture = capture
        self.compact_evidence_labels = getattr(provider, "compact_evidence_labels", False)
        self.receipt = dict(status="NOT_CALLED", raw_capture=capture)

    def generate(self, request):
        started = time.perf_counter()
        self.receipt.update(
            status="REQUESTED",
            context_sha256=hashlib.sha256(request.evidence_context.encode()).hexdigest(),
            context_bytes=len(request.evidence_context.encode()),
            prompt_version=request.prompt_version,
        )
        if self.capture:
            self.receipt["context"] = request.evidence_context
        try:
            response = self.provider.generate(request)
            self.receipt.update(
                status="RESPONSE_RECEIVED",
                response_sha256=hashlib.sha256(response.text.encode()).hexdigest(),
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                finish_reason=response.finish_reason,
            )
            if self.capture:
                self.receipt["raw_response"] = response.text[:16000]
            return response
        except Exception as exc:
            self.receipt.update(status="PROVIDER_FAILED", error_class=type(exc).__name__)
            if isinstance(exc, ValueError) and str(exc).startswith("No silent truncation"):
                self.receipt["error_code"] = "CONTEXT_BUDGET_EXCEEDED"
            raise
        finally:
            self.receipt["provider_roundtrip_seconds"] = time.perf_counter() - started
