"""Actual native Chrome zoom using a disposable profile, no user settings changed."""

import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8828")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="klima-v3-zoom-") as profile:
        with sync_playwright() as runtime:
            context = runtime.chromium.launch_persistent_context(
                profile,
                channel="chrome",
                headless=True,
                viewport=None,
                args=["--window-size=1440,1000"],
            )
            try:
                page = context.pages[0]
                page.goto(args.base)
                before = page.evaluate("({width:innerWidth,dpr:devicePixelRatio})")
                settings = context.new_page()
                settings.goto("chrome://settings/appearance")
                settings.locator("#zoomLevel").select_option("2")
                settings.close()
                checks = []
                for route in ["/", "/corpus-graph", "/validation"]:
                    page.goto(args.base + route)
                    page.locator("main").wait_for()
                    after = page.evaluate("({width:innerWidth,dpr:devicePixelRatio})")
                    assert after["dpr"] == before["dpr"] * 2, (before, after)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                    for _ in range(15):
                        page.keyboard.press("Tab")
                        assert page.evaluate(
                            "() => document.activeElement.closest('[hidden]') === null"
                        )
                    if route == "/":
                        page.locator("#send").scroll_into_view_if_needed()
                        bounds = page.locator("#send").bounding_box()
                        height = page.evaluate("innerHeight")
                        assert bounds and 0 <= bounds["y"] < height
                        assert bounds["y"] + bounds["height"] <= height + 1
                        page.screenshot(path=str(args.output / "composer.png"))
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(path=str(args.output / ((route.strip("/") or "chat") + ".png")))
                    checks.append(
                        {
                            "route": route,
                            "before": before,
                            "after": after,
                            "focus_steps": 15,
                            "status": "PASS",
                        }
                    )
                receipt = {
                    "checks": checks,
                    "native_browser_zoom": 2,
                    "independent_user_acceptance": "NOT_EVALUATED",
                }
                (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
                print(json.dumps(receipt, indent=2))
            finally:
                context.close()


if __name__ == "__main__":
    main()
