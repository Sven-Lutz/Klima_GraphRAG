r"""Read-only: find the rank of given chunk IDs in a query.py --output json result.

Finds the longest list of dicts that carry a chunk id, treats list order as rank.
Usage:
  python -B -I klima_rank_check.py retrieval_NEW-009.json 44585cb3 af31bfba a7752678
"""
import json, sys

ID_KEYS = ("chunk_id", "chunkId", "id", "evidence_id", "source_id")
URL_KEYS = ("url_canonical", "url_final", "source_url", "url")

def cid(d):
    for k in ID_KEYS:
        if isinstance(d.get(k), str):
            return d[k]
    return None

def lists(o):
    if isinstance(o, list):
        if o and all(isinstance(x, dict) for x in o) and any(cid(x) for x in o):
            yield o
        for x in o:
            yield from lists(x)
    elif isinstance(o, dict):
        for v in o.values():
            yield from lists(v)

def url(d):
    for k in URL_KEYS:
        if isinstance(d.get(k), str):
            return d[k]
    for v in d.values():
        if isinstance(v, dict):
            u = url(v)
            if u:
                return u
    return ""

def main(path, prefixes):
    raw = open(path, encoding="utf-8-sig").read()
    data = json.loads(raw[raw.index("{") if "{" in raw[:200] else 0:])
    cands = sorted(lists(data), key=len, reverse=True)
    if not cands:
        sys.exit("No ranked list with chunk ids found; send me the first 40 lines of the JSON.")
    res = cands[0]
    print(f"{len(res)} ranked results in {path}")
    for p in prefixes:
        hit = [(i + 1, d) for i, d in enumerate(res) if (cid(d) or "").startswith(p)]
        if hit:
            for r, d in hit:
                print(f"  {p}: RANK {r}  {url(d)[:110]}")
        else:
            print(f"  {p}: NOT in returned results")
    print("Top 8 for reference:")
    for i, d in enumerate(res[:8], 1):
        print(f"  {i}. {(cid(d) or '')[:8]}  {url(d)[:100]}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
