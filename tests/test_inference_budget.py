"""The transport-level budget mirror must agree with the qualified provider guard."""

import pytest

from crawler.core.answer_generation import GenerationInput, GenerationParameters
from crawler.web.inference_control import fits_budget
from crawler.web.local_chat_provider import LocalChatProvider


def request(chars):
    return GenerationInput(
        user_question="Frage",
        evidence_context="x" * chars,
        system_instructions="System",
        allowed_citation_labels=("S1",),
        prompt_version="test",
        model="m",
        parameters=GenerationParameters(max_output_tokens=256, timeout_seconds=1),
    )


@pytest.mark.parametrize("chars", [100, 1700, 1780, 1781, 1800, 3000])
def test_mirror_agrees_with_provider_guard(chars):
    provider = LocalChatProvider(
        dict(endpoint="http://127.0.0.1:11435", model="m", digest="d" * 64)
    )
    req = request(chars)
    raised = False
    try:
        provider.generate(req)
    except ValueError as exc:
        raised = "budget" in str(exc)
    except Exception:  # noqa: BLE001 - any later failure means the guard passed
        raised = False
    assert fits_budget(provider, req) is (not raised)


def test_budget_refusals_are_recognized_and_other_errors_are_not():
    from crawler.web.inference_control import ContextBudgetExceeded, is_budget_refusal

    assert is_budget_refusal(ContextBudgetExceeded("x"))
    assert is_budget_refusal(
        ValueError("Conservative context budget exceeded; no implicit truncation")
    )
    assert is_budget_refusal(ValueError("No complete source span fits generation budget"))
    assert not is_budget_refusal(ValueError("Claim citation does not carry the requested topic"))
    assert not is_budget_refusal(RuntimeError("context budget exceeded"))
