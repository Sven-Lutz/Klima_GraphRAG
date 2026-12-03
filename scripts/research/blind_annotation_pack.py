"""Build a method-blind pooled relevance annotation pack; never fills in judgements.

Pools top-k items of all arms per sampled question, deduplicates by evidence id, shuffles with
a fixed seed and strips method, rank, score and scope-tier information. The unblinding key is
written to a separate file that annotators must not receive. Judgement fields stay empty.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

FIELDS = {
    "relevant": "ja / nein / teilweise: Passage relevant für die Frage",
    "supported_statement": "Freitext: welche Aussage stützt die Passage (leer, wenn keine)",
    "place_correct": "ja / nein / unklar: gilt die Aussage für den gefragten Ort",
    "statement_meaning": "Plan / Beschluss / Umsetzung / Bericht / Absicht / sonstiges",
    "reliability": "hoch / mittel / gering: Quellenzuverlässigkeit",
    "uncertainty": "Freitext: Unsicherheit der Aussage",
    "ambiguity": "ja / nein: mehrdeutig (Ort, Zeit, Akteur)",
    "missing_or_conflicting": "Freitext: fehlende oder widersprüchliche Belege",
    "original_checked": "ja / nein: Passage im Original geprüft",
    "annotator_id": "Kürzel",
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--catalog-questions", type=Path, required=True, help="JSON list or JSONL")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--per-type", type=int, default=4)
    p.add_argument("--seed", type=int, default=20261118)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    raw = args.catalog_questions.read_text()
    questions = (
        json.loads(raw)
        if raw.lstrip().startswith("[")
        else [json.loads(x) for x in raw.splitlines() if x.strip()]
    )
    text = {q["question_id"]: q for q in questions}
    pooled = defaultdict(dict)
    key = defaultdict(lambda: defaultdict(list))
    types = {}
    for line in args.results.read_text().splitlines():
        r = json.loads(line)
        types[r["question_id"]] = r["question_type"]
        for rank, item in enumerate(r.get("items") or [], 1):
            pooled[r["question_id"]].setdefault(item["evidence_id"], item)
            key[r["question_id"]][item["evidence_id"]].append(
                dict(method=r["method"], rank=rank, scope_tier=r.get("scope_tier", "frame"))
            )
    rng = random.Random(args.seed)
    by_type = defaultdict(list)
    for qid in sorted(pooled):
        by_type[types[qid]].append(qid)
    sample = []
    for t in sorted(by_type):
        ids = by_type[t][:]
        rng.shuffle(ids)
        sample += sorted(ids[: args.per_type])
    pack, unblind = [], []
    for qid in sample:
        items = list(pooled[qid].values())
        rng.shuffle(items)
        for n, item in enumerate(items, 1):
            blind_id = hashlib.sha256(
                f"{args.seed}:{qid}:{item['evidence_id']}".encode()
            ).hexdigest()[:16]
            pack.append(
                dict(
                    blind_id=blind_id,
                    question_id=qid,
                    question=text.get(qid, {}).get("question"),
                    position=n,
                    passage=item["text_preview"],
                    heading=item.get("heading"),
                    source_url=item.get("source_url"),
                    source_id=item["source_id"],
                    **{f: None for f in FIELDS},
                )
            )
            unblind.append(
                dict(
                    blind_id=blind_id,
                    evidence_id=item["evidence_id"],
                    retrieved_by=key[qid][item["evidence_id"]],
                )
            )
    (args.output / "ANNOTATION_PACK.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pack)
    )
    # Two identical, separately handed-out copies; annotators must not see each other's file.
    for annotator in ("A", "B"):
        (args.output / f"ANNOTATOR_{annotator}.jsonl").write_text(
            "".join(
                json.dumps({**x, "annotator_slot": annotator}, ensure_ascii=False) + "\n"
                for x in pack
            )
        )
    sealed = args.output / "SEALED_UNBLINDING_KEY.jsonl"
    sealed.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in unblind))
    manifest = dict(
        schema="blind-pooled-relevance-pack-v1",
        status="PREPARED_NOT_ANNOTATED",
        seed=args.seed,
        questions=len(sample),
        passages=len(pack),
        results_sha256=hashlib.sha256(args.results.read_bytes()).hexdigest(),
        pack_sha256=hashlib.sha256(
            (args.output / "ANNOTATION_PACK.jsonl").read_bytes()
        ).hexdigest(),
        key_sha256=hashlib.sha256(sealed.read_bytes()).hexdigest(),
        fields=FIELDS,
        rules=[
            "Annotierende erhalten nur ANNOTATION_PACK.jsonl, nie den Schlüssel.",
            "Mindestens zwei unabhängige Annotierende; Abweichungen adjudizieren; Kappa berichten.",
            "Keine Vorbefüllung durch Generator, Retriever oder LLM.",
            "Entwicklungsfragen: Ergebnisse gelten nicht als Holdout-Evaluation.",
        ],
    )
    (args.output / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in manifest.items() if k not in ("fields", "rules")}))


if __name__ == "__main__":
    main()
