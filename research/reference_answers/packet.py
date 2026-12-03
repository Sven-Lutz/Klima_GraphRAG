"""Blinded review packets for AI-drafted, source-bound reference claims.

Input: a ``draft.py`` run directory (``drafts.jsonl`` + ``run.json``). Before anything is
written, every claim span is re-read from the read-only ledgers of the explicit manifest and
checked byte-exactly (unit text hash, quote hash, offsets); a mismatch aborts the build.

Output (only below ``generated/reference-drafts/packets/``):

  <out>/reviewer_A/  one Markdown file per question, review_template.csv, README.md
  <out>/reviewer_B/  same content, independently randomised question and claim order
  <out>/coordinator/key.json   opaque-ID -> question/claim mapping and draft judgements
  <out>/manifest.json          inputs, seed, every file's SHA256, blinding statement

Blinding: no system/method identity, no KlimaRAG or frontier answers, no ranking scores,
no draft rank order (claims shuffled with a seeded RNG per reviewer and question), no
question-set IDs (opaque item IDs). The draft answerability is withheld from reviewers by
default (``--reveal-draft-answerability`` to override) to limit anchoring. Packets remain
``AI_DRAFT_UNVERIFIED``; completed reviewer files are proposals, not gold.

Usage:
  python -m research.reference_answers.packet --drafts generated/reference-drafts/<run> \
      --manifest "<workspace.json>" --out generated/reference-drafts/packets/<new> --seed 20261125
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import sys
from pathlib import Path

from research.reference_answers import LABEL_STATUS, require_private_output
from research.reference_answers.draft import (
    claim_within_span,
    connect_ro,
    file_sha256,
    git_head,
    open_workspace,
    sha256_text,
)

SCHEMA = "klima-reference-review-packet-v1"
SLOTS = ("A", "B")
CSV_FIELDS = [
    "reviewer_slot", "reviewer_pseudonym", "item_id", "claim_item_id", "row_type",
    "support", "citation_precision", "scope", "temporal", "event_time", "publication_time",
    "authority", "modality", "relevance", "component_ids_supported", "completeness",
    "answerability", "missing_information", "additional_evidence", "reference_answer_text",
    "rationale", "original_opened", "minutes_spent", "completed_at",
]
SUPPORT = ("supports_fully", "supports_partially", "does_not_support", "cannot_judge")
CITATION = ("span_found_in_original", "span_not_found", "original_unavailable")
SCOPE = ("local", "shared", "external", "unknown")
TEMPORAL = ("correct", "wrong", "missing", "not_decidable")
AUTHORITY = ("official", "institutional", "unclear", "not_authoritative")
MODALITY = ("plan", "implementation", "projection", "measurement", "unclear")
RELEVANCE = ("directly_relevant", "context", "irrelevant")
COMPLETENESS = ("complete", "partial", "none", "not_decidable")
ANSWERABILITY = ("ANSWERABLE", "PARTIAL", "NOT_ANSWERABLE_IN_CORPUS", "UNKNOWN")


def opaque(seed: int, kind: str, value: str) -> str:
    return f"{kind}-" + sha256_text(f"{seed}|{kind}|{value}")[:10]


def shuffled(items: list, seed: int, *salt: str) -> list:
    """Deterministic shuffle; independent streams per salt (e.g. reviewer slot, question)."""
    rng = random.Random(sha256_text("|".join([str(seed), *salt])))
    out = list(items)
    rng.shuffle(out)
    return out


def options(values: tuple[str, ...]) -> str:
    return "  ".join(f"[ ] {v}" for v in values)


def fenced(text: str) -> str:
    fence = "````" if "```" in text else "```"
    return f"{fence}text\n{text}\n{fence}"


def verify_claims(records: list[dict], manifest: Path) -> list[dict]:
    """Re-read every bound unit read-only; return failures (empty list = all verified)."""
    ws = open_workspace(manifest)
    by_ledger = {p.parent.name: p for p in ws.ledgers}
    failures = []
    for record in records:
        for claim in record["claims"]:
            path = by_ledger.get(claim["ledger"])
            text = None
            if path is not None:
                conn = connect_ro(path)
                try:
                    row = conn.execute("SELECT text, sha256 FROM units WHERE unit_id = ?",
                                       (claim["unit_id"],)).fetchone()
                finally:
                    conn.close()
                if row and row["sha256"] == claim["document_sha256"]:
                    text = row["text"]
            ok = (text is not None and sha256_text(text) == claim["unit_text_sha256"]
                  and claim_within_span(claim, text))
            if not ok:
                failures.append(dict(question_id=record["question_id"],
                                     claim_id=claim["claim_id"], unit_id=claim["unit_id"]))
    return failures


def render_question(record: dict, item_id: str, claim_ids: dict[str, str], order: list[dict],
                    slot: str, reveal: bool) -> str:
    lines = [
        f"# Prüfaufgabe {item_id}",
        "",
        f"**Status:** {LABEL_STATUS} — KI-Entwurf, ungeprüft. Kein Goldstandard, keine "
        "Systemantwort. Reviewer-Kopie " + slot + ".",
        "",
        "## Frage",
        "",
        record["question"],
        "",
        "**Gemeinde(n) (AGS):** " + (", ".join(
            f"{m['name']} ({m['ags'] or 'nicht aufgelöst'})" for m in record["municipalities"]
        ) or "keine Gemeinde angegeben"),
        "",
        f"**Aufgabenfamilie (Entwurf):** {record['task_family'] or 'nicht zugeordnet'}"
        + (f" — {record['task_family_name']}" if record.get("task_family_name") else ""),
        "",
        "**Durchsuchter Bestand (Entwurf):** alle archivierten Texteinheiten, die den genannten "
        "Gemeinden zugeordnet sind; nur vollständige Sätze mit Themen-/Fragebegriffen. Nicht "
        "archivierte Seiten und Dokumente sind nicht erfasst. Ein fehlender Kandidat ist kein "
        "Beleg für Nichtexistenz.",
        "",
        "Archivierte Texteinheiten je Gemeinde: " + ", ".join(
            f"{m['name']}: {m['units']} Einheiten / {m['documents']} Dokumente"
            for m in record["municipalities"]) if record["municipalities"] else "",
        "",
        "## Erforderliche Antwortbestandteile (Entwurf, bitte prüfen)",
        "",
    ]
    if not record["required_components"]:
        lines.append("_Kein Bestandteilsschema für diesen Fragetyp; bitte selbst festlegen._")
    for comp in record["required_components"]:
        lines.append(f"- **{comp['id']}**: {comp['description']}  ")
        lines.append(f"  Im Original belegt? {options(COMPLETENESS)}")
    lines += ["", "Fehlende oder anders zu fassende Bestandteile: ______", ""]
    lines += [f"## Kandidatenaussagen ({len(order)})", ""]
    if not order:
        lines += ["_Keine Kandidatenaussage im durchsuchten Bestand gefunden. Bitte die "
                  "Originalquellen der Gemeinde prüfen, bevor 'NOT_ANSWERABLE_IN_CORPUS' "
                  "gewählt wird._", ""]
    for claim in order:
        cid = claim_ids[claim["claim_id"]]
        date = claim.get("source_date") or {}
        auth = claim["authority"]
        lines += [
            f"### Aussage {cid}",
            "",
            "Entwurfsaussage = wörtliche Spanne (Leerraum normalisiert):",
            "",
            fenced(claim["claim_text"]),
            "",
            "Kontext davor / danach (aus derselben Texteinheit):",
            "",
            fenced(f"… {' '.join(claim['context_before'].split())[-300:]} ⟦SPANNE⟧ "
                   f"{' '.join(claim['context_after'].split())[:300]} …"),
            "",
            f"- Gemeinde: {claim['municipality_name']} ({claim['municipality_ags']})",
            f"- URL: {claim['url']}",
            f"- Dokument-SHA256: `{claim['document_sha256']}`",
            f"- Unit-ID: `{claim['unit_id']}` "
            f"(Unit-Text-SHA256 `{claim['unit_text_sha256'][:16]}…`)",
            f"- Spanne: Zeichen {claim['span']['start']}–{claim['span']['end']}; "
            f"Quote-SHA256 `{claim['quote_sha256'][:16]}…`",
            f"- Seite/Locator: {claim.get('page_ref') or '—'}; Überschrift: "
            f"{(claim.get('heading') or '—')[:120]}",
            f"- Archiviert (Abrufzeit, kein Publikationsdatum): "
            f"{(claim.get('archived_at') or {}).get('value') or 'unbekannt'}",
            f"- Datumshinweis im Text (Entwurf): {date.get('value') or 'keiner erkannt'}"
            + (f" — „{date.get('cue')}“" if date.get("cue") else ""),
            f"- Quellenautorität (Evidenzstatus, nicht verifiziert): {auth['state']}; Host "
            f"{auth['host'] or '—'}; registrierter Host {auth['registered_host'] or '—'}; "
            f"Signale {auth.get('signals') or '—'}",
            f"- Modalität (heuristischer Entwurf): {claim['features']['modality']}",
            "- Bestandteile laut Entwurf: "
            + (", ".join(claim.get("supports_components") or []) or "—"),
            "",
            f"Stützung: {options(SUPPORT)}  ",
            f"Zitatgenauigkeit (Spanne im Original): {options(CITATION)}  ",
            f"Geltungsbereich: {options(SCOPE)}  ",
            f"Zeitbezug: {options(TEMPORAL)} — Ereigniszeit: ____ Publikationszeit: ____  ",
            f"Autorität: {options(AUTHORITY)}  ",
            f"Modalität: {options(MODALITY)}  ",
            f"Relevanz für die Frage: {options(RELEVANCE)}  ",
            "Begründung: ______",
            "",
        ]
    lines += [
        "## Gesamturteil zur Frage (nach Prüfung der Originale)",
        "",
        f"Vollständigkeit der belegten Antwort: {options(COMPLETENESS)}  ",
        f"Antwortbarkeit im Bestand: {options(ANSWERABILITY)}  ",
        "(NOT_ANSWERABLE_IN_CORPUS nur, wenn der Suchraum vollständig geprüft wurde.)",
        "",
        "Fehlende Informationen: ______  ",
        "Zusätzliche Belege (Unit-ID oder URL + wörtliche Spanne): ______  ",
        "Eigene Referenzantwort (optional, nur aus geprüften Belegen): ______  ",
        "Zeitaufwand (Minuten): ____",
        "",
    ]
    if reveal:
        lines += ["## Entwurfsurteil (erst nach eigener Einschätzung lesen)", "",
                  f"{record['answerability']} — {record['answerability_reason']}", ""]
        lines += [f"- {m}" for m in record["missing_information"]]
        lines.append("")
    return "\n".join(lines)


def csv_template(slot: str, rows: list[tuple[str, str, str]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for item_id, claim_item, row_type in rows:
        writer.writerow({"reviewer_slot": slot, "item_id": item_id,
                         "claim_item_id": claim_item, "row_type": row_type})
    return buffer.getvalue()


README = """# Review-Paket {slot}

Status: {status}. Alle Aussagen sind maschinell aus archivierten Originalen ausgewählte
wörtliche Satzspannen. Sie sind weder geprüft noch Antworten eines Systems.

1. Lies zuerst docs/research/REFERENCE_ANSWER_GUIDELINES.md (Entscheidungsregeln).
2. Bearbeite die Dateien in der Reihenfolge dieser Liste. Öffne für jede Aussage die URL
   bzw. das archivierte Original; der Kontext im Paket ersetzt das Original nicht.
3. Trage Urteile in review_template.csv ein (eine Zeile je Aussage, eine je Frage).
   Kein Austausch mit der anderen Reviewer-Kopie vor Abgabe der eigenen Erstreferenz.
4. Gib die CSV unverändert an die Koordination zurück; spätere Korrekturen gehören in die
   Adjudikation, nicht in die abgegebene Datei.

Aufgaben ({n}):
{items}
"""


def build(records: list[dict], out: Path, seed: int, reveal: bool) -> dict:
    files: dict[str, str] = {}
    key = dict(schema=SCHEMA + "-key", seed=seed, items={}, claims={})
    for record in records:
        item = opaque(seed, "Q", record["question_id"])
        key["items"][item] = dict(
            question_id=record["question_id"], pool_task_id=record.get("pool_task_id"),
            question_set=record.get("question_set"), draft_answerability=record["answerability"],
            draft_answerability_reason=record["answerability_reason"])
        for claim in record["claims"]:
            key["claims"][opaque(seed, "C", record["question_id"] + claim["claim_id"])] = dict(
                question_id=record["question_id"], claim_id=claim["claim_id"],
                draft_rank_score=claim.get("draft_rank_score"))
    for slot in SLOTS:
        rows, listing = [], []
        for record in shuffled(records, seed, slot, "questions"):
            item = opaque(seed, "Q", record["question_id"])
            ids = {c["claim_id"]: opaque(seed, "C", record["question_id"] + c["claim_id"])
                   for c in record["claims"]}
            order = shuffled(record["claims"], seed, slot, record["question_id"])
            name = f"reviewer_{slot}/{item}.md"
            files[name] = render_question(record, item, ids, order, slot, reveal)
            listing.append(f"- {item}.md ({len(order)} Aussagen)")
            rows += [(item, ids[c["claim_id"]], "claim") for c in order]
            rows.append((item, "", "question"))
        files[f"reviewer_{slot}/review_template.csv"] = csv_template(slot, rows)
        files[f"reviewer_{slot}/README.md"] = README.format(
            slot=slot, status=LABEL_STATUS, n=len(records), items="\n".join(listing))
    files["coordinator/key.json"] = json.dumps(key, ensure_ascii=False, indent=1,
                                               sort_keys=True)
    for name, content in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return {name: hashlib.sha256(content.encode()).hexdigest()
            for name, content in sorted(files.items())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build blinded reviewer packets")
    parser.add_argument("--drafts", type=Path, required=True, help="draft run directory")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--reveal-draft-answerability", action="store_true")
    args = parser.parse_args(argv)
    out = require_private_output(args.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"output directory exists and is not empty: {out}")
    run = json.loads((args.drafts / "run.json").read_text())
    drafts = args.drafts / "drafts.jsonl"
    if file_sha256(drafts) != run["drafts"]["sha256"]:
        raise SystemExit("drafts.jsonl does not match the hash recorded in run.json")
    records = [json.loads(line) for line in drafts.open()]
    if any(r.get("label_status") != LABEL_STATUS or r.get("human_gold") for r in records):
        raise SystemExit("unexpected label status in drafts")
    failures = verify_claims(records, args.manifest)
    if failures:
        raise SystemExit(f"span verification failed for {len(failures)} claims: {failures[:5]}")
    out.mkdir(parents=True, exist_ok=True)
    hashes = build(records, out, args.seed, args.reveal_draft_answerability)
    manifest = dict(
        schema=SCHEMA,
        label_status=LABEL_STATUS,
        human_gold=False,
        git_head=git_head(),
        packet_code_sha256=file_sha256(Path(__file__)),
        drafts=dict(path=str(drafts), sha256=run["drafts"]["sha256"],
                    run_sha256=file_sha256(args.drafts / "run.json")),
        snapshot_id=run["manifest"]["snapshot_id"],
        seed=args.seed,
        reviewer_slots=list(SLOTS),
        questions=len(records),
        claims=sum(len(r["claims"]) for r in records),
        span_verification=dict(status="ALL_VERIFIED_READ_ONLY", claims_checked=sum(
            len(r["claims"]) for r in records)),
        blinding=dict(
            hidden=["system/method identity", "KlimaRAG answers", "frontier answers",
                    "draft rank scores and rank order", "question-set IDs"]
            + ([] if args.reveal_draft_answerability else ["draft answerability"]),
            shown=["question", "municipality/AGS", "verbatim draft claims with spans",
                   "heuristic modality and authority evidence state (to be verified)"],
            caveat="Drafts are AI-selected; verifying drafts is not equivalent to independent "
                   "reference construction (anchoring). Coordinator key must not be given to "
                   "reviewers."),
        files=hashes,
        rights="LOCAL_RESEARCH_ONLY_CONTAINS_MUNICIPAL_EXCERPTS",
    )
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    print(json.dumps({k: manifest[k] for k in ("questions", "claims", "seed")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
