"""Same seeded mechanical source cases, new generator profile; never human answer gold."""

import argparse
import hashlib
import json
import random
import time
from pathlib import Path

from crawler.web.conversation_generation import synthesize
from crawler.web.local_chat_provider import (
    QUALIFIED_MAX_OUTPUT_TOKENS,
    QUALIFIED_PROFILE,
    load_general,
)
from research.bavaria.workspace.core import write_guard


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--new-prompt", action="store_true")
    a = p.parse_args()
    if a.output.exists():
        p.error("Fresh immutable output required")
    write_guard(a.output, 16 * 1024**2)
    gen = load_general(a.config)
    provider = gen["provider"].for_research()
    if a.new_prompt:
        from crawler.web.assistant_research_prompt import ResearchPromptProvider

        provider = ResearchPromptProvider(provider)
    rng = random.Random(73491)
    rows = []
    a.output.mkdir(parents=True)
    for i in range(10):
        amount = rng.randint(11, 90)
        text = (
            f"Die Stadtwerke Test planen eine Solaranlage mit {amount} kWp."
            if i % 2
            else f"Die Stadtwerke Test betreiben eine Solaranlage mit {amount} kWp."
        )
        question = rng.choice(
            [
                "Welche Leistung ist dokumentiert?",
                "Was berichtet die Quelle zur Solaranlage?",
                "Beschreibe das Energieprojekt.",
            ]
        )
        anchor = dict(
            evidence_id=f"synthetic-{i}",
            quote=text,
            passage_sha256=hashlib.sha256(text.encode()).hexdigest(),
            municipality_ids=["SYNTHETIC"],
            offset_start=0,
            offset_end=len(text),
        )
        start = time.perf_counter()
        try:
            claims, receipt = synthesize(
                provider,
                gen["metadata"]["model"],
                question,
                [
                    dict(
                        evidence_kind="PLAN" if i % 2 else "REPORTED_IMPLEMENTATION",
                        evidence=[anchor],
                    )
                ],
                options={"max_tokens": QUALIFIED_MAX_OUTPUT_TOKENS, "temperature": 0, "seed": 42},
            )
            if a.new_prompt:
                receipt = provider.bind_receipt(receipt)
            row = dict(
                case=i,
                status="ACCEPTED" if claims else "ABSTAINED",
                claims=claims,
                receipt=receipt,
                runtime=provider.metrics,
            )
        except Exception as exc:
            row = dict(case=i, status="CONTROLLED_REJECTION", error_class=type(exc).__name__)
        row["seconds"] = time.perf_counter() - start
        rows.append(row)
        (a.output / "partial.json").write_text(json.dumps(rows, indent=2) + "\n")
        print(i, row["status"], flush=True)
    report = dict(
        schema="assistant-local-research-qualification-v1",
        model=gen["metadata"],
        seed=73491,
        cases=10,
        accepted=sum(r["status"] == "ACCEPTED" for r in rows),
        rows=rows,
        runtime_profile=QUALIFIED_PROFILE,
        max_output_tokens=QUALIFIED_MAX_OUTPUT_TOKENS,
        budget_studies=[
            "generated/claude-budget-study-01",
            "generated/claude-budget-study-02",
            "generated/claude-budget-study-03-prompt-v2",
            "generated/claude-budget-study-04-supplied-span",
            "generated/answer-quality-20261125/residency_probe.json",
        ],
        human_gold=False,
        quality="NOT_EVALUATED",
        source="SYNTHETIC_MECHANICAL_CASES_NOT_MUNICIPAL_GOLD",
        implementation={
            str(f): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in [
                Path("crawler/web/local_chat_provider.py"),
                Path("crawler/web/conversation_generation.py"),
                Path("crawler/web/assistant_research_prompt.py"),
            ]
        },
    )
    (a.output / "qualification.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
