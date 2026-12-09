r"""Offline regression tests for KLIMA_TRUST_FIX_V1 (no Ollama, no database).

Run from the project root:
  $env:PYTHONPATH = (Get-Location).Path
  & ".\.venv312\Scripts\python.exe" -B .\evaluation\test_klima_trust_fix_v1.py
"""
import hashlib
import sys

from crawler.core import retrieval as R
from crawler.core.answer_context import build_answer_context, POLICY_CLASSIFICATION_PROMPT_VERSION_V4
from crawler.core.answer_generation import _policy_quote_audit_failure, _validate_policy_quote_audit
from crawler.core.provenance import evidence_id_for

PASSED = []


def check(name, condition, detail=""):
    if not condition:
        print(f"FAIL: {name} {detail}")
        sys.exit(1)
    PASSED.append(name)


# ---------- retrieval: funding inflections (all municipalities) ----------
BALCONY = ("Balkonkraftwerk", "Balkonkraftwerke", "Steckersolargerät", "Stecker-Solar",
           "Steckersolar", "Mini-PV")


def rank(text, heading, url, city):
    return R._lexical_rank_candidate(
        text, heading, url, query="q", aliases=BALCONY, family="balkonkraftwerk_subsidy",
        support_kind="financial", channels={"concept": (1, -5.0)},
        query_city=R._lexical_normalize(city), query_terms=frozenset(), query_city_raw=city)


for word in ("Förderung", "gefördert", "fördert", "Fördersatz", "Förderhöhe", "foerdert"):
    check(f"funding form '{word}' recognised",
          bool(R._LEXICAL_FUNDING_STEM.search(f"die stadt {word.casefold()} anlagen")))
check("'fordert' (demands) is NOT funding",
      not R._LEXICAL_FUNDING_STEM.search("die fraktion fordert balkonkraftwerke"))

muc_head = "Förderung von Stecker-Solar-Geräten (Balkonkraftwerken) (FKG)"
muc_text = "Der Fördersatz beträgt 0,40 Euro je Wp, bis 800 Wp je Wohneinheit, jedoch maximal 50 Prozent der Kosten."
muc_url = "https://stadt.muenchen.de/service/info/sachgebiet-forderprogramm-klimaneutrale-gebaeude/10414151/"
score_city, ok_city = rank(muc_text, muc_head, muc_url, "München")
check("München FKG rate chunk is accepted (was rejected)", ok_city)
score_swm, ok_swm = rank(muc_text, muc_head, "https://www.swm.de/x", "München")
check("official city copy outranks utility copy", ok_swm and score_city > score_swm,
      f"city={score_city} swm={score_swm}")
_, ok_demand = rank("Der Antrag der Fraktion fordert mehr Balkonkraftwerke im Stadtgebiet.",
                    "Antrag", "https://www.nuernberg.de/x", "Nürnberg")
check("political demand without funding still rejected", not ok_demand)

# ---------- retrieval: official city host for all 9 pilots ----------
OFFICIAL = {
    "Ingolstadt": "https://www.ingolstadt.de/x", "München": "https://stadt.muenchen.de/x",
    "Regensburg": "https://www.regensburg.de/x", "Bayreuth": "https://monitoring.bayreuth.de/x",
    "Erlangen": "https://erlangen.de/x", "Fürth": "https://www.fuerth.de/x",
    "Nürnberg": "https://www.nuernberg.de/x", "Würzburg": "https://www.wuerzburg.de/x",
    "Augsburg": "https://www.augsburg.de/x",
}
for city, url in OFFICIAL.items():
    check(f"official host {city}", R._lexical_city_host(url, city))
check("RIS subdomain is city", R._lexical_city_host("https://risi.muenchen.de/risi/x", "München"))
for city, url in (("Augsburg", "https://www.stadtwerke-augsburg.de/x"),
                  ("München", "https://www.swm.de/x"),
                  ("Erlangen", "https://www.landkreis-erlangen-hoechstadt.de/x"),
                  ("Fürth", "https://www.infra-fuerth.de/x"),
                  ("Bayreuth", "https://www.stadtwerke-bayreuth.de/x")):
    check(f"non-city host rejected: {url}", not R._lexical_city_host(url, city))

# ---------- answer context: same-host duplicate text ----------
def ev(chunk, text, url, ags, rank_no):
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return R.RetrievedEvidence(
        database_snapshot_id="snap", evidence_id=evidence_id_for("chunk", chunk, h),
        source_type="chunk", source_id=chunk, segment_id="seg-" + chunk, chunk_id=chunk,
        document=R.DocumentSource(document_id="doc-" + chunk, source_url=url,
                                  heading_context=None, municipality_ids=(ags,)),
        evidence_text=text, extraction_run_ids=(), graph_artifact_ids=(), assertions=(),
        retrieval_traces=(), retrieval_score=1.0, rank=rank_no)


def result(query, items):
    return R.RetrievalResult(query=query, mode="semantic_lexical", database_snapshot_id="snap",
                             projection_id=None, items=tuple(items))


dup = [ev("a", muc_text, muc_url, "09162000", 1),
       ev("b", muc_text, muc_url + "?n0", "09162000", 2),
       ev("c", muc_text, "https://www.swm.de/y", "09162000", 3)]
ctx = build_answer_context(result("q", dup), prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V4)
reasons = {e.reason for e in ctx.excluded_evidence}
check("same-host duplicate excluded", len(ctx.selected_evidence_ids) == 2
      and "duplicate_text_same_host" in reasons, str(reasons))

# ---------- verifier: NO needs an official city issuer ----------
WUE = "MIt der Förderperiode 2026 gibt es diesen Zuschuss nicht mehr."
WUE_TEXT = "Balkonkraftwerke in Würzburg. " + WUE + " Informationen zu anderen Programmen."
REG = "Der Erwerb von Balkonkraftwerken wir seit 1. Januar 2025 nicht mehr bezuschusst."
REG_TEXT = "Investitionsprogramm. " + REG + " Weitere Maßnahmen folgen."


def audit(text, url, ags, quote, verdict="NO", question="q"):
    items = [ev("x", text, url, ags, 1)]
    retr = result(question, items)
    c = build_answer_context(retr, prompt_version=POLICY_CLASSIFICATION_PROMPT_VERSION_V4)
    label = c.allowed_citation_labels[0]
    draft = f"{verdict}: The subsidy ended [{label}]"
    payload = '{"verdict": "%s", "citation": "%s", "quote": "%s"}' % (verdict, label, quote)
    return _policy_quote_audit_failure(payload, draft, c, retr, ags), (payload, draft, c, retr, ags)


code, args = audit(WUE_TEXT, "https://www.wuerzburg.de/themen/x.html", "09663000", WUE)
check("Würzburg official NO accepted", code is None, str(code))
check("boolean wrapper agrees", _validate_policy_quote_audit(*args) is True)
code, _ = audit(REG_TEXT, "https://www.regensburg.de/fm/121/haushalt-2026.pdf", "09362000", REG)
check("Regensburg NEW-017 official NO accepted", code is None, str(code))
code, _ = audit(WUE_TEXT, "https://www.example-energie.de/x", "09663000", WUE)
check("NO from non-city source rejected", code == "no_issuer_not_city", str(code))
code, _ = audit(WUE_TEXT, "https://www.landratsamt-wuerzburg.de/x", "09663000", WUE)
check("NO from Landratsamt rejected (unchanged)", code == "landkreis_source", str(code))
code, args = audit(WUE_TEXT, "https://www.wuerzburg.de/x", "09663000", "Diese Worte stehen nicht in der Quelle drin.")
check("invented quote rejected (unchanged)", code == "quote_not_in_source", str(code))
check("boolean wrapper agrees on failure", _validate_policy_quote_audit(*args) is False)

print(f"PASS: {len(PASSED)} offline assertions (retrieval, evidence selection, verifier).")
