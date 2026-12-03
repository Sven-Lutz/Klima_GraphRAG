"""Build a private, source-linked annotation queue; never assert answerability or ground truth."""

import hashlib
import json
import re
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from research.bavaria.federation import source_connection
from research.bavaria.workspace.core import write_guard
from research.product_evaluation.catalog import TOPICS

from .protocol import digest


def build(workspace, output, count=96):
    output = Path(output)
    if output.exists() or not 1 <= count <= 120:
        raise ValueError("Fresh output and bounded candidate count required")
    write_guard(output, 16 * 1024**2)
    seeds = defaultdict(list)
    with closing(source_connection(workspace.db, workspace.source_databases)) as conn:
        places = defaultdict(set)
        for row in conn.execute("SELECT sha256,ags FROM associations"):
            places[row["sha256"]].add(row["ags"])
        for row in conn.execute(
            "SELECT unit_id,sha256,text,ordinal FROM units ORDER BY sha256,ordinal"
        ):
            text = row["text"]
            if len(text) < 100 or re.search("cookie|datenschutzerklärung", text, re.I):
                continue
            topic = next((name for name, pattern in TOPICS if re.search(pattern, text, re.I)), None)
            if not topic:
                continue
            for ags in sorted(places[row["sha256"]]):
                if len(seeds[ags]) < 4 and all(
                    x["source_sha256"] != row["sha256"] for x in seeds[ags]
                ):
                    seeds[ags].append(
                        dict(
                            unit_id=row["unit_id"],
                            source_sha256=row["sha256"],
                            ordinal=row["ordinal"],
                            quote=text[:1800],
                            topic=topic,
                            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                        )
                    )
    tasks = []
    types = [
        "fact",
        "actor",
        "numeric",
        "temporal",
        "multi_document",
        "comparison",
        "conflict_search",
        "insufficient_evidence_probe",
    ]
    # Hash order avoids selecting alphabetically prominent places or graph-covered cases only.
    ordered = sorted(seeds, key=lambda ags: digest([workspace.snapshot_id, ags]))
    for i, ags in enumerate(ordered[:count]):
        name = workspace.municipalities[ags]["name"]
        evidence = seeds[ags]
        topic = evidence[0]["topic"]
        kind = types[i % len(types)]
        questions = {
            "fact": f"Welche konkreten Vorhaben zu {topic} dokumentiert {name}?",
            "actor": (
                f"Welche Akteure sind in {name} für die dokumentierten Vorhaben zu "
                f"{topic} zuständig?"
            ),
            "numeric": (
                f"Welche Kennzahlen mit Einheit und Bezugsjahr sind zu {topic} in {name} belegt?"
            ),
            "temporal": f"Welche zeitlichen Veränderungen zu {topic} sind in {name} dokumentiert?",
            "multi_document": (
                f"Welche Aussagen zu {topic} in {name} lassen sich aus mehreren "
                f"Originalen gemeinsam belegen?"
            ),
            "comparison": (
                f"Wie unterscheiden sich die dokumentierten Vorhaben zu {topic} in "
                f"{name} und {{other}}?"
            ),
            "conflict_search": (
                f"Gibt es widersprüchliche Angaben zu {topic} in {name}? Nenne nur "
                f"belegte Konflikte."
            ),
            "insufficient_evidence_probe": (
                f"Welche gemessene kausale Wirkung der Vorhaben zu {topic} in "
                f"{name} ist nachgewiesen?"
            ),
        }
        scopes = [ags]
        if kind == "comparison":
            other = ordered[(i + 1) % len(ordered)]
            if other == ags:
                continue
            scopes.append(other)
            evidence = [*evidence, *seeds[other]]
            questions[kind] = questions[kind].replace(
                "{other}", workspace.municipalities[other]["name"]
            )
        question = questions[kind]
        tasks.append(
            dict(
                task_id="V3Q-" + digest([question, workspace.snapshot_id])[:20],
                question=question,
                municipality_ids=scopes,
                question_type=kind,
                snapshot=workspace.snapshot_id,
                annotation_status="ANNOTATION_CANDIDATE",
                exposure="DEVELOPMENT_EXPOSED_NEW_SOURCE_SEEDED_NOT_HELD_OUT",
                cluster_source_versions=sorted({e["source_sha256"] for e in evidence}),
                evidence_candidates=evidence,
                reference_answer=None,
                qrels=None,
                answerability="NOT_JUDGED",
                suitable_methods="ALL_NATIVE_ARMS_NO_WINNER_ASSIGNED",
                expected_format="Prose or typed table, per-claim citations; explicit gaps",
                evidence_requirement=(
                    "Multiple compatible originals required"
                    if kind in {"comparison", "multi_document", "temporal", "conflict_search"}
                    else "Original passage with correct actor/place/time/unit"
                ),
                suitability="HUMAN_SCREENING_REQUIRED",
            )
        )
    payload = dict(
        schema="v3-evaluation-benchmark-v1",
        snapshot=workspace.snapshot_id,
        tasks=tasks,
        tasks_sha256=digest(tasks),
        requested=count,
        human_gold=False,
        rights="PRIVATE_LOCAL_RESEARCH_NO_REDISTRIBUTION",
        annotation_status="ANNOTATION_CANDIDATES_NOT_GROUND_TRUTH",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload


def graph_diagnostic(workspace, output, count=4):
    """Separate graph-seeded software probe; deliberately not a neutral quality benchmark."""
    output = Path(output)
    if output.exists():
        raise ValueError("Fresh diagnostic benchmark required")
    write_guard(output, 1024**2)
    tasks, seen = [], set()
    for relation in sorted(workspace.relation_rows, key=lambda r: r["relation_id"]):
        if relation["predicate"] != "COMMISSIONED_FOR":
            continue
        record = relation["record"]
        evidence = workspace.evidence_rows[relation["evidence_id"]]
        scope = record.get("claim_scope_ags") or []
        if len(scope) != 1 or evidence["source_sha256"] in seen:
            continue
        seen.add(evidence["source_sha256"])
        ags = scope[0]
        project = workspace.entities[relation["object_id"]]["label"]
        name = workspace.municipalities[ags]["name"]
        question = f"Wer wurde für {project} in {name} beauftragt?"
        tasks.append(
            dict(
                task_id="V3GCTX-" + digest(question)[:20],
                question=question,
                municipality_ids=[ags],
                question_type="actor_graph_diagnostic",
                snapshot=workspace.snapshot_id,
                annotation_status="ANNOTATION_CANDIDATE",
                exposure="GRAPH_SEEDED_DEVELOPMENT_DIAGNOSTIC_NOT_NEUTRAL_BENCHMARK",
                cluster_source_versions=[evidence["source_sha256"]],
                evidence_candidates=[
                    dict(
                        unit_id=evidence["unit_id"],
                        source_sha256=evidence["source_sha256"],
                        quote=record["quote"],
                    )
                ],
                reference_answer=None,
                qrels=None,
                answerability="NOT_JUDGED",
                suitable_methods="SOFTWARE_GRAPH_CONTEXT_PROBE_ONLY",
                expected_format="Prose with exact original citation",
                evidence_requirement="Documented commissioned actor; roles not affiliation",
                suitability="DIAGNOSTIC_ONLY_HUMAN_SCREENING_REQUIRED",
            )
        )
        if len(tasks) == count:
            break
    payload = dict(
        schema="v3-evaluation-benchmark-v1",
        snapshot=workspace.snapshot_id,
        tasks=tasks,
        tasks_sha256=digest(tasks),
        human_gold=False,
        annotation_status="GRAPH_SEEDED_SOFTWARE_DIAGNOSTIC_NOT_QUALITY_SAMPLE",
        rights="PRIVATE_LOCAL_RESEARCH_NO_REDISTRIBUTION",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return payload
