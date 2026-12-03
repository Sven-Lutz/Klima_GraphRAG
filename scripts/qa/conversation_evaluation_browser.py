"""Owner-local evaluation journey. Outputs contain private evidence; never publish."""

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
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route(
                "**/api/chat/scientific-evaluation/notes",
                lambda route: route.continue_(
                    post_data=json.dumps(
                        {**route.request.post_data_json, "origin": "AUTOMATED_TECHNICAL_TEST"}
                    )
                ),
            )
            page.goto(args.base + "/experiments")
            page.get_by_role("heading", name="Wissenschaftliche Evaluation", exact=True).wait_for()
            picker = page.get_by_label("Benchmarkfrage auswählen", exact=True)
            picker.wait_for()
            assert picker.locator("option").count() == 96
            page.get_by_label("Fragetyp filtern", exact=True).select_option("actor")
            page.get_by_label("Fragetyp filtern", exact=True).select_option("ALL")
            original = page.get_by_role(
                "link", name="Archiviertes Original öffnen", exact=True
            ).first
            response = page.request.get(args.base + original.get_attribute("href"))
            assert response.status == 200
            assert "sandbox" in response.headers["content-security-policy"]
            assert len(response.headers["x-original-sha256"]) == 64
            page.get_by_label("Optionaler Annotationskommentar").fill(
                "AUTOMATED_TECHNICAL_TEST: autosave probe, no suitability or human judgment."
            )
            page.get_by_role("status").filter(has_text="Lokale Notiz gespeichert").wait_for()
            with page.expect_download() as download:
                page.get_by_role("button", name="Evaluationslauf exportieren", exact=True).click()
            download.value.save_as(args.output / "evaluation-private.json")
            record = json.loads((args.output / "evaluation-private.json").read_text())
            assert all(n["human_gold"] is False for n in record["notes"])
            assert all(n["decision"] == "pending" for n in record["notes"])
            assert all(
                m["value"] is None
                for a in record["report"]["aggregates"]
                for m in a["metrics"].values()
            )
            for width in [320, 360, 375, 768, 1024, 1440]:
                page.set_viewport_size({"width": width, "height": 1000})
                page.wait_for_timeout(100)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(args.output / f"evaluation-{width}.png"))
            page.reload()
            page.get_by_label("Optionaler Annotationskommentar").wait_for()
            assert (
                "AUTOMATED_TECHNICAL_TEST"
                in page.get_by_label("Optionaler Annotationskommentar").input_value()
            )
            other = browser.new_context()
            second = other.new_page()
            second.goto(args.base + "/experiments")
            second.get_by_label("Optionaler Annotationskommentar").wait_for()
            assert second.get_by_label("Optionaler Annotationskommentar").input_value() == ""
            other.close()
            assert not errors, errors
            (args.output / "receipt.json").write_text(
                json.dumps(
                    {
                        "status": "SOFTWARE_PASS",
                        "human_judgments_created": 0,
                        "quality": "SCIENTIFIC_REVIEW_REQUIRED",
                        "widths": [320, 360, 375, 768, 1024, 1440],
                        "private_output": True,
                    },
                    indent=2,
                )
                + "\n"
            )
            print("SOFTWARE_PASS: bound report, originals, autosave, isolation, export, six widths")


if __name__ == "__main__":
    main()
