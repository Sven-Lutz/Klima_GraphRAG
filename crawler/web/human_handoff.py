"""Anonymous isolated review proposals; independent identity and gold stay external gates."""

import threading
from types import SimpleNamespace
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from crawler.web.scientific_evaluation import load_report
from research.conversation_evaluation.protocol import answer_metrics, digest


class HumanProposal(BaseModel):
    task_id: str = Field(max_length=100)
    packet_sha256: str = Field(max_length=64)
    slot: Literal["A", "B"]
    pseudonym: str = Field(min_length=3, max_length=100)
    kind: Literal["draft", "reference", "answer", "answer_draft"]
    origin: Literal["SELF_ATTESTED_HUMAN", "AUTOMATED_TECHNICAL_TEST", "IMPORTED_UNVERIFIED"] = (
        "SELF_ATTESTED_HUMAN"
    )
    imported_from_sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    source_event_sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    inspected: bool = False
    independent: bool = False
    reference_answer: str = Field(default="", max_length=12000)
    answerability: Literal["answerable", "unanswerable", "unknown"] = "unknown"
    aspects: list[str] = Field(default_factory=list, max_length=40)
    citation_requirements: list[str] = Field(default_factory=list, max_length=40)
    requirements_complete: bool = False
    relevant_unit_ids: list[str] = Field(default_factory=list, max_length=100)
    additional_unit_ids: list[str] = Field(default_factory=list, max_length=10)
    uncertainty: str = Field(default="", max_length=2000)
    case_id: str | None = Field(default=None, max_length=64)
    judgments: dict = Field(default_factory=dict)


def report_for(service):
    path = getattr(service, "human_review_report", None)
    if not path:
        return None
    return load_report(
        SimpleNamespace(
            evaluation_report=path,
            evaluation_report_sha256=getattr(service, "human_review_report_sha256", None),
            database_snapshot_id=service.database_snapshot_id,
        )
    )


def cases_for(report, task_id):
    cases = {}
    for row in report.get("cases", []):
        if row["task_id"] == task_id:
            output = row["output"]
            key = digest(output)
            cases[key] = dict(case_id=key, output=output)
    return sorted(cases.values(), key=lambda c: digest([task_id, c["case_id"]]))


def source_metadata(service, benchmark):
    from contextlib import closing

    from research.bavaria.federation import source_connection

    workspace = getattr(service, "workspace", None)
    if not workspace:
        return {}
    getattr(service.retriever, "baseline", service.retriever).check_identity()
    versions = sorted({sha for t in benchmark["tasks"] for sha in t["cluster_source_versions"]})
    if not versions:
        return {}
    with closing(source_connection(workspace.db, workspace.source_databases)) as connection:
        rows = connection.execute(
            "SELECT sha256,ags,url FROM associations WHERE sha256 IN ("
            + ",".join("?" for _ in versions)
            + ")",
            versions,
        ).fetchall()
    result = {}
    for row in rows:
        entry = result.setdefault(
            row["sha256"],
            {
                "urls": [],
                "associated_frame": [],
                "authority": "HUMAN_REVIEW_REQUIRED",
                "qualified_date": None,
            },
        )
        if row["url"] not in entry["urls"]:
            entry["urls"].append(row["url"])
        place = dict(
            ags=row["ags"], name=workspace.municipalities.get(row["ags"], {}).get("name", "UNKNOWN")
        )
        if place not in entry["associated_frame"]:
            entry["associated_frame"].append(place)
    return result


def attach_human_handoff(app, service, store, actor, assets):
    from crawler.web.local_annotations import LocalEvents

    events = LocalEvents(store.directory / "human-proposals", store.budget)

    @app.get("/human-review")
    def page():
        return FileResponse(assets / "human_handoff.html")

    def context(request):
        owner = actor(request)
        report = report_for(service)
        if not report:
            raise HTTPException(404, "No bound human pilot configured")
        history = events.read(owner)
        return owner, report, history

    @app.get("/api/chat/human-review")
    def packet(request: Request):
        _, report, history = context(request)
        return dict(
            benchmark=report["benchmark"],
            packet_sha256=digest(report["benchmark"]),
            events=history,
            source_metadata=source_metadata(service, report["benchmark"]),
            human_gold=False,
            status="SCIENTIFIC_REVIEW_REQUIRED",
        )

    @app.get("/api/chat/human-review/{task_id}/answers")
    def answers(task_id: str, request: Request):
        _, report, history = context(request)
        if not any(e["task_id"] == task_id and e["kind"] == "reference" for e in history):
            raise HTTPException(409, "Submit independent reference proposal before viewing outputs")
        return dict(
            cases=cases_for(report, task_id),
            method_labels_hidden=True,
            limits="Content/style may reveal methods; independent identities not verified",
        )

    submission_lock = threading.Lock()

    @app.post("/api/chat/human-review")
    def save(data: HumanProposal, request: Request):
        with submission_lock:
            return save_locked(data, request)

    def save_locked(data: HumanProposal, request: Request):
        owner, report, history = context(request)
        benchmark = report["benchmark"]
        task = next((t for t in benchmark["tasks"] if t["task_id"] == data.task_id), None)
        if not task or digest(benchmark) != data.packet_sha256:
            raise HTTPException(422, "Exact frozen pilot binding required")
        if history and any(
            e["slot"] != data.slot or e["pseudonym"] != data.pseudonym for e in history
        ):
            raise HTTPException(409, "One reviewer slot/pseudonym per isolated session")
        prior = [e for e in history if e["task_id"] == data.task_id]
        reference = next((e for e in prior if e["kind"] == "reference"), None)
        if data.kind in {"draft", "reference"} and reference:
            raise HTTPException(409, "Submitted first reference is immutable")
        if data.kind != "draft" and data.origin != "AUTOMATED_TECHNICAL_TEST":
            if not data.inspected or not data.independent:
                raise HTTPException(422, "Personal original inspection and independence required")
        allowed_units = {e["unit_id"] for e in task["evidence_candidates"]}
        # Additional source units are allowed, but must be exact manifested anchors in export.
        if set(data.relevant_unit_ids) - allowed_units:
            raise HTTPException(
                422, "Use exact listed unit anchors; additional search is a separate review gate"
            )
        if any(not x.strip() or len(x) > 300 for x in data.aspects + data.citation_requirements):
            raise HTTPException(422, "Bounded explicit aspects and citation requirements required")
        if len(set(data.aspects)) != len(data.aspects) or len(
            set(data.citation_requirements)
        ) != len(data.citation_requirements):
            raise HTTPException(422, "Distinct requirement identities required")
        if (
            data.kind == "reference"
            and data.answerability == "answerable"
            and not data.reference_answer.strip()
        ):
            raise HTTPException(422, "Actual independent reference text required")
        if data.kind in {"answer", "answer_draft"}:
            if not reference:
                raise HTTPException(409, "First reference required")
            case = next(
                (c for c in cases_for(report, data.task_id) if c["case_id"] == data.case_id), None
            )
            if not case or any(
                e["kind"] == "answer" and e["case_id"] == data.case_id for e in prior
            ):
                raise HTTPException(409, "Known, not previously submitted answer required")
            annotation = dict(
                answer_judgments=data.judgments,
                required_aspects=reference["aspects"],
                required_aspects_complete=reference["requirements_complete"],
                required_citation_units=reference["citation_requirements"],
                required_citation_units_complete=reference["requirements_complete"],
            )
            try:
                answer_metrics(
                    case["output"], annotation
                )  # Contract validation, no quality publication.
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(422, "Claim/citation/aspect unit contract mismatch") from exc
        extra = []
        if data.additional_unit_ids:
            from contextlib import closing

            from crawler.web.workbench_runtime import original_for_anchor
            from research.bavaria.federation import source_connection
            from research.bavaria.relational.prepare import read_case

            workspace = service.workspace
            with closing(source_connection(workspace.db, workspace.source_databases)) as conn:
                for unit in data.additional_unit_ids:
                    row = conn.execute(
                        "SELECT unit_id,sha256,text FROM units WHERE unit_id=?", (unit,)
                    ).fetchone()
                    if not row or len(unit) > 300:
                        raise HTTPException(422, "Known exact additional source unit required")
                    original_for_anchor(service, {"source_sha256": row["sha256"]})
                    checked = read_case(conn, row["unit_id"], row["text"][:1200])
                    extra.append(
                        dict(
                            unit_id=checked["unit_id"],
                            source_sha256=checked["source_sha256"],
                            quote=checked["text"],
                        )
                    )
        event = {
            **data.model_dump(),
            "additional_evidence": extra,
            "version": len(prior) + 1,
            "previous_event_sha256": history[-1]["event_sha256"] if history else None,
            "human_gold": False,
            "identity_status": "SELF_ATTESTED_NOT_INDEPENDENTLY_VERIFIED",
            "quality_status": "SCIENTIFIC_REVIEW_REQUIRED",
        }
        event["event_sha256"] = digest(event)
        events.append(owner, event)
        return event

    @app.get("/api/chat/human-review/export")
    def export(request: Request):
        _, report, history = context(request)
        payload = dict(
            schema="v3-human-review-proposals-v1",
            benchmark=report["benchmark"],
            source_metadata=source_metadata(service, report["benchmark"]),
            reviewed_outputs={
                c["case_id"]: c["output"]
                for task_id in {e["task_id"] for e in history}
                for c in cases_for(report, task_id)
                if any(e.get("case_id") == c["case_id"] for e in history)
            },
            packet_sha256=digest(report["benchmark"]),
            snapshot=report["benchmark"]["snapshot"],
            events=history,
            human_gold=False,
            status="SCIENTIFIC_REVIEW_REQUIRED",
            independent_review_protocol="Required before any gold/reference admission",
        )
        payload["content_sha256"] = digest(payload)
        return payload

    @app.get("/api/chat/human-review/{task_id}/original/{sha}")
    def original(task_id: str, sha: str, request: Request):
        from crawler.web.workbench_runtime import original_for_anchor

        _, report, history = context(request)
        task = next((t for t in report["benchmark"]["tasks"] if t["task_id"] == task_id), None)
        extra_sources = {
            e["source_sha256"]
            for event in history
            if event["task_id"] == task_id
            for e in event.get("additional_evidence", [])
        }
        if not task or sha not in set(task["cluster_source_versions"]) | extra_sources:
            raise HTTPException(404, "Unknown pilot original")
        body, media, filename = original_for_anchor(service, {"source_sha256": sha})
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "X-Original-SHA256": sha,
            },
        )
