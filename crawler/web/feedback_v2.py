"""Typed, provenance-bound user feedback (PRD R10). Feedback never changes corpus or gold.

Every record binds the turn's snapshot, retrieval method, model and answer type at the time of
feedback. Triage assigns a cause class; nothing here writes to ledgers, graphs or labels.
"""

from __future__ import annotations

import json
import secrets
import time
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

SCHEMA = "klima-feedback-v2"
Category = Literal[
    "CORRECT",
    "WRONG",
    "MISSING_INFORMATION",
    "WRONG_SOURCE",
    "WRONG_MUNICIPALITY",
    "WRONG_TIME",
    "MISLEADING_VISUALIZATION",
    "UNCLEAR",
    "POOR_CONVERSATION",
    "INSUFFICIENT_ANSWER",
    "TECHNICAL_PROBLEM",
]
Target = Literal["answer", "claim", "source", "visualization", "datapoint"]
Cause = Literal["UNTRIAGED", "CODE", "DATA", "RETRIEVAL", "MODEL", "UX", "NOT_A_DEFECT"]
DDL = """CREATE TABLE IF NOT EXISTS feedback_v2(id TEXT PRIMARY KEY, owner TEXT, chat TEXT,
turn TEXT, at TEXT, record TEXT, triage TEXT DEFAULT 'UNTRIAGED',
review_status TEXT DEFAULT 'UNREVIEWED', triaged_at TEXT)"""


class FeedbackInput(BaseModel):
    category: Category
    target_kind: Target = "answer"
    target_id: str | None = Field(default=None, max_length=200)
    comment: str = Field(default="", max_length=2000)
    proposed_correction: str = Field(default="", max_length=2000)


class TriageInput(BaseModel):
    cause: Cause
    note: str = Field(default="", max_length=2000)


def _target_exists(turn, kind, target_id):
    if kind == "answer":
        return True
    if not target_id:
        return False
    if kind == "claim":
        return any(c.get("claim_id") == target_id for c in turn.get("claims", []))
    if kind == "source":
        return any(
            e.get("evidence_id") == target_id
            for c in turn.get("claims", [])
            for e in c.get("evidence", [])
        )
    if kind in ("visualization", "datapoint"):
        spec = turn.get("visualization_spec") or {}
        if kind == "visualization":
            return spec.get("source_turn_id") == target_id or turn["turn_id"] == target_id
        return any(r.get("ags") == target_id for r in spec.get("rows", []))
    return False


def attach(app, store, actor, now):
    with store.conn() as c:
        c.execute(DDL)

    @app.post("/api/chat/conversations/{cid}/feedback-v2/{tid}")
    def give(cid: str, tid: str, data: FeedbackInput, request: Request):
        owner = actor(request)
        turn = next((t for t in store.turns(owner, cid) if t["turn_id"] == tid), None)
        if turn is None:
            raise HTTPException(404, "Turn unavailable")
        if not _target_exists(turn, data.target_kind, data.target_id):
            raise HTTPException(422, "Feedback target is not part of this turn")
        store.budget()
        record = dict(
            schema=SCHEMA,
            **data.model_dump(),
            dataset_snapshot=turn.get("dataset_snapshot"),
            retrieval_method=(turn.get("query_plan") or {}).get("method"),
            model=turn.get("model_version"),
            prompt=turn.get("prompt_version"),
            answer_type=turn.get("answer_type"),
            question=turn.get("question"),
            corpus_effect="NONE_FEEDBACK_IS_NOT_EVIDENCE_OR_GOLD",
        )
        fid = secrets.token_hex(16)
        with store.conn() as c:
            c.execute(
                "INSERT INTO feedback_v2(id,owner,chat,turn,at,record) VALUES(?,?,?,?,?,?)",
                (fid, owner, cid, tid, now(), json.dumps(record, ensure_ascii=False)),
            )
        return {"saved": True, "feedback_id": fid, "human_gold": False, "corpus_effect": "NONE"}

    @app.get("/api/chat/feedback-queue")
    def queue(request: Request, triage: str = ""):
        owner = actor(request)
        with store.conn() as c:
            rows = c.execute(
                "SELECT id,chat,turn,at,record,triage,review_status FROM feedback_v2 "
                "WHERE owner=? AND (?='' OR triage=?) ORDER BY at DESC LIMIT 500",
                (owner, triage, triage),
            ).fetchall()
        return [
            dict(
                id=r[0],
                chat=r[1],
                turn=r[2],
                at=r[3],
                record=json.loads(r[4]),
                triage=r[5],
                review_status=r[6],
            )
            for r in rows
        ]

    @app.post("/api/chat/feedback-queue/{fid}/triage")
    def triage(fid: str, data: TriageInput, request: Request):
        owner = actor(request)
        with store.conn() as c:
            row = c.execute(
                "SELECT record FROM feedback_v2 WHERE id=? AND owner=?", (fid, owner)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Feedback unavailable")
            record = json.loads(row[0])
            record.setdefault("triage_history", []).append(
                dict(cause=data.cause, note=data.note, at=time.time())
            )
            c.execute(
                "UPDATE feedback_v2 SET triage=?, record=?, triaged_at=? WHERE id=?",
                (data.cause, json.dumps(record, ensure_ascii=False), now(), fid),
            )
        return {"triaged": True, "cause": data.cause, "corpus_effect": "NONE"}
