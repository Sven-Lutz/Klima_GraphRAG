"""Deterministic helpers for docs/paper/STATISTICAL_ANALYSIS_PLAN.md (draft, not approved).

Pure functions plus a small CLI. Nothing here creates, infers or upgrades labels; every
quality input must declare its label origin, and only ``independent_human`` rows can ever
yield a result marked eligible for confirmatory reporting. Inputs are read-only; outputs are
written only to a new file given explicitly with ``--out``.

Subcommands
  validate  check docs/paper/EXPERIMENT_REGISTRY.csv (columns, enums, RQ/H ids, paths)
  power     print the sample-size / minimum-cluster tables quoted in the SAP
  analyze   paired, municipality-macro, component-bootstrap analysis of a per-item CSV
  overlap   municipality-name overlap between holdout questions and development sets
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist

REGISTRY_COLUMNS = [
    "experiment_id", "stage", "rq", "hypothesis", "intervention", "comparator", "dataset",
    "split", "unit_of_analysis", "primary_metric", "secondary_metrics", "required_labels",
    "label_status", "code_entrypoint", "reproduction_command", "corpus_snapshot", "model",
    "budgets", "known_confounders", "execution_status", "artifact_path", "limitations",
]
STAGES = {"EXPLORATORY", "DEVELOPMENT", "CONFIRMATORY"}
EXECUTION = {
    "RUN", "RUNNABLE_NOW", "NEEDS_CAPABILITY", "NEEDS_HUMAN_LABELS", "NEEDS_OWNER",
    "NEEDS_RIGHTS",
}
RQ_IDS = {f"RQ{i}" for i in range(1, 9)}
H_IDS = {f"H{i}" for i in range(1, 7)}
INDEPENDENT = "independent_human"
ORIGINS = {"independent_human", "exposed_human", "ai_reading", "heuristic", "synthetic"}
STATES = {"ANSWERED", "PARTIAL", "ABSTAINED", "CLARIFICATION", "ERROR"}
_PATH = re.compile(r"(?:docs|research|scripts|tests|crawler|generated)/[\w./\-]+")


# ---------------------------------------------------------------- registry validation
def validate_registry(path: Path, repo_root: Path) -> dict:
    errors: list[str] = []
    private: set[str] = set()
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != REGISTRY_COLUMNS:
            return {"rows": 0, "errors": [f"header mismatch: {reader.fieldnames}"]}
        rows = list(reader)
    seen: set[str] = set()
    for number, row in enumerate(rows, start=2):
        rid = row["experiment_id"]
        where = f"line {number} ({rid})"
        if not rid or rid in seen:
            errors.append(f"{where}: empty or duplicate experiment_id")
        seen.add(rid)
        if row["stage"] not in STAGES:
            errors.append(f"{where}: stage {row['stage']!r}")
        if row["execution_status"] not in EXECUTION:
            errors.append(f"{where}: execution_status {row['execution_status']!r}")
        rqs = set(re.findall(r"RQ\d+", row["rq"]))
        if not rqs or not rqs <= RQ_IDS:
            errors.append(f"{where}: rq {row['rq']!r}")
        hyps = set(re.findall(r"\bH\d+\b", row["hypothesis"]))
        if not hyps <= H_IDS:
            errors.append(f"{where}: hypothesis {row['hypothesis']!r}")
        if not hyps and "none" not in row["hypothesis"].lower():
            errors.append(f"{where}: hypothesis must name H1-H6 or say none")
        if row["execution_status"] == "RUN" and not row["artifact_path"].strip():
            errors.append(f"{where}: RUN without artifact_path")
        if row["stage"] == "CONFIRMATORY" and row["execution_status"] == "RUN":
            if not row["label_status"].startswith("INDEPENDENT_HUMAN_ADJUDICATED"):
                errors.append(f"{where}: confirmatory RUN without adjudicated independent labels")
        for field in ("code_entrypoint", "artifact_path", "reproduction_command"):
            for candidate in _PATH.findall(row[field]):
                candidate = candidate.rstrip(".,;)")
                if candidate.startswith("generated/"):
                    private.add(candidate)
                    continue
                if "<" in candidate or "*" in candidate:
                    continue
                target = repo_root / candidate
                module = repo_root / (candidate.replace(".", "/") + ".py")
                if not (target.exists() or module.exists()):
                    errors.append(f"{where}: {field} path not found: {candidate}")
    return {
        "rows": len(rows),
        "errors": errors,
        "private_generated_paths": sorted(private),
        "status_counts": _count(r["execution_status"] for r in rows),
        "stage_counts": _count(r["stage"] for r in rows),
    }


def _count(values) -> dict:
    out: dict[str, int] = defaultdict(int)
    for value in values:
        out[value] += 1
    return dict(sorted(out.items()))


# ---------------------------------------------------------------- dependency clusters
def connected_components(items: dict[str, list[str]]) -> dict[str, str]:
    """Map item id -> component id. Items sharing any link key (AGS, source family,
    document hash, paraphrase family, evidence chain) are in one component."""
    parent = {item: item for item in items}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict[str, str] = {}
    for item in sorted(items):
        for key in items[item]:
            if key in owner:
                a, b = find(item), find(owner[key])
                parent[max(a, b)] = min(a, b)
            else:
                owner[key] = item
    return {item: find(item) for item in items}


# ---------------------------------------------------------------- paired estimands
def macro_delta(rows: list[dict]) -> dict:
    """Protocol estimand: per task family, the municipality-macro mean of within-task
    score(A) - score(B). The macro unit is the item's municipality set (a joint key for
    multi-municipality items). Missing scores are excluded and counted, never zero."""
    by_family: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    missing: dict[str, int] = defaultdict(int)
    for row in rows:
        if row.get("a") is None or row.get("b") is None:
            missing[row["family"]] += 1
            continue
        by_family[row["family"]][row["unit"]].append(float(row["a"]) - float(row["b"]))
    out = {}
    for family in sorted(set(by_family) | set(missing)):
        units = by_family.get(family, {})
        means = [sum(v) / len(v) for v in units.values()]
        out[family] = {
            "delta": sum(means) / len(means) if means else None,
            "macro_units": len(means),
            "paired_items": sum(len(v) for v in units.values()),
            "missing_pairs": missing.get(family, 0),
        }
    return out


def cluster_bootstrap(rows: list[dict], reps: int = 4000, seed: int = 20261125) -> dict:
    """Whole-component percentile bootstrap of macro_delta, per family."""
    clusters: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        clusters[row["component"]].append(row)
    keys = sorted(clusters)
    point = macro_delta(rows)
    if len(keys) < 2:
        return {"status": "INSUFFICIENT_CLUSTERS", "clusters": len(keys), "point": point}
    rng = random.Random(seed)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(reps):
        sample = []
        for index, key in enumerate(rng.choices(keys, k=len(keys))):
            # relabel units so a cluster drawn twice counts twice
            sample += [dict(r, unit=f"{index}:{r['unit']}") for r in clusters[key]]
        for family, value in macro_delta(sample).items():
            if value["delta"] is not None:
                draws[family].append(value["delta"])
    intervals = {}
    for family, values in draws.items():
        values.sort()
        lo = values[int(0.025 * (len(values) - 1))]
        hi = values[int(0.975 * (len(values) - 1))]
        intervals[family] = [lo, hi]
    return {
        "status": "COMPUTED",
        "clusters": len(keys),
        "point": point,
        "percentile_95": intervals,
        "reps": reps,
        "seed": seed,
        "warning": "Conditional on the supplied components; few clusters give unstable"
        " percentile intervals (report sign-flip test and leave-one-cluster-out too).",
    }


def sign_flip_test(cluster_means: list[float], alternative: str = "greater",
                   mc: int = 20000, seed: int = 20261125) -> dict:
    """Cluster-level sign-flip randomization test of mean difference = 0."""
    k = len(cluster_means)
    if k == 0:
        return {"clusters": 0, "p": None}
    observed = sum(cluster_means) / k

    def stat(signs):
        return sum(s * x for s, x in zip(signs, cluster_means)) / k

    if k <= 16:
        values = [stat(s) for s in itertools.product((1, -1), repeat=k)]
        exact = True
    else:
        rng = random.Random(seed)
        values = [stat([rng.choice((1, -1)) for _ in range(k)]) for _ in range(mc)]
        exact = False
    eps = 1e-12
    if alternative == "greater":
        hits = sum(v >= observed - eps for v in values)
    elif alternative == "less":
        hits = sum(v <= observed + eps for v in values)
    else:
        hits = sum(abs(v) >= abs(observed) - eps for v in values)
    return {
        "clusters": k,
        "observed_mean": observed,
        "p": hits / len(values),
        "exact": exact,
        "min_attainable_p": min_attainable_p(k, alternative),
    }


def min_attainable_p(k: int, alternative: str = "greater") -> float:
    return 2.0 ** (-k) * (2 if alternative == "two-sided" else 1)


def min_clusters_for_alpha(alpha: float, alternative: str = "greater") -> int:
    k = 1
    while min_attainable_p(k, alternative) > alpha:
        k += 1
    return k


def leave_one_cluster_out(rows: list[dict]) -> dict:
    out = {}
    for key in sorted({r["component"] for r in rows}):
        out[key] = macro_delta([r for r in rows if r["component"] != key])
    return out


def selective_metrics(rows: list[dict]) -> dict:
    """Abstention outcomes reported jointly. ERROR and CLARIFICATION are separate states,
    never counted as abstention. An abstained task has zero assertions."""
    for row in rows:
        if row["state"] not in STATES:
            raise ValueError(f"unknown state {row['state']!r}")
    answerable = [r for r in rows if r.get("answerable") is True]
    unanswerable = [r for r in rows if r.get("answerable") is False]
    answered = [r for r in rows if r["state"] in {"ANSWERED", "PARTIAL"}]
    judged = [r for r in answered if r.get("unsupported_claims") is not None]
    all_judged = [r for r in rows if r["state"] == "ABSTAINED" or r in judged]

    def ratio(n, d):
        return n / d if d else None

    return {
        "tasks": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "answerable_retention": ratio(
            sum(r["state"] in {"ANSWERED", "PARTIAL"} for r in answerable), len(answerable)),
        "false_abstention": ratio(sum(r["state"] == "ABSTAINED" for r in answerable),
                                  len(answerable)),
        "correct_abstention_unanswerable": ratio(
            sum(r["state"] == "ABSTAINED" for r in unanswerable), len(unanswerable)),
        "selective_risk": ratio(sum(r["unsupported_claims"] > 0 for r in judged), len(judged)),
        "unsupported_assertion_rate_all": ratio(
            sum((r.get("unsupported_claims") or 0) > 0 for r in all_judged), len(all_judged)),
        "clarification": sum(r["state"] == "CLARIFICATION" for r in rows),
        "error": sum(r["state"] == "ERROR" for r in rows),
        "unjudged_answers": len(answered) - len(judged),
    }


# ---------------------------------------------------------------- power / sample size
_Z = NormalDist()


def _betacf(a: float, b: float, x: float) -> float:
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    tail = 0.5 * _betainc(df / 2, 0.5, df / (df + t * t))
    return 1 - tail if t >= 0 else tail


def t_ppf(p: float, df: float) -> float:
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def paired_binary_pairs(delta: float, discordance: float, alpha: float = 0.05,
                        power: float = 0.8) -> int:
    """Connor (1987) McNemar sample size, one-sided alpha (directional hypotheses)."""
    if not 0 < abs(delta) < discordance <= 1:
        raise ValueError("need 0 < |delta| < discordance <= 1")
    za, zb = _Z.inv_cdf(1 - alpha), _Z.inv_cdf(power)
    n = (za * math.sqrt(discordance) + zb * math.sqrt(discordance - delta**2)) ** 2 / delta**2
    return math.ceil(n)


def continuous_pairs(dz: float, alpha: float = 0.05, power: float = 0.8) -> int:
    za, zb = _Z.inv_cdf(1 - alpha), _Z.inv_cdf(power)
    return math.ceil(((za + zb) / dz) ** 2)


def clusters_needed(independent_pairs: int, per_cluster: int, icc: float,
                    alpha: float = 0.05, power: float = 0.8) -> dict:
    """Inflate by the design effect, then by the t(K-1)/z ratio until K is stable."""
    deff = 1 + (per_cluster - 1) * icc
    za, zb = _Z.inv_cdf(1 - alpha), _Z.inv_cdf(power)
    k = max(2, math.ceil(independent_pairs * deff / per_cluster))
    for _ in range(100):
        ratio = ((t_ppf(1 - alpha, k - 1) + t_ppf(power, k - 1)) / (za + zb)) ** 2
        new = max(2, math.ceil(independent_pairs * deff * ratio / per_cluster))
        if new == k:
            break
        k = new
    k = max(k, min_clusters_for_alpha(alpha))
    return {"design_effect": round(deff, 3), "clusters": k, "tasks": k * per_cluster}


def mde_paired_binary(clusters: int, per_cluster: int, icc: float, discordance: float,
                      alpha: float = 0.05, power: float = 0.8) -> float | None:
    """Smallest delta detectable with the given clusters (None if no delta < discordance)."""
    if min_attainable_p(clusters) > alpha:
        return None
    lo, hi = 1e-4, discordance - 1e-4
    if clusters_needed(paired_binary_pairs(hi, discordance, alpha, power), per_cluster, icc,
                       alpha, power)["clusters"] > clusters:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        need = clusters_needed(paired_binary_pairs(mid, discordance, alpha, power),
                               per_cluster, icc, alpha, power)["clusters"]
        lo, hi = (mid, hi) if need > clusters else (lo, mid)
    return round(hi, 3)


def power_tables() -> dict:
    alpha_family = 0.05 / 6  # Holm worst case across H1-H6 primary outcomes
    binary = []
    for delta, psi in [(0.05, 0.15), (0.10, 0.20), (0.10, 0.40), (0.15, 0.25),
                       (0.20, 0.30), (0.20, 0.50)]:
        for alpha in (0.05, alpha_family):
            n = paired_binary_pairs(delta, psi, alpha)
            row = {"delta": delta, "discordance": psi, "alpha_one_sided": round(alpha, 4),
                   "independent_pairs": n}
            for m, icc in [(4, 0.05), (4, 0.20), (8, 0.20)]:
                row[f"K_m{m}_icc{icc}"] = clusters_needed(n, m, icc, alpha)["clusters"]
            binary.append(row)
    continuous = [{"dz": dz, "pairs_a05": continuous_pairs(dz),
                   "pairs_holm": continuous_pairs(dz, alpha_family)} for dz in (0.2, 0.35, 0.5)]
    mde = []
    for k in (4, 8, 18, 28, 60, 120):
        mde.append({"clusters": k, **{
            f"psi{psi}_m4_icc0.2": mde_paired_binary(k, 4, 0.2, psi) for psi in (0.2, 0.4)}})
    minimum = {
        "one_sided_0.05": min_clusters_for_alpha(0.05),
        "two_sided_0.05": min_clusters_for_alpha(0.05, "two-sided"),
        "one_sided_holm_0.05/6": min_clusters_for_alpha(alpha_family),
        "min_p_4_clusters_one_sided": min_attainable_p(4),
    }
    return {"binary": binary, "continuous": continuous, "mde": mde,
            "min_clusters_sign_flip": minimum,
            "assumptions": "one-sided alpha, power 0.8, Connor McNemar, DEFF=1+(m-1)ICC,"
            " t(K-1) small-cluster inflation; inputs are planning scenarios, not estimates"}


# ---------------------------------------------------------------- analysis CLI
def load_items(path: Path) -> list[dict]:
    """CSV columns: item_id, family, municipalities (';'), links (';'), label_origin, a, b."""
    rows = []
    with path.open(newline="", encoding="utf-8") as handle:
        for raw in csv.DictReader(handle):
            if raw["label_origin"] not in ORIGINS:
                raise ValueError(f"{raw['item_id']}: label_origin {raw['label_origin']!r}")
            munis = sorted(x for x in raw["municipalities"].split(";") if x)
            rows.append({
                "item_id": raw["item_id"],
                "family": raw["family"],
                "unit": "+".join(munis) or "NO_MUNICIPALITY",
                "links": [f"m:{x}" for x in munis]
                + [f"l:{x}" for x in raw.get("links", "").split(";") if x],
                "label_origin": raw["label_origin"],
                "a": float(raw["a"]) if raw["a"] not in ("", "NA") else None,
                "b": float(raw["b"]) if raw["b"] not in ("", "NA") else None,
            })
    return rows


def analyze(rows: list[dict], alternative: str) -> dict:
    components = connected_components({r["item_id"]: r["links"] or [r["item_id"]]
                                       for r in rows})
    for row in rows:
        row["component"] = components[row["item_id"]]
    per_component: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row["a"] is not None and row["b"] is not None:
            per_component[row["component"]].append(row["a"] - row["b"])
    means = [sum(v) / len(v) for _, v in sorted(per_component.items())]
    origins = {r["label_origin"] for r in rows}
    return {
        "eligibility": "CONFIRMATORY_ELIGIBLE_IF_PREREGISTERED" if origins == {INDEPENDENT}
        else "EXPLORATORY_ONLY_NON_INDEPENDENT_LABELS",
        "label_origins": sorted(origins),
        "bootstrap": cluster_bootstrap(rows),
        "sign_flip_pooled_families": sign_flip_test(means, alternative),
        "leave_one_cluster_out": leave_one_cluster_out(rows),
    }


def overlap(holdout: Path, dev_sets: list[Path]) -> dict:
    cases = json.loads(holdout.read_text(encoding="utf-8"))["cases"]
    names: dict[str, set[str]] = defaultdict(set)
    for path in dev_sets:
        data = json.loads(path.read_text(encoding="utf-8"))
        questions = list(data.get("questions", []))
        exemplars = data.get("owner_exemplars")
        if isinstance(exemplars, dict):
            questions += exemplars.get("questions", [])
        for q in questions:
            for name in q.get("municipalities", []):
                for variant in {name, name.split(" (")[0]}:
                    names[variant].add(f"{path.name}:{q['id']}")
    hits = {}
    for case in cases:
        found = sorted({ref for name, refs in names.items()
                        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", case["question"])
                        for ref in refs})
        if found:
            hits[case["id"]] = found
    return {"holdout_cases": len(cases), "cases_with_name_overlap": hits,
            "basis": "municipality-name string match; proxy, AGS binding absent in holdout"}


def _write_new(path: Path, payload: dict) -> None:
    if path.exists():
        raise SystemExit(f"refusing to overwrite existing output {path}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("validate")
    p.add_argument("--registry", type=Path, required=True)
    p.add_argument("--repo", type=Path, required=True)
    sub.add_parser("power")
    p = sub.add_parser("analyze")
    p.add_argument("--items", type=Path, required=True)
    p.add_argument("--alternative", choices=["greater", "less", "two-sided"], required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("overlap")
    p.add_argument("--holdout", type=Path, required=True)
    p.add_argument("--dev", type=Path, nargs="+", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "validate":
        report = validate_registry(args.registry, args.repo)
        print(json.dumps(report, indent=2))
        return 1 if report["errors"] else 0
    if args.cmd == "power":
        print(json.dumps(power_tables(), indent=2))
        return 0
    if args.cmd == "analyze":
        _write_new(args.out, analyze(load_items(args.items), args.alternative))
        return 0
    print(json.dumps(overlap(args.holdout, args.dev), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
