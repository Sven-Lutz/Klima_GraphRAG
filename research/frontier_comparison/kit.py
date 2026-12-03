"""Minimal exploratory frontier-comparison kit.

Conditions
  A  frontier LLM product with native web search (manual, owner-executed)
  B  KlimaRAG product path via the local chat API (executed here)
  C  frontier LLM given exactly the evidence KlimaRAG retrieved for B (manual)

Subcommands
  run-local  ask every question once, in a fresh conversation, via the chat API
  packets    write ready-to-paste Markdown packets for A and C plus a response template

Outputs contain municipal source text and stay under ignored ``generated/``.
Nothing here labels quality; all outputs are UNVALIDATED.
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.cookiejar
import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_API = "http://127.0.0.1:8828/api/chat/"

PROMPT_A = """Bitte beantworte die folgende Frage zu bayerischen Kommunen so gründlich und \
korrekt wie möglich. Nutze die Websuche. Belege jede wesentliche Aussage mit einer \
Quelle (URL) und nenne, wenn möglich, das Datum der Quelle. Kennzeichne klar, was du \
nicht belegen kannst oder was veraltet sein könnte.

Frage: {question}
"""

PROMPT_C = """Beantworte die folgende Frage ausschließlich auf Grundlage der unten \
aufgeführten Belegstellen. Nutze kein weiteres Wissen und keine Websuche. Belege jede \
Aussage mit der Nummer der Belegstelle, z. B. [2]. Wenn die Belege die Frage nicht oder \
nur teilweise beantworten, sage das ausdrücklich und benenne, was fehlt. Achte auf das \
Alter der Belege.

Frage: {question}

Belegstellen:
{evidence}
"""


def _git_head(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "UNKNOWN"


def _all_questions(selection: dict) -> list[dict]:
    exemplars = (selection.get("owner_exemplars") or {}).get("questions", [])
    return list(selection["questions"]) + list(exemplars)


class ChatClient:
    def __init__(self, base: str, timeout: float) -> None:
        self.base = base
        self.timeout = timeout
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.csrf = self._call("session")["csrf"]

    def _call(self, path: str, data: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json", "X-CSRF-Token": getattr(self, "csrf", "")},
        )
        with self.opener.open(request, timeout=self.timeout) as response:
            return json.load(response)

    def ask_fresh(
        self, question: str, answer_mode: str = "configured", mode: str | None = None
    ) -> dict:
        conversation = self._call("conversations", {})["id"]
        body = {
            "question": question,
            "parent_turn_id": None,
            "diagnostic_capture": True,
            "answer_mode": answer_mode,
        }
        if mode:
            body["mode"] = mode  # explicit retrieval method (controlled ablation)
        return self._call(f"conversations/{conversation}/turns", body)


def evidence_items(row: dict) -> list[dict]:
    """Evidence exactly as retrieved for the turn, in rank order, with exclusion reasons."""
    excluded = {
        e["evidence_id"]: e.get("reason") for e in row["diagnostics"].get("excluded_evidence", [])
    }
    items = []
    for item in (row.get("trace") or {}).get("evidence", []):
        meta = item.get("source_metadata") or {}
        citation = item.get("citation") or {}
        document = item.get("document") or {}
        items.append(
            {
                "rank": item.get("rank"),
                "evidence_id": item["evidence_id"],
                "kept_by_product": item["evidence_id"] not in excluded,
                "exclusion_reason": excluded.get(item["evidence_id"]),
                "url": document.get("source_url") or meta.get("url") or citation.get("url"),
                "title": document.get("heading_context")
                or (meta.get("locator") or {}).get("heading"),
                # Publication dates are mostly unknown; never substitute the crawl date for them.
                "date": (
                    f"veröffentlicht {meta['publication_date']}"
                    if meta.get("publication_date")
                    else (
                        f"Veröffentlichungsdatum unbekannt, abgerufen {meta['retrieved_at'][:10]}"
                        if meta.get("retrieved_at")
                        else "Datum unbekannt"
                    )
                ),
                "municipality_ids": document.get("municipality_ids"),
                "text": item.get("evidence_text", ""),
            }
        )
    return items


def run_local(
    selection: dict,
    output: Path,
    api: str,
    repo: Path,
    timeout: float,
    max_attempts: int = 4,
    backoff_s: float = 20.0,
    answer_mode: str = "configured",
    mode: str | None = None,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing run: {output}")
    client = ChatClient(api, timeout)
    commit = _git_head(repo)
    with output.open("w", encoding="utf-8") as sink:
        for q in _all_questions(selection):
            started = dt.datetime.now(dt.timezone.utc).isoformat()
            t0 = time.perf_counter()
            record = {
                "id": q["id"],
                "condition": "B",
                "question": q["natural_question"],
                "started_utc": started,
                "repo_commit": commit,
                "answer_mode": answer_mode,
                "requested_retrieval_mode": mode,
            }
            attempts: list[dict] = []
            row = None
            for attempt in range(1, max_attempts + 1):
                t_attempt = time.perf_counter()
                try:
                    row = client.ask_fresh(q["natural_question"], answer_mode, mode)
                    break
                except urllib.error.HTTPError as exc:
                    attempts.append(
                        {
                            "attempt": attempt,
                            "http_status": exc.code,
                            "seconds": round(time.perf_counter() - t_attempt, 2),
                        }
                    )
                    if exc.code not in (429, 503, 504) or attempt == max_attempts:
                        break
                    time.sleep(backoff_s * attempt)
                except (urllib.error.URLError, TimeoutError) as exc:
                    attempts.append(
                        {
                            "attempt": attempt,
                            "error": type(exc).__name__,
                            "seconds": round(time.perf_counter() - t_attempt, 2),
                        }
                    )
                    break
            record["failed_attempts"] = attempts
            try:
                if row is None:
                    raise RuntimeError(f"no response after {len(attempts)} attempts: {attempts}")
                record.update(
                    status="OK",
                    latency_s=round(time.perf_counter() - t0, 2),
                    answer=row.get("answer"),
                    answer_status=row.get("answer_status"),
                    answer_type=row.get("answer_type"),
                    generation_outcome=row["diagnostics"].get("generation_outcome"),
                    generation_error_code=row["diagnostics"].get("generation_error_code"),
                    assembly_state=(row["diagnostics"].get("assembly") or {}).get("state"),
                    route=row["diagnostics"].get("route"),
                    method=(row.get("query_plan") or {}).get("method"),
                    model=(row.get("generation_configuration") or {}).get("model"),
                    model_digest=(row.get("generation_configuration") or {}).get("digest"),
                    provider=row.get("generation_provider"),
                    prompt_version=row.get("prompt_version"),
                    snapshot=row.get("dataset_snapshot"),
                    scope=row.get("context_labels"),
                    evidence=evidence_items(row),
                    validation="UNVALIDATED",
                    raw=row,
                )
            except Exception as exc:  # recorded, never hidden
                record.update(
                    status="ERROR",
                    latency_s=round(time.perf_counter() - t0, 2),
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
            sink.flush()
            print(
                q["id"],
                record["status"],
                record.get("answer_status"),
                record.get("latency_s"),
                flush=True,
            )


def _format_evidence(items: list[dict], limit_chars: int) -> str:
    lines, used = [], 0
    for number, item in enumerate(items, 1):
        text = " ".join(item["text"].split())
        if used + len(text) > limit_chars:
            text = text[: max(0, limit_chars - used)] + " …"
        used += len(text)
        meta = ", ".join(x for x in (item.get("title"), item.get("url"), item.get("date")) if x)
        lines.append(f"[{number}] ({meta or 'Quelle ohne Metadaten'})\n{text}\n")
        if used >= limit_chars:
            break
    return "\n".join(lines) if lines else "(KlimaRAG hat keine Belegstellen gefunden.)"


def packets(selection: dict, run: Path, out_dir: Path, limit_chars: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    b_rows = {}
    for line in run.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        b_rows[rec["id"]] = rec
    a_parts = [
        "# Bedingung A — Frontier-LLM mit Websuche\n",
        "Jede Frage in einem **neuen Chat** stellen, Websuche **an**. Antwort vollständig "
        "kopieren. Modell, Produkt, Datum und Websuche-Status im Antwort-Template notieren.\n",
    ]
    c_parts = [
        "# Bedingung C — Frontier-LLM mit KlimaRAG-Belegen\n",
        "Jede Frage in einem **neuen Chat** stellen, Websuche **aus**. Antwort vollständig "
        "kopieren und im Antwort-Template notieren.\n",
    ]
    template = []
    for q in _all_questions(selection):
        prompt_a = PROMPT_A.format(question=q["natural_question"])
        a_parts.append(f"\n---\n\n## {q['id']}\n\n```text\n{prompt_a}```\n")
        items = b_rows.get(q["id"], {}).get("evidence") or []
        c_parts.append(
            f"\n---\n\n## {q['id']}\n\n```text\n"
            + PROMPT_C.format(
                question=q["natural_question"], evidence=_format_evidence(items, limit_chars)
            )
            + "```\n"
        )
        for condition in ("A", "C"):
            template.append(
                {
                    "id": q["id"],
                    "condition": condition,
                    "product": "",
                    "model_shown_in_ui": "",
                    "date": "",
                    "web_search": condition == "A",
                    "response_text": "",
                    "notes": "",
                    "entered_by": "",
                }
            )
    (out_dir / "condition_A_web.md").write_text("".join(a_parts), encoding="utf-8")
    (out_dir / "condition_C_evidence.md").write_text("".join(c_parts), encoding="utf-8")
    (out_dir / "responses_template.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in template), encoding="utf-8"
    )
    print("wrote", out_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run-local")
    p_run.add_argument("--selection", type=Path, required=True)
    p_run.add_argument("--output", type=Path, required=True)
    p_run.add_argument("--api", default=DEFAULT_API)
    p_run.add_argument("--repo", type=Path, default=Path("."))
    p_run.add_argument("--timeout", type=float, default=300)
    p_run.add_argument("--answer-mode", choices=["configured", "extractive"], default="configured")
    p_run.add_argument("--mode", default=None, help="explicit retrieval mode, e.g. semantic|hybrid")
    p_pk = sub.add_parser("packets")
    p_pk.add_argument("--selection", type=Path, required=True)
    p_pk.add_argument("--run", type=Path, required=True)
    p_pk.add_argument("--output-dir", type=Path, required=True)
    p_pk.add_argument("--evidence-chars", type=int, default=6000)
    args = parser.parse_args(argv)
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    if args.command == "run-local":
        run_local(
            selection,
            args.output,
            args.api,
            args.repo,
            args.timeout,
            answer_mode=args.answer_mode,
            mode=args.mode,
        )
    else:
        packets(selection, args.run, args.output_dir, args.evidence_chars)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
