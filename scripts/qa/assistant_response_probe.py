"""Bounded real local assistant probe, exposed technical cases, not human quality labels."""

import argparse
import http.cookiejar
import json
import urllib.request
from pathlib import Path

QUESTIONS = [
    "Hallo!",
    "Was kannst du mir denn sagen?",
    "Was ist kommunale Wärmeplanung?",
    "Erkläre mir RAG.",
    "Was ist der Unterschied zwischen BM25 und Dense Retrieval?",
    "Warum sind kommunale Klimadaten relevant?",
    "Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?",
    "Was macht dieses Institut sonst noch?",
    "Wie viele E-Ladesäulen gibt es in Günzburg?",
    "Wie werden Photovoltaikanlagen in München gefördert?",
    "Vergleiche die Klimamaßnahmen von zwei Kommunen.",
    "Erkläre den Unterschied zwischen einer Prognose und einer Messung.",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(path, data=None, csrf=""):
        req = urllib.request.Request(
            "http://127.0.0.1:8828/api/chat/" + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
        )
        return json.load(op.open(req, timeout=40))

    session = request("session")
    cid = request("conversations", {}, session["csrf"])["id"]
    rows = []
    parent = None
    for q in QUESTIONS:
        row = request(
            "conversations/" + cid + "/turns",
            dict(question=q, parent_turn_id=parent, diagnostic_capture=True),
            session["csrf"],
        )
        rows.append(row)
        parent = row["turn_id"]
        (args.output / "turns-private.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2)
        )
        print(q, row["answer_status"], row["answer"][:350], flush=True)
    (args.output / "receipt.json").write_text(
        json.dumps(
            dict(
                scope="EXPOSED_REAL_TECHNICAL_PROBE_NOT_INDEPENDENT_QUALITY",
                attempts=len(rows),
                statuses=[r["answer_status"] for r in rows],
                human_labels_created=0,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
