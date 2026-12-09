r"""Offline tests for KLIMA_TRUST_FIX_V2 (observation dates). No Ollama, no project DB.

  $env:PYTHONPATH = (Get-Location).Path
  & ".\.venv312\Scripts\python.exe" -B .\evaluation\test_klima_trust_fix_v2.py
"""
import datetime
from dataclasses import replace
import hashlib
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from crawler.core import retrieval as R
from crawler.core.answer_context import build_answer_context, POLICY_CLASSIFICATION_PROMPT_VERSION_V4
from crawler.core import answer_generation as G
from crawler.core.provenance import evidence_id_for

PASSED = []


def check(name, cond, detail=""):
    if not cond:
        print(f"FAIL: {name} {detail}")
        sys.exit(1)
    PASSED.append(name)


# ---- which pages may carry an observation date ----
OBS = G._policy_observable_official_page
check("München service page observable",
      OBS("https://stadt.muenchen.de/service/info/sachgebiet-forderprogramm-klimaneutrale-gebaeude/10414151/", "München"))
check("Regensburg advice page observable",
      OBS("https://www.regensburg.de/greendeal/mitmachen/energieberatung", "Regensburg"))
check("Würzburg topic page observable",
      OBS("https://www.wuerzburg.de/themen/umwelt-klima/foerderungen-und-beratungen/x.html", "Würzburg"))
for url, city in (
    ("https://stadt.muenchen.de/dam/Home/x/FKG-RiLi_2023-09-28.pdf", "München"),
    ("https://risi.muenchen.de/risi/dokument/v/9711529", "München"),
    ("https://www.regensburg.de/fm/121/haushalt-2026.pdf", "Regensburg"),
    ("https://www.regensburg.de/sixcms/media.php/464/x.pdf", "Regensburg"),
    ("https://www.wuerzburg.de/media/www.wuerzburg.de/org/x.pdf", "Würzburg"),
    ("https://www.augsburg.de/fileadmin/user_upload/x.pdf", "Augsburg"),
    ("https://erlangen.de/uwao-api/faila/files/bypath/Dokumente/x.pdf", "Erlangen"),
    ("https://www.swm.de/photovoltaik/foerderung", "München"),
    ("https://www.landratsamt-wuerzburg.de/foerderung", "Würzburg"),
):
    check(f"not observable: {url}", not OBS(url, city))

# ---- verified observation from SQLite provenance ----
REF = datetime.date(2026, 10, 15)
LIVE = "https://stadt.muenchen.de/service/info/x/10414151/"
PDF = "https://stadt.muenchen.de/dam/Home/x/FKG-RiLi_2023.pdf"
UTIL = "https://www.swm.de/x"
LATE = "https://stadt.muenchen.de/service/info/late/1/"
STALE = "https://stadt.muenchen.de/service/info/stale/1/"
ERR = "https://stadt.muenchen.de/service/info/error/1/"
TEXT = "Der Fördersatz beträgt 0,40 Euro je Wp, bis 800 Wp je Wohneinheit, jedoch maximal 50 Prozent der Kosten."


def ev(cid, url):
    text = TEXT + " " + cid
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return R.RetrievedEvidence(
        database_snapshot_id="snap", evidence_id=evidence_id_for("chunk", cid, h),
        source_type="chunk", source_id=cid, segment_id="s" + cid, chunk_id=cid,
        document=R.DocumentSource(document_id="d" + cid, source_url=url,
                                  heading_context="Förderung von Stecker-Solar-Geräten",
                                  municipality_ids=("09162000",)),
        evidence_text=text, extraction_run_ids=(), graph_artifact_ids=(), assertions=(),
        retrieval_traces=(), retrieval_score=1.0, rank=0)


rows = [("live", LIVE, "2026-10-11T16:08:11+00:00", 200), ("pdf", PDF, "2026-10-11T16:00:00+00:00", 200),
        ("util", UTIL, "2026-10-11T16:00:00+00:00", 200), ("late", LATE, "2026-11-20T10:00:00+00:00", 200),
        ("stale", STALE, "2026-05-01T10:00:00+00:00", 200), ("err", ERR, "2026-10-11T10:00:00+00:00", 404)]
items = []
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    db = Path(tmp) / "obs.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE documents_raw(document_id TEXT, url_canonical TEXT, fetched_at TEXT, http_status INTEGER)")
    con.execute("CREATE TABLE chunks(chunk_id TEXT, document_id TEXT, text TEXT)")
    for i, (cid, url, fetched, status) in enumerate(rows, 1):
        item = replace(ev(cid, url), rank=i)
        items.append(item)
        con.execute("INSERT INTO documents_raw VALUES (?,?,?,?)", ("d" + cid, url, fetched, status))
        con.execute("INSERT INTO chunks VALUES (?,?,?)", (cid, "d" + cid, item.evidence_text))
    con.commit()
    con.close()

    retrieval = R.RetrievalResult(query="q", mode="semantic_lexical", database_snapshot_id="snap",
                                  projection_id=None, items=tuple(items))
    request = SimpleNamespace(prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V4, reference_date=REF,
                              retrieval_request=SimpleNamespace(municipality_ids=("09162000",)),
                              database_snapshot_id="snap")
    owner = SimpleNamespace(retriever=SimpleNamespace(source_db=str(db)))
    obs = G.CanonicalAnswerGenerator._official_page_observations(owner, request, retrieval)
    by_cid = {it.chunk_id: obs.get(it.evidence_id) for it in items}
    check("live official page observed 2026-10-11", by_cid["live"] == "2026-10-11", str(by_cid))
    check("PDF guideline gets no observation", by_cid["pdf"] is None)
    check("utility page gets no observation", by_cid["util"] is None)
    check("fetch AFTER reference date gets no observation", by_cid["late"] is None)
    check("fetch >90 days before gets no observation", by_cid["stale"] is None)
    check("failed fetch (HTTP 404) gets no observation", by_cid["err"] is None)

    no_ref = SimpleNamespace(**{**vars(request), "reference_date": None})
    check("no reference date -> no observations",
          G.CanonicalAnswerGenerator._official_page_observations(owner, no_ref, retrieval) == {})
    broken = SimpleNamespace(retriever=SimpleNamespace(source_db=str(Path(tmp) / "missing.sqlite")))
    check("missing DB fails closed",
          G.CanonicalAnswerGenerator._official_page_observations(broken, request, retrieval) == {})

    # ---- observation reaches ONLY the right evidence block ----
    ctx = build_answer_context(retrieval, prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V4,
                               source_observations=obs)
    check("observation in context", '"source_observed_on": "2026-10-11"' in ctx.evidence_context)
    check("exactly one block carries it", ctx.evidence_context.count("source_observed_on") == 1)
    plain = build_answer_context(retrieval, prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V4)
    check("no observations -> unchanged context", "source_observed_on" not in plain.evidence_context)

    # Windows: every SQLite handle must be closed, otherwise the file stays locked.
    try:
        db.unlink()
        released = True
    except PermissionError:
        released = False
    check("observation lookup closes its SQLite connection", released)

rule = G._POLICY_OBSERVATION_RULE
for phrase in ("NOT a legal effective date", "takes precedence", "never establish a municipal programme",
               "source_observed_on", "90 days"):
    check(f"rule states: {phrase}", phrase in rule)

print(f"PASS: {len(PASSED)} offline assertions (observation dates).")
