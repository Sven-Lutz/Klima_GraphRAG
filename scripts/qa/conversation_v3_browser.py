"""Owner-local V3 journey; private outputs must never be uploaded or used as gold."""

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
    with sync_playwright() as runtime:
        with runtime.chromium.launch(channel="chrome", headless=True) as browser:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(90000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(args.base)
            page.locator("#dataset-notice").filter(has_text="REAL LOCAL CORPUS").wait_for()
            methods = ["lexical", "semantic", "hybrid", "graph", "sql", "graphrag"]
            for method in methods:
                option = page.locator(f'#method option[value="{method}"]')
                option.wait_for(state="attached")
                assert option.is_enabled(), method
            page.locator("#expert").evaluate("e => e.open = true")
            page.locator("#method").select_option("graphrag")
            page.locator("#question").fill(
                "Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?"
            )
            page.locator("#question").press("Enter")
            page.wait_for_function(
                "() => turns.length > 0 && !document.querySelector('#send').disabled"
            )
            turn = page.evaluate("turns[turns.length - 1]")
            (args.output / "turn-private.json").write_text(
                json.dumps(turn, ensure_ascii=False, indent=2)
            )
            assert turn["claims"], turn["answer_status"]
            page.locator("#turns .citation").last.click()
            page.locator("#evidence-dialog").wait_for(state="visible")
            original = page.get_by_role("link", name="Archiviertes Original öffnen", exact=True)
            response = page.request.get(args.base + original.get_attribute("href"))
            assert response.status == 200
            assert "sandbox" in response.headers["content-security-policy"]
            assert len(response.headers["x-original-sha256"]) == 64
            page.keyboard.press("Escape")
            page.locator("#question").fill("Welche wurden bereits umgesetzt?")
            page.locator("#question").press("Enter")
            page.wait_for_function(
                "() => turns.length > 1 && !document.querySelector('#send').disabled"
            )
            assert page.evaluate(
                "turns[turns.length-1].parent_turn_id === turns[turns.length-2].turn_id"
            )
            page.reload()
            page.locator("#turns article").first.wait_for()
            page.goto(args.base + "/corpus-graph")
            page.locator("#root option").first.wait_for(state="attached")
            page.locator("#entity-search").fill("Nennslingen")
            page.locator("#search").click()
            page.wait_for_function('() => document.querySelector("#root").options.length > 0')
            page.locator("#depth").select_option("2")
            page.locator("#graph-form button").last.click()
            page.locator("#edges table tr").nth(1).wait_for()
            with page.expect_download() as download:
                page.locator("#export-json").click()
            download.value.save_as(args.output / "graph-private.json")
            graph = json.loads((args.output / "graph-private.json").read_text())
            assert graph["edges"] and all(e["evidence_id"] for e in graph["edges"])
            with page.expect_download() as download:
                page.locator("#export-png").click()
            download.value.save_as(args.output / "graph-private.png")
            for width in [320, 360, 375, 768, 1024, 1440]:
                page.set_viewport_size({"width": width, "height": 1000})
                page.wait_for_timeout(150)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (
                    width
                )
                page.screenshot(path=str(args.output / f"corpus-{width}.png"))
            assert not errors, errors
            receipt = {
                "status": "PASS",
                "scope": "TECHNICAL_LOCAL_EXPOSED_JOURNEY",
                "methods_available": methods,
                "answer_status": turn["answer_status"],
                "snapshot": turn["dataset_snapshot"],
                "graph_edges": len(graph["edges"]),
                "widths": [320, 360, 375, 768, 1024, 1440],
                "answer_quality": "NOT_EVALUATED",
                "human_labels_created": 0,
                "rights": "PRIVATE_LOCAL_OUTPUT_NOT_FOR_UPLOAD",
            }
            (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
