"""Separate normal-assistant synthesis from the frozen research-generator baseline."""

import hashlib
import json
from pathlib import Path

from crawler.web.assistant_research_prompt import ResearchPromptProvider


def load_assistant_research(general, binding):
    path = Path(binding["path"]).resolve(strict=True)
    if (
        path.stat().st_size > 1024**2
        or hashlib.sha256(path.read_bytes()).hexdigest() != binding["sha256"]
    ):
        raise ValueError("Exact bounded assistant qualification required")
    q = json.loads(path.read_text())
    if (
        q.get("cases") != 10
        or q.get("accepted", 0) < 8
        or q["model"]["digest"] != general["metadata"]["digest"]
    ):
        raise ValueError("Assistant mechanical qualification threshold/model mismatch")
    root = Path(__file__).resolve().parents[2]
    expected = {
        "crawler/web/local_chat_provider.py",
        "crawler/web/conversation_generation.py",
        "crawler/web/assistant_research_prompt.py",
    }
    if set(q.get("implementation", {})) != expected:
        raise ValueError("Complete assistant implementation binding required")
    for name, sha in q["implementation"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != sha:
            raise ValueError("Assistant qualification stale; rerun bounded technical study")
    return dict(
        provider=ResearchPromptProvider(general["provider"].for_research()),
        metadata={
            **general["metadata"],
            "provider": "ollama",
            "role": "assistant_research",
            "qualification": "MECHANICAL_ONLY_NOT_INDEPENDENT_ANSWER_QUALITY",
            "qualification_artifact_sha256": binding["sha256"],
        },
    )
