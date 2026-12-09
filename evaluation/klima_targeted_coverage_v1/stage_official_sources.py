"""Stage a narrowly scoped, provenance-preserving *candidate* document supplement.

This never opens or changes the GraphRAG SQLite snapshot or embedding artifacts.
Standard library only. Nothing staged here is automatically eligible as model evidence.
"""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import secrets
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
EVAL_DIR = ROOT.parent
MANIFEST = ROOT / "sources.json"
MAX_BYTES = 20 * 1024 * 1024
ALLOWED_HOSTS = {"www.ingolstadt.de", "ingolstadt.de"}

class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str,str|None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
        elif not self.skip_depth and tag in {"p", "div", "li", "h1", "h2", "h3", "h4", "section", "article", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        elif not self.skip_depth and tag in {"p", "div", "li", "h1", "h2", "h3", "h4", "section", "article"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth and data.strip():
            self.parts.append(data)

    def get_text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


def is_allowed_url(url: str) -> bool:
    parts = urlparse(url)
    return parts.scheme == "https" and (parts.hostname or "").lower() in ALLOWED_HOSTS and not parts.username and not parts.password


def get_sources() -> dict:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert data["municipality_id"] == "09161000"
    assert data["evaluation_reference_date"] == "2026-10-15"
    ids = set()
    urls = set()
    for entry in data["sources"]:
        assert re.fullmatch(r"IN-[A-Z]+-\d{3}", entry["id"]), entry
        assert entry["id"] not in ids, "Duplicate ID"
        assert entry["url"] not in urls, "Duplicate URL"
        assert is_allowed_url(entry["url"]), "URL outside allowed municipal hosts"
        ids.add(entry["id"])
        urls.add(entry["url"])
    return data


def capture_one(source: dict, out: Path) -> dict:
    result = {
        "source_id": source["id"],
        "topic": source["topic"],
        "requested_url": source["url"],
        "downloaded_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_2026_10_15_verified": False,
        "approved_for_model_evidence": False,
    }
    try:
        req = Request(source["url"], headers={"User-Agent": "KlimaResearchCoverageAudit/1.0 (manual authorized research; no broad crawl)", "Accept": "text/html,application/pdf,application/octet-stream;q=0.8,*/*;q=0.5"})
        with urlopen(req, timeout=30) as resp:
            final_url = resp.geturl()
            if not is_allowed_url(final_url):
                raise ValueError(f"Redirected outside approved municipal host: {final_url}")
            content_type = resp.headers.get_content_type().lower()
            charset = resp.headers.get_content_charset() or "utf-8"
            content = resp.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise ValueError("File exceeds 20 MiB safety limit")
            if content_type not in {"text/html", "application/pdf", "text/plain", "application/octet-stream"}:
                raise ValueError(f"Unsupported content type: {content_type}")
            # HTML pages can be served as octet-stream. Prefer magic header for PDF.
            pdf = content.startswith(b"%PDF-")
            suffix = ".pdf" if pdf else ".html" if content_type == "text/html" else ".bin"
            filename = source["id"] + suffix
            (out / filename).write_bytes(content)
            result.update({
                "status": "captured",
                "final_url": final_url,
                "content_type": content_type,
                "content_sha256": hashlib.sha256(content).hexdigest(),
                "byte_length": len(content),
                "raw_file": filename,
                "last_modified_header": resp.headers.get("Last-Modified"),
                "etag_header": resp.headers.get("ETag"),
            })
            if content_type == "text/html" and not pdf:
                parser = TextExtractor()
                parser.feed(content.decode(charset, errors="replace"))
                txtfile = source["id"] + ".txt"
                (out / txtfile).write_text(parser.get_text(), encoding="utf-8")
                result["extracted_text_file"] = txtfile
    except Exception as exc:
        result.update(status="capture_failed", error=f"{type(exc).__name__}: {exc}"[:500])
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    actions = ap.add_mutually_exclusive_group(required=True)
    actions.add_argument("--check", action="store_true", help="Validate seed manifest only; no network or disk writes")
    actions.add_argument("--fetch", action="store_true", help="Download only the listed official URLs to new isolated folder")
    ap.add_argument("--limit", type=int, default=0, help="Fetch only first N sources; 0 means all")
    args = ap.parse_args()
    data = get_sources()
    print("SEED MANIFEST: PASS")
    print("MUNICIPALITY: Ingolstadt (09161000)")
    print("REFERENCE DATE:", data["evaluation_reference_date"])
    print("CANDIDATE OFFICIAL SOURCES:", len(data["sources"]))
    print("FROZEN SQLITE: UNTOUCHED")
    print("CURRENT EVIDENCE STATUS: UNVERIFIED")
    for entry in data["sources"]:
        print(entry["id"], entry["topic"], entry["url"])
    if args.check:
        print("CHECK PASSED: no files changed; no network used")
        return
    if args.limit < 0:
        ap.error("--limit cannot be negative")
    chosen = data["sources"][:args.limit or None]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + secrets.token_hex(3)
    out = EVAL_DIR / "coverage_supplements" / "ingolstadt" / run_id
    out.mkdir(parents=True, exist_ok=False)
    captures = []
    for source in chosen:
        result = capture_one(source, out)
        captures.append(result)
        print("SOURCE", source["id"], "=>", result["status"], result.get("raw_file", result.get("error")))
    meta = {
        "schema_version": "1.0",
        "original_manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "evaluation_reference_date": data["evaluation_reference_date"],
        "scope": "external_candidate_source_staging_ONLY",
        "approved_for_model_evidence": False,
        "sources": captures,
    }
    (out / "capture_manifest.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("OUTPUT FOLDER:", out)
    print("CAPTURED:", sum(r["status"] == "captured" for r in captures), "/", len(captures))
    print("No integration into V7 was attempted; historical validity and policy assertions require review")

if __name__ == "__main__":
    main()
