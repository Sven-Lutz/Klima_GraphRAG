"""Actual municipal context path; outputs stay private and unvalidated."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8828")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(args.base)
        page.locator("#method option[value=graph]").wait_for(state="attached")
        page.locator("#expert").evaluate("e => e.open = true")
        page.locator("#method").select_option("graph")
        page.locator("#question").fill("Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?")
        page.locator("#question").press("Enter")
        page.locator("#turns .citation").first.wait_for()
        page.locator("#question").fill(
            "Welche weiteren Projekte hat diese Organisation dort durchgeführt?"
        )
        page.locator("#question").press("Enter")
        page.wait_for_function("() => turns.length === 2")
        page.locator("#turns .citation").first.click()
        page.locator("#evidence-dialog").wait_for(state="visible")
        for _ in range(16):
            page.keyboard.press("Tab")
            assert page.evaluate(
                "document.getElementById('evidence-dialog').contains(document.activeElement)"
            )
        page.screenshot(path=str(args.output / "evidence-drawer.png"))
        page.locator("#evidence-relations summary").click()
        page.set_viewport_size({"width": 375, "height": 1000})
        page.wait_for_timeout(150)
        page.screenshot(path=str(args.output / "evidence-mobile.png"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.set_viewport_size({"width": 1440, "height": 1000})
        for _ in range(16):
            page.keyboard.press("Tab")
            assert page.evaluate(
                "document.getElementById('evidence-dialog').contains(document.activeElement)"
            )
        page.keyboard.press("Escape")
        assert not page.locator("#evidence-dialog").is_visible()
        records = page.evaluate("turns")
        state = records[1]["conversation_state"]
        assert state["entities"] and "Institut für Energietechnik" in state["effective_question"]
        assert state["scope"]["municipality_ids"] == ["09577151"]
        assert records[1]["parent_turn_id"] == records[0]["turn_id"]
        assert any(e["kind"] == "EVIDENCED_ORGANIZATION_REFERENCE" for e in state["events"])
        # Exact turn history survives reload under this anonymous owner.
        page.reload()
        page.wait_for_function("() => turns.length === 2")
        assert page.evaluate("turns.map(t=>t.turn_id)") == [t["turn_id"] for t in records]
        page.screenshot(path=str(args.output / "dialogue-1440.png"))
        # Controlled transport failure must retain the existing conversation.
        page.route(
            "**/api/chat/conversations/*/turns",
            lambda r: r.fulfill(
                status=503,
                content_type="application/json",
                body='{"error":"technical_test_failure"}',
            ),
        )
        page.locator("#question").fill("Welche Quellen fehlen noch?")
        page.locator("#question").press("Enter")
        page.locator("#status").filter(has_text="nicht abgeschlossen").wait_for()
        assert page.evaluate("turns.length") == 2
        page.unroute("**/api/chat/conversations/*/turns")
        page.locator("#new-chat").click()
        page.locator("#question").fill("Was hat diese Organisation gemacht?")
        page.locator("#question").press("Enter")
        page.wait_for_function("() => turns.length === 1")
        assert page.evaluate("turns[0].answer_status") == "CLARIFICATION_REQUIRED"
        assert not page.evaluate("turns[0].claims")
        (args.output / "dialogue-private.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2)
        )
        receipt = dict(
            status="PASS",
            scope="REAL_SOURCE_CONTEXT_TECHNICAL",
            human_labels_created=0,
            answer_quality="NOT_EVALUATED",
            second_answer_state=records[1]["answer_status"],
            reference_resolution="ONE_EVIDENCED_ORGANIZATION",
            reload="PASS",
            isolation="PASS",
            controlled_transport_failure_retains_history="PASS",
        )
        (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt))
        browser.close()


if __name__ == "__main__":
    main()
