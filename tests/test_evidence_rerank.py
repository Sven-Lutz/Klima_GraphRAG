"""Evidence reranking is opt-in, ordering-only and visibly degrades when unavailable."""

from crawler.web import evidence_rerank

EV = [dict(evidence_id="a", evidence_text="Hitzeaktionsplan beschlossen", document={}),
      dict(evidence_id="b", evidence_text="Öffnungszeiten Bürgerbüro", document={})]


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("KLIMA_EVIDENCE_RERANK", raising=False)
    assert evidence_rerank.rerank_scores("Hitze", EV) == {}


def test_unavailable_model_is_reported_not_fatal(monkeypatch):
    monkeypatch.setenv("KLIMA_EVIDENCE_RERANK", "1")
    monkeypatch.setattr(evidence_rerank, "_model", None)
    monkeypatch.setattr(evidence_rerank, "_failed", "FileNotFoundError")
    out = evidence_rerank.rerank_scores("Hitze", EV)
    assert out["receipt"]["status"] == "RERANKER_UNAVAILABLE" and out["scores"] == {}


def test_scores_order_only(monkeypatch):
    class Fake:
        def score(self, q, texts):
            return [2.0 if "Hitze" in t else -5.0 for t in texts]

    monkeypatch.setenv("KLIMA_EVIDENCE_RERANK", "1")
    monkeypatch.setattr(evidence_rerank, "_model", Fake())
    monkeypatch.setattr(evidence_rerank, "_failed", None)
    out = evidence_rerank.rerank_scores("Hitze", EV)
    assert set(out["scores"]) == {"a", "b"} and out["scores"]["a"] > out["scores"]["b"]
    assert "no score threshold" in out["receipt"]["semantics"]
