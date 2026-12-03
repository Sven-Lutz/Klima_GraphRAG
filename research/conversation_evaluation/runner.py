"""Owner-local native experiments with randomized order and explicit missing labels."""

import argparse
import json
import random
import resource
import secrets
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from crawler.core.retrieval import RetrievalMode
from crawler.web.conversation import TurnInput, create_conversation_app
from crawler.web.conversation_provider import load_generation
from crawler.web.workbench_runtime import create_local_workbench_service
from research.bavaria.workspace.core import write_guard

from .benchmark import build, graph_diagnostic
from .protocol import ANSWER_METRIC_CONTRACT, digest, references_from_export, score, summarize
from .resources import MemorySampler
from .retention import release_temporary_store

ARMS = ["lexical", "semantic", "hybrid", "graph", "sql", "graphrag", "graphrag_no_context"]


class TimedProvider:
    def __init__(self, delegate):
        self.delegate = delegate
        self.compact_evidence_labels = delegate.compact_evidence_labels
        self.seconds = None

    def generate(self, request):
        start = time.perf_counter()
        try:
            return self.delegate.generate(request)
        finally:
            self.seconds = time.perf_counter() - start


def run(
    config, answer_config, benchmark, output, *, limit=8, repeats=2, seed=42017, references=None
):
    output = Path(output)
    if output.exists() or not 1 <= limit <= 120 or not 1 <= repeats <= 5:
        raise ValueError("Fresh output, <=120 tasks, 1..5 repeats required")
    write_guard(output, 128 * 1024**2)
    dataset = json.loads(Path(benchmark).read_text())
    if digest(dataset["tasks"]) != dataset["tasks_sha256"]:
        raise ValueError("Benchmark task hash mismatch")
    service = create_local_workbench_service(config)
    if service.database_snapshot_id != dataset["snapshot"]:
        raise ValueError("Benchmark/index snapshot mismatch")
    references = references_from_export(references, dataset["tasks"]) if references else {}
    generation = load_generation(answer_config)
    timed = TimedProvider(generation["provider"])
    generation = {**generation, "provider": timed}
    output.mkdir(parents=True)
    app = create_conversation_app(
        service=service, directory=output / "sessions", generation=generation
    )
    engine, store = app.state.chat_engine, app.state.chat_store
    temporary_capability = secrets.token_hex(24)
    (output / "sessions/.ephemeral-harness.json").write_text(
        json.dumps({"capability": temporary_capability, "use": "IN_PROCESS_HARNESS_ONLY"})
    )
    tasks = dataset["tasks"][:limit]
    configuration = dict(
        schema="v3-scientific-run-v1",
        answer_metric_contract=ANSWER_METRIC_CONTRACT,
        seed=seed,
        repeats=repeats,
        task_ids=[t["task_id"] for t in tasks],
        benchmark_sha256=digest(dataset),
        reference_binding=digest(references),
        snapshot=dataset["snapshot"],
        concurrency=1,
        top_k=8,
        model=generation["metadata"],
        arms=ARMS,
        code_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        runner_sha256=digest(Path(__file__).read_text()),
        budget=dict(max_tokens=256, temperature=0, seed=42, evidence_characters=24000),
        experiment="NATIVE_SYSTEMS_PLUS_PAIRED_GRAPH_CONTEXT_ABLATION",
        warmup="NO_EXCLUDED_WARMUP; FIRST_REPEAT_INCLUDES_COLD_LOAD",
        no_retrieval_baseline="NOT_RUN: separate ungrounded protocol required",
    )
    (output / "configuration.json").write_text(json.dumps(configuration, indent=2) + "\n")
    configuration["implementation_binding"] = {
        str(p): digest(p.read_text())
        for p in [
            *Path("crawler/web").glob("*.py"),
            Path("crawler/core/retrieval.py"),
            Path("crawler/core/answer_generation.py"),
            *Path("research/conversation_evaluation").glob("*.py"),
        ]
    }
    (output / "configuration.json").write_text(json.dumps(configuration, indent=2) + "\n")
    rows, rng = [], random.Random(seed)
    measured_start = time.perf_counter()
    original_execute = service.execute
    retrieval_seconds = None
    retrieval_core_seconds = None
    original_retrieve = service.retriever.retrieve

    def measured_retrieve(request):
        nonlocal retrieval_core_seconds
        start = time.perf_counter()
        try:
            return original_retrieve(request)
        finally:
            retrieval_core_seconds = time.perf_counter() - start

    service.retriever.retrieve = measured_retrieve

    def measured_execute(options):
        nonlocal retrieval_seconds
        start = time.perf_counter()
        try:
            return original_execute(options)
        finally:
            retrieval_seconds = time.perf_counter() - start

    service.execute = measured_execute
    sampler = MemorySampler().start()
    try:
        with TestClient(app) as client:
            session = client.get("/api/chat/session").json()
            client.headers["X-CSRF-Token"] = session["csrf"]
            owner = store.session(client.cookies.get("klima_chat"))["owner"]
            for repeat in range(repeats):
                for task in tasks:
                    order = rng.sample(ARMS, len(ARMS))
                    for position, arm in enumerate(order):
                        write_guard(output, 1024**2)
                        service.retriever.baseline.check_identity()
                        if service.database_snapshot_id != dataset["snapshot"]:
                            raise ValueError("Snapshot changed; experiment invalid")
                        timed.seconds, retrieval_seconds, retrieval_core_seconds = None, None, None
                        cid = client.post("/api/chat/conversations").json()["id"]
                        start, cpu = time.perf_counter(), time.process_time()
                        try:
                            turn = engine.answer(
                                owner,
                                cid,
                                TurnInput(
                                    question=task["question"],
                                    municipality_ids=task["municipality_ids"],
                                    mode=RetrievalMode(
                                        "graphrag" if arm == "graphrag_no_context" else arm
                                    ),
                                    graph_context_enabled=arm != "graphrag_no_context",
                                ),
                            )
                            status = "ERROR" if turn["answer_status"] == "ERROR" else "COMPLETED"
                        except Exception as exc:
                            turn, status = (
                                {"answer_status": "ERROR", "failure_class": type(exc).__name__},
                                "ERROR",
                            )
                        elapsed = time.perf_counter() - start
                        items = (
                            (turn.get("trace") or {}).get("retrieval_result", {}).get("items", [])
                        )
                        ranked = list(
                            dict.fromkeys(i.get("source_id") or i["evidence_id"] for i in items)
                        )
                        normalized = dict(
                            ranked_ids=ranked,
                            claims=turn.get("claims", []),
                            answer=turn.get("answer"),
                            answer_status=turn["answer_status"],
                            snapshot_id=dataset["snapshot"],
                            query_sha256=digest(task["question"]),
                        )
                        row = dict(
                            task_id=task["task_id"],
                            question_type=task["question_type"],
                            cluster_source_versions=task["cluster_source_versions"],
                            arm=arm,
                            repeat=repeat,
                            order_position=position,
                            status=status,
                            seconds=elapsed,
                            retrieval_service_seconds=retrieval_seconds,
                            retrieval_core_seconds=retrieval_core_seconds,
                            provider_roundtrip_seconds=timed.seconds,
                            cpu_process_seconds=time.process_time() - cpu,
                            process_lifetime_peak_rss_bytes=resource.getrusage(
                                resource.RUSAGE_SELF
                            ).ru_maxrss
                            * (1 if sys.platform == "darwin" else 1024),
                            memory_scope="HARNESS_PROCESS_LIFETIME_HIGH_WATER_EXCLUDES_OLLAMA",
                            output=normalized,
                            turn=turn,
                            output_sha256=digest(normalized),
                            metrics=score(
                                task,
                                normalized,
                                references.get(task["task_id"]) if status != "ERROR" else None,
                            ),
                        )
                        rows.append(row)
                        with (output / "results.jsonl").open("a") as stream:
                            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                        client.delete(f"/api/chat/conversations/{cid}").raise_for_status()
    finally:
        memory = sampler.finish()
        raw_memory = json.dumps(memory, indent=2) + "\n"
        try:
            write_guard(output / "memory.json", len(raw_memory.encode()))
        except RuntimeError:
            pass  # Reserve failure must not be bypassed to write a final receipt.
        else:
            (output / "memory.json").write_text(raw_memory)
    if any(
        digest(Path(p).read_text()) != h for p, h in configuration["implementation_binding"].items()
    ):
        raise ValueError("Implementation changed; partial results retained, no summary released")
    wall = time.perf_counter() - measured_start
    paired = []
    for task in tasks:
        for repeat in range(repeats):
            pair = {
                r["arm"]: r
                for r in rows
                if r["task_id"] == task["task_id"]
                and r["repeat"] == repeat
                and r["arm"] in {"graphrag", "graphrag_no_context"}
            }
            a, b = pair["graphrag"], pair["graphrag_no_context"]
            paired.append(
                dict(
                    task_id=task["task_id"],
                    repeat=repeat,
                    ranked_units_identical=a["output"]["ranked_ids"] == b["output"]["ranked_ids"],
                    graph_context_actually_used=bool(
                        a["turn"].get("generation_receipt", {}).get("graph_context")
                    ),
                    quality_effect="NOT_EVALUATED",
                )
            )
    report = dict(
        schema="v3-scientific-summary-v1",
        configuration=configuration,
        benchmark=dataset,
        memory=memory,
        paired_graph_context_audit=paired,
        aggregates=summarize(rows),
        cases=[
            {
                k: r[k]
                for k in [
                    "task_id",
                    "arm",
                    "repeat",
                    "status",
                    "seconds",
                    "retrieval_service_seconds",
                    "provider_roundtrip_seconds",
                    "output",
                    "metrics",
                ]
            }
            for r in rows
        ],
        attempts=len(rows),
        errors=sum(r["status"] == "ERROR" for r in rows),
        wall_seconds=wall,
        throughput_attempts_per_second=len(rows) / wall,
        temporary_store_retention="PRESERVED_UNTIL_BOUND_SUMMARY_WRITTEN",
        quality_status="SCIENTIFIC_REVIEW_REQUIRED",
        quality_vs_latency="NOT_EVALUATED_WITHOUT_INDEPENDENT_LABELS",
        results_sha256=digest((output / "results.jsonl").read_text()),
        confidence_intervals="NOT_COMPUTED: no quality labels; dependent timing sample",
        memory_limit="Process RSS excludes Ollama/Metal; not total system memory",
    )
    raw_report = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    write_guard(output / "summary.json", len(raw_report.encode()))
    (output / "summary.json").write_text(raw_report)
    report["temporary_store_retention"] = release_temporary_store(output, temporary_capability)
    raw_report = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    write_guard(output / "summary.json", len(raw_report.encode()))
    (output / "summary.json").write_text(raw_report)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--build-benchmark", action="store_true")
    parser.add_argument("--graph-diagnostic", action="store_true")
    parser.add_argument("--answer-config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--references", type=Path)
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    if args.build_benchmark:
        from scripts.research.v3_pipeline import open_workspace

        config = json.loads(args.config.read_text())
        builder = graph_diagnostic if args.graph_diagnostic else build
        result = builder(open_workspace(config["workspace"]), args.benchmark)
        print(
            json.dumps({"candidates": len(result["tasks"]), "status": result["annotation_status"]})
        )
    else:
        if not args.answer_config or not args.output:
            parser.error("--answer-config and --output required for execution")
        result = run(
            args.config,
            args.answer_config,
            args.benchmark,
            args.output,
            limit=args.limit,
            repeats=args.repeats,
            references=json.loads(args.references.read_text()) if args.references else None,
        )
        print(
            json.dumps(
                {k: result[k] for k in ["attempts", "errors", "wall_seconds", "quality_status"]}
            )
        )


if __name__ == "__main__":
    main()
