"""Real chat shell, responsive and keyboard check; screenshots remain owner-local."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

p = argparse.ArgumentParser()
p.add_argument("--output", type=Path, required=True)
a = p.parse_args()
out = a.output
out.mkdir(parents=True, exist_ok=False)
with sync_playwright() as p:
    with p.chromium.launch(channel="chrome", headless=True) as b:
        context = b.new_context()
        page = context.new_page()
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto("http://127.0.0.1:8828/")
        page.locator("#method option[value=graph]").wait_for(state="attached")
        page.screenshot(path=str(out / "empty-desktop.png"))
        page.locator("#question").fill("Was kannst du mir denn sagen?")
        page.locator("#question").press("Enter")
        page.wait_for_function("()=>turns.length===1")
        page.screenshot(path=str(out / "capabilities-desktop.png"))
        for width in [320, 375, 768, 1440]:
            page.set_viewport_size({"width": width, "height": 900})
            page.screenshot(path=str(out / f"chat-{width}.png"))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        page.set_viewport_size({"width": 375, "height": 900})
        page.locator("#sidebar-toggle").click()
        assert page.locator("#conversation-sidebar").is_visible()
        page.keyboard.press("Escape")
        assert not page.locator("#conversation-sidebar").is_visible()
        page.locator("#question").focus()
        page.keyboard.type("Zeile eins")
        page.keyboard.press("Shift+Enter")
        page.keyboard.type("Zeile zwei")
        assert "\n" in page.locator("#question").input_value()
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.locator("#question").fill("")
        page.locator("#turns .message-more > summary").first.click()
        page.get_by_role("button", name="Bearbeiten / neue Version", exact=True).click()
        assert page.locator("#question").input_value() == "Was kannst du mir denn sagen?"
        page.locator("#question").fill("Was kannst du mir erzählen?")
        page.locator("#question").press("Enter")
        page.wait_for_function("()=>turns.length===2")
        page.get_by_role("button", name="Erneut versuchen", exact=True).last.click()
        page.wait_for_function("()=>turns.length===3")
        page.reload()
        page.wait_for_function("()=>turns.length===3")
        page.locator("#chat-search").fill("was kannst")
        page.wait_for_function("()=>document.querySelectorAll('#chats li').length===1")
        with page.expect_download() as download:
            page.locator("#turns .message-more > summary").last.click()
            page.get_by_role("button", name="Export", exact=True).last.click()
        download.value.save_as(out / "turn-export-private.json")
        cancelled = []
        page.on(
            "response",
            lambda response: (
                cancelled.append(response.status) if "/cancel/" in response.url else None
            ),
        )
        page.locator("#question").fill("Erkläre RAG.")
        page.locator("#question").press("Enter")
        page.locator("#cancel").wait_for(state="visible")
        page.locator("#cancel").click()
        page.wait_for_function("()=>!document.querySelector('#send').disabled")
        assert 200 in cancelled, "No successful server cancellation request"
        assert page.evaluate("turns.length") == 3
        receipt = dict(
            status="PASS_DEFINED_TECHNICAL_SCOPE",
            screenshots=True,
            responsive=True,
            keyboard=True,
            edit=True,
            retry=True,
            reload=True,
            search=True,
            export=True,
            frontend_server_cancel=True,
            human_acceptance="PENDING",
        )
        (out / "receipt.json").write_text(json.dumps(receipt, indent=2))
        print(json.dumps(receipt))
