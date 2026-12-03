"""Adaptive, topic-oriented acquisition (RQ1). The frozen 4-document wave stays unchanged.

Why: the original wave (`acquisition.crawl_one`, max_docs=4) only followed links whose URL or
anchor already named a topic. Municipal sites place climate content two navigation levels
deep ("Rathaus > Bauen & Umwelt > Klimaschutz"), so 14 of 32 pilot municipalities never got
past their homepage although the homepages had 17-93 same-host links.

This module adds, on top of the existing robots/fetch/storage/parser functions:

* sitemap discovery (robots.txt ``Sitemap:`` lines and ``/sitemap.xml``; bounded index
  recursion, gzip supported), ranked by topic vocabulary in the URL path;
* navigation hubs (Rathaus, Bauen, Umwelt, Aktuelles, ...) as bounded intermediate hops
  (depth <= 2) at lower priority than topical links;
* a population-dependent document budget instead of a fixed count, with a marginal-gain stop
  (no new topical text unit in the last ``STALL`` stored documents);
* robots crawl delays up to ``MAX_CRAWL_DELAY`` are honoured by reducing the budget instead
  of deferring the municipality.

It never bypasses robots rules, authentication or redirects to unverified hosts (all
enforced by the reused ``fetch``/``robots`` functions). Output goes into an explicitly given,
separate acquisition ledger created with ``python -m research.bavaria init``.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import hashlib
import heapq
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from crawler.core.engine import Engine
from crawler.core.models import FetchResult
from crawler.core.parsers.html_parser import parse_html

from . import acquisition as acq

VERSION = "adaptive-topic-acquisition-v1"

# Topic vocabulary for URL paths/anchors (umlaut and ae/oe/ue spellings). Category-level only.
TOPIC_PATH = re.compile(
    r"klima|energie|waerme|wärme|fernwaerme|fernwärme|nahwaerme|nahwärme|solar|photovolta|"
    r"\bpv\b|windkraft|erneuerbar|hitze|hochwasser|starkregen|anpassung|co2|emission|"
    r"treibhaus|radverkehr|radweg|mobilitaet|mobilität|oepnv|öpnv|nahverkehr|lades[aä]ul|"
    r"sanierung|nachhaltig|umweltschutz|entsiegel|begruen|begrün|stadtgruen|stadtgrün|"
    r"agenda|leitbild|energienutzungsplan|waermeplan|wärmeplan|klimaschutzkonzept",
    re.I,
)
# Navigation hubs that typically lead to the topic pages; never topical themselves.
HUB_PATH = re.compile(
    r"rathaus|verwaltung|buerger|bürger|leben|wohnen|bauen|umwelt|natur|planen|planung|"
    r"stadtentwicklung|gemeindeentwicklung|ortsentwicklung|aktuelles|aktuell|neuigkeiten|"
    r"projekte|themen|politik|gremien|sitzung|ratsinfo|bekanntmachung|amtsblatt|wirtschaft|"
    r"service|stadtwerke|gemeindewerke|infrastruktur",
    re.I,
)
SKIP_PATH = re.compile(
    r"impressum|datenschutz|barrierefrei|kontakt|login|anmeld|warenkorb|suche\b|search|"
    r"veranstaltung.*\d{4}|kalender|galerie|bildergalerie|stellenangebot|karriere|"
    r"\.(?:jpg|jpeg|png|gif|svg|zip|docx?|xlsx?|pptx?|mp4|mp3|ics)$",
    re.I,
)
TOPIC_TEXT = re.compile(acq.TOPIC.pattern + r"|wärmeplan|waermeplan|treibhaus|co2|hitze", re.I)

BUDGET = ((2_000, 15), (5_000, 20), (20_000, 30), (100_000, 50), (math.inf, 80))
STALL = 8  # stop after this many stored documents without a new topical unit
MAX_CRAWL_DELAY = 60.0
MAX_SITEMAPS = 6
MAX_SITEMAP_URLS = 5_000


def document_budget(population: int | None) -> int:
    """Population-dependent cap on stored documents (larger sites publish more)."""
    population = population or 0
    return next(budget for bound, budget in BUDGET if population < bound)


def delay_adjusted_budget(budget: int, delay: float) -> int:
    """Honour long robots delays by fetching less, keeping one municipality <= ~10 min."""
    if delay <= 0:
        return budget
    return max(3, min(budget, int(600 / max(delay, 1.0))))


def url_priority(url: str, anchor: str = "", source: str = "link") -> tuple[int, str]:
    """(priority, kind): topical > hub > other; PDFs and council systems via Engine.score."""
    bare = urlsplit(url).path
    path = bare + ("?" + urlsplit(url).query if urlsplit(url).query else "")
    text = f"{path} {anchor or ''}"
    if SKIP_PATH.search(bare) or SKIP_PATH.search(anchor or ""):
        return 0, "skip"
    base = Engine.score(None, url, anchor)
    hits = len(TOPIC_PATH.findall(text))
    if hits:
        return 1000 + 100 * min(hits, 3) + base + (50 if source == "sitemap" else 0), "topic"
    if HUB_PATH.search(text):
        return 100 + min(base, 99), "hub"
    return 0, "other"


def parse_sitemap(body: bytes) -> tuple[list[str], list[str]]:
    """Return (page URLs, child sitemap URLs) of a sitemap or sitemap index."""
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return [], []
    tag = root.tag.rsplit("}", 1)[-1].lower()
    locs = [
        (el.text or "").strip()
        for el in root.iter()
        if el.tag.rsplit("}", 1)[-1].lower() == "loc" and (el.text or "").strip()
    ]
    return ([], locs) if tag == "sitemapindex" else (locs, [])


def sitemap_candidates(session, homepage, policy, hosts, ags, db) -> list[str]:
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(homepage))
    queue = list(dict.fromkeys([*(policy.parser.sitemaps or []), origin + "/sitemap.xml"]))
    pages: list[str] = []
    seen = set()
    while queue and len(seen) < MAX_SITEMAPS and len(pages) < MAX_SITEMAP_URLS:
        url = queue.pop(0)
        if url in seen or urlsplit(url).hostname not in hosts:
            continue
        seen.add(url)
        started = time.monotonic()
        try:
            code, final, headers, body = acq.fetch(session, url, hosts)
        except (requests.RequestException, ValueError) as exc:
            acq.record_request(db, ags, url, error="SITEMAP:" + str(exc)[:120], started=started)
            continue
        acq.record_request(db, ags, url, final, code, size=len(body), media="sitemap",
                           started=started)
        if code != 200:
            continue
        found, children = parse_sitemap(body)
        pages.extend(u for u in found if urlsplit(u).hostname in hosts)
        # Topic-named child sitemaps first (e.g. sitemap-pages.xml before sitemap-news.xml).
        children.sort(key=lambda u: (not TOPIC_PATH.search(u), "page" not in u.lower(), u))
        queue.extend(children)
    return pages[:MAX_SITEMAP_URLS]


NETWORK_MARKERS = ("NameResolutionError", "Failed to resolve", "Temporary failure in name",
                   "nodename nor servname", "Network is unreachable")


def is_network_failure(error: str) -> bool:
    """Local connectivity loss (DNS/network), as opposed to an unreachable municipal site."""
    return any(marker in (error or "") for marker in NETWORK_MARKERS)


PROBES = ("https://www.bayern.de/", "https://www.destatis.de/")


def connectivity_ok(probes=PROBES, attempts: int = 2, pause: float = 5.0) -> bool:
    """Network is down only if every probe host fails on every attempt (one throttled or slow
    host must not stop a whole wave; 2026-11-30: breaker tripped twice with bayern.de reachable)."""
    for attempt in range(attempts):
        for probe in probes:
            try:
                requests.head(probe, timeout=8, headers={"User-Agent": acq.UA})
                return True
            except requests.RequestException:
                continue
        if attempt + 1 < attempts:
            time.sleep(pause)
    return False


def topical_units(db, digest: str) -> set[str]:
    with acq.connect(db) as conn:
        rows = conn.execute("SELECT text FROM units WHERE sha256=?", (digest,)).fetchall()
    return {
        hashlib.sha256(" ".join(r["text"].split()).encode()).hexdigest()
        for r in rows
        if TOPIC_TEXT.search(r["text"])
    }


def crawl_adaptive(db, root, row) -> tuple[str, str, dict]:
    record = json.loads(row["record"])
    ags, homepage = record["ags"], record.get("homepage_candidate")
    stats = dict(budget=document_budget(record.get("population")), stored=0, topical_units=0,
                 sitemap_urls=0, stop_reason=None)
    if not homepage:
        return ags, "NOT_UNAMBIGUOUSLY_ASSIGNED", dict(stats, stop_reason="MISSING_DOMAIN")
    session = requests.Session()
    session.headers["User-Agent"] = acq.UA
    host = urlsplit(homepage).hostname
    hosts = acq.OfficialHosts(
        {host, host[4:] if host.startswith("www.") else "www." + host},
        acq.official_domains(record),
    )
    status, error = "CHECKED_NO_RELEVANT_FOUND", None
    seen_units: set[str] = set()
    heap: list[tuple[int, int, str, str, int]] = []
    queued: set[str] = set()
    counter = 0

    def push(url, anchor, source, depth):
        nonlocal counter
        url = url.split("#", 1)[0]
        if url in queued or urlsplit(url).hostname not in hosts:
            return
        priority, kind = url_priority(url, anchor, source)
        if kind in ("skip", "other") or (kind == "hub" and depth > 2):
            return
        queued.add(url)
        counter += 1
        heapq.heappush(heap, (-priority, counter, url, kind, depth))

    try:
        started = time.monotonic()
        policy, response = acq.robots(session, homepage)
        code, final, _, body = response
        acq.record_request(db, ags, final or homepage, final, code, size=len(body),
                           media="text/plain", started=started)
        delay = policy.crawl_delay(acq.UA) or 0
        if delay > MAX_CRAWL_DELAY:
            raise ValueError(f"CRAWL_DELAY_DEFERRED:{delay}")
        with acq.LOCK:
            key = urlsplit(homepage).netloc.lower()
            acq.HOST_DELAY[key] = max(acq.HOST_DELAY.get(key, 1.5), delay or 1.5)
        stats["budget"] = delay_adjusted_budget(stats["budget"], delay)
        if policy.can_fetch(acq.UA, homepage):
            queued.add(homepage)
            heapq.heappush(heap, (-10_000, 0, homepage, "seed", 0))  # homepage first
        for url in sitemap_candidates(session, homepage, policy, hosts, ags, db):
            if TOPIC_PATH.search(urlsplit(url).path):
                push(url, "", "sitemap", 1)
                stats["sitemap_urls"] += 1
        since_gain = 0
        requests_made = 0
        while heap and stats["stored"] < stats["budget"]:
            if since_gain >= STALL:
                stats["stop_reason"] = "MARGINAL_GAIN_STALL"
                break
            if requests_made >= 2 * stats["budget"] + 10:
                stats["stop_reason"] = "REQUEST_CAP"
                break
            acq.resource_gate(root)
            _, _, url, kind, depth = heapq.heappop(heap)
            if not policy.can_fetch(acq.UA, url):
                acq.record_request(db, ags, url, error="ROBOTS_DISALLOW")
                continue
            started = time.monotonic()
            requests_made += 1
            try:
                code, final, headers, body = acq.fetch(session, url, hosts)
            except ValueError as exc:
                acq.record_request(db, ags, url, error=str(exc)[:120], started=started)
                if str(exc).startswith("DEFER_RETRY_AFTER"):
                    stats["stop_reason"] = "SERVER_ASKED_TO_DEFER"
                    break
                continue
            media = acq.effective_media(headers.get("Content-Type", ""), body)
            digest = None
            if code == 200 and ("html" in media or "pdf" in media or body.startswith(b"%PDF")):
                final_host = (urlsplit(final).hostname or "").lower()
                authority = (
                    "CANDIDATE_HOST_ONLY"
                    if set.__contains__(hosts, final_host)
                    else "OFFICIAL_ADMINISTRATION_DOMAIN"
                )
                digest = acq.store_document(db, root, ags, final, media, body, authority)
                new = topical_units(db, digest) - seen_units
                seen_units |= new
                stats["stored"] += 1
                if new:
                    since_gain = 0
                    stats["topical_units"] += len(new)
                    status = "RELEVANT_CANDIDATES_FOUND"
                else:
                    since_gain += 1
                if "html" in media:
                    parsed = parse_html(FetchResult(final, code, media, body, headers), final)
                    links = [(u, a or "") for u, a in parsed.out_links]
                    with acq.connect(db) as conn:
                        conn.executemany(
                            "INSERT OR IGNORE INTO links VALUES (?,?,?,?)",
                            [(ags, u, a, url_priority(u, a)[0]) for u, a in links],
                        )
                    for u, a in links:
                        push(u, a, "link", depth + 1)
            acq.record_request(db, ags, url, final, code, digest=digest, size=len(body),
                               media=media, started=started)
        stats["stop_reason"] = stats["stop_reason"] or (
            "BUDGET_REACHED" if stats["stored"] >= stats["budget"] else "FRONTIER_EXHAUSTED"
        )
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        error = str(exc)[:180]
        if error.startswith("SOURCE_INTEGRITY_STOP"):
            acq.INTEGRITY_STOP.set()
            raise
        status = (
            "NETWORK_DEFERRED" if is_network_failure(error)
            else "RESOURCE_DEFERRED" if error.startswith("STORAGE_")
            else "CRAWL_DELAY_DEFERRED" if error.startswith("CRAWL_DELAY")
            else "ROBOTS_UNAVAILABLE" if error.startswith("ROBOTS_")
            else "TECHNICALLY_UNREACHABLE"
        )
        stats["stop_reason"] = status
        acq.record_request(db, ags, homepage, error=error)
    finally:
        session.close()
    with acq.connect(db) as conn:
        conn.execute(
            "UPDATE municipalities SET status=?,checked_at=?,error=? WHERE ags=?",
            (status, acq.now(), json.dumps(dict(stats, error=error)), ags),
        )
    return ags, status, stats


RETRYABLE = ("NETWORK_DEFERRED", "RESOURCE_DEFERRED")


def archive_and_reset(conn, statuses, reason):
    """Append the current outcome of retryable rows to the attempt history, then reset them.

    History rows are never updated or deleted; partial documents/requests stay in their tables.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS municipality_attempts(ags TEXT NOT NULL, status TEXT NOT NULL,"
        " error TEXT, checked_at TEXT, archived_at TEXT NOT NULL, reason TEXT NOT NULL,"
        " provenance TEXT NOT NULL DEFAULT 'ledger_row')"
    )
    marks = ",".join("?" * len(statuses))
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    conn.execute(
        "INSERT INTO municipality_attempts(ags,status,error,checked_at,archived_at,reason) "
        f"SELECT ags,status,error,checked_at,?,? FROM municipalities WHERE status IN ({marks})",
        (now, reason, *statuses),
    )
    return conn.execute(
        f"UPDATE municipalities SET status='NOT_CHECKED' WHERE status IN ({marks})", statuses
    ).rowcount


def ledger_lock(db):
    """Exclusive non-blocking lock: two jobs must never modify the same ledger."""
    import fcntl

    handle = open(str(db) + ".job.lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"Ledger is locked by another acquisition job: {db}")
    handle.write(str(__import__("os").getpid()))
    handle.flush()
    return handle


def run(db, root, workers=4, limit=0, retry_deferred=False):
    lock = ledger_lock(db)  # noqa: F841  held for the lifetime of the job
    acq.resource_gate(root)
    if not connectivity_ok():
        raise SystemExit("No network connectivity; nothing started")
    with acq.connect(db) as conn:
        if retry_deferred:
            archive_and_reset(conn, RETRYABLE, "retry_deferred")
        conn.execute(
            "INSERT OR REPLACE INTO metadata VALUES (?,?)",
            ("adaptive_policy", json.dumps(dict(version=VERSION, budget=BUDGET[:-1],
                                                stall=STALL, max_crawl_delay=MAX_CRAWL_DELAY,
                                                max_sitemaps=MAX_SITEMAPS))),
        )
        rows = conn.execute(
            "SELECT * FROM municipalities WHERE status='NOT_CHECKED' ORDER BY ags"
        ).fetchall()
    if limit:
        rows = rows[:limit]
    stop = acq.threading.Event()

    def guarded(row):
        # Circuit breaker: once connectivity is lost, remaining rows stay NOT_CHECKED.
        if stop.is_set():
            return json.loads(row["record"])["ags"], "NOT_STARTED_NETWORK_DOWN", {}
        result = crawl_adaptive(db, root, row)
        if result[1] == "NETWORK_DEFERRED" and not connectivity_ok():
            stop.set()
        return result

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(guarded, row) for row in rows]
        for index, job in enumerate(concurrent.futures.as_completed(jobs), 1):
            ags, status, stats = job.result()
            print(json.dumps(dict(completed=index, total=len(jobs), ags=ags, status=status,
                                  **stats)), flush=True)
    if stop.is_set():
        print(json.dumps(dict(circuit_breaker="NETWORK_DOWN",
                              resume="rerun with --retry-deferred")), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--retry-deferred", action="store_true")
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Explicit database does not exist; run `python -m research.bavaria init`")
    if not 1 <= args.workers <= 8:
        parser.error("workers must be 1..8")
    run(args.db, args.root, args.workers, args.limit, args.retry_deferred)


if __name__ == "__main__":
    main()
