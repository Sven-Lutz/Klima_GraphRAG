"""Owner-local visual/access/performance inspection. Private sources never uploaded."""

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROUTES = [
    "/",
    "/compare",
    "/experiments",
    "/corpus-graph",
    "/human-review",
    "/validation",
    "/settings",
    "/coverage",
    "/visualizations",
    "/research",
]
WIDTHS = [320, 375, 768, 1024, 1440, 1920]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8828")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    checks, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for width in WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 1000})
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            for route in ROUTES:
                start = time.perf_counter()
                response = page.goto(args.base + route)
                page.locator("main").wait_for()
                page.wait_for_timeout(250)
                if route == "/human-review":
                    page.locator("#human-question h2").wait_for()
                elif route in ["/settings", "/coverage", "/experiments"]:
                    page.locator("#workspace-content").filter(has_text="").wait_for()
                    page.wait_for_function(
                        "() => document.getElementById('workspace-content').textContent.length > 30"
                    )
                assert response.status == 200, route
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (
                    route,
                    width,
                )
                # Explicit field names (not placeholder-only); native labels remain available.
                unnamed = page.locator("input:not([type=hidden]),textarea,select").evaluate_all(
                    """els=>els.filter(e=>!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!(e.labels?.length)).map(e=>e.id)"""
                )
                assert not unnamed, (route, unnamed)
                assert page.locator("main").count() == 1
                if route == "/":
                    box = page.locator("#send").bounding_box()
                    assert box and box["y"] >= 0 and box["y"] + box["height"] <= 1001, box
                page.screenshot(path=str(args.output / f"{route.strip('/') or 'chat'}-{width}.png"))
                checks.append(
                    dict(
                        route=route,
                        width=width,
                        elapsed_to_inspection_seconds=time.perf_counter() - start,
                    )
                )
            context.close()
        # Light-only product: no theme controls, persistence or OS-dark variant.
        context = browser.new_context(color_scheme="dark")
        page = context.new_page()
        page.goto(args.base)
        assert page.locator(".theme-toggle").count() == 0
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "light"
        context.close()
        # Actual browser cross-site link navigation; remote response is intercepted locally.
        context = browser.new_context()
        page = context.new_page()
        page.route(
            "https://navigation.invalid/**",
            lambda r: r.fulfill(
                content_type="text/html",
                body=(
                    f'<a href="{args.base}/?utm_source=external">Research</a>'
                    f'<a target="_blank" href="{args.base}/compare">New tab</a>'
                ),
            ),
        )
        page.goto("https://navigation.invalid/")
        page.get_by_text("Research", exact=True).click()
        page.locator("#question").wait_for()
        page.reload()
        page.locator("#question").wait_for()
        page.goto("https://navigation.invalid/")
        with context.expect_page() as new:
            page.get_by_text("New tab", exact=True).click()
        new.value.locator("#question").wait_for()
        context.close()
        # Human-readable failure, not backend JSON, when session API is unavailable.
        context = browser.new_context()
        page = context.new_page()
        page.route(
            "**/api/chat/session",
            lambda r: r.fulfill(
                status=503,
                content_type="application/json",
                body='{"error":"internal_private_detail"}',
            ),
        )
        page.goto(args.base)
        page.locator("#status").filter(has_text="lokale Sitzung").wait_for()
        assert "internal_private_detail" not in page.locator("body").inner_text()
        page.screenshot(path=str(args.output / "offline.png"))
        context.close()
        browser.close()
    assert not errors, errors
    receipt = dict(
        status="PASS",
        checks=checks,
        external_link="PASS",
        reload="PASS",
        new_tab="PASS",
        api_failure="PASS",
        human_acceptance="PENDING",
        scientific_review="REQUIRED",
        timing_scope="local navigation plus inspection wait/screenshot; not inference latency",
    )
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print("PASS", len(checks), "route/viewport checks; external navigation and offline state")


if __name__ == "__main__":
    main()
