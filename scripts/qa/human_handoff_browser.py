"""Real-source human-workflow mechanics, all proposals AUTOMATED_TECHNICAL_TEST and unjudged."""

import argparse
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8828")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--report", type=Path, default=Path("generated/v3-human-pilot-run-01/summary.json")
    )
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    probe = next(c for c in report["cases"] if c["output"].get("claims"))
    probe_id = hashlib.sha256(
        json.dumps(probe["output"], sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    probe_task = next(t for t in report["benchmark"]["tasks"] if t["task_id"] == probe["task_id"])
    args.output.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as runtime:
        with runtime.chromium.launch(channel="chrome", headless=True) as browser:
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def technical(route):
                if route.request.method == "POST":
                    route.continue_(
                        post_data=json.dumps(
                            {**route.request.post_data_json, "origin": "AUTOMATED_TECHNICAL_TEST"}
                        )
                    )
                else:
                    route.continue_()

            page.route("**/api/chat/human-review", technical)
            page.goto(args.base + "/human-review?slot=A")
            page.locator("#human-task option").nth(27).wait_for(state="attached")
            page.locator("#human-task").select_option(probe["task_id"])
            page.locator("#human-question h2").filter(has_text=probe_task["question"]).wait_for()
            assert page.locator("#human-answers").is_hidden()
            assert page.locator("input[type=password]").count() == 0
            page.locator("#reviewer-name").fill("TECHNICAL_AUTOMATION_NOT_A_PERSON")
            page.locator("#reference-answer").fill("AUTOMATED_TECHNICAL_TEST; no human reference.")
            page.locator("#aspects").fill("TECHNICAL unjudged aspect")
            page.locator("#citation-requirements").fill("TECHNICAL unjudged citation requirement")
            page.get_by_text("Originalbelege und Belegauswahl", exact=True).click()
            source = page.get_by_role(
                "link", name="Vollständiges Original öffnen", exact=True
            ).first
            response = page.request.get(args.base + source.get_attribute("href"))
            assert (
                response.status == 200 and "sandbox" in response.headers["content-security-policy"]
            )
            assert len(response.headers["x-original-sha256"]) == 64
            page.locator("#submit-reference").click()
            page.locator("#human-answers").wait_for(state="visible")
            assert page.locator("#reference-answer").is_disabled()
            page.locator("#human-case").select_option(probe_id)
            page.get_by_label("Fachlich korrekt?", exact=True).first.wait_for()
            page.get_by_label(
                "Trägt dieses konkrete Zitat die Aussage?", exact=True
            ).first.wait_for()
            page.locator("#case-comment").fill("AUTOMATED_TECHNICAL_TEST; all judgments unknown.")
            page.get_by_role("status").filter(has_text="Bewertungsentwurf gespeichert").wait_for()
            page.locator("#submit-answer").click()
            page.locator("#submit-answer").wait_for(state="visible")
            page.wait_for_function('() => document.getElementById("submit-answer").disabled')
            with page.expect_download() as download:
                page.locator("#human-export").click()
            download.value.save_as(args.output / "technical-proposals-private.json")
            data = json.loads((args.output / "technical-proposals-private.json").read_text())
            assert data["human_gold"] is False
            assert all(e["origin"] == "AUTOMATED_TECHNICAL_TEST" for e in data["events"])
            assert all(
                v is None
                for e in data["events"]
                for group in e["judgments"].values()
                for v in group.values()
            )
            for width in [320, 360, 375, 768, 1024, 1440]:
                capture = browser.new_context(
                    viewport={"width": width, "height": 1000}, storage_state=context.storage_state()
                )
                view = capture.new_page()
                view.goto(args.base + "/human-review")
                view.locator("#human-task option").nth(27).wait_for(state="attached")
                view.locator("#human-task").select_option(probe["task_id"])
                view.wait_for_function("() => document.getElementById('reference-answer').disabled")
                view.locator("#human-case").select_option(probe_id)
                view.get_by_label("Fachlich korrekt?", exact=True).first.wait_for()
                assert view.evaluate("document.querySelectorAll('#reference-form').length === 1")
                assert view.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                view.locator("#human-answers").scroll_into_view_if_needed()
                view.screenshot(path=str(args.output / f"human-review-{width}.png"))
                view.locator("#case-content").screenshot(
                    path=str(args.output / f"claims-{width}.png")
                )
                capture.close()
            page.reload()
            page.locator("#human-task option").nth(27).wait_for(state="attached")
            page.locator("#human-task").select_option(probe["task_id"])
            page.wait_for_function('() => document.getElementById("reference-answer").disabled')
            second = browser.new_context()
            other = second.new_page()
            other.goto(args.base + "/human-review?slot=B")
            other.locator("#human-task option").nth(27).wait_for(state="attached")
            assert other.locator("#reference-answer").input_value() == ""
            assert other.locator("#human-answers").is_hidden()
            third = browser.new_context()
            resumed = third.new_page()
            resumed.goto(args.base + "/human-review?slot=A")
            resumed.locator("#human-task option").nth(27).wait_for(state="attached")
            resumed.locator("#human-import").set_input_files(
                args.output / "technical-proposals-private.json"
            )
            resumed.get_by_role("status").filter(has_text="Eigenes Paket fortgesetzt").wait_for()
            resumed.locator("#human-task").select_option(probe["task_id"])
            resumed.wait_for_function("() => document.getElementById('reference-answer').disabled")
            assert resumed.locator("#reference-answer").is_disabled()
            assert (
                resumed.locator("#reference-answer")
                .input_value()
                .startswith("AUTOMATED_TECHNICAL_TEST")
            )
            second.close()
            third.close()
            context.close()
            assert not errors, errors
            receipt = dict(
                status="SOFTWARE_PASS",
                pilot_tasks=28,
                human_judgments_created=0,
                identity="TECHNICAL_AUTOMATION_ONLY",
                independent_gold=False,
                checks=[
                    "original_integrity",
                    "reference_first_blinding",
                    "immutable_submission",
                    "autosave",
                    "export",
                    "import_resume",
                    "owner_isolation",
                    "responsive_layout",
                ],
            )
            (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps(receipt))


if __name__ == "__main__":
    main()
