"""Rendered-application E2E with real 4B inference (Playwright + system Chrome, no download).

Records per step: rendered answer status badge, visible text excerpt, screenshot, page errors,
console errors, horizontal overflow. Pass criteria are technical (rendered, interactive, no
errors); answer quality and UX acceptance remain human decisions.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

FLOW = [
    "Was ist der Stand der Wärmeplanung in Mainaschaff?",
    "Wer ist dort zuständig?",
    "Zeige die zeitliche Entwicklung der Wärmeplanung dort.",
    "Vergleiche das mit zwei ähnlichen Gemeinden.",
    "Visualisiere die Unterschiede.",
    "Füge Nürnberg hinzu.",
]
MOBILE_FLOW = FLOW[:2]
VISUAL_FLOW = [
    "Vergleiche die Wärmeplanung von Nennslingen, Mainaschaff, Cadolzburg, Schnelldorf und Graben.",
    "Zeige die Entwicklung seit 2023.",
    "Stelle es auf einer Karte dar.",
    "Zeige den Stand der Wärmeplanung im Landkreis Roth auf einer Karte.",
    "Vergleiche die Wärmeplanung in Niederbayern nach Landkreisen.",
    "Welche Organisation betreut mehrere Gemeinden bei der Wärmeplanung?",
]
MOBILE_VISUAL_FLOW = [VISUAL_FLOW[0], VISUAL_FLOW[3], VISUAL_FLOW[5]]


def run(base, out, width, height, flow, tag):
    steps, errors, console, missing = [], [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": width, "height": height})
        page.on("pageerror", lambda e: errors.append(str(e)[:300]))
        page.on("console", lambda m: console.append(m.text[:300]) if m.type == "error" else None)
        page.on(
            "response",
            lambda r: missing.append(f"{r.status} {r.url[:160]}") if r.status >= 400 else None,
        )
        page.goto(base + "/")
        page.wait_for_selector("#question")
        for n, question in enumerate(flow, 1):
            t0 = time.time()
            page.fill("#question", question)
            page.keyboard.press("Enter")
            article = page.locator("#turns article").nth(n - 1)
            article.wait_for(timeout=150000)
            page.wait_for_timeout(600)
            badge = (
                article.locator(".badge").first.inner_text()
                if article.locator(".badge").count()
                else ""
            )
            shot = out / f"{tag}-{n:02d}.png"
            article.scroll_into_view_if_needed()
            page.screenshot(path=str(shot))
            steps.append(
                dict(
                    step=n,
                    question=question,
                    seconds=round(time.time() - t0, 1),
                    badge=badge,
                    text=article.inner_text()[:500],
                    visual=article.locator(".visual-spec").count(),
                    timeline=article.locator(".visual-timeline").count(),
                    citations=article.locator(".citation").count(),
                    graphics=article.locator(".visual-spec svg, .visual-spec canvas").count(),
                    tables=article.locator(".visual-spec table").count(),
                    screenshot=shot.name,
                )
            )
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        extra = {}
        if tag.endswith("visual"):
            interactions = {}
            details = page.locator(".visual-spec details > summary")
            if details.count():
                details.first.click()
                interactions["table_view_opened"] = True
            point = page.locator(".visual-spec svg circle, .visual-spec svg [role=button]")
            if point.count():
                point.first.click(force=True)
                page.wait_for_timeout(400)
                interactions["map_point_detail"] = page.locator(
                    ".visual-detail"
                ).first.inner_text()[:200]
            page.screenshot(path=str(out / f"{tag}-interactions.png"))
            extra["interactions"] = interactions
        if tag == "desktop":
            citation = page.locator(".citation").first
            if citation.count():
                citation.click()
                page.wait_for_timeout(1500)
                page.screenshot(path=str(out / f"{tag}-evidence.png"))
                extra["evidence_opened"] = True
                page.keyboard.press("Escape")
            last = page.locator("#turns article").last
            more = last.locator("details.message-more > summary").first
            if more.count():
                more.click()
            fb = last.locator("button", has_text="Feedback geben")
            if fb.count():
                fb.first.click()
                page.locator("dialog select").first.select_option("WRONG_SOURCE")
                page.locator("dialog textarea").fill("Browser-E2E: technischer Feedbacktest")
                page.screenshot(path=str(out / f"{tag}-feedback.png"))
                page.locator("dialog button[type=submit]").click()
                page.wait_for_timeout(800)
                extra["feedback_sent"] = (
                    page.locator('dialog[aria-label="Feedback zur Antwort"]').count() == 0
                )
            page.goto(base + "/coverage")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(out / f"{tag}-coverage.png"), full_page=True)
            extra["coverage_tables"] = page.locator("#workspace-content table").count()
        browser.close()
    return dict(
        viewport=[width, height],
        steps=steps,
        page_errors=errors,
        console_errors=console,
        csp_violations=[c for c in console if "Content Security Policy" in c],
        http_errors=missing,
        horizontal_overflow=overflow,
        **extra,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8828")
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    result = dict(
        schema="klima-prototype-browser-e2e-v1",
        desktop=run(a.base, a.output, 1440, 1000, FLOW, "desktop"),
        mobile=run(a.base, a.output, 390, 844, MOBILE_FLOW, "mobile"),
        desktop_visual=run(a.base, a.output, 1440, 1000, VISUAL_FLOW, "desktop-visual"),
        mobile_visual=run(a.base, a.output, 390, 844, MOBILE_VISUAL_FLOW, "mobile-visual"),
        semantics="TECHNICAL_RENDERING_CHECK_NOT_UX_OR_QUALITY_ACCEPTANCE",
    )
    (a.output / "receipt.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    for k in ("desktop", "mobile", "desktop_visual", "mobile_visual"):
        r = result[k]
        print(
            k,
            [
                (s["step"], s["badge"], s["seconds"], s["visual"], s["timeline"], s["citations"])
                for s in r["steps"]
            ],
            "errors",
            len(r["page_errors"]),
            "console",
            len(r["console_errors"]),
            "overflow",
            r["horizontal_overflow"],
            {x: r[x] for x in r if x in ("evidence_opened", "feedback_sent", "coverage_tables")},
        )


if __name__ == "__main__":
    main()
