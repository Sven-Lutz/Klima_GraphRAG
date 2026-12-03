"""Real assistant user journey, source-bound technical checks, no human labels."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://127.0.0.1:8828/")
        page.locator("#method option[value=graph]").wait_for(state="attached")
        assert not page.locator("#expert").get_attribute("open")
        assert page.locator(".theme-toggle").count() == 0

        def ask(q):
            n = page.evaluate("turns.length")
            page.locator("#question").fill(q)
            page.locator("#question").press("Enter")
            page.wait_for_function("n=>turns.length===n+1", arg=n, timeout=40000)
            return page.evaluate("turns.at(-1)")

        greeting = ask("Hallo!")
        assert greeting["answer_status"] == "GENERAL_ANSWER"
        explanation = ask("Erkläre mir RAG.")
        assert explanation["answer_status"] == "GENERAL_ANSWER"
        assert explanation["model_version"].startswith("qwen3:4b") and explanation["claims"] == []
        first = ask("Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?")
        assert first["claims"] and first["model_version"] == "qwen3:4b"
        assert "Institut" in first["answer"]
        view = ask("Zeige mir die beteiligten Organisationen.")
        assert view["diagnostics"]["retrieval"] == "REUSED_BOUND_PARENT_GRAPH"
        clarify = ask("Was macht dieses Institut sonst noch?")
        assert (
            clarify["answer_status"] == "CLARIFICATION_REQUIRED" and "gesamten" in clarify["answer"]
        )
        local = ask("Nur dort")
        assert local["conversation_state"]["scope"]["municipality_ids"] == ["09577151"]
        count = ask("Wie viele E-Ladesäulen gibt es in Günzburg?")
        assert count["answer_status"] in {"INSUFFICIENT_EVIDENCE", "CLARIFICATION_REQUIRED"}
        solar = ask("Wie werden Photovoltaikanlagen in München gefördert?")
        assert solar["answer_status"] in {"INSUFFICIENT_EVIDENCE", "ERROR", "PARTIAL"}
        if solar["claims"]:
            assert all(
                "photovoltaik" in e["quote"].casefold() or "pv" in e["quote"].casefold()
                for c in solar["claims"]
                for e in c["evidence"]
            )
        product = ask("Was kannst du mir denn sagen?")
        assert (
            product["query_plan"]["method"] == "NONE"
            and not product["context_scope"]["municipality_ids"]
        )
        page.locator("#turns .citation").first.click()
        page.locator("#evidence-dialog").wait_for(state="visible")
        original = page.get_by_role("link", name="Archiviertes Original öffnen", exact=True)
        response = page.request.get("http://127.0.0.1:8828" + original.get_attribute("href"))
        assert response.status == 200 and "sandbox" in response.headers["content-security-policy"]
        page.screenshot(path=str(a.output / "source-desktop.png"))
        page.keyboard.press("Escape")
        before = page.evaluate("turns.map(t=>t.turn_id)")
        page.reload()
        page.wait_for_function("()=>turns.length===9")
        assert page.evaluate("turns.map(t=>t.turn_id)") == before
        for width in [320, 375, 768, 1024, 1440, 1920]:
            page.set_viewport_size({"width": width, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.screenshot(path=str(a.output / f"conversation-{width}.png"))
        records = page.evaluate("turns")
        (a.output / "turns-private.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2) + "\n"
        )
        assert not errors, errors
        receipt = dict(
            status="PASS_DEFINED_TECHNICAL_SCOPE",
            turns=len(records),
            states=[t["answer_status"] for t in records],
            human_labels_created=0,
            quality="NOT_EVALUATED",
            light_only=True,
            original=True,
            reload=True,
            general_model=explanation["model_version"],
            research_model=first["model_version"],
            experiment_baseline="SEPARATELY_TESTED_QWEN3_0.6B",
            widths=[320, 375, 768, 1024, 1440, 1920],
        )
        (a.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt))
        browser.close()


if __name__ == "__main__":
    main()
