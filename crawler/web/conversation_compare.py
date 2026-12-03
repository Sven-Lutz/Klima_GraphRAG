"""Peer selection for "compare with N similar municipalities"; the criterion is shown, not hidden.

"Similar" has no objective definition, so the selection is a declared, reproducible rule:
same Landkreis as the anchor, at least one indexed passage on the comparison topic, then the
smallest population ratio to the anchor. Population comes from the registry record (Wikidata
candidate, not an official statistic) and is labelled as such. The user can override peers.
"""

from __future__ import annotations

import math
import re

VERSION = "comparison-peers-v1"
_NUMBERS = {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "einer": 1, "eine": 1}
_REQUEST = re.compile(
    r"vergleich\w*.*?\b(?P<n>\d|zwei|drei|vier|fünf|eine[rn]?)?\s*"
    r"(?:ähnlich\w*|vergleichbar\w*|benachbart\w*|nachbar\w*|andere\w*|weitere\w*)\s+"
    r"(?:gemeinden|kommunen|orte\w*|städte\w*|nachbargemeinden)",
    re.I,
)
MAX_PEERS = 5


def requested_peers(question: str) -> int | None:
    m = _REQUEST.search(question)
    if not m:
        return None
    raw = (m.group("n") or "drei").casefold()
    n = int(raw) if raw.isdigit() else _NUMBERS.get(raw, 3)
    return max(1, min(MAX_PEERS, n))


def _fts(terms):
    return " OR ".join('"' + t.replace('"', '""') + '"' for t in sorted(terms))


def topic_counts(index, ags_list, topic_terms):
    """Indexed passages per municipality frame that match any topic term (BM25 index)."""
    if not ags_list or not topic_terms:
        return {}
    marks = ",".join("?" for _ in ags_list)
    with index.conn() as c:
        rows = c.execute(
            "SELECT f.ags, count(*) FROM terms JOIN frames f ON f.id = terms.rowid "
            f"WHERE terms MATCH ? AND f.ags IN ({marks}) GROUP BY f.ags",
            (_fts(topic_terms), *ags_list),
        ).fetchall()
    return dict(rows)


def select_peers(workspace, index, anchor: str, topic_terms, n: int) -> dict:
    registry = workspace.municipalities
    base = registry[anchor]
    district = base.get("district")
    pool = [a for a, r in registry.items() if a != anchor and r.get("district") == district]
    counts = topic_counts(index, pool + [anchor], topic_terms)
    eligible = [a for a in pool if counts.get(a)]

    def distance(ags):
        p0, p1 = base.get("population"), registry[ags].get("population")
        if not p0 or not p1:
            return math.inf
        return abs(math.log(p1 / p0))

    eligible.sort(key=lambda a: (distance(a), -counts[a], a))
    peers = eligible[:n]
    return dict(
        version=VERSION,
        anchor=anchor,
        peers=peers,
        requested=n,
        criterion=(
            f"gleicher Landkreis ({district}), mindestens eine durchsuchbare Fundstelle zum "
            "Thema, danach ähnlichste Einwohnerzahl"
        ),
        population_source="REGISTRY_WIKIDATA_CANDIDATE_NOT_OFFICIAL_STATISTIC",
        district_pool=len(pool),
        eligible=len(eligible),
        topic_passages={a: counts.get(a, 0) for a in [anchor] + peers},
        populations={
            a: dict(value=registry[a].get("population"), date=registry[a].get("population_date"))
            for a in [anchor] + peers
        },
        shortfall=max(0, n - len(peers)),
    )


def describe(selection: dict, registry) -> str:
    names = [registry[a]["name"] for a in selection["peers"]]
    if selection.get("user_named"):
        return (
            "Vergleich der genannten Gemeinden: "
            + ", ".join(registry[a]["name"] for a in [selection["anchor"], *selection["peers"]])
            + ". Je Gemeinde wurde getrennt gesucht."
        )
    text = (
        "Vergleichsgruppe: "
        + (", ".join(names) if names else "keine")
        + ". Auswahlregel: "
        + selection["criterion"]
        + ". Einwohnerzahlen stammen aus dem Gemeindeverzeichnis (Wikidata-Kandidat, "
        "nicht amtlich geprüft). Sie können die Gemeinden auch selbst benennen."
    )
    if selection["shortfall"]:
        text += (
            f" Nur {len(names)} von {selection['requested']} gewünschten Gemeinden erfüllen "
            "die Regel; ich ergänze keine Gemeinden ohne Fundstellen."
        )
    return text


def explicit_selection(workspace, index, ids, topic_terms) -> dict:
    """Comparison over municipalities the user named; no similarity rule is applied."""
    registry = workspace.municipalities
    counts = topic_counts(index, list(ids), topic_terms)
    return dict(
        version=VERSION,
        anchor=ids[0],
        peers=list(ids[1:]),
        requested=len(ids) - 1,
        criterion="vom Nutzer genannte Gemeinden",
        population_source="REGISTRY_WIKIDATA_CANDIDATE_NOT_OFFICIAL_STATISTIC",
        district_pool=None,
        eligible=None,
        topic_passages={a: counts.get(a, 0) for a in ids},
        populations={
            a: dict(value=registry[a].get("population"), date=registry[a].get("population_date"))
            for a in ids
        },
        shortfall=0,
        user_named=True,
    )
