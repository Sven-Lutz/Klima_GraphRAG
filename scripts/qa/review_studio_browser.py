"""Real Chrome smoke test of the Review Studio on an isolated technical fixture store.

Starts its OWN loopback app (never the shared runtime) on a free port with a technical
fixture workspace, imports three synthetic claim objects, logs in as a technical reviewer and
decides cards by keyboard only: confirm, undo within the grace period, reason chip, comment.
Screenshots at 1440 and 390 px go to generated/review-studio-screens/. No model, no network.

  python -m scripts.qa.review_studio_browser [--output generated/review-studio-screens]
"""

import argparse
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from test_local_validation import product  # noqa: E402

QUOTE = "TECHNICAL Planung Waerme 2026"
CLAIMS = [
    "SYNTHETIC Die Planung einer Waermeversorgung ist fuer 2026 dokumentiert.",
    "SYNTHETIC Die Planung umfasst 40 Prozent der Haushalte.",
    "SYNTHETIC Die Planung wurde 2019 abgeschlossen.",
]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def prepare(tmp):
    app, index = product(tmp)
    p = app.state.review_protocol
    assert p.technical, "Never run synthetic decisions against a real store"
    for name in ["studio_a", "studio_b"]:
        p.create_account("owner", name, "separate-secret-" + name, identity="SYNTHETIC " + name)
    p.create_account(
        "owner", "studio_adj", "separate-secret-adj", identity="SYNTHETIC adj", role="adjudicator"
    )
    with index.conn() as c:
        sha = c.execute("SELECT sha256 FROM sources LIMIT 1").fetchone()[0]
    ids = p.import_candidates(
        "owner",
        [
            dict(
                kind="claim",
                key=f"studio-browser-{i}",
                payload=dict(
                    label=text,
                    claim=text,
                    question="SYNTHETIC Welche Waermeplanung ist dokumentiert?",
                    municipalities=[dict(ags="09162111", name="TECHNICAL Teststadt")],
                    source_title="TECHNICAL FIXTURE",
                    source_url="https://example.invalid/fixture",
                    snapshot=p.snapshot,
                ),
                sources=[dict(sha256=sha, quote=QUOTE)],
                task_id="synthetic-task",
            )
            for i, text in enumerate(CLAIMS)
        ],
    )
    for oid in ids:
        p.assign("owner", oid, ["studio_a", "studio_b"], "studio_adj")
    return app, p, ids


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    checks, errors = [], []
    with tempfile.TemporaryDirectory() as tmp:
        app, protocol, ids = prepare(Path(tmp))
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
        )
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)

        def submitted(user):
            return {o for o in ids if user in protocol._latest("protocol_review", o)}

        def login(page, user):
            page.goto(base + "/studio", wait_until="networkidle")
            page.locator("#u").fill(user)
            page.locator("#p").fill("separate-secret-" + user)
            page.locator("#login-form button").press("Enter")
            page.locator("#attest-box").wait_for(state="visible")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            ctx = browser.new_context(viewport=dict(width=1440, height=1000))
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            # The anonymous /status probe on page load answers 401 by design (login prompt).
            page.on(
                "console",
                lambda m: m.type == "error" and "401" not in m.text and errors.append(m.text),
            )
            login(page, "studio_a")
            page.screenshot(path=str(output / "studio-1440-attest.png"))
            assert page.locator("#attest-go").is_disabled(), "Attestation must gate deciding"
            page.locator("#attest-box").focus()
            page.keyboard.press("Space")
            page.locator("#attest-go").focus()
            page.keyboard.press("Enter")
            page.locator("#card").wait_for(state="visible")
            checks.append("Attestation required and keyboard-operable before the first card")
            assert "1 von 3" not in page.locator("#progress-text").inner_text()
            assert page.locator("#progress-text").inner_text() == "0 von 3"
            assert page.locator("#c-quote mark").count() >= 1
            page.screenshot(path=str(output / "studio-1440-card.png"))

            # Card 1: SUPPORTED by keyboard, context via key C, confirm, grace period.
            first = page.locator("#c-claim").inner_text()
            page.keyboard.press("c")
            page.locator("#ctx p.anchor").wait_for()
            checks.append("Context (C) shows archive units with the anchored passage marked")
            page.keyboard.press("1")
            page.screenshot(path=str(output / "studio-1440-decided.png"))
            page.keyboard.press("Enter")
            page.locator("#toast").wait_for(state="visible")
            assert not submitted("studio_a"), "POST must wait for the grace period"
            assert page.locator("#c-claim").inner_text() != first
            checks.append("Card 1 confirmed by keys; next card shown while submit is pending")

            # Card 2: UNSUPPORTED + chip, confirm, undo within the grace period, reconfirm.
            second = page.locator("#c-claim").inner_text()
            for key in ["3", "q", "Enter"]:
                page.keyboard.press(key)
            page.wait_for_function(
                "()=>document.getElementById('toast-text').textContent.includes('Nicht gestützt')"
            )
            assert len(submitted("studio_a")) == 1, "Next decision flushes the previous submit"
            page.keyboard.press("u")
            page.wait_for_function(
                "(t)=>document.getElementById('c-claim').textContent===t", arg=second
            )
            assert page.locator("#chips button[aria-pressed=true]").count() == 1
            assert len(submitted("studio_a")) == 1, "Undone decision must not have been sent"
            checks.append("Undo restores card, decision and chip; nothing was submitted")
            page.keyboard.press("Enter")
            page.wait_for_function("()=>document.getElementById('c-claim').textContent!==''")

            # Card 3: PARTIALLY_SUPPORTED, free comment through K, Enter in the textarea.
            page.keyboard.press("2")
            page.keyboard.press("k")
            page.keyboard.type("SYNTHETIC Zahl nicht in der Passage.")
            page.keyboard.press("Enter")
            page.locator("#done").wait_for(state="visible")
            deadline = time.time() + 12
            while len(submitted("studio_a")) < 3 and time.time() < deadline:
                time.sleep(0.2)
            assert len(submitted("studio_a")) == 3, (
                "All pending submits flush after the grace period"
            )
            reviews = {
                o: protocol._latest("protocol_review", o)["studio_a"]["payload"] for o in ids
            }
            decisions = sorted(r["decision"] for r in reviews.values())
            assert decisions == ["PARTIALLY_SUPPORTED", "SUPPORTED", "UNSUPPORTED"], decisions
            for r in reviews.values():
                assert r["interaction"]["client"] == "studio-v1" and r["independent"]
                assert r["evidence_inspected"] is True and r["human"] is False  # technical store
            assert any(r["interaction"]["context_opened"] for r in reviews.values())
            assert any("Zahl/Einheit falsch" in r["comment"] for r in reviews.values())
            page.screenshot(path=str(output / "studio-1440-done.png"))
            checks.append("3 cards decided by keyboard; judgments stored with interaction metrics")
            ctx.close()

            # Mobile 390 px (second reviewer, nothing submitted).
            mobile = browser.new_context(viewport=dict(width=390, height=844), is_mobile=True)
            m = mobile.new_page()
            m.on("pageerror", lambda e: errors.append(str(e)))
            login(m, "studio_b")
            m.locator("#attest-box").check()
            m.locator("#attest-go").click()
            m.locator("#card").wait_for(state="visible")
            m.keyboard.press("3")
            m.screenshot(path=str(output / "studio-390-card.png"), full_page=True)
            overflow = m.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            assert overflow <= 1, f"Horizontal overflow at 390 px: {overflow}"
            assert not submitted("studio_b")
            checks.append("390 px layout without horizontal overflow")
            mobile.close()
            browser.close()
        server.should_exit = True
    assert not errors, errors
    return checks


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=ROOT / "generated/review-studio-screens")
    for line in run(ap.parse_args().output):
        print("OK", line)
