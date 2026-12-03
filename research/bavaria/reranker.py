"""Bounded local cross-encoder relevance scoring (question, passage), pinned by hash manifest.

Model: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 (multilingual, Apache-2.0), int8 ONNX, fetched
by scripts/ops/fetch_reranker.py. The score is a *ranking* signal of topical question–passage
relevance learned on translated MS MARCO; it is not entailment, support or answer correctness,
and thresholds on it are development choices that require validation against human relevance
labels.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

DEFAULT = Path.home() / "Library/Application Support/KlimaGraphRAG/models/reranker"
MODEL_FILE = "onnx/model_qint8_arm64.onnx"
VERSION = "mmarco-mminilmv2-l12-qint8-v1"


class CrossEncoder:
    def __init__(self, model: Path = DEFAULT, max_length: int = 256):
        model = Path(model)
        self.manifest = json.loads((model / "manifest.json").read_bytes())
        for name, record in self.manifest["files"].items():
            if hashlib.sha256((model / name).read_bytes()).hexdigest() != record["sha256"]:
                raise ValueError("Reranker checksum mismatch: " + name)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(model / MODEL_FILE), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=max_length)
        pad = self.tokenizer.token_to_id("<pad>")
        self.tokenizer.enable_padding(pad_id=1 if pad is None else pad, pad_token="<pad>")
        self.input_names = {item.name for item in self.session.get_inputs()}

    def score(self, question: str, passages: list[str], batch: int = 8) -> np.ndarray:
        """Raw logits, higher = more relevant; same order as ``passages``."""
        out = []
        for offset in range(0, len(passages), batch):
            enc = self.tokenizer.encode_batch(
                [(question, p) for p in passages[offset : offset + batch]]
            )
            inputs = {
                "input_ids": np.array([x.ids for x in enc], dtype=np.int64),
                "attention_mask": np.array([x.attention_mask for x in enc], dtype=np.int64),
                "token_type_ids": np.array([x.type_ids for x in enc], dtype=np.int64),
            }
            logits = self.session.run(
                None, {k: v for k, v in inputs.items() if k in self.input_names}
            )[0]
            out.append(np.asarray(logits, dtype=np.float32).reshape(len(enc), -1)[:, 0])
        scores = np.concatenate(out) if out else np.zeros(0, dtype=np.float32)
        if not np.isfinite(scores).all():
            raise ValueError("Nonfinite reranker output")
        return scores
