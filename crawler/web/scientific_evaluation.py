"""Read-only bound experiment report and append-only local screening notes; never gold."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from research.conversation_evaluation.protocol import digest


class ScreeningNote(BaseModel):
    task_id: str = Field(max_length=100)
    dataset_sha256: str = Field(max_length=64)
    decision: Literal["pending", "suitable", "revise", "exclude"] = "pending"
    comment: str = Field(default="", max_length=2000)
    origin: Literal["UNVERIFIED_LOCAL_SCREENING", "AUTOMATED_TECHNICAL_TEST"] = (
        "UNVERIFIED_LOCAL_SCREENING"
    )


def load_report(service):
    path = getattr(service, "evaluation_report", None)
    if not path:
        return None
    path = Path(path).resolve(strict=True)
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("Bounded evaluation report required")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != getattr(service, "evaluation_report_sha256", None):
        raise ValueError("Evaluation report checksum mismatch")
    report = json.loads(raw)
    data = report["benchmark"]
    if (
        report["configuration"]["snapshot"] != service.database_snapshot_id
        or data["snapshot"] != service.database_snapshot_id
        or digest(data["tasks"]) != data["tasks_sha256"]
        or digest(data) != report["configuration"]["benchmark_sha256"]
    ):
        raise ValueError("Evaluation benchmark/snapshot mismatch")
    return report


def attach_scientific_evaluation(app, service, store, actor):
    from crawler.web.local_annotations import LocalEvents

    notes = LocalEvents(store.directory / "scientific-notes", store.budget)

    @app.get("/api/chat/scientific-evaluation")
    def report(request: Request):
        owner = actor(request)
        data = load_report(service)
        return dict(
            available=data is not None,
            human_pilot_available=bool(getattr(service, "human_review_report", None)),
            report=data,
            notes=notes.read(owner),
            states=[
                "SOFTWARE_PASS",
                "RETRIEVAL_EVALUATED",
                "ANSWER_QUALITY_EVALUATED",
                "SCIENTIFIC_REVIEW_REQUIRED",
            ],
            explanation="Technische Messung und fachliche Validierung sind getrennt.",
        )

    @app.post("/api/chat/scientific-evaluation/notes")
    def save(data: ScreeningNote, request: Request):
        owner = actor(request)
        report = load_report(service)
        if (
            not report
            or data.dataset_sha256 != report["benchmark"]["tasks_sha256"]
            or data.task_id not in {t["task_id"] for t in report["benchmark"]["tasks"]}
        ):
            raise HTTPException(422, "Exact benchmark task binding required")
        event = {
            **data.model_dump(),
            "human_gold": False,
            "annotation_status": "LOCAL_SINGLE_REVIEW_NOT_INDEPENDENT",
        }
        notes.append(owner, event)
        return event

    @app.get("/api/chat/scientific-evaluation/original/{task_id}/{source_sha}")
    def original(task_id: str, source_sha: str, request: Request):
        from fastapi.responses import Response

        from crawler.web.workbench_runtime import original_for_anchor

        actor(request)
        report = load_report(service)
        task = next(
            (
                t
                for t in (report or {}).get("benchmark", {}).get("tasks", [])
                if t["task_id"] == task_id
            ),
            None,
        )
        if not task or source_sha not in task["cluster_source_versions"]:
            raise HTTPException(404, "Unknown task original")
        body, media, filename = original_for_anchor(service, {"source_sha256": source_sha})
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "X-Original-SHA256": source_sha,
            },
        )
