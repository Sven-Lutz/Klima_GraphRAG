"""Real disposable HTTP server/provider fault injection; never alters the live model worker."""

import argparse
import http.client
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def serve(directory):
    import uvicorn

    from crawler.web.conversation import create_conversation_app
    from crawler.web.fixture import create_fixture_service
    from crawler.web.local_chat_provider import LocalChatProvider

    class FailingBackend(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    backend = ThreadingHTTPServer(("127.0.0.1", 0), FailingBackend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    service = create_fixture_service(directory / "fixture")
    service.general_generation = dict(
        provider=LocalChatProvider(
            dict(
                endpoint=f"http://127.0.0.1:{backend.server_port}",
                model="SYNTHETIC_FAULT",
                digest="0" * 64,
            )
        ),
        metadata=dict(model="SYNTHETIC_FAULT", digest="0" * 64, context_window=2048),
    )
    app = create_conversation_app(service, directory)
    uvicorn.run(app, host="127.0.0.1", port=8839, access_log=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--serve", action="store_true")
    a = p.parse_args()
    if a.serve:
        serve(a.output)
        return
    a.output.mkdir(parents=True, exist_ok=False)
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "scripts.qa.inference_failure_probe",
            "--serve",
            "--output",
            str(a.output),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    cookie, csrf = "", ""

    def call(path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", 8839, timeout=10)
        try:
            conn.request(
                "GET" if body is None else "POST",
                path,
                json.dumps(body) if body is not None else None,
                {"Cookie": cookie, "X-CSRF-Token": csrf, "Content-Type": "application/json"},
            )
            r = conn.getresponse()
            return r.status, json.loads(r.read()), r.getheader("set-cookie")
        finally:
            conn.close()

    try:
        for _ in range(100):
            if child.poll() is not None:
                raise RuntimeError("Disposable server startup failed (reserve/port); no pass")
            try:
                if call("/healthz")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.1)
        status, session, raw_cookie = call("/api/chat/session")
        assert status == 200
        cookie = raw_cookie.split(";")[0]
        csrf = session["csrf"]
        cid = call("/api/chat/conversations", {})[1]["id"]
        path = f"/api/chat/conversations/{cid}/turns"
        status, failure, _ = call(path, dict(question="Erkläre RAG.", chat_mode="general"))
        assert status == 200 and failure["answer_status"] == "ERROR"
        status, recovery, _ = call(path, dict(question="Was kannst du mir denn sagen?"))
        assert status == 200 and recovery["answer_status"] == "GENERAL_ANSWER"
        assert call("/healthz")[0] == 200
        receipt = dict(
            scope="SYNTHETIC_REAL_HTTP_FAULT_NOT_ANSWER_QUALITY",
            provider_http=503,
            turn_http=200,
            turn_status="ERROR",
            next_request="GENERAL_ANSWER",
            health=200,
            server_survived=True,
        )
        (a.output / "receipt.json").write_text(json.dumps(receipt, indent=2))
        print(json.dumps(receipt))
    finally:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


if __name__ == "__main__":
    main()
