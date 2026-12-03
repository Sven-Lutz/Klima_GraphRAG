"""One test report per architecture arm from an architecture_experiment run (deterministic).

Inputs: an immutable run directory (MANIFEST.json, results.jsonl) and optionally human/AI
label exports (JSONL rows: question_id, arm, dimension, value, reviewer, provenance).
Every criterion of docs/research/BASELINE_EVALUATION_CRITERIA.md §3 appears in every report;
criteria without labels are NOT_EVALUATED, never zero. AI readings are reported separately from
human labels and never count as human validation.

  python -m scripts.research.architecture_reports --run generated/<run> \
      --output docs/research/architecture-reports/<label> [--labels <export.jsonl> ...]
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ARM_DOC = {
    "A_llm_only": ("Lokales LLM ohne Retrieval", "Baseline A (lokal, direkte Frage)"),
    "B_bm25": ("Lexikalisch (BM25)", "Baseline E (klassisches RAG)"),
    "C_dense": ("Dense / semantisch", "Baseline E (klassisches RAG)"),
    "D_hybrid": ("Hybrid (BM25 + dense)", "RQ4 / H1"),
    "E_graph_native": ("Nativer Graph-Retrieval", "RQ5 / H5"),
    "F_graphrag": ("GraphRAG (graphgestützte Generierung)", "RQ5 / H5"),
    "G_structured_sql": ("Strukturiert / SQL", "RQ3 / H4"),
    "K_auto_product": ("KlimaRAG Auto-Router (Produkt)", "Kandidat"),
}

# (criterion, label dimension in exports, kind) — mirrors BASELINE_EVALUATION_CRITERIA.md §3.
CRITERIA = [
    ("P1 vollständig belegte korrekte Antwort", "p1_fully_supported", "human"),
    ("P2 Unsupported-Assertion", "unsupported_assertion", "human"),
    ("Faktische Korrektheit", "factual_correct", "human"),
    ("Vollständigkeit", "completeness", "human"),
    ("Zitat-Validität", "citation_valid", "human"),
    ("Zeitliche Korrektheit", "temporal_correct", "human"),
    ("Quantitative Korrektheit", "numeric_correct", "human"),
    ("Gemeindevergleich", "comparison_valid", "human"),
    ("Korrekte Abstention", "abstention_correct", "human"),
]


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


def pct(k, n):
    return f"{k}/{n} ({k / n:.0%})" if n else "0/0"


def load_labels(paths):
    out = defaultdict(lambda: defaultdict(list))
    for p in paths or []:
        for line in Path(p).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["arm"]][r["dimension"]].append(r)
    return out


def label_cell(rows):
    human = [r for r in rows if r.get("provenance") == "human"]
    ai = [r for r in rows if r.get("provenance") != "human"]
    parts = []
    for name, rs in (("Mensch", human), ("KI-Lesung", ai)):
        if not rs:
            continue
        yes = sum(r["value"] in (True, 1, "yes", "supported") for r in rs)
        ci = wilson(yes, len(rs))
        parts.append(f"{name}: {pct(yes, len(rs))}" + (f", Wilson 95% {ci}" if ci else ""))
    return "; ".join(parts) if parts else "NOT_EVALUATED"


def technical(rows):
    ok = [r for r in rows if r["http"] == 200]
    ms = sorted(r["server_ms"] for r in ok if r.get("server_ms") is not None)
    gen_fail = Counter(r["generation_outcome"] for r in ok if r.get("generation_outcome"))
    return dict(
        n=len(rows),
        http_errors=len(rows) - len(ok),
        answer_types=Counter(r.get("answer_type") for r in ok),
        with_evidence=sum((r.get("anchors") or 0) > 0 for r in ok),
        strict_with_evidence=sum(
            (r.get("anchors") or 0) > 0 and not r.get("fallback_flagged") for r in ok
        ),
        anchors_median=statistics.median([r.get("anchors") or 0 for r in ok]) if ok else None,
        generation_fallbacks=gen_fail,
        graph_fallback=sum(bool(r.get("fallback_flagged")) for r in ok),
        methods=Counter(r.get("method") for r in ok),
        p50=statistics.median(ms) if ms else None,
        p95=ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None,
    )


def render(arm, rows, manifest, labels):
    name, role = ARM_DOC.get(arm, (arm, ""))
    t = technical(rows)
    lines = [
        f"# Testbericht — {name} (`{arm}`)",
        "",
        f"Rolle: {role}. Run: `{manifest.get('question_set')}`, Commit `{manifest.get('commit', '')[:10]}`"
        f"{' (dirty)' if manifest.get('dirty') else ''}, Snapshot `{manifest.get('snapshot')}`, "
        f"Generator `{manifest.get('assistant_model')}`, Parameter `{json.dumps(manifest.get('params'))}`, "
        f"Splits {manifest.get('splits')}, gestartet {manifest.get('started_at')}.",
        "",
        "**Status:** technisch ausgeführt. Qualitätsaussagen nur, wo unten Labels genannt sind; "
        "KI-Lesungen sind keine menschliche Validierung. Exponierte Entwicklungsfragen → explorativ.",
        "",
        "## Technische Messung (automatisch, alle Versuche im Nenner)",
        "",
        "| Kennzahl | Wert |",
        "|---|---|",
        f"| Versuche | {t['n']} |",
        f"| HTTP-Fehler | {t['http_errors']} |",
        f"| Antworten mit Belegankern (Ende-zu-Ende) | {pct(t['with_evidence'], t['n'])} |",
        f"| davon strikt ohne Fallback | {pct(t['strict_with_evidence'], t['n'])} |",
        f"| Median Belegankern je Antwort | {t['anchors_median']} |",
        f"| Antworttypen | {dict(t['answer_types'])} |",
        f"| Generierungs-Fallbacks (Zitat statt Synthese) | {dict(t['generation_fallbacks']) or 0} |",
        f"| Graph→Hybrid-Fallback markiert | {t['graph_fallback']} |",
        f"| Effektive Methoden | {dict(t['methods'])} |",
        f"| Server-Latenz p50 / p95 (ms) | {t['p50']} / {t['p95']} |",
        "",
        "## Qualitätskriterien (PA-10 §2–3)",
        "",
        "| Kriterium | Ergebnis |",
        "|---|---|",
    ]
    for crit, dim, _ in CRITERIA:
        lines.append(f"| {crit} | {label_cell(labels.get(arm, {}).get(dim, []))} |")
    lines += [
        "",
        "## Grenzen",
        "",
        "* Paarweiser Vergleich mit anderen Armen nur über `INDEX.md` (gleiche Fragen, gleiche Parameter).",
        "* Fragen teilen Gemeinden/Quellfamilien; Anteile sind keine unabhängigen Beobachtungen.",
        "* Latenz hängt vom Host-Zustand ab (8 GB RAM, Swap); Kaltstart enthalten.",
    ]
    if arm == "A_llm_only":
        lines.append(
            "* Kein Retrieval-Kontext by design; das ist das lokale Modell, nicht ein Frontier-LLM."
        )
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True, action="append")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--labels", nargs="*")
    a = ap.parse_args()
    manifests = [json.loads((r / "MANIFEST.json").read_text()) for r in a.run]
    if (
        len({m.get("snapshot") for m in manifests}) != 1
        or len({m.get("questions_sha256") for m in manifests}) != 1
    ):
        raise SystemExit("Runs must share snapshot and question set")
    manifest = dict(
        manifests[0],
        params={m["question_set"]: m.get("params") for m in manifests},
        commit=",".join(sorted({m["commit"][:10] for m in manifests})),
        dirty=any(m.get("dirty") for m in manifests),
    )
    rows = [
        json.loads(x)
        for r in a.run
        for x in (r / "results.jsonl").read_text().splitlines()
        if x.strip()
    ]
    labels = load_labels(a.labels)
    by = defaultdict(list)
    for r in rows:
        by[r["arm"]].append(r)
    a.output.mkdir(parents=True, exist_ok=True)
    index = [
        f"# Architektur-Testberichte — `{manifest.get('question_set')}`",
        "",
        f"Quelle: {[str(r) for r in a.run]}; Kriterien: `docs/research/BASELINE_EVALUATION_CRITERIA.md`.",
        "",
        "| Arm | Rolle | n | HTTP-Fehler | mit Belegen (E2E) | strikt ohne Fallback | Fallbacks | Synthese-Fallbacks | p50 ms | P1 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for arm in sorted(by):
        (a.output / f"{arm}.md").write_text(render(arm, by[arm], manifest, labels))
        t = technical(by[arm])
        index.append(
            f"| [{arm}]({arm}.md) | {ARM_DOC.get(arm, ('', ''))[1]} | {t['n']} | {t['http_errors']} | "
            f"{pct(t['with_evidence'], t['n'])} | {pct(t['strict_with_evidence'], t['n'])} | "
            f"{t['graph_fallback']} | {sum(t['generation_fallbacks'].values())} | {t['p50']} | "
            f"{label_cell(labels.get(arm, {}).get('p1_fully_supported', []))} |"
        )
    index += [
        "",
        "Frontier-Baselines (A–D der Mission) erscheinen hier erst mit echten Provider-Antworten.",
    ]
    (a.output / "INDEX.md").write_text("\n".join(index) + "\n")
    print(a.output / "INDEX.md")


if __name__ == "__main__":
    main()
