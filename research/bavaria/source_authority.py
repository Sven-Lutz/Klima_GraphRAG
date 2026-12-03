"""Multi-signal source authentication per municipality (RQ1; read-only, deterministic).

The acquisition marked 1,809 of 2,056 source hosts CANDIDATE_HOST_ONLY because the only
check was a redirect against official contact e-mail domains. This module combines
independent signals for each municipality's source host:

  EMAIL_DOMAIN       host is (a subdomain of) an e-mail domain of the municipality's own
                     administration in the official address list (statistikportal, 2026-01-31)
  ADMIN_UNIT_DOMAIN  host matches the e-mail domain of the administrative unit that runs the
                     municipality (Verwaltungsgemeinschaft) - legitimate, but shared
  SELF_IDENTIFIED    archived text on that host names the administration as publisher
                     ("Gemeinde|Markt|Stadt <Name>") together with an imprint/publisher cue
  NAME_IN_DOMAIN     normalised municipality name occurs in the registrable domain (weak)
  WIKIDATA_SOURCE    candidate came from Wikidata/Wikipedia (weak, secondary)
  CONFLICT           host is an official e-mail domain of a *different* municipality only

States (most to least certain): CORROBORATED_OFFICIAL (email domain + self-identified),
OFFICIAL_EMAIL_DOMAIN, ADMIN_UNIT_SOURCE, SELF_IDENTIFIED_ONLY, WEAK_CANDIDATE, CONFLICT,
NO_SOURCE. These are evidence states, not human verification.

Usage: python -m research.bavaria.source_authority --manifest <workspace.json> --out <csv>
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from research.bavaria.topic_coverage import ledgers

VERSION = "source-authority-v1"
IMPRINT = re.compile(r"impressum|herausgeber|vertreten durch|körperschaft des öffentlichen|"
                     r"verantwortlich (?:für den inhalt|i\.?\s?s\.?\s?d)|anbieterkennzeichnung",
                     re.I)


def fold(text: str) -> str:
    text = text.casefold().replace("ß", "ss")
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def registrable(host: str) -> str:
    parts = (host or "").lower().strip(".").split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host or ""


def host_matches(host: str, domain: str) -> bool:
    host, domain = (host or "").lower(), (domain or "").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def self_identification(name: str, texts: list[str]) -> bool:
    base = re.sub(r"\s*\(.*?\)", "", name).strip()
    pattern = re.compile(
        r"\b(?:gemeinde|markt|stadt|große kreisstadt|landeshauptstadt|marktgemeinde)\s+"
        + re.escape(base),
        re.I,
    )
    named = any(pattern.search(t) for t in texts)
    imprint = any(IMPRINT.search(t) for t in texts)
    return named and imprint


def classify(signals: set[str]) -> str:
    # A Verwaltungsgemeinschaft host is "owned" by the seat municipality's administration;
    # serving a member municipality from it is an explained relationship, not a conflict.
    if "CONFLICT" in signals and not signals & {"EMAIL_DOMAIN", "SELF_IDENTIFIED",
                                                "ADMIN_UNIT_DOMAIN"}:
        return "CONFLICT"
    if {"EMAIL_DOMAIN", "SELF_IDENTIFIED"} <= signals:
        return "CORROBORATED_OFFICIAL"
    if "EMAIL_DOMAIN" in signals:
        return "OFFICIAL_EMAIL_DOMAIN"
    if "ADMIN_UNIT_DOMAIN" in signals:
        return "ADMIN_UNIT_SOURCE"
    if "SELF_IDENTIFIED" in signals:
        return "SELF_IDENTIFIED_ONLY"
    if signals & {"NAME_IN_DOMAIN", "WIKIDATA_SOURCE"}:
        return "WEAK_CANDIDATE"
    return "NO_SOURCE"


def build(manifest: Path) -> list[dict]:
    dbs = ledgers(manifest)
    base = sqlite3.connect(f"file:{dbs[0]}?mode=ro", uri=True)
    records = {a: json.loads(r) for a, r in base.execute("SELECT ags, record FROM municipalities")}
    base.close()
    own_domains = {}
    domain_owners: dict[str, set] = defaultdict(set)
    for ags, record in records.items():
        domains = set()
        for contact in record.get("official_contacts") or []:
            email = (contact.get("email") or "").strip().lower()
            if "@" in email:
                domain = email.rsplit("@", 1)[1]
                is_own = fold(record["name"].split(" (")[0])[:6] in fold(
                    contact.get("administration") or ""
                )
                domains.add((domain, is_own))
                if is_own:
                    domain_owners[domain].add(ags)
        own_domains[ags] = domains
    texts: dict[str, list[str]] = defaultdict(list)
    for db in dbs:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT a.ags, a.url, u.text FROM associations a JOIN units u USING(sha256)"
            )
            for ags, url, text in rows:
                record = records.get(ags)
                if not record or not record.get("homepage_candidate"):
                    continue
                if registrable(urlsplit(url).hostname or "") == registrable(
                    urlsplit(record["homepage_candidate"]).hostname or ""
                ) and len(texts[ags]) < 400:
                    texts[ags].append(text)
        except sqlite3.OperationalError:
            continue
        finally:
            conn.close()
    out = []
    for ags, record in sorted(records.items()):
        homepage = record.get("homepage_candidate")
        host = (urlsplit(homepage).hostname or "").lower() if homepage else ""
        signals: set[str] = set()
        if host:
            for domain, is_own in own_domains[ags]:
                if host_matches(host, domain) or registrable(host) == registrable(domain):
                    signals.add("EMAIL_DOMAIN" if is_own else "ADMIN_UNIT_DOMAIN")
            owners = {a for d, owners in domain_owners.items()
                      if registrable(d) == registrable(host) for a in owners}
            if owners and ags not in owners:
                signals.add("CONFLICT")
            name = fold(re.sub(r"\s*\(.*?\)", "", record["name"])).replace(" ", "")
            if name[:6] and name[:6] in fold(registrable(host)).replace("-", ""):
                signals.add("NAME_IN_DOMAIN")
            if "wiki" in (record.get("domain_candidate_source") or "").lower():
                signals.add("WIKIDATA_SOURCE")
            if self_identification(record["name"], texts.get(ags, [])):
                signals.add("SELF_IDENTIFIED")
        out.append(dict(ags=ags, name=record["name"], host=host or None,
                        state=classify(signals), signals=";".join(sorted(signals)),
                        archived_units_on_host=len(texts.get(ags, [])),
                        method=VERSION))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = build(args.manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as sink:
        writer = csv.DictWriter(sink, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(dict(Counter(r["state"] for r in rows)), indent=1))


if __name__ == "__main__":
    main()
