"""Real HTTP lifecycle/inference probe; local private receipts only, no quality labels."""

import argparse
import concurrent.futures
import http.client
import json
import time
import uuid
from http.cookies import SimpleCookie
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--wait-loaded", action="store_true")
    p.add_argument("--cancel-only", action="store_true")
    p.add_argument("--warmup", action="store_true", help="Bounded explicit warm loaded-model test")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    cookie, csrf = "", ""

    def call(path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", 8828, timeout=55)
        headers = {"Content-Type": "application/json", "Cookie": cookie, "X-CSRF-Token": csrf}
        started = time.perf_counter()
        try:
            conn.request(
                "POST" if data is not None else "GET",
                path,
                json.dumps(data) if data is not None else None,
                headers,
            )
            r = conn.getresponse()
            return (
                r.status,
                json.loads(r.read()),
                r.getheader("set-cookie"),
                time.perf_counter() - started,
            )
        finally:
            conn.close()

    status, session, raw_cookie, _ = call("/api/chat/session")
    assert status == 200
    jar = SimpleCookie(raw_cookie)
    cookie = "klima_chat=" + jar["klima_chat"].value
    csrf = session["csrf"]
    status, chat, _, _ = call("/api/chat/conversations", {})
    assert status == 200
    cid = chat["id"]
    path = f"/api/chat/conversations/{cid}"
    rows = []
    if args.warmup:
        assert call("/readyz")[0] == 200
        backend = http.client.HTTPConnection("127.0.0.1", 11435, timeout=40)
        backend.request(
            "POST",
            "/api/chat",
            json.dumps(
                dict(
                    model="qwen3:4b",
                    messages=[dict(role="user", content="Antworte nur OK.")],
                    think=False,
                    stream=False,
                    keep_alive="10s",
                    options=dict(num_ctx=2048, num_predict=8, num_thread=2),
                )
            ),
            {"Content-Type": "application/json"},
        )
        response = backend.getresponse()
        assert response.status == 200
        response.read(65536)
        backend.close()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rid = str(uuid.uuid4())
        pending = pool.submit(
            call,
            path + "/turns",
            dict(question="Erkläre kommunale Wärmeplanung.", chat_mode="general", request_id=rid),
        )
        time.sleep(0.1)
        busy = call(path + "/turns", dict(question="Erkläre RAG.", chat_mode="general"))
        assert busy[0] == 429, (busy[0], pending.result()[1].get("generation_receipt"))
        if args.wait_loaded:
            loaded = False
            for _ in range(150):
                backend = http.client.HTTPConnection("127.0.0.1", 11435, timeout=3)
                backend.request("GET", "/api/ps")
                loaded = bool(json.loads(backend.getresponse().read())["models"])
                backend.close()
                if loaded or pending.done():
                    break
                time.sleep(0.1)
            assert loaded and not pending.done(), "No active loaded inference to cancel"
            time.sleep(1)
            assert not pending.done(), "Generation finished before loaded cancellation window"
        assert call("/healthz")[0] == 200
        cancelled = call(path + "/cancel/" + rid, {})
        assert cancelled[0] == 200 and cancelled[1]["cancellation_requested"]
        first = pending.result(timeout=8)
        assert first[0] == 499, first[0]
        assert call(path)[1] == [], "Cancelled turn was persisted"
        rows.append(
            dict(
                test="parallel_busy_and_cancel",
                cancellation_phase="loaded_model" if args.wait_loaded else "transport_startup",
                http=first[0],
                busy=busy[0],
                seconds=first[3],
                persisted=False,
            )
        )
    (args.output / "partial.json").write_text(json.dumps(rows, indent=2))
    questions = (
        []
        if args.cancel_only
        else [
            ("Was kannst du mir denn sagen?", "auto"),
            ("Erkläre mir RAG.", "general"),
            ("Was ist kommunale Wärmeplanung?", "general"),
        ]
    )
    for question, mode in questions:
        status, data, _, seconds = call(path + "/turns", dict(question=question, chat_mode=mode))
        rows.append(
            dict(
                test="conversation",
                question=question,
                http=status,
                answer_status=data.get("answer_status"),
                model=data.get("model_version"),
                seconds=seconds,
            )
        )
        (args.output / "answers-private.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2)
        )
        (args.output / "partial.json").write_text(json.dumps(rows, indent=2))
        assert status == 200 and data["answer_status"] == "GENERAL_ANSWER", rows[-1]
    release_started = time.monotonic()
    for _ in range(50):
        conn = http.client.HTTPConnection("127.0.0.1", 11435, timeout=3)
        conn.request("GET", "/api/ps")
        loaded = json.loads(conn.getresponse().read())["models"]
        conn.close()
        if not loaded:
            break
        time.sleep(0.1)
    assert loaded == [], "keep_alive=0 did not unload model within bounded observation"
    assert call("/healthz")[0] == 200
    receipt = dict(
        status="PASS_DEFINED_TECHNICAL_SCOPE",
        rows=rows,
        model_unloaded=True,
        model_release_observation_seconds=time.monotonic() - release_started,
        warmup=args.warmup,
        health=200,
        quality="NOT_EVALUATED",
    )
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
