r"""Read-only check, step 2: for sources PRESENT in the snapshot, does the snapshot
copy contain the decisive sentence, and did the checkpoint's saved run use it?

Part A: searches TEXT columns of document/chunk tables in the DB (mode=ro) for key phrases.
Part B: scans results.jsonl / answer_run_log.jsonl (plain text) for the source URLs per question.
No writes, no Ollama, no imports from project code.

Usage (PowerShell):
  & ".\.venv312\Scripts\python.exe" -B -I .\evaluation\klima_evidence_reach_check.py `
      ".\crawler\data\db\FINAL_V3_GRAPH_PILOT_SNAPSHOT_20261015.sqlite" `
      ".\evaluation\klima_finish_runs\dev_dd02c9b6b307"
"""
import json, pathlib, sqlite3, sys

PHRASES = {  # question -> (decisive phrase, url fragment)
    "NEW-009": ("0,40 Euro je Wp", "10414151"),
    "NEW-066": ("endete wie geplant", "Infoblatt_8_Steckersolar"),
    "NEW-057": ("gibt es diesen Zuschuss nicht mehr", "549148.Balkonkraftwerke"),   # control
    "NEW-017": ("nicht mehr bezuschusst", "haushalt-2026"),                        # control
}
TEXT_HINTS = ("text", "content", "body", "chunk", "markdown", "clean")
URL_HINTS = ("url_canonical", "url_final", "source_url", "url")

def part_a(db):
    con = sqlite3.connect(f"file:{pathlib.Path(db).resolve().as_posix()}?mode=ro", uri=True)
    targets = []
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        tl = t.lower()
        if tl.startswith("sqlite_") or "fts" in tl or "embedding" in tl:
            continue
        if not any(k in tl for k in ("document", "chunk", "page", "text")):
            continue
        info = list(con.execute(f'PRAGMA table_info("{t}")'))
        tcols = [c[1] for c in info if (c[2] or "").upper() in ("", "TEXT")
                 and any(h in c[1].lower() for h in TEXT_HINTS) and "hash" not in c[1].lower()]
        ucol = next((c[1] for h in URL_HINTS for c in info if c[1].lower() == h), None)
        idcol = info[0][1]
        if tcols:
            targets.append((t, tcols, ucol, idcol))
    print("Part A - text columns searched:",
          "; ".join(f"{t}({', '.join(c)})" for t, c, _, _ in targets) or "NONE FOUND")
    for q, (phrase, _) in PHRASES.items():
        found = []
        for t, tcols, ucol, idcol in targets:
            for c in tcols:
                sel = f'"{ucol}"' if ucol else f'"{idcol}"'
                for (ref,) in con.execute(
                        f'SELECT {sel} FROM "{t}" WHERE instr("{c}", ?) > 0 LIMIT 3', (phrase,)):
                    found.append(f"{t}.{c} -> {ref}")
        print(f"  {q} {'FOUND ' if found else 'MISSING'} '{phrase}'")
        for f in found[:4]:
            print("       ", f)
    con.close()

def qid_of(rec):
    for k in ("question_id", "case_id", "id", "qid"):
        if isinstance(rec.get(k), str) and rec[k].startswith("NEW-"):
            return rec[k]
    return None

def part_b(run_dir):
    print("\nPart B - saved checkpoint records mentioning the source URL:")
    for name in ("results.jsonl", "answer_run_log.jsonl"):
        p = pathlib.Path(run_dir) / name
        if not p.exists():
            print(f"  {name}: not found"); continue
        hits = {q: 0 for q in PHRASES}; seen = {q: 0 for q in PHRASES}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            q = qid_of(rec) if isinstance(rec, dict) else None
            if q in PHRASES:
                seen[q] += 1
                if PHRASES[q][1].lower() in line.lower():
                    hits[q] += 1
        for q in PHRASES:
            print(f"  {name:22s} {q}: {seen[q]} records, {hits[q]} mention '{PHRASES[q][1]}'")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    part_a(sys.argv[1])
    part_b(sys.argv[2])
