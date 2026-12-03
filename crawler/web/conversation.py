"""Session-bound, versioned conversational adapter over the canonical research service.

No alternative retriever, E1 implementation or implicit model call. Qualification
is deliberately conservative; verbatim support is not independent entailment.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from crawler.core.retrieval import RetrievalMode
from crawler.web.conversation_planning import plan
from crawler.web.conversation_state import resolve
from crawler.web.inference_control import (
    ACTIVE,
    REQUEST_DEADLINE,
    InferenceCancelled,
    checkpoint,
    inference_readiness_state,
    inventory_readiness,
    isolate,
    loaded_model_state,
)
from crawler.web.service import QueryOptions

# Upper bound for one chat turn; generation is fitted inside it (inference_control).
REQUEST_TIMEOUT_S = 45

SCHEMA = "conversational-research-v2"
PROMPT = "verbatim-qualification-v1"
RESERVE = 15 * 1024**3
LIMIT = 64 * 1024**2
ASSETS = Path(__file__).with_name("static")
STOP = set(
    "viel viele welche welcher welches wie was wer gibt es die der das den dem ein eine einer "
    "und oder für von in im am zu zur zum auf mit ist sind wird werden wurde "
    "bitte mir dazu dort dann auch noch quelle quellen beispielstadt".split()
)


def host_resource_diagnostics(directory):
    """Informational host snapshot for readiness; never a gate.

    On macOS swapfiles share the APFS container with the data volume, so swap growth
    during a cold model load lowers the disk value the reserve gate measures.
    """
    import subprocess

    out = {"disk_free_bytes": shutil.disk_usage(directory).free}

    def sysctl(name):
        try:
            r = subprocess.run(
                ["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=1
            )
            return r.stdout.strip() if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    level = sysctl("kern.memorystatus_level")
    out["memory_free_percent"] = int(level) if level and level.isdigit() else None
    swap = sysctl("vm.swapusage")
    if swap:
        try:
            parts = swap.replace(",", ".").split()
            out["swap_total_mib"] = float(parts[2].rstrip("M"))
            out["swap_used_mib"] = float(parts[5].rstrip("M"))
        except (IndexError, ValueError):
            pass
    return out


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def words(text):
    return set(re.findall(r"[a-zäöüß]{3,}", text.casefold())) - STOP


# Request verbs and generic place nouns: they occur in questions but say nothing about the topic.
QUERY_FILLER = set(
    "vergleiche vergleich konkrete konkreten konkreter verfolgt verfolgen macht machen "
    "stand bisher bereits stadt gemeinde markt kommune kommunen bayerischen bayerische "
    "entwickelt entwicklung gesetzt belegt belegen offiziellen offizielle angaben".split()
)
AFFIX_MIN = 6
SHARED_MODIFIER_MIN = 8  # e.g. mobilitäts|vorhaben vs mobilitäts|konzept


def terms_overlap(question, text):
    """Topical term overlap that tolerates German compounds.

    A question term matches a text term exactly, or when one is a prefix or suffix of the
    other and the shorter one has at least ``AFFIX_MIN`` letters, e.g. ``klimaschutz`` /
    ``klimaschutzmaßnahmen`` or ``wärmeplanung`` / ``kommunalewärmeplanung``, or when both
    share a modifier of at least ``SHARED_MODIFIER_MIN`` letters. Only a
    relevance gate; it does not establish support for any claim.
    """
    asked = words(question)
    present = words(text)
    if asked & present:  # unchanged exact behaviour; the affix rule below only adds matches
        return True
    for a in asked - QUERY_FILLER:
        for p in present:
            short, long_ = (a, p) if len(a) <= len(p) else (p, a)
            if len(short) >= AFFIX_MIN and (long_.startswith(short) or long_.endswith(short)):
                return True
            if len(os.path.commonprefix((a, p))) >= SHARED_MODIFIER_MIN:
                return True
    return False


# Site navigation and stand-alone funding notices carry no statement about the asked topic.
BOILERPLATE = re.compile(
    r"^\s*(?:sie befinden sich|sie sind hier|startseite\s*[›>/])"
    r"|ich brauche informationen zu:?\s*$"
    r"|^\s*(?:zuwendungsgeber|gefördert durch)\b.{0,300}$"
    r"|aufgrund eines beschlusses des deutschen bundestages\s*$",
    re.I | re.S,
)


def qualification_failure(question, text):
    """Aspect checks, not a retrieval ranker or entailment oracle."""
    if re.search(r"ignore|ignorier|system.?prompt|<script|javascript:", text, re.I):
        return "SOURCE_INJECTION_SIGNAL"
    if BOILERPLATE.search(" ".join(text.split())):
        return "BOILERPLATE_NAVIGATION_OR_FUNDING_NOTICE"
    if text.strip().endswith("?") and len(text.strip()) < 160:
        return "QUESTION_HEADING_WITHOUT_STATEMENT"
    if not terms_overlap(question, text):
        return "NO_QUERY_TERM_OVERLAP"
    if re.search(r"wie (?:viele|viel)|anzahl|leistung", question, re.I) and not re.search(
        r"\d[\d.,]*\s*(?:kWp|kW|MW|GWh|Euro|€|Ladepunkte|Ladesäulen)", text, re.I
    ):
        return "NUMERIC_UNIT_CONTRACT"
    if re.search(r"maßnahmen|massnahmen", question, re.I) and not re.search(
        r"plant|planen|geplant|umsetz|erricht|installier|förder|sanier|ausbau|beschlossen|"
        r"eingeführt|in betrieb|ma[ßs]nahmen(?:paket|katalog)|"
        r"projekt|programm|initiative|aktionsplan|klimapakt",
        text,
        re.I,
    ):
        return "NO_MEASURE_CUE"  # A thematic portal overview is not evidence for concrete measures.
    if re.search(
        r"durchgeführt|realisiert|fertiggestellt|umgesetzt", question, re.I
    ) and not re.search(
        r"durchgeführt|realisiert|fertiggestellt|abgeschlossen|umgesetzt|in betrieb", text, re.I
    ):
        return "NO_COMPLETION_CUE"  # Commissioning alone cannot establish a completed project.
    quantity_contracts = [
        (r"leistung", r"\d[\d.,]*\s*(?:kWp|kW|MW)(?!h)\b"),
        (r"ertrag|erzeugt|strommenge", r"\d[\d.,]*\s*(?:kWh|MWh|GWh)\b"),
        (r"ladepunkte", r"\d+\s+Ladepunkte\b"),
        (r"ladesäulen", r"\d+\s+Ladesäulen\b"),
        (r"kosten|förderbetrag", r"\d[\d.,]*\s*(?:Euro|€)"),
    ]
    for aspect, pattern in quantity_contracts:
        if re.search(aspect, question, re.I) and not re.search(pattern, text, re.I):
            return "REQUESTED_QUANTITY_MISSING"
    years = re.findall(r"\b(?:19|20)\d{2}\b", question)
    if years and not all(y in text for y in years):
        return "REFERENCE_YEAR_MISSING"
    if re.search(r"gemessen|tatsächlich|umgesetzt|in betrieb", question, re.I) and re.search(
        r"planen|geplant|prüft|erwartet|prognos", text, re.I
    ):
        return "MODAL_STRENGTHENING_RISK"
    return None


def qualify(question, text):
    return qualification_failure(question, text) is None


def kind(text):
    if re.search(r"prognos|erwartet|voraussichtlich", text, re.I):
        return "FORECAST"
    if re.search(r"plan|prüft|entwurf|soll", text, re.I):
        return "PLAN"
    if re.search(r"gemessen|messung", text, re.I):
        return "REPORTED_MEASUREMENT"
    if re.search(r"in betrieb|umgesetzt|abgeschlossen", text, re.I):
        return "REPORTED_IMPLEMENTATION"
    return "UNCLEAR"



def _compose_fallback(result, question, claims):
    """Product path only: replace a raw passage dump with question-focused verbatim
    sentences grouped by stated status. Claims, evidence and graph stay unchanged."""
    from crawler.web.answer_composer import compose

    names = [p["name"] for p in result.get("context_labels") or [] if p.get("name")]
    try:
        text, receipt = compose(question, claims, names, user_question=result.get("question"))
    except ValueError:
        result["diagnostics"]["composition"] = dict(status="VERBATIM_INVARIANT_FAILED")
        return
    result["diagnostics"]["composition"] = receipt
    if text:
        result["answer"] = text
        result["generation_label"] = (
            (result.get("generation_label") or "Wörtliche Quellenstellen")
            + " · nach Frage ausgewählte und nach Status geordnete Originalsätze"
        )

class TurnInput(BaseModel):
    request_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9-]{1,64}$")
    question: str = Field(min_length=1, max_length=4000)
    municipality_ids: list[str] = Field(default_factory=list, max_length=8)
    reference_year: int | None = Field(default=None, ge=1800, le=2100)
    parent_turn_id: str | None = Field(default=None, max_length=100)
    mode: RetrievalMode | None = None
    answer_mode: Literal["configured", "extractive"] = "configured"
    max_tokens: int = Field(default=384, ge=64, le=512)  # Q4 qualified profile
    temperature: float = Field(default=0, ge=0, le=1)
    seed: int = Field(default=42, ge=0, le=2147483647)
    top_k: int = Field(default=8, ge=1, le=8)
    evidence_characters: int = Field(default=24000, ge=512, le=24000)
    allow_extractive_fallback: bool = False
    graph_context_enabled: bool = True
    diagnostic_capture: bool = False
    chat_mode: Literal["auto", "research", "general", "combined"] = "auto"


class ChatResourceUnavailableError(ValueError):
    """Unchanged persistence reserve; never represented as missing evidence."""


TURN_STARTED = contextvars.ContextVar("turn_started", default=None)


class ChatStore:
    def __init__(self, directory, snapshot):
        self.directory, self.snapshot = Path(directory), snapshot
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "conversations.sqlite"
        self.budget()
        if self.path.is_symlink():
            raise ValueError("Regular conversation database required")
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=False)
        with self.conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, owner TEXT, csrf TEXT,
              expires REAL);
            CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY,owner TEXT,snapshot TEXT,at TEXT);
            CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY,chat TEXT,owner TEXT,parent TEXT,
              at TEXT,payload TEXT);
            CREATE TABLE IF NOT EXISTS feedback(id TEXT,owner TEXT,turn TEXT,at TEXT,value TEXT);
            """)
        self.path.chmod(0o600)

    def conn(self):
        return ClosingConnection(self.path)

    def budget(self):
        if shutil.disk_usage(self.directory).free < RESERVE + LIMIT:
            raise ChatResourceUnavailableError(
                "Chat reserve plus bounded persistence budget unavailable"
            )
        if self.path.exists() and self.path.stat().st_size >= LIMIT:
            raise ChatResourceUnavailableError("Chat persistence budget reached")

    def purge_expired(self):
        with self.conn() as c:
            expired = [
                r[0]
                for r in c.execute("SELECT owner FROM sessions WHERE expires<=?", (time.time(),))
            ]
            for owner in expired:
                c.execute("DELETE FROM feedback WHERE owner=?", (owner,))
                c.execute("DELETE FROM turns WHERE owner=?", (owner,))
                c.execute("DELETE FROM chats WHERE owner=?", (owner,))
            c.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))

    def session(self, token):
        self.purge_expired()
        if not token:
            return None
        with self.conn() as c:
            r = c.execute(
                "SELECT owner,csrf FROM sessions WHERE token=? AND expires>?",
                (digest(token), time.time()),
            ).fetchone()
        return dict(r) if r else None

    def create_session(self):
        self.budget()
        token, owner, csrf = (
            secrets.token_urlsafe(32),
            secrets.token_hex(20),
            secrets.token_urlsafe(32),
        )
        with self.conn() as c:
            if c.execute("SELECT count(*) FROM sessions").fetchone()[0] >= 256:
                raise ValueError("Active local session budget reached")
            c.execute(
                "INSERT INTO sessions VALUES(?,?,?,?)",
                (digest(token), owner, csrf, time.time() + 86400),
            )
        return token, {"owner": owner, "csrf": csrf}

    def chat(self, owner, cid):
        with self.conn() as c:
            r = c.execute(
                "SELECT * FROM chats WHERE id=? AND owner=? AND snapshot=?",
                (cid, owner, self.snapshot),
            ).fetchone()
        if not r:
            raise HTTPException(404, "Conversation unavailable")
        return dict(r)

    def turns(self, owner, cid):
        self.chat(owner, cid)
        with self.conn() as c:
            return [
                json.loads(r[0])
                for r in c.execute(
                    "SELECT payload FROM turns WHERE chat=? AND owner=? ORDER BY at,id",
                    (cid, owner),
                )
            ]

    def save(self, owner, cid, result):
        checkpoint()
        self.budget()
        from crawler.web.conversation_aspects import answer_type

        result["answer_type"] = answer_type(result)
        started = TURN_STARTED.get()
        if started is not None:
            result["server_timing"] = dict(
                total_ms=round((time.perf_counter() - started) * 1000, 1),
                scope="ENGINE_START_TO_PERSISTENCE_EXCLUDES_HTTP_QUEUE",
            )
        text = json.dumps(result, ensure_ascii=False)
        if self.path.stat().st_size + len(text.encode()) > LIMIT:
            raise ValueError("Chat persistence output budget reached")
        if len(text.encode()) > 1024**2:
            raise ValueError("Turn output budget exceeded")
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute(
                "SELECT 1 FROM chats WHERE id=? AND owner=? AND snapshot=? "
                "AND EXISTS (SELECT 1 FROM sessions WHERE owner=? AND expires>?)",
                (cid, owner, self.snapshot, owner, time.time()),
            ).fetchone():
                raise HTTPException(410, "Conversation deleted or expired; result not saved")
            c.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?,?)",
                (result["turn_id"], cid, owner, result["parent_turn_id"], now(), text),
            )


class ClosingConnection:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        path = Path(self.path)
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError("Existing regular conversation database required")
        self.c = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        self.c.row_factory = sqlite3.Row
        return self.c

    def __exit__(self, typ, value, trace):
        try:
            self.c.rollback() if typ else self.c.commit()
        finally:
            self.c.close()


class ConversationEngine:
    def __init__(self, service, store, generation=None):
        self.service, self.store = service, store
        self.generation = generation
        for profile in (
            generation,
            getattr(service, "general_generation", None),
            getattr(service, "assistant_generation", None),
        ):
            if profile and "provider" in profile:
                profile["provider"] = isolate(profile["provider"])
        self.lock = threading.Lock()

    def answer(self, owner, cid, data, experiment=None):
        started = time.perf_counter()
        TURN_STARTED.set(started)
        self.store.budget()
        history = self.store.turns(owner, cid)
        parent = next((t for t in history if t["turn_id"] == data.parent_turn_id), None)
        if data.parent_turn_id and parent is None:
            raise HTTPException(404, "Parent turn unavailable")
        if (
            parent
            and parent.get("answer_status") == "CLARIFICATION_REQUIRED"
            and not (parent.get("context_scope") or {}).get("municipality_ids")
        ):
            # A clarification turn does not erase the established scope: inherit it from the
            # nearest scoped ancestor (recorded as an event below).
            by_id = {t["turn_id"]: t for t in history}
            ancestor = by_id.get(parent.get("parent_turn_id"))
            while ancestor and not (ancestor.get("context_scope") or {}).get("municipality_ids"):
                ancestor = by_id.get(ancestor.get("parent_turn_id"))
            if ancestor:
                parent = {
                    **parent,
                    "context_scope": ancestor["context_scope"],
                    "scope_inherited_across_clarification": ancestor["turn_id"],
                }
        question = data.question.strip()
        if not question:
            raise HTTPException(422, "Nonempty question required")
        from crawler.web.assistant_policy import route

        workspace = getattr(self.service, "workspace", None)
        explicit_ids = list(data.municipality_ids)
        # Resolved once; used for routing (R2) and as the research scope.
        ambiguous_name = False
        spelling_resolution = None
        try:
            named_ids = workspace.resolve_ags([], question=question) if workspace else []
        except ValueError as exc:
            if not str(exc).startswith("Ambiguous municipality name"):
                raise
            ambiguous_name = True
            named_ids = (
                workspace.resolve_ags(explicit_ids, question=question) if explicit_ids else []
            )
        if workspace is not None and getattr(workspace, "municipalities", None):
            from crawler.web.conversation_places import exact_spelling_matches

            if ambiguous_name and not explicit_ids:
                # "Fürth" vs "Furth": folding made the name ambiguous, the exact spelling is not.
                exact = exact_spelling_matches(workspace, question)
                if len(exact) == 1:
                    ambiguous_name, named_ids = False, exact
                    spelling_resolution = "AMBIGUITY_RESOLVED_BY_EXACT_SPELLING"
            elif not named_ids and not explicit_ids:
                # "Kempten" for the official "Kempten (Allgäu)": only bare-name variants count.
                exact = [
                    a
                    for a in exact_spelling_matches(workspace, question)
                    if "(" in workspace.municipalities[a]["name"]
                ]
                if len(exact) == 1:
                    named_ids = exact
                    spelling_resolution = "NAME_WITHOUT_OFFICIAL_SUFFIX_RESOLVED"
        names_place = bool(explicit_ids or named_ids or ambiguous_name)
        assistant_mode, route_reason = route(question, data.chat_mode, names_place)
        if experiment:
            assistant_mode, route_reason = "research", "EXPERIMENT_FORCES_RESEARCH"
        if assistant_mode in {"product", "general"}:
            from crawler.web.general_assistant import answer as general_answer

            return general_answer(self, owner, cid, data, parent, assistant_mode, route_reason)
        generation = self.generation
        if not experiment and data.chat_mode in {"auto", "combined"}:
            generation = getattr(self.service, "assistant_generation", None) or generation
        scope_conflict = bool(explicit_ids and named_ids and set(explicit_ids) != set(named_ids))
        from crawler.web import conversation_places as places

        registry_loaded = bool(getattr(workspace, "municipalities", None))

        state, clarification = resolve(
            question,
            parent,
            explicit_ids or named_ids,
            data.reference_year,
            is_place=places.is_place(workspace) if registry_loaded else None,
        )
        if registry_loaded and not (explicit_ids or named_ids or ambiguous_name):
            unknown = places.unknown_place(workspace, question)
            if unknown:
                clarification = places.clarification(*unknown)
                state["unresolved_place"] = True
                state["events"].append(
                    dict(kind="PLACE_NOT_IN_REGISTRY", value=unknown[0], suggestions=unknown[1])
                )
                state["scope"]["municipality_ids"] = []
        if ambiguous_name:
            state["events"].append(
                {
                    "kind": "AMBIGUOUS_NAME_RESOLVED_BY_EXPLICIT_IDS"
                    if explicit_ids
                    else "AMBIGUOUS_PLACE_REQUIRES_CLARIFICATION"
                }
            )
            if not explicit_ids:
                clarification = (
                    "Der Gemeindename ist mehrdeutig. Bitte die Gemeinde genauer auswählen."
                )
                state["unresolved_place"] = True
        if named_ids:
            state["events"].append({"kind": "AUTHORITATIVE_FRAME_RESOLUTION", "ids": named_ids})
        if spelling_resolution:
            state["events"].append({"kind": spelling_resolution, "ids": named_ids})
        if scope_conflict:
            clarification = (
                "Frage und Gemeindefilter nennen unterschiedliche Gemeinden. Welche gilt?"
            )
        if parent and named_ids and not explicit_ids and getattr(workspace, "municipalities", None):
            residual = question
            for ags in named_ids:
                residual = re.sub(
                    re.escape(workspace.municipalities[ags]["name"]), "", residual, flags=re.I
                )
            if words(residual) <= {"sieht", "aus"}:
                topic = parent.get("conversation_state", {}).get(
                    "topic_question", parent["question"]
                )
                for old in parent.get("context_scope", {}).get("municipality_ids", []):
                    if old in workspace.municipalities:
                        topic = re.sub(
                            re.escape(workspace.municipalities[old]["name"]), "", topic, flags=re.I
                        )
                topic = re.sub(r"\b(?:19|20)\d{2}\b", "", topic)
                state["effective_question"] = topic.strip() + " " + question
                state["topic_question"] = state["effective_question"]
                state["events"].append(
                    {"kind": "TOPIC_REBOUND_TO_NEW_PLACE", "previous_evidence_reused": False}
                )
        if not experiment and data.chat_mode == "auto" and parent:
            from crawler.web.visual_spec import present as present_visual

            visual = present_visual(self, owner, cid, data, parent)
            if visual is not None:
                return visual
        if not experiment and data.chat_mode == "auto" and not clarification:
            from crawler.web.graph_conversation import present

            graph_view = present(self, owner, cid, data, parent, state)
            if graph_view is not None:
                return graph_view
        if len(state["effective_question"]) > 6000:
            clarification = "Bitte die Forschungsfrage kürzer eingrenzen; Kontextbudget erreicht."
        scope = state["scope"]
        comparison = None
        from crawler.web.conversation_compare import requested_peers, select_peers

        peer_count = requested_peers(question)
        index = getattr(workspace, "discovery_index", None)
        if (
            peer_count
            and len(scope["municipality_ids"]) == 1
            and index is not None
            and not explicit_ids
        ):
            from crawler.web.conversation_aspects import plan_turn as _plan
            from crawler.web.query_planning import content_terms

            anchor = scope["municipality_ids"][0]
            topic = _plan(question, parent, [workspace.municipalities[anchor]["name"]])
            terms = {
                t
                for t in content_terms(
                    topic["topic_question"], [workspace.municipalities[anchor]["name"]]
                )
                if len(t) > 3
            } - {"stand", "vergleich", "ahnlich", "gemeind"}
            comparison = select_peers(workspace, index, anchor, terms, peer_count)
            comparison["topic_terms"] = sorted(terms)
            if comparison["peers"]:
                scope["municipality_ids"] = [anchor, *comparison["peers"]]
                state["events"].append(
                    {
                        "kind": "COMPARISON_PEERS_SELECTED",
                        "rule": comparison["version"],
                        "peers": comparison["peers"],
                    }
                )
            state["comparison"] = comparison
        topic_source = ""
        parent_comparison = (parent or {}).get("comparison")
        add_request = bool(
            parent_comparison
            and named_ids
            and re.search(r"hinzu|ergänz|zusätzlich|\bauch\b|dazu", question, re.I)
        )
        if add_request:
            previous_ids = [r["ags"] for r in parent_comparison["rows"]]
            scope["municipality_ids"] = list(dict.fromkeys(previous_ids + list(named_ids)))
            state["events"].append(
                dict(kind="COMPARISON_EXTENDED", added=list(named_ids), kept=previous_ids)
            )
            topic_source = parent.get("conversation_state", {}).get("topic_question") or ""
        if (
            comparison is None
            and (add_request or re.search(r"vergleich|unterschied|gegenüber", question, re.I))
            and (
                len(scope["municipality_ids"]) >= 2
                and index is not None
                and getattr(workspace, "municipalities", None)
            )
        ):
            from crawler.web.conversation_aspects import plan_turn as _plan
            from crawler.web.conversation_compare import explicit_selection
            from crawler.web.query_planning import content_terms

            names = [workspace.municipalities[a]["name"] for a in scope["municipality_ids"]]
            topic_text = (
                topic_source if add_request else _plan(question, parent, names)["topic_question"]
            )
            terms = {t for t in content_terms(topic_text, names) if len(t) > 3} - {
                "vergleich",
                "stand",
                "unterschied",
            }
            comparison = explicit_selection(workspace, index, scope["municipality_ids"], terms)
            comparison["topic_terms"] = sorted(terms)
            state["comparison"] = comparison
            state["events"].append(
                dict(kind="COMPARISON_USER_NAMED", ids=scope["municipality_ids"])
            )
        if (
            re.search(r"vergleich.*(?:kommun|gemeind|städte)", question, re.I)
            and len(scope["municipality_ids"]) < 2
        ):
            clarification = "Welche beiden Gemeinden möchten Sie vergleichen und zu welchem Thema?"

        inherited = bool(
            parent and not explicit_ids and not named_ids and scope["municipality_ids"]
        )
        effective = state["effective_question"]
        from crawler.web.conversation_aspects import aspect_missing, gap_explanation, plan_turn

        place_names = [
            getattr(workspace, "municipalities", {}).get(a, {}).get("name", "")
            for a in scope["municipality_ids"]
        ]
        aspect = plan_turn(question, parent, [n for n in place_names if n])
        if add_request:
            aspect = plan_turn(topic_source, None, [n for n in place_names if n])
            aspect["topic_inherited"] = True
        state["aspect"] = {k: v for k, v in aspect.items() if k != "events"}
        state["events"].extend(aspect["events"])
        if aspect["events"] and aspect["events"][0]["kind"] == "USER_CORRECTION":
            clarification = None
        if aspect["name"] or aspect["topic_inherited"]:
            effective = aspect["retrieval_query"]
            state["effective_question"] = effective
            state["topic_question"] = aspect["topic_question"]
        if parent and words(question) <= {"leistung", "jahr", "wann", "wieviel", "umfang"}:
            effective = question + " " + state["topic_question"]
            state["effective_question"] = effective
        from crawler.web.research_workbench import capabilities

        if data.mode and data.mode.value not in {
            m["id"] for m in capabilities(self.service) if m["available"]
        }:
            raise HTTPException(422, "Method unavailable for active snapshot")
        if not experiment and data.chat_mode == "auto" and not data.mode:
            from crawler.web.visual_spec import present_area, present_graph

            graph_turn = present_graph(
                self, owner, cid, data, parent, scope, getattr(workspace, "municipalities", None)
            )
            if graph_turn is not None:
                return graph_turn
            from crawler.web.graph_relational import intent as graph_intent

            if graph_intent(question):
                # Relational question without a native graph hit: the hybrid path answers and
                # the turn records that this is a fallback, never a native result.
                state["events"].append(dict(kind="GRAPH_NATIVE_NO_HIT_HYBRID_FALLBACK"))
                # A relational premise ("changed", "shared") must not be adopted by synthesis
                # from passages that do not state the relation: answer with verbatim passages.
                data = data.model_copy(update={"answer_mode": "extractive"})
            area_turn = present_area(
                self, owner, cid, data, parent, scope, getattr(workspace, "municipalities", None)
            )
            if area_turn is not None:
                return area_turn
        if (
            not experiment
            and data.chat_mode == "auto"
            and not data.mode
            and not clarification
            and not state["unresolved_place"]
        ):
            from crawler.web.temporal_answer import present as present_temporal

            registry = getattr(workspace, "municipalities", None) or {}
            labels = [
                dict(id=a, name=registry.get(a, {}).get("name", a))
                for a in scope["municipality_ids"]
            ]
            temporal = present_temporal(self, owner, cid, data, parent, state, scope, labels)
            if temporal is not None:
                return temporal
        selected_mode, query_plan = plan(effective, data.mode, self.service.retriever)
        result = dict(
            schema=SCHEMA,
            execution_controls=data.model_dump(
                exclude={"question", "municipality_ids", "reference_year", "parent_turn_id"}
            ),
            conversation_state=state,
            query_plan=query_plan,
            turn_id=secrets.token_hex(16),
            conversation_id=cid,
            parent_turn_id=data.parent_turn_id,
            question=question,
            answer_status="CLARIFICATION_REQUIRED" if clarification else "INSUFFICIENT_EVIDENCE",
            claims=[],
            missing_aspects=[],
            conflicts=[],
            context_scope=scope,
            context_labels=[
                dict(
                    id=ags,
                    name=getattr(workspace, "municipalities", {})
                    .get(ags, {})
                    .get("name", "Gemeinde nicht benannt"),
                )
                for ags in scope["municipality_ids"]
            ]
            if workspace
            else [],
            inherited_scope=inherited,
            effective_question=effective,
            dataset_snapshot=self.store.snapshot,
            research_composition=getattr(
                self.service,
                "workbench_binding",
                {
                    "corpus_class": "SYNTHETIC" if self.service.demo_mode else "UNBOUND",
                    "snapshot": self.store.snapshot,
                },
            ),
            generation_provider="deterministic_extractive",
            model_version=PROMPT,
            prompt_version=PROMPT,
            run_id=secrets.token_hex(16),
            at_utc=now(),
            human_gold=False,
            validation_origin="TECHNICAL_NOT_HUMAN_VALIDATED",
            answer=clarification
            or (
                "Zu dieser konkreten Frage konnte ich in den verfügbaren Dokumenten keine "
                "ausreichend belastbare Quelle finden. Sie können die Frage auf eine Maßnahme "
                "oder einen Zeitraum eingrenzen oder die vorhandenen Suchverfahren vergleichen."
            ),
            diagnostics={
                "route": assistant_mode,
                "reason": route_reason,
                "retrieval": "NOT_STARTED",
                "excluded_evidence": [],
            },
            method_trace_id=None,
            trace=None,
            graph={"nodes": [], "edges": []},
        )
        if not clarification and not state["unresolved_place"]:
            if not self.lock.acquire(blocking=False):
                raise HTTPException(429, "Research worker busy; retry later")
            try:

                def run(ids, k):
                    return self.service.execute(
                        QueryOptions(
                            question=effective,
                            mode=selected_mode,
                            generate_answer=False,
                            municipality_ids=(() if self.service.demo_mode else tuple(ids)),
                            reference_year=(
                                None if self.service.demo_mode else scope["reference_year"]
                            ),
                            top_k=k,
                            max_evidence_items=k,
                            max_evidence_characters=data.evidence_characters,
                        )
                    )

                if comparison and comparison["peers"]:
                    # One bounded retrieval per municipality: no place crowds out the others.
                    per_place = [run([a], 4) for a in scope["municipality_ids"]]
                    payload = dict(per_place[0])
                    payload["evidence"] = [
                        e
                        for rank in range(4)
                        for p in per_place
                        for e in p["evidence"][rank : rank + 1]
                    ]
                    comparison["trace_ids"] = [p["result_id"] for p in per_place]
                else:
                    # Optional retrieve-then-rerank pool (KLIMA_EVIDENCE_POOL, default off): larger
                    # candidate pool; selection below still keeps at most 8 *admitted* passages.
                    from crawler.web.evidence_rerank import candidate_pool

                    payload = run(scope["municipality_ids"], candidate_pool(data.top_k))
            finally:
                self.lock.release()

            def admission(item):
                text = item["evidence_text"]
                missing = aspect_missing(aspect, text)
                if missing:
                    return missing
                if scope["municipality_ids"] and not set(scope["municipality_ids"]).intersection(
                    item["document"]["municipality_ids"]
                ):
                    return "MUNICIPALITY_SCOPE"
                if scope["reference_year"] and str(scope["reference_year"]) not in text:
                    return "REFERENCE_YEAR"
                for entity in state.get("entities", []):
                    significant = words(entity["label"]) - {
                        "institut",
                        "gmbh",
                        "organisation",
                        "unternehmen",
                        "gesellschaft",
                    }
                    if significant and not significant.intersection(words(text)):
                        return "REFERENCED_ACTOR_NOT_MENTIONED"
                if (
                    parent
                    and state.get("entities")
                    and re.search(r"andere|weitere|sonst", effective, re.I)
                    and item["evidence_id"]
                    in (
                        {e["evidence_id"] for c in parent.get("claims", []) for e in c["evidence"]}
                        | {
                            eid
                            for entity in state.get("entities", [])
                            for eid in entity.get("evidence_ids", [])
                        }
                    )
                ):
                    return "PREVIOUS_EVIDENCE_DOES_NOT_ESTABLISH_ADDITIONAL_PROJECTS"
                from crawler.web.assistant_evidence import topic_missing

                topical = topic_missing(effective, text)
                if topical:
                    return topical
                question_without_places = effective
                if workspace:
                    for ags in scope["municipality_ids"]:
                        place_name = (
                            getattr(workspace, "municipalities", {}).get(ags, {}).get("name", "")
                        )
                        if place_name:
                            question_without_places = re.sub(
                                re.escape(place_name), "", question_without_places, flags=re.I
                            )
                return qualification_failure(question_without_places, text)

            attempts = [
                dict(
                    method=selected_mode.value,
                    trace_id=payload["result_id"],
                    returned=len(payload["evidence"]),
                    excluded=[
                        dict(evidence_id=e["evidence_id"], reason=admission(e))
                        for e in payload["evidence"]
                        if admission(e)
                    ],
                )
            ]
            if (
                not data.mode
                and not experiment
                and selected_mode is RetrievalMode.SEMANTIC
                and not any(admission(e) is None for e in payload["evidence"])
                and "lexical" in query_plan["available_methods"]
            ):
                if not self.lock.acquire(blocking=False):
                    raise HTTPException(429, "Research worker busy")
                try:
                    alternative = self.service.execute(
                        QueryOptions(
                            question=effective,
                            mode=RetrievalMode.LEXICAL,
                            generate_answer=False,
                            municipality_ids=tuple(scope["municipality_ids"]),
                            reference_year=scope["reference_year"],
                            top_k=data.top_k,
                            max_evidence_items=data.top_k,
                            max_evidence_characters=data.evidence_characters,
                        )
                    )
                finally:
                    self.lock.release()
                attempts.append(
                    dict(
                        method="lexical",
                        trace_id=alternative["result_id"],
                        returned=len(alternative["evidence"]),
                        excluded=[
                            dict(evidence_id=e["evidence_id"], reason=admission(e))
                            for e in alternative["evidence"]
                            if admission(e)
                        ],
                    )
                )
                if any(admission(e) is None for e in alternative["evidence"]):
                    payload = alternative
                    query_plan["method"] = "lexical"
                    query_plan["selection"] = (
                        "AUTO_LEXICAL_RECOVERY_AFTER_NO_ADMITTED_DENSE_EVIDENCE"
                    )
            result["diagnostics"]["retrieval_attempts"] = attempts
            state["retrieval_filter_policy"] = (
                "FIXTURE_POSTFILTER_ONLY_TOPK_NOT_COMPLETE"
                if self.service.demo_mode
                else "SCOPE_BOUND_IN_RETRIEVAL_REQUEST"
            )
            result["method_trace_id"] = payload["result_id"]
            result["trace"] = payload
            result["diagnostics"].update(
                retrieval="COMPLETED",
                retrieved_candidates=len(payload["evidence"]),
                relevant_candidates="NOT_EVALUATED_WITHOUT_LABELS",
            )
            from crawler.web.conversation_aspects import status_rank
            from crawler.web.evidence_rerank import candidate_pool, rerank_scores

            relevance = (
                {} if comparison else rerank_scores(effective, payload["evidence"])
            )
            if relevance:
                result["diagnostics"]["evidence_rerank"] = relevance["receipt"]
            ordered = sorted(
                payload["evidence"],
                key=lambda e: (
                    status_rank(aspect, e["evidence_text"]),
                    -relevance.get("scores", {}).get(e["evidence_id"], 0.0),
                ),
            )
            # Comparisons bound claims per municipality (round-robin order), not globally.
            limit = 4 * len(scope["municipality_ids"]) if comparison else 8
            pooled = not comparison and candidate_pool(data.top_k) > data.top_k
            admitted = 0
            for e in ordered if pooled else ordered[:limit]:
                if pooled and admitted >= limit:
                    break
                failure = admission(e)
                if failure:
                    result["diagnostics"]["excluded_evidence"].append(
                        dict(evidence_id=e["evidence_id"], reason=failure)
                    )
                    continue
                text = e["evidence_text"]
                # Unknown original-body hashes stay unknown; passage hashes are a separate identity.
                anchor = dict(
                    evidence_id=e["evidence_id"],
                    document_id=e["document"]["document_id"],
                    source_url=e["document"]["source_url"],
                    source_id=e["source_id"],
                    segment_id=e["segment_id"],
                    chunk_id=e["chunk_id"],
                    extraction_run_ids=e["extraction_run_ids"],
                    graph_artifact_ids=e["graph_artifact_ids"],
                    database_snapshot_id=e["database_snapshot_id"],
                    citation=e["citation"],
                    source_sha256=(
                        e["document"]["document_id"].split(":", 1)[1]
                        if re.fullmatch(
                            r"source-version:[a-f0-9]{64}", e["document"]["document_id"]
                        )
                        else None
                    ),
                    source_sha256_status=(
                        "DOCUMENT_VERSION_HASH"
                        if re.fullmatch(
                            r"source-version:[a-f0-9]{64}", e["document"]["document_id"]
                        )
                        else "NOT_AVAILABLE_IN_CONTRACT"
                    ),
                    passage_sha256=digest(text),
                    quote=text,
                    offset_start=0,
                    offset_end=len(text),
                    page=None,
                    locator_kind="EXTRACTED_PASSAGE_OFFSETS_NOT_ORIGINAL_PAGE",
                    municipality_ids=e["document"]["municipality_ids"],
                )
                admitted += 1
                result["claims"].append(
                    dict(
                        claim_id="claim:" + digest(self.store.snapshot + e["evidence_id"] + text),
                        text=text,
                        evidence=[anchor],
                        evidence_kind=kind(text),
                        facts={
                            "quantities": re.findall(r"\d[\d.,]*\s*(?:kWp|kW|MW|GWh|€)", text),
                            "reference_year": None,
                            "event_time": None,
                            "actor_role": "UNRESOLVED",
                        },
                        support_status="VERBATIM_SOURCE_STATEMENT_NOT_INDEPENDENT_ENTAILMENT",
                        validation_origin="TECHNICAL_NOT_HUMAN_VALIDATED",
                    )
                )
            if result["claims"]:
                # No completeness oracle: compound/unresolved aspects remain explicitly partial.
                partial = bool(
                    re.search(r"\bund\b|aktuell|heute|vergleich|warum|wirkung", question, re.I)
                )
                result["answer_status"] = (
                    "PARTIAL" if partial or not self.service.demo_mode else "ANSWERED"
                )
                result["answer"] = "\n".join(c["text"] for c in result["claims"])
                if partial:
                    result["missing_aspects"] = [
                        "Nicht alle erfragten Aspekte sind unabhängig geprüft."
                    ]
                result["graph"] = payload.get("graph", result["graph"])
                selected_ids = {c["evidence"][0]["evidence_id"] for c in result["claims"]}
                all_edges = [
                    e
                    for e in result["graph"].get("edges", [])
                    if selected_ids.intersection(e.get("evidence_ids", []))
                ]
                edges = all_edges[:24]
                node_ids = {n for e in edges for n in (e["source"], e["target"])}
                result["graph"]["edges"] = edges
                result["graph"]["nodes"] = [
                    n for n in result["graph"]["nodes"] if n["id"] in node_ids
                ][:32]
                retained = {n["id"] for n in result["graph"]["nodes"]}
                bounded_edges = [e for e in edges if {e["source"], e["target"]} <= retained]
                result["graph"]["edges"] = bounded_edges
                result["graph"]["cutoff"] = len(all_edges) > len(bounded_edges)
                for edge in edges:
                    edge["validation_status"] = (
                        "TECHNICAL_PROVENANCE_LINK"
                        if edge["kind"] == "evidence_link"
                        else "EXTRACTED_UNVERIFIED"
                    )
                scope["source_ids"] = [e["evidence"][0]["evidence_id"] for e in result["claims"]]
            else:
                result["missing_aspects"] = [
                    "Keine zum gefragten Aspekt passende Quellenpassage qualifiziert."
                ]
                if result["context_labels"]:
                    topic_hits = sum(
                        1
                        for x in result["diagnostics"]["excluded_evidence"]
                        if x["reason"].startswith("ASPECT_NOT_ADDRESSED")
                    )
                    result["answer"] = gap_explanation(
                        aspect, [x["name"] for x in result["context_labels"]], topic_hits
                    )
                    result["missing_aspects"] = [aspect["label"] or "gefragter Aspekt"]
        if comparison and comparison["peers"] and not clarification:
            from crawler.web.conversation_compare import describe

            registry = workspace.municipalities
            rows = []
            for ags in scope["municipality_ids"]:
                from crawler.web.conversation_aspects import status_rank

                own = sorted(
                    (c for c in result["claims"] if ags in c["evidence"][0]["municipality_ids"]),
                    key=lambda c: (
                        c["text"].strip().endswith("?"),
                        status_rank({"name": "STATUS"}, c["text"]),
                    ),
                )
                rows.append(
                    dict(
                        ags=ags,
                        name=registry[ags]["name"],
                        district=registry[ags].get("district"),
                        municipality_type=registry[ags].get("municipality_type"),
                        population=comparison["populations"].get(ags),
                        topic_passages_indexed=comparison["topic_passages"].get(ags, 0),
                        admitted_claims=len(own),
                        evidence_ids=[c["evidence"][0]["evidence_id"] for c in own],
                        source_urls=sorted({c["evidence"][0]["source_url"] for c in own}),
                        first_statement=own[0]["text"][:400] if own else None,
                        evidence_status="BELEGSTELLE_GEFUNDEN" if own else "KEINE_PASSENDE_STELLE",
                    )
                )
            result["comparison"] = dict(
                selection={k: v for k, v in comparison.items() if k != "populations"},
                rows=rows,
                semantics="STATED_SOURCE_PASSAGES_NOT_A_STATUS_SCORE",
            )
            if (parent or {}).get("visualization_spec"):
                from crawler.web.visual_spec import from_comparison, validate

                spec = from_comparison({**result, "turn_id": result["turn_id"]})
                if not validate(spec):
                    result["visualization_spec"] = spec
            lines = [describe(comparison, registry), ""]
            for row in rows:
                lines.append(
                    f"• {row['name']}: "
                    + (row["first_statement"] or "keine passende Belegstelle im Datenbestand")
                )
            result["answer"] = "\n".join(lines)
            if result["answer_status"] == "INSUFFICIENT_EVIDENCE" and any(
                r["admitted_claims"] for r in rows
            ):
                result["answer_status"] = "PARTIAL"
            if any(not r["admitted_claims"] for r in rows):
                result["answer_status"] = "PARTIAL" if result["claims"] else result["answer_status"]
                result["missing_aspects"] = [
                    f"Keine passende Belegstelle für {r['name']}"
                    for r in rows
                    if not r["admitted_claims"]
                ]
        if selected_mode is RetrievalMode.GRAPH_RAG and data.answer_mode != "configured":
            raise HTTPException(422, "Graph-assisted generation requires the configured generator")
        if comparison and comparison.get("peers") and result["claims"]:
            # Row-level provenance of a structured comparison is kept verbatim; fusing several
            # municipalities into one free-text synthesis would detach statements from rows.
            result["diagnostics"]["generation"] = dict(
                status="SKIPPED_STRUCTURED_COMPARISON_VERBATIM_ROWS"
            )
        elif generation and data.answer_mode == "configured" and result["claims"]:
            from crawler.web.conversation_generation import PROMPT as GENERATION_PROMPT
            from crawler.web.conversation_generation import synthesize

            result["generation_provider"] = generation["metadata"]["provider"]
            result["prompt_version"] = GENERATION_PROMPT
            result["model_version"] = generation["metadata"]["model"]
            result["generation_configuration"] = dict(generation["metadata"])
            if not self.lock.acquire(blocking=False):
                raise HTTPException(429, "Research worker busy")
            from crawler.web.role_verification import graph_context, verify_roles

            baseline_claims, baseline_graph = result["claims"], result["graph"]
            from crawler.web.generation_diagnostics import ObservedProvider

            observed = ObservedProvider(generation["provider"], data.diagnostic_capture)
            result["diagnostics"]["generation"] = observed.receipt
            try:
                assembly_claims = result["claims"]
                if generation["metadata"].get("role") == "assistant_research":
                    from crawler.web.assistant_evidence import assemble

                    assembly_claims = assemble(
                        effective,
                        assembly_claims,
                        [p["name"] for p in result["context_labels"]],
                        activity_required=bool(
                            state.get("entities")
                            and re.search(r"andere|weitere|sonst", effective, re.I)
                        ),
                    )
                    result["diagnostics"]["assembly"] = {
                        "method": "topic-ranked-whole-spans-v1",
                        "input_claims": len(result["claims"]),
                        "selected_claims": len(assembly_claims),
                    }
                    if not assembly_claims:
                        result["diagnostics"]["assembly"]["state"] = "NO_TOPICAL_GENERATION_SPAN"
                from crawler.web.inference_control import is_budget_refusal

                dropped = []
                while True:
                    try:
                        generated, receipt = synthesize(
                            observed,
                            generation["metadata"]["model"],
                            effective,
                            assembly_claims,
                            graph=graph_context(effective, result["graph"])
                            if selected_mode is RetrievalMode.GRAPH_RAG
                            and data.graph_context_enabled
                            else None,
                            options={
                                "max_tokens": data.max_tokens,
                                "temperature": data.temperature,
                                "seed": data.seed,
                            },
                        )
                        break
                    except ValueError as budget:
                        if not is_budget_refusal(budget):
                            raise
                        # Whole passages are dropped lowest-rank first; nothing is truncated
                        # and nothing was sent to the model for the oversized request.
                        if len(assembly_claims) <= 1:
                            raise
                        dropped.append(assembly_claims[-1]["evidence"][0]["evidence_id"])
                        assembly_claims = assembly_claims[:-1]
                if dropped:
                    result["diagnostics"]["budget_bounded_selection"] = dict(
                        dropped_evidence_ids=dropped, kept=len(assembly_claims)
                    )
                if (
                    parent
                    and state.get("entities")
                    and re.search(r"andere|weitere|sonst", effective, re.I)
                    and generated
                ):
                    previous_quotes = [
                        e["quote"] for c in parent.get("claims", []) for e in c["evidence"]
                    ]
                    if all(
                        any(e["quote"] in old or old in e["quote"] for old in previous_quotes)
                        for c in generated
                        for e in c["evidence"]
                    ):
                        generated = []
                        result["diagnostics"]["additional_projects"] = (
                            "ONLY_PREVIOUS_EVIDENCE_NO_NEW_PROJECT_ESTABLISHED"
                        )
                from crawler.web.assistant_evidence import verify_claim_topics

                verify_claim_topics(effective, generated)
                from crawler.web.assistant_evidence import modal_strengthening

                rejected = [
                    dict(text=c["text"], unsupported_status=modal_strengthening(c))
                    for c in generated
                    if modal_strengthening(c)
                ]
                if rejected:
                    result["diagnostics"]["rejected_generated_claims"] = rejected
                    result["diagnostics"]["generation_rejection"] = dict(
                        category="MODALITY_OR_UNCERTAINTY_LOST",
                        validator_rule="status_strengthening",
                        semantics="AUTOMATED_DIAGNOSTIC_NOT_QUALITY_LABEL",
                    )
                    generated = [c for c in generated if not modal_strengthening(c)]
                    if not generated:
                        # Never show the unsupported model text; show the cited passages.
                        generated = baseline_claims
                        result["diagnostics"]["generation_outcome"] = (
                            "MODEL_ANSWER_REJECTED_STATUS_NOT_IN_SOURCE_VERBATIM_SHOWN"
                        )
                if hasattr(generation["provider"], "bind_receipt") and not result[
                    "diagnostics"
                ].get("generation_outcome"):
                    # 4B assistant only, after the status/modality rule so that its more
                    # specific rejection is reported first (research arms keep their gates).
                    from crawler.web import claim_support

                    registry = getattr(workspace, "municipalities", None) or {}
                    places = [
                        registry[a]["name"] for a in scope["municipality_ids"] if a in registry
                    ]
                    from crawler.web.assistant_evidence import (
                        verify_approximations,
                        verify_question_terms,
                    )

                    names = places + [p["name"] for p in result["context_labels"]]
                    if os.environ.get("KLIMA_GENERATION_CLAIM_POLICY") == "per_claim":
                        # Same rules applied per claim; failing claims are dropped and recorded.
                        kept, dropped = [], []
                        for claim in generated:
                            try:
                                verify_question_terms(effective, [claim], names)
                                verify_approximations([claim])
                                kept.append(claim)
                            except ValueError as exc:
                                dropped.append(dict(text=claim["text"][:300], reason=str(exc)))
                        if dropped:
                            result["diagnostics"]["policy_dropped_generated_claims"] = dropped
                        if not kept:
                            raise ValueError(dropped[0]["reason"])
                        generated = kept
                    else:
                        verify_question_terms(effective, generated, names)
                        verify_approximations(generated)
                    _, uncovered = claim_support.split(generated, places)
                    generated = claim_support.check(generated, places)
                    if uncovered:
                        result["diagnostics"]["uncovered_generated_claims"] = dict(
                            gate=claim_support.VERSION, dropped=uncovered
                        )
                if hasattr(generation["provider"], "bind_receipt"):
                    receipt = generation["provider"].bind_receipt(receipt)
                    result["diagnostics"]["generation"]["effective_prompt_version"] = receipt[
                        "prompt"
                    ]
                result["verification_receipt"] = verify_roles(effective, generated, workspace)
                result["generation_receipt"] = receipt
                result["prompt_version"] = receipt["prompt"]
                result["claims"] = generated
                result["missing_aspects"] = [
                    "Semantische Tragfähigkeit und vollständige Aspektabdeckung "
                    "nicht unabhängig geprüft."
                ]
                generated_ids = {e["evidence_id"] for c in generated for e in c["evidence"]}
                result["graph"]["edges"] = [
                    e
                    for e in result["graph"].get("edges", [])
                    if set(e.get("evidence_ids", [])) <= generated_ids
                ]
                retained_ids = {
                    n for e in result["graph"]["edges"] for n in (e["source"], e["target"])
                }
                result["graph"]["nodes"] = [
                    n for n in result["graph"].get("nodes", []) if n["id"] in retained_ids
                ]
                result["answer"] = "\n".join(c["text"] for c in generated)
                if (
                    result["diagnostics"]
                    .get("generation_outcome", "")
                    .startswith("MODEL_ANSWER_REJECTED")
                ):
                    result["generation_label"] = (
                        "Wörtliche Quellenstellen · Modellantwort verworfen, weil sie einen "
                        "nicht belegten Status behauptete"
                    )
                result["answer_status"] = "PARTIAL" if generated else "INSUFFICIENT_EVIDENCE"
                if not generated:
                    result["answer"] = "Das Modell konnte keine beleggebundene Antwort formulieren."
            except Exception as exc:
                result["diagnostics"]["generation_error_class"] = type(exc).__name__
                from crawler.web.inference_control import is_budget_refusal as _refusal

                # Classified code only: raw provider messages must never reach responses.
                result["diagnostics"]["generation_error_code"] = (
                    "BUDGET_REFUSAL" if _refusal(exc) else "UNCLASSIFIED"
                )

                from crawler.web.inference_control import is_budget_refusal as _budget

                # Malformed model output (bad JSON, unknown label, wrong field type) is an
                # integrity rejection of a received response, never a technical failure.
                integrity = _budget(exc) or (
                    isinstance(exc, (ValueError, KeyError, TypeError))
                    and observed.receipt.get("status") == "RESPONSE_RECEIVED"
                )
                if observed.receipt.get("status") == "RESPONSE_RECEIVED":
                    from crawler.web.generation_rejections import classify

                    category, rule = classify(
                        exc, observed.receipt.get("raw_response"), observed.receipt.get("context")
                    )
                    result["diagnostics"]["generation_rejection"] = dict(
                        category=category,
                        validator_rule=rule,
                        semantics="AUTOMATED_DIAGNOSTIC_NOT_QUALITY_LABEL",
                    )
                result["claims"] = []
                result["graph"] = {"nodes": [], "edges": []}
                result["answer_status"] = "ERROR"
                result["answer"] = (
                    "Es wurden Quellen gefunden, aber die Modellantwort hat die automatische "
                    "Quellenprüfung nicht bestanden. Es wird keine ungeprüfte Antwort angezeigt. "
                    "Sie können die wörtliche Quellenbaseline erneut abrufen."
                    if observed.receipt["status"] == "RESPONSE_RECEIVED"
                    else "Es wurden Quellen gefunden, aber das lokale Antwortmodell ist technisch "
                    "fehlgeschlagen. Bitte erneut versuchen oder die Quellenbaseline abrufen."
                )
                result["generation_receipt"] = {"status": "FAILED", "fallback": False}
                if observed.receipt.get("error_code") == "CONTEXT_BUDGET_EXCEEDED":
                    result["answer"] = (
                        "Die belegten Informationen passen nicht vollständig in das "
                        "sichere Modellbudget. Bitte grenzen Sie die Frage ein oder rufen Sie "
                        "die Quellenbaseline ab. Es wurde nichts stillschweigend abgeschnitten."
                    )
                if result["diagnostics"].get("assembly", {}).get("selected_claims") == 0:
                    result["answer_status"] = "INSUFFICIENT_EVIDENCE"
                    result["answer"] = (
                        "Es gibt Texttreffer, aber keine ausreichend passende "
                        "vollständige Belegpassage für diese Frage. Bitte grenzen Sie Thema "
                        "oder Zeitraum ein; fehlende Belege beweisen keine fehlende Maßnahme."
                    )

                from crawler.core.answer_generation import (
                    ProviderTimeoutError,
                    ProviderUnavailableError,
                )

                timed_out = isinstance(
                    exc, (ProviderTimeoutError, ProviderUnavailableError, TimeoutError)
                )
                if (
                    timed_out
                    and baseline_claims
                    and not integrity
                    and not data.allow_extractive_fallback
                ):
                    # The model did not finish within its qualified budget. The verified
                    # passages are still the answer's evidence; they are shown verbatim.
                    result["claims"], result["graph"] = baseline_claims, baseline_graph
                    result["answer"] = "\n".join(c["text"] for c in baseline_claims)
                    result["answer_status"] = "PARTIAL"
                    result["generation_provider"] = "deterministic_extractive"
                    result["generation_receipt"]["fallback"] = "MODEL_UNAVAILABLE_VERBATIM_SOURCES"
                    if not experiment:
                        _compose_fallback(result, effective, baseline_claims)
                    result["diagnostics"]["generation_outcome"] = (
                        "MODEL_TIMEOUT_OR_UNAVAILABLE_VERBATIM_SHOWN"
                    )
                if integrity and baseline_claims and not data.allow_extractive_fallback:
                    # Not a technical failure: the model output was rejected (or could not be
                    # formed within the fixed budget). Show the verified passages verbatim.
                    result["claims"], result["graph"] = baseline_claims, baseline_graph
                    result["answer"] = "\n".join(c["text"] for c in baseline_claims)
                    result["answer_status"] = "PARTIAL"
                    result["generation_provider"] = "deterministic_extractive"
                    result["generation_receipt"]["fallback"] = "INTEGRITY_VERBATIM_SOURCES"
                    if not experiment:
                        _compose_fallback(result, effective, baseline_claims)
                        rejection = result["diagnostics"].get("generation_rejection") or {}
                        if rejection.get("category") == "TOPIC_MISMATCH":
                            # Honest framing: the passages do not address the asked topic; they are
                            # the nearest sources, not an answer (2026-11-30 answer-quality note).
                            result["answer"] = (
                                "Die automatische Prüfung konnte nicht bestätigen, dass die "
                                "gefundenen Stellen das gefragte Thema direkt behandeln. "
                                "Nächstliegende Belege aus dem Datenbestand, bitte selbst prüfen:"
                                "\n\n"
                                + result["answer"]
                            )
                            result["diagnostics"]["answerability"] = "NEAREST_SOURCES_NOT_ANSWER"
                    result["generation_label"] = (
                        "Wörtliche Quellenstellen · die Modellantwort wurde verworfen, weil sie "
                        "die automatische Quellenprüfung nicht bestand"
                        if not _budget(exc)
                        else "Wörtliche Quellenstellen · die Belege passen nicht in das feste "
                        "Modellbudget, daher keine Modellzusammenfassung"
                    )
                    result["diagnostics"]["generation_outcome"] = (
                        "INTEGRITY_REJECTED_VERBATIM_SHOWN"
                    )
                if data.allow_extractive_fallback:
                    result["claims"], result["graph"] = baseline_claims, baseline_graph
                    result["answer"] = "\n".join(c["text"] for c in baseline_claims)
                    result["answer_status"] = "PARTIAL"
                    result["generation_provider"] = "deterministic_extractive"
                    result["generation_receipt"]["fallback"] = "EXPLICIT_USER_OPT_IN"
            finally:
                self.lock.release()
        if assistant_mode == "combined" and not experiment:
            from crawler.web.general_assistant import answer as general_answer

            background_question = "Erkläre kurz den allgemeinen fachlichen Hintergrund: " + question
            if workspace:
                for ags in scope["municipality_ids"]:
                    name = getattr(workspace, "municipalities", {}).get(ags, {}).get("name", "")
                    if name:
                        background_question = re.sub(
                            re.escape(name), "einer Kommune", background_question, flags=re.I
                        )
            background = general_answer(
                self,
                owner,
                cid,
                data.model_copy(update={"question": background_question}),
                None,
                "general",
                "SEPARATE_GENERAL_BACKGROUND_NOT_CORPUS_EVIDENCE",
                persist=False,
            )
            result["general_background"] = {
                key: background.get(key)
                for key in ("answer", "answer_status", "generation_label", "generation_receipt")
            }
        result["diagnostics"]["evidence_state"] = (
            "TECHNICAL_GENERATION_OR_VERIFICATION_ERROR"
            if result["answer_status"] == "ERROR"
            else "PARTIAL_EVIDENCE"
            if result["claims"]
            else "CLARIFICATION"
            if clarification
            else "CANDIDATES_FILTERED_RELEVANCE_NOT_ESTABLISHED"
            if result["diagnostics"]["excluded_evidence"]
            else "NO_MATCH_FOUND_NOT_PROOF_OF_SOURCE_ABSENCE"
        )
        result["finished_at_utc"] = now()
        result["elapsed_seconds"] = time.perf_counter() - started
        result["implementation_file_sha256"] = hashlib.sha256(
            Path(__file__).read_bytes()
        ).hexdigest()
        if experiment:
            result["comparison"] = experiment
        result["validation_status"] = "UNVALIDATED"
        heat_topic = re.search(r"wärme|waerme|kwp", (question + " " + effective), re.I)
        if (
            not experiment
            and not data.mode
            and heat_topic
            and scope["municipality_ids"]
            and result["answer_status"] not in ("CLARIFICATION_REQUIRED", "ERROR")
        ):
            from crawler.web.external_status import block as external_block

            registry = getattr(workspace, "municipalities", None) or {}
            ext = external_block(
                self.service,
                scope["municipality_ids"],
                {a: registry.get(a, {}).get("name", a) for a in scope["municipality_ids"]},
                want_deadline=bool(
                    re.search(r"frist|bis wann|vorlegen|spätestens", question, re.I)
                ),
            )
            if ext and ext["items"]:
                from crawler.web.external_status import conflict_text
                from crawler.web.external_status import conflicts as status_conflicts

                result["external_status"] = ext
                found = status_conflicts(ext, result["claims"])
                if found:
                    result["conflicts"] = list(result.get("conflicts") or []) + found
                    ext["text"] += "\n\n" + conflict_text(found)
                result["answer"] = (result["answer"] or "").rstrip() + "\n\n" + ext["text"]
                if result["answer_status"] == "INSUFFICIENT_EVIDENCE":
                    result["answer_status"] = "PARTIAL"
                    result["missing_aspects"] = [
                        "Keine passende Primärquelle im Korpus; nur externe Statusangabe."
                    ]
        if any(e.get("kind") == "GRAPH_NATIVE_NO_HIT_HYBRID_FALLBACK" for e in state["events"]):
            result["diagnostics"]["graph"] = dict(
                retrieval="HYBRID_FALLBACK", native_hit=False, fallback=True
            )
            result["answer"] = (
                "Im Kandidatengraphen ist dazu keine dokumentierte Beziehung vorhanden. "
                "Es folgen wörtliche Textstellen aus der Hybridsuche (keine Modellzusammenfassung, "
                "keine Aussage über die gefragte Beziehung):\n\n" + (result["answer"] or "")
            )
        outcome = result["diagnostics"].get("generation_outcome", "")
        reasons = {
            "MODEL_ANSWER_REJECTED_STATUS_NOT_IN_SOURCE_VERBATIM_SHOWN": (
                "die Modellantwort behauptete einen nicht belegten Status"
            ),
            "INTEGRITY_REJECTED_VERBATIM_SHOWN": (
                "die Modellantwort bestand die Quellenprüfung nicht oder die Belege passten "
                "nicht in das feste Modellbudget"
            ),
            "MODEL_TIMEOUT_OR_UNAVAILABLE_VERBATIM_SHOWN": (
                "die Modellzusammenfassung hat ihr Zeitbudget überschritten"
            ),
        }
        if outcome in reasons:
            result["generation_label"] = (
                "Wörtliche Quellenstellen ohne Modellzusammenfassung · " + reasons[outcome]
            )
        else:
            result["generation_label"] = (
                "Extraktive Baseline · wörtliche Quellenbelege, keine LLM-Synthese"
                if result["generation_provider"] == "deterministic_extractive"
                else "Lokale quellengebundene Synthese · " + result["model_version"]
            )
        self.store.save(owner, cid, result)
        return result


def create_conversation_app(service=None, directory=None, generation=None):
    """Loopback-only composition. External deployment requires a separate reviewed gateway."""
    if directory is None:
        directory = Path("generated/conversational-local")
    directory = Path(directory).resolve()
    if service is None:
        from crawler.web.fixture import create_fixture_service, load_fixture_service

        # A fresh immutable fixture directory per start; never overwrite an existing snapshot.
        fixture_dir = directory / "fixture"
        service = (
            load_fixture_service(fixture_dir)
            if (fixture_dir / "fixture-snapshot.sqlite.manifest.json").exists()
            else create_fixture_service(fixture_dir)
        )
    store = ChatStore(directory, service.database_snapshot_id)
    if generation:
        metadata = generation["metadata"]
        if (
            metadata.get("qualification") != "EXPLICITLY_QUALIFIED"
            or metadata.get("execution") != "local"
            or not metadata.get("qualification_artifact")
            or not metadata.get("digest")
        ):
            raise ValueError("Explicit local model qualification and digest required")
    service.answer_generation_enabled = bool(generation)
    engine = ConversationEngine(service, store, generation)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.chat_store, app.state.chat_engine = store, engine
    app.state.research_service = service
    rate = {}

    @app.middleware("http")
    async def boundary(request, call_next):
        origin = request.headers.get("origin")
        # Cross-site links may enter only known read-only HTML workspaces.
        # APIs, assets, originals, explicit foreign Origins and mutations stay closed.
        html_entry = (
            request.method in {"GET", "HEAD"}
            and request.url.path
            in {
                "/",
                "/research",
                "/compare",
                "/experiments",
                "/graph",
                "/corpus-graph",
                "/visualizations",
                "/settings",
                "/coverage",
                "/validation",
                "/human-review",
            }
            and request.headers.get("sec-fetch-mode") == "navigate"
            and request.headers.get("sec-fetch-dest") == "document"
            and "text/html" in request.headers.get("accept", "")
        )
        if (
            request.url.hostname not in {"127.0.0.1", "localhost", "::1", "testserver"}
            or (origin and origin != str(request.base_url).rstrip("/"))
            or (request.headers.get("sec-fetch-site") == "cross-site" and not html_entry)
        ):
            if "text/html" in request.headers.get("accept", ""):
                return FileResponse(
                    ASSETS / "access_blocked.html",
                    status_code=403,
                    headers={
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": (
                            "sandbox allow-top-navigation-by-user-activation; "
                            "default-src 'none'; style-src 'unsafe-inline'"
                        ),
                    },
                )
            return JSONResponse({"error": "local_same_origin_only"}, status_code=403)
        if request.method in {"POST", "DELETE", "PUT", "PATCH"}:
            session = store.session(request.cookies.get("klima_chat"))
            if not session:
                return JSONResponse({"error": "session_expired"}, status_code=401)
            if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), session["csrf"]):
                return JSONResponse({"error": "csrf_or_session_required"}, status_code=403)
            body = b""
            async for part in request.stream():
                body += part
                if len(body) > 24 * 1024:
                    return JSONResponse({"error": "body_budget"}, status_code=413)
            request._body = body
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; "
                "style-src 'self'; img-src 'self' data:; object-src 'none'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        if request.url.path.startswith(
            ("/api/chat/corpus-original/", "/api/chat/scientific-evaluation/original/")
        ) or (
            request.url.path.startswith("/api/chat/human-review/")
            and "/original/" in request.url.path
        ):
            response.headers["Content-Security-Policy"] = (
                "sandbox; default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
            )
        if (
            request.url.path.startswith("/api/chat/conversations/")
            and "/original/" in request.url.path
        ):
            response.headers["Content-Security-Policy"] = (
                "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
                "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
        return response

    def actor(request):
        s = store.session(request.cookies.get("klima_chat"))
        if not s:
            raise HTTPException(401, "Session required")
        return s["owner"]

    @app.exception_handler(Exception)
    async def safe_failure(_request, _exc):
        return JSONResponse(
            {
                "answer_status": "ERROR",
                "error": "research_unavailable",
                "message": "Backend unavailable; no answer or validation inferred.",
            },
            status_code=503,
        )

    @app.exception_handler(ChatResourceUnavailableError)
    async def resource_failure(_request, _exc):
        return JSONResponse(
            {
                "answer_status": "ERROR",
                "error": "local_resource_reserve",
                "message": "Unchanged local storage reserve unavailable",
            },
            status_code=507,
        )

    @app.exception_handler(ValueError)
    async def invalid(_request, _exc):
        return JSONResponse({"error": "bounded_operation_unavailable"}, status_code=422)

    @app.get("/healthz")
    def healthz():
        return {
            "status": "alive",
            "runtime_id": os.getenv("KLIMA_RUNTIME_ID"),
            "model_readiness": "not_probed",
        }

    @app.get("/readyz")
    def readyz():
        """Readiness after composition, without session writes or model loading."""
        try:
            store.budget()
        except ChatResourceUnavailableError:
            # Diagnostic only: report the measured disk value and the unchanged threshold.
            # Note: macOS swapfiles share the APFS container, so RAM pressure can lower this.
            return JSONResponse(
                {
                    "status": "resource_blocked",
                    "error": "local_resource_reserve",
                    "resource": "disk_free_bytes",
                    "measured": shutil.disk_usage(store.directory).free,
                    "required": RESERVE + LIMIT,
                    "chat_db_bytes": store.path.stat().st_size if store.path.exists() else 0,
                    "chat_db_limit": LIMIT,
                    "liveness": "alive",
                    "resource_readiness": "blocked",
                    "inference_readiness": "not_verified",
                    "host": host_resource_diagnostics(store.directory),
                },
                status_code=507,
            )
        profiles = (
            engine.generation,
            getattr(service, "general_generation", None),
            getattr(service, "assistant_generation", None),
        )
        if not inventory_readiness(profiles):
            return JSONResponse(
                {
                    "status": "model_inventory_unavailable",
                    "error": "configured_model_backend_unavailable",
                    "liveness": "alive",
                    "resource_readiness": "reserve_met_before_model_load",
                    "inference_readiness": "backend_unavailable",
                    "host": host_resource_diagnostics(store.directory),
                },
                status_code=503,
            )
        models = loaded_model_state(profiles)
        return {
            "status": "ok",
            "runtime_id": os.getenv("KLIMA_RUNTIME_ID"),
            "model_inventory": "available",
            "model_readiness": "not_probed",
            "liveness": "alive",
            "resource_readiness": "reserve_met_before_model_load",
            # Readyz never loads weights or generates: "warm_loaded_not_verified" means
            # resident weights only; "cold_first_turn_loads_model" means the first turn
            # will load weights, which can grow swap and trip the unchanged disk reserve.
            "inference_readiness": inference_readiness_state(models),
            "model_state": models,
            "host": host_resource_diagnostics(store.directory),
        }

    @app.get("/api/chat/session")
    def bootstrap(request: Request):
        token = request.cookies.get("klima_chat")
        s = store.session(token)
        created = not s
        recovered = bool(token and created)
        if not s:
            token, s = store.create_session()
        response = JSONResponse(
            {
                "csrf": s["csrf"],
                "recovered": recovered,
                "created": created,
                "schema": SCHEMA,
                "snapshot": store.snapshot,
                "fixture": service.demo_mode,
                "corpus_binding": getattr(service, "workbench_binding", None),
                "notice": service.demo_notice,
                "provider": (
                    generation["metadata"]["provider"] if generation else "deterministic_extractive"
                ),
                "assistant_model": getattr(service, "assistant_generation", {})
                .get("metadata", {})
                .get("model"),
                "general_model": getattr(service, "general_generation", {})
                .get("metadata", {})
                .get("model"),
                "retention": (
                    "Session 24h; logical deletion on expiry/logout or explicit delete; "
                    "backups excluded"
                ),
            }
        )
        response.set_cookie(
            "klima_chat",
            token,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            max_age=86400,
        )
        return response

    @app.delete("/api/chat/session")
    def close_session(request: Request):
        owner = actor(request)
        with store.conn() as c:
            c.execute("UPDATE sessions SET expires=0 WHERE owner=?", (owner,))
        store.purge_expired()
        response = JSONResponse({"logged_out": True, "conversations_logically_deleted": True})
        response.delete_cookie("klima_chat")
        return response

    @app.get("/api/chat/conversations")
    def chats(request: Request, q: str = ""):
        owner = actor(request)
        if len(q) > 200:
            raise HTTPException(422, "Bounded search required")
        with store.conn() as c:
            c.create_function("casefold", 1, lambda value: str(value or "").casefold())
            return [
                dict(r)
                for r in c.execute(
                    "SELECT id,at,(SELECT json_extract(payload,'$.question') FROM turns t "
                    "WHERE t.chat=chats.id AND t.owner=chats.owner ORDER BY at,id LIMIT 1) title "
                    "FROM chats WHERE owner=? AND snapshot=? AND (?='' OR EXISTS ("
                    "SELECT 1 FROM turns t WHERE t.chat=chats.id AND t.owner=chats.owner AND "
                    "(instr(casefold(json_extract(payload,'$.question')),casefold(?))>0 OR "
                    "instr(casefold(json_extract(payload,'$.answer')),casefold(?))>0))) "
                    "ORDER BY at DESC",
                    (owner, store.snapshot, q, q, q),
                )
            ]

    @app.post("/api/chat/conversations")
    def create(request: Request):
        owner, cid = actor(request), secrets.token_hex(16)
        store.budget()
        with store.conn() as c:
            count = c.execute("SELECT count(*) FROM chats WHERE owner=?", (owner,)).fetchone()[0]
            if count >= 100:
                raise HTTPException(429, "Conversation budget reached")
            c.execute("INSERT INTO chats VALUES(?,?,?,?)", (cid, owner, store.snapshot, now()))
        return {"id": cid}

    @app.get("/api/chat/conversations/{cid}")
    def history(cid: str, request: Request):
        return store.turns(actor(request), cid)

    @app.delete("/api/chat/conversations/{cid}")
    def delete(cid: str, request: Request):
        owner = actor(request)
        store.chat(owner, cid)
        with store.conn() as c:
            c.execute(
                "DELETE FROM feedback WHERE owner=? AND turn IN "
                "(SELECT id FROM turns WHERE chat=? AND owner=?)",
                (owner, cid, owner),
            )
            c.execute("DELETE FROM turns WHERE chat=? AND owner=?", (cid, owner))
            c.execute("DELETE FROM chats WHERE id=? AND owner=?", (cid, owner))
        return {"deleted": True, "notice": "Logical deletion; filesystem backups not erased"}

    active_requests = {}

    @app.post("/api/chat/conversations/{cid}/turns")
    async def ask(cid: str, data: TurnInput, request: Request):
        owner = actor(request)
        charge(owner)
        key = (owner, cid, data.request_id or secrets.token_hex(16))
        if key in active_requests:
            raise HTTPException(409, "Request ID already active")
        if len(active_requests) >= 16:
            raise HTTPException(429, "Active request budget reached")
        event = threading.Event()
        active_requests[key] = event

        request_deadline = time.monotonic() + REQUEST_TIMEOUT_S

        def execute():
            token = ACTIVE.set(event)
            deadline_token = REQUEST_DEADLINE.set(request_deadline)
            try:
                checkpoint()
                return engine.answer(owner, cid, data)
            finally:
                REQUEST_DEADLINE.reset(deadline_token)
                ACTIVE.reset(token)

        async def disconnected():
            while True:
                await asyncio.sleep(0.2)
                if await request.is_disconnected():
                    event.set()
                    return

        task = asyncio.create_task(run_in_threadpool(execute))
        watcher = asyncio.create_task(disconnected())
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout=REQUEST_TIMEOUT_S)
        except InferenceCancelled as exc:
            raise HTTPException(499, "Generation cancelled; no turn saved") from exc
        except asyncio.TimeoutError as exc:
            event.set()
            raise HTTPException(504, "Request deadline; cancellation requested") from exc
        finally:
            watcher.cancel()
            if task.done():
                active_requests.pop(key, None)
            else:
                event.set()

                def completed(done):
                    active_requests.pop(key, None)
                    if not done.cancelled():
                        done.exception()

                task.add_done_callback(completed)

    @app.post("/api/chat/conversations/{cid}/cancel/{request_id}")
    async def cancel(cid: str, request_id: str, request: Request):
        owner = actor(request)
        store.chat(owner, cid)
        event = active_requests.get((owner, cid, request_id))
        if event is not None:
            event.set()
        return {"cancellation_requested": event is not None}

    def charge(owner, count=1):
        for key in list(rate):
            if not rate[key] or time.monotonic() - rate[key][-1] >= 60:
                rate.pop(key)
        if owner not in rate and len(rate) >= 256:
            raise HTTPException(429, "Active query budget reached")
        recent = rate.setdefault(owner, [])
        recent[:] = [t for t in recent if time.monotonic() - t < 60]
        if len(recent) + count > 12:
            raise HTTPException(429, "12 method executions per minute; retry later")
        recent.extend([time.monotonic()] * count)

    from crawler.web.research_workbench import attach_workbench

    attach_workbench(app, store, engine, actor, charge)
    from crawler.web.corpus_graph import attach_corpus_graph

    attach_corpus_graph(app, service, actor, ASSETS)
    from crawler.web.scientific_evaluation import attach_scientific_evaluation

    attach_scientific_evaluation(app, service, store, actor)
    from crawler.web.human_handoff import attach_human_handoff

    attach_human_handoff(app, service, store, actor, ASSETS)

    @app.get("/api/chat/conversations/{cid}/export")
    def export(cid: str, request: Request):
        return {"schema": SCHEMA, "human_gold": False, "turns": store.turns(actor(request), cid)}

    @app.post("/api/chat/conversations/{cid}/feedback/{tid}")
    async def feedback(cid: str, tid: str, request: Request):
        owner = actor(request)
        if not any(t["turn_id"] == tid for t in store.turns(owner, cid)):
            raise HTTPException(404, "Turn unavailable")
        value = await request.json()
        if value not in {"helpful", "unsupported", "unclear"}:
            raise HTTPException(422, "Known feedback required")
        store.budget()
        with store.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute(
                "SELECT 1 FROM turns t JOIN chats ch ON ch.id=t.chat AND ch.owner=t.owner "
                "WHERE t.id=? AND t.owner=? AND ch.id=? AND ch.snapshot=? "
                "AND EXISTS (SELECT 1 FROM sessions WHERE owner=? AND expires>?)",
                (tid, owner, cid, store.snapshot, owner, time.time()),
            ).fetchone():
                raise HTTPException(410, "Conversation deleted or expired; feedback not saved")
            c.execute(
                "INSERT INTO feedback VALUES(?,?,?,?,?)",
                (secrets.token_hex(16), owner, tid, now(), value),
            )
        return {"saved": True, "human_gold": False, "purpose": "product_feedback_only"}

    @app.get("/api/chat/conversations/{cid}/evidence/{tid}/{eid}")
    def evidence(cid: str, tid: str, eid: str, request: Request):
        turns = store.turns(actor(request), cid)
        turn = next((t for t in turns if t["turn_id"] == tid), None)
        if turn:
            for claim in turn["claims"]:
                for anchor in claim["evidence"]:
                    if anchor["evidence_id"] == eid:
                        return anchor
        raise HTTPException(404, "Evidence unavailable")

    @app.get("/api/chat/conversations/{cid}/original/{tid}/{eid}")
    def original(cid: str, tid: str, eid: str, request: Request):
        from crawler.web.workbench_runtime import original_for_anchor

        anchor = evidence(cid, tid, eid, request)
        if service.demo_mode or not getattr(service, "workbench_binding", None):
            raise HTTPException(404, "No archived municipal original in synthetic composition")
        body, media, filename = original_for_anchor(service, anchor)
        return Response(
            body,
            media_type=media,
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "X-Original-SHA256": anchor["source_sha256"],
            },
        )

    from crawler.web.conversation_workspaces import settings, visualization

    @app.get("/api/chat/settings")
    def active_settings(request: Request):
        actor(request)
        from crawler.web.research_workbench import capabilities

        config = settings(
            store.snapshot, service.demo_mode, generation["metadata"] if generation else None
        )
        config["retrieval_ranking"]["methods"] = capabilities(service)
        config["model_roles"] = {
            "general": getattr(service, "general_generation", {}).get("metadata"),
            "assistant_research": getattr(service, "assistant_generation", {}).get("metadata"),
            "experiment_baseline": generation["metadata"] if generation else None,
        }
        config["corpus_binding"] = getattr(service, "workbench_binding", None)
        config["corpus_class"] = "SYNTHETIC" if service.demo_mode else "REAL_LOCAL_RESEARCH"
        return config

    @app.get("/api/chat/conversations/{cid}/visualization/{tid}")
    def chart_data(cid: str, tid: str, request: Request):
        turn = next((t for t in store.turns(actor(request), cid) if t["turn_id"] == tid), None)
        if turn is None:
            raise HTTPException(404, "Turn unavailable")
        return visualization(turn)

    app.mount("/static", StaticFiles(directory=ASSETS), name="static")

    @app.get("/")
    @app.get("/research")
    @app.get("/compare")
    @app.get("/experiments")
    @app.get("/graph")
    @app.get("/visualizations")
    @app.get("/settings")
    @app.get("/coverage")
    def index():
        return FileResponse(ASSETS / "conversation.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(ASSETS / "mark.svg", media_type="image/svg+xml")

    @app.get("/validation")
    def validation():
        return FileResponse(ASSETS / "local_validation.html")

    @app.get("/validation/protocol")
    def independent_validation():
        return FileResponse(ASSETS / "conversation_validation.html")

    from crawler.web.coverage_api import attach as attach_coverage

    attach_coverage(app, service)
    from crawler.web.feedback_v2 import attach as attach_feedback_v2

    attach_feedback_v2(app, store, actor, now)

    from crawler.web.local_annotations import attach_local_notes

    attach_local_notes(app, store, actor)

    from crawler.web.conversation_review import attach_conversation_review

    # Review material is explicitly registered; never auto-promote chat feedback.
    app.state.review_sources = {}
    if service.demo_mode:
        from crawler.web.fixture import FIXTURE_TEXTS

        for ordinal, text in enumerate(FIXTURE_TEXTS):
            sha = digest(text)
            app.state.review_sources[sha] = {
                "sha256": sha,
                "quote": text,
                "unit_id": "synthetic-review-" + str(ordinal),
                "source_kind": "SYNTHETIC_REVIEW_DOCUMENT",
                "snapshot_id": store.snapshot,
                "page_ref": None,
                "note": "Own synthetic source bytes; not a municipal original or chat gold label",
            }
    attach_conversation_review(
        app,
        directory / "review",
        store.snapshot,
        technical=service.demo_mode,
        sources=app.state.review_sources,
    )
    # Formal independent review (Review Studio, /studio and /api/review-protocol/*) on the
    # same immutable snapshot; separate store, same rules as the validation composition.
    review_index = getattr(getattr(service, "workspace", None), "discovery_index", None)
    if not service.demo_mode and review_index is not None and hasattr(review_index, "conn"):
        from types import SimpleNamespace

        from crawler.web.review_protocol import attach_review_protocol

        attach_review_protocol(
            app,
            SimpleNamespace(
                directory=directory / "review",
                snapshot=store.snapshot,
                technical=False,
                service=service,
                index=review_index,
            ),
        )
    if service.demo_mode:
        from crawler.web.conversation_demo import attach_demo_review

        attach_demo_review(
            app,
            directory / "review",
            app.state.conversation_review,
            app.state.review_sources,
            store,
        )
    return app


if __name__ == "__main__":
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(
        description="Loopback conversational research — synthetic fixture"
    )
    parser.add_argument("--directory", type=Path, default=Path("generated/conversational-local"))
    parser.add_argument("--port", type=int, default=8825)
    args = parser.parse_args()
    uvicorn.run(
        create_conversation_app(directory=args.directory),
        host="127.0.0.1",
        port=args.port,
        access_log=False,
    )
