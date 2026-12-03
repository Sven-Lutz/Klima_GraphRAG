"""Optional cross-encoder ordering of retrieved evidence before claim selection.

Enabled with KLIMA_EVIDENCE_RERANK=1 (default off until the A/B comparison is recorded in
docs/research/EVIDENCE_RERANK_20261130.md). Ordering only: no passage is dropped by score,
because no threshold has been validated against human relevance labels. Unavailable model →
no reordering, stated in the receipt.
"""

from __future__ import annotations

import os
import threading

_lock = threading.Lock()
_model = None
_failed = None


def enabled() -> bool:
    return os.environ.get("KLIMA_EVIDENCE_RERANK") == "1"


def _encoder():
    global _model, _failed
    with _lock:
        if _model is None and _failed is None:
            try:
                from research.bavaria.reranker import CrossEncoder

                _model = CrossEncoder()
            except Exception as exc:  # model absent or checksum mismatch: visible, not fatal
                _failed = type(exc).__name__
        return _model


def rerank_scores(question: str, evidence: list[dict]) -> dict:
    if not enabled() or not evidence:
        return {}
    model = _encoder()
    if model is None:
        return dict(scores={}, receipt=dict(status="RERANKER_UNAVAILABLE", error=_failed))
    from research.bavaria.reranker import VERSION

    texts = [
        ((e.get("document") or {}).get("heading_context") or "") + "\n" + e["evidence_text"]
        for e in evidence
    ]
    values = model.score(question, texts)
    scores = {e["evidence_id"]: float(v) for e, v in zip(evidence, values)}
    return dict(
        scores=scores,
        receipt=dict(
            status="ORDERED",
            model=VERSION,
            query=question[:300],
            scores={k: round(v, 3) for k, v in scores.items()},
            semantics="ranking signal, not support or correctness; no score threshold applied",
        ),
    )


def candidate_pool(top_k: int) -> int:
    """Retrieval depth: KLIMA_EVIDENCE_POOL (e.g. 32) when set, else the requested top_k."""
    try:
        pool = int(os.environ.get("KLIMA_EVIDENCE_POOL", "0"))
    except ValueError:
        pool = 0
    return max(top_k, min(pool, 20))  # workspace retriever bound (bavaria.py: top_k <= 20)
