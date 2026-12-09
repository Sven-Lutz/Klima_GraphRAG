r"""Read-only audit: does the lexical index include heading_context, and how many chunks
carry their policy topic ONLY in heading_context (not in text)?  Per municipality.

Usage (PowerShell):
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_heading_orphan_audit.py `
     ".\crawler\data\db\FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite" `
     ".\crawler\data\db\FINAL_V3_LEXICAL_FTS_V7_COMPAT.sqlite"
"""
import collections, pathlib, re, sqlite3, sys

CITIES = {"09161000": "Ingolstadt", "09162000": "München", "09362000": "Regensburg",
          "09462000": "Bayreuth", "09562000": "Erlangen", "09563000": "Fürth",
          "09564000": "Nürnberg", "09663000": "Würzburg", "09761000": "Augsburg"}
# policy-topic stems used by the 54 dev categories (diagnostic only, NOT a reranker)
TOPICS = ["balkon", "stecker", "photovolt", "pv-", "solar", "wärmepump", "waermepump",
          "dämm", "sanier", "wallbox", "ladeinfra", "ladestation", "ladepunkt",
          "energieberat", "fernwärm", "wärmeplan", "waermeplan", "hitze"]
FUND = ["förder", "zuschuss", "bezuschuss", "fördersatz"]

def ro(p):
    return sqlite3.connect(f"file:{pathlib.Path(p).resolve().as_posix()}?mode=ro", uri=True)

def topics(s):
    s = (s or "").lower()
    return {t for t in TOPICS if t in s}

def main(snap_path, lex_path):
    lex = ro(lex_path)
    print("== Lexical FTS schema ==")
    for name, sql in lex.execute("SELECT name, sql FROM sqlite_master WHERE sql LIKE '%fts%'"):
        print(f"  {name}: {sql}")
    fts_has_heading = any("heading" in (r[0] or "").lower()
                          for r in lex.execute("SELECT sql FROM sqlite_master WHERE sql LIKE '%fts%'"))
    print(f"  -> heading_context indexed in FTS: {fts_has_heading}")
    lex.close()

    snap = ro(snap_path)
    stats = collections.defaultdict(collections.Counter)
    examples = collections.defaultdict(list)
    q = "SELECT chunk_id, municipality_id, token_count, heading_context, text FROM chunks"
    for cid, mun, ntok, head, text in snap.execute(q):
        st = stats[mun]
        st["chunks"] += 1
        if not head:
            continue
        st["with_heading"] += 1
        ht, tt = topics(head), topics(text)
        orphan = ht - tt
        if orphan:
            st["topic_only_in_heading"] += 1
            funded = any(f in (text or "").lower() for f in FUND)
            if funded:
                st["  …and text is about funding"] += 1
                if len(examples[mun]) < 2:
                    examples[mun].append((cid[:8], ntok, head[:70], (text or "")[:70]))
    snap.close()

    print("\n== Chunks whose policy topic appears ONLY in heading_context ==")
    print(f"{'Municipality':12s} {'chunks':>8s} {'w/heading':>10s} {'topic-only-in-heading':>22s} {'+funding text':>14s}")
    tot = collections.Counter()
    for mun, name in CITIES.items():
        s = stats.get(mun, collections.Counter())
        tot.update(s)
        print(f"{name:12s} {s['chunks']:8d} {s['with_heading']:10d} "
              f"{s['topic_only_in_heading']:22d} {s['  …and text is about funding']:14d}")
    print(f"{'TOTAL':12s} {tot['chunks']:8d} {tot['with_heading']:10d} "
          f"{tot['topic_only_in_heading']:22d} {tot['  …and text is about funding']:14d}")
    print("\n== Examples (funding text, topic only in heading) ==")
    for mun, ex in examples.items():
        for cid, ntok, h, t in ex:
            print(f"  {CITIES.get(mun, mun)} {cid} ({ntok} tok)\n     heading: {h}\n     text:    {t}")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
