#!/usr/bin/env python3
"""Versioned, isolated SQLite FTS5 evidence index for two vetted Ingolstadt PDFs.

Does not import or modify Klima GraphRAG source modules, the frozen benchmark,
or the frozen SQLite dataset. Historical evidence != current entitlement.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_PARENT = (
    PROJECT_ROOT / "evaluation" / "coverage_supplements" / "ingolstadt"
)

SOURCES = (
    {
        "id": "IN-SOLAR-003",
        "filename": "IN-SOLAR-003.pdf",
        "sha256": "0a44389530f25765c038587bc71d83565f26cc62512a28bd2f9f822ab5489aee",
        "expected_pages": 7,
        "url": "https://www.ingolstadt.de/sessionnet/getfile.php?id=201399&type=do",
        "document_type": "directive_annex_to_2023_council_submission",
        "document_date": None,
        "effective_start_reported": "2023-07-01",
        "historical_end_reported": None,
        "valid_on_2026_10_15": "UNVERIFIED",
        "notes": "Directive says effective 1 July 2023; do not infer 2026 validity.",
    },
    {
        "id": "IN-SOLAR-004",
        "filename": "IN-SOLAR-004-financing-decision.pdf",
        "sha256": "6c363d95bfcd828f53e2a694e38a09069a10270465c75cb3507f576ff0b9abb1",
        "expected_pages": 5,
        "url": "https://www.ingolstadt.de/sessionnet/getfile.php?id=205534&type=do",
        "document_type": "council_financing_proposal_not_confirmed_adopted",
        "document_date": "2023-07-10",
        "council_meeting_scheduled": "2023-07-25",
        "effective_start_reported": None,
        "historical_end_reported": "2024-12-31_OR_BUDGET_EXHAUSTION",
        "valid_on_2026_10_15": "UNVERIFIED",
        "notes": "Proposal says program until 31 Dec 2024 or until funds exhausted; adoption and later extension not verified.",
    },
)

MUNICIPALITY_ID = "09161000"
REFERENCE_DATE = "2026-10-15"


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_source_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    if not DEFAULT_SOURCE_PARENT.is_dir():
        raise FileNotFoundError(f"Source folder not found: {DEFAULT_SOURCE_PARENT}")
    candidates = sorted(
        (p for p in DEFAULT_SOURCE_PARENT.iterdir()
         if p.is_dir() and all((p / s["filename"]).is_file() for s in SOURCES)),
        key=lambda p: p.name,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(
            f"No folder under {DEFAULT_SOURCE_PARENT} contains both reviewed PDF files. "
            "Use --source-dir to select the capture folder."
        )
    return candidates[0]


def verify_sources(folder: Path) -> list[dict]:
    verified = []
    for spec in SOURCES:
        path = folder / spec["filename"]
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}")
        data = path.read_bytes()
        h = digest_bytes(data)
        if h != spec["sha256"]:
            raise ValueError(
                f"SHA256 mismatch for {path.name}: expected {spec['sha256']}, got {h}; "
                "refuse to index a changed document"
            )
        if not data.startswith(b"%PDF-"):
            raise ValueError(f"Not a PDF: {path}")
        verified.append({**spec, "path": str(path), "size_bytes": len(data)})
    return verified


def chunks_for_page(text: str, max_chars: int = 1700, overlap: int = 220):
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return
    start = 0
    while start < len(clean):
        proposed = min(len(clean), start + max_chars)
        end = proposed
        if proposed < len(clean):
            stop = clean.rfind(" ", max(start + 900, proposed - 220), proposed + 1)
            if stop > start:
                end = stop
        chunk = clean[start:end].strip()
        if chunk:
            yield start, end, chunk
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)


def source_fingerprint(verified: list[dict]) -> str:
    value = "|".join(f"{s['id']}:{s['sha256']}" for s in verified)
    return digest_bytes(value.encode("ascii"))[:16]


def check_sources(folder: Path):
    verified = verify_sources(folder)
    from pypdf import PdfReader
    print("=== SUPPLEMENT SOURCE CHECK ===")
    print("Source folder:", folder)
    for spec in verified:
        reader = PdfReader(spec["path"])
        pages = len(reader.pages)
        if pages != spec["expected_pages"]:
            raise ValueError(f"Unexpected page count for {spec['id']}: {pages}")
        print(f"PASS {spec['id']}: {pages} pages, SHA256 {spec['sha256']}")
    print("READ-ONLY CHECK PASSED; frozen V7 untouched")
    return verified


def create_index(folder: Path) -> Path:
    verified = check_sources(folder)
    target_parent = DEFAULT_SOURCE_PARENT / "derived_indices_v1"
    version = "index_v1_" + source_fingerprint(verified)
    target = target_parent / version
    if target.exists():
        manifest = target / "manifest.json"
        if not manifest.exists():
            raise FileExistsError(f"Target exists but is incomplete: {target}")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if data.get("version") != version:
            raise ValueError("Existing index manifest version does not match")
        print("INDEX EXISTS (no overwrite):", target)
        return target

    from pypdf import PdfReader
    target_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="staging_", dir=target_parent) as tmp:
        staging = Path(tmp)
        index_path = staging / "supplement.sqlite"
        con = sqlite3.connect(index_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("""
                CREATE TABLE sources (
                    source_id TEXT PRIMARY KEY,
                    municipality_id TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    document_sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
            """)
            con.execute("""
                CREATE TABLE chunks (
                    chunk_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL REFERENCES sources(source_id),
                    municipality_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    start_char INTEGER NOT NULL,
                    end_char INTEGER NOT NULL,
                    evidence_text TEXT NOT NULL,
                    text_sha256 TEXT NOT NULL
                )
            """)
            con.execute("""
                CREATE VIRTUAL TABLE chunk_search USING fts5(
                    chunk_id UNINDEXED,
                    evidence_text,
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
            total_chunks = 0
            for spec in verified:
                metadata = {k: v for k, v in spec.items() if k != "path"}
                con.execute(
                    "INSERT INTO sources VALUES (?,?,?,?,?,?)",
                    (spec["id"], MUNICIPALITY_ID, spec["url"],
                     spec["document_type"], spec["sha256"],
                     json.dumps(metadata, ensure_ascii=False, sort_keys=True)),
                )
                reader = PdfReader(spec["path"])
                if len(reader.pages) != spec["expected_pages"]:
                    raise ValueError(f"Page-count mismatch in {spec['id']}")
                for page_number, page in enumerate(reader.pages, start=1):
                    content = page.extract_text() or ""
                    for part, (start, end, excerpt) in enumerate(chunks_for_page(content), start=1):
                        key = f"{spec['id']}:p{page_number}:c{part}"
                        con.execute(
                            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)",
                            (key, spec["id"], MUNICIPALITY_ID, page_number,
                             start, end, excerpt, digest_bytes(excerpt.encode("utf-8"))),
                        )
                        con.execute(
                            "INSERT INTO chunk_search(chunk_id,evidence_text) VALUES (?,?)",
                            (key, excerpt),
                        )
                        total_chunks += 1
            con.commit()
            check = con.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise ValueError(f"SQLite integrity check failed: {check}")
        finally:
            con.close()

        manifest = {
            "index_type": "isolated_fts5_historical_evidence",
            "version": version,
            "municipality_id": MUNICIPALITY_ID,
            "reference_date": REFERENCE_DATE,
            "asof_answer": "UNVERIFIED",
            "frozen_v7_modified": False,
            "sources": [{k: v for k, v in spec.items() if k != "path"} for spec in verified],
            "chunk_count": total_chunks,
            "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "caveat": (
                "Source IN-SOLAR-004 is a financing proposal, not proof of council adoption. "
                "Historic directives do not establish active subsidies on 2026-10-15."
            ),
        }
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        staging.rename(target)
    print("INDEX CREATED:", target)
    print("CHUNKS:", total_chunks)
    print("FROZEN V7: UNCHANGED")
    return target


STOP = {
    "der", "die", "das", "dem", "den", "des", "ein", "eine", "einer", "und", "oder",
    "ist", "war", "zum", "zur", "von", "mit", "für", "auf", "bei", "am", "im", "in",
    "als", "durch", "wurde", "wurden", "stadt", "october", "oct", "oktober", "the",
    "did", "does", "has", "have", "was", "were", "of", "for", "and", "with", "from",
    "2026", "2025", "2024", "2023", "ingolstadt", "municipal", "separate", "provide",
    "finanziell", "finanziellen", "installation",
}


def search_terms(query: str) -> list[str]:
    raw = re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE)
    terms = [s for s in raw if (len(s) >= 4 or s == "pv") and s not in STOP]
    if any(s.startswith(("photovolta", "solar", "dach", "pv")) for s in terms):
        terms += ["photovoltaik", "photovoltaikanlagen", "solaranlagen", "pv", "dach"]
    if any(s.startswith(("förder", "foerder", "zuschuss", "bezuschuss", "subsid")) for s in terms):
        terms += ["förderung", "fördermittel", "zuschüsse", "zuschuss", "gefördert"]
    result = []
    for term in terms:
        if term not in result:
            result.append(term)
    return result[:22]


def search_index(index_dir: Path, query: str, top_k: int) -> None:
    db_path = index_dir / "supplement.sqlite"
    if not db_path.is_file():
        raise FileNotFoundError(f"Index not found: {db_path}. Run --build first.")
    conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    try:
        terms = search_terms(query)
        if not terms:
            raise ValueError("Search query has no usable content words")
        fts_query = " OR ".join(f'"{s}"' for s in terms)
        rows = conn.execute(
            """
            SELECT c.chunk_id, c.source_id, c.page_number, c.evidence_text,
                   s.source_url, s.document_type,
                   bm25(chunk_search) AS relevance
            FROM chunk_search
            JOIN chunks c ON c.chunk_id=chunk_search.chunk_id
            JOIN sources s ON s.source_id=c.source_id
            WHERE chunk_search MATCH ? AND c.municipality_id = ?
            ORDER BY relevance ASC
            LIMIT ?
            """,
            (fts_query, MUNICIPALITY_ID, top_k),
        ).fetchall()
    finally:
        conn.close()
    print("=== HISTORICAL SIDECAR RETRIEVAL ===")
    print("Reference date:", REFERENCE_DATE)
    print("Query terms:", ", ".join(terms))
    print("Retrieved:", len(rows))
    for rank, (key, source_id, page, evidence_text, url, kind, score) in enumerate(rows, 1):
        print(f"\nRANK {rank}: {key} | relevance={score:.4f}")
        print("TYPE:", kind)
        print("SOURCE:", url)
        print("PAGE:", page)
        print("EXCERPT:", evidence_text[:1200])
    print("\nPOLICY STATUS ON 2026-10-15: UNVERIFIED")
    print("No conclusion about active funding is generated by this retrieval test.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    action = ap.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Verify captured document hashes and page counts")
    action.add_argument("--build", action="store_true", help="Build isolated versioned SQLite FTS5 index")
    action.add_argument("--search", metavar="QUESTION", help="Search a previously built supplement index")
    ap.add_argument("--source-dir", help="Explicit folder holding the verified PDF files")
    ap.add_argument("--index-dir", help="Explicit versioned index folder (for --search)")
    ap.add_argument("--top-k", type=int, default=8)
    args = ap.parse_args()
    if not 1 <= args.top_k <= 100:
        ap.error("--top-k must be between 1 and 100")
    try:
        if args.search is not None:
            if args.index_dir:
                index = Path(args.index_dir).expanduser().resolve()
            else:
                source_dir = find_source_dir(args.source_dir)
                verified = verify_sources(source_dir)
                index = DEFAULT_SOURCE_PARENT / "derived_indices_v1" / (
                    "index_v1_" + source_fingerprint(verified)
                )
            search_index(index, args.search, args.top_k)
        else:
            source_dir = find_source_dir(args.source_dir)
            if args.check:
                check_sources(source_dir)
            else:
                create_index(source_dir)
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
