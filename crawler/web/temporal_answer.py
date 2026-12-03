"""Temporal evidence path (PRD R5): timelines, periods and cut-off dates from event candidates.

Events come from the snapshot-bound store built by scripts/research/build_temporal_events.py.
Each event is an unreviewed rule candidate bound to its exact source sentence. The answer keeps
event time, modality (planned vs reported) and acquisition time apart and never interpolates.
"""

from __future__ import annotations

import copy
import hashlib
import re
import sqlite3
from pathlib import Path

VERSION = "temporal-answer-v1"
REQUEST = re.compile(
    r"zeitleiste|zeitlich|chronolog|entwicklung|verlauf|historisch|seit (?:19|20)\d{2}"
    r"|zwischen (?:19|20)\d{2} und (?:19|20)\d{2}|(?:stand|stichtag) (?:am|zum|im|vom) "
    r"|was ist (?:bisher )?passiert|welche schritte|bisherige",
    re.I,
)
LABELS = {
    "DECISION_TO_PLAN": "Beschluss zur Erstellung",
    "COMMISSIONING": "Beauftragung",
    "PLANNING_START": "Planungsbeginn",
    "DRAFT_PUBLISHED": "Entwurf veröffentlicht",
    "PARTICIPATION": "Beteiligung / Information",
    "PLAN_ADOPTED": "Planbeschluss",
    "IMPLEMENTATION": "Umsetzung",
    "COMPLETION": "Abschluss",
    "AMENDMENT": "Änderung / Fortschreibung",
    "REPEAL": "Aufhebung",
    "DEADLINE": "Frist",
    "STATUTORY_DEADLINE": "Gesetzliche Frist (keine Gemeindeentscheidung)",
    "LONG_TERM_TARGET": "Langfristiges Ziel",
}
MODALITY = {
    "PLANNED_OR_REQUIRED": "geplant/vorgeschrieben",
    "REPORTED_AS_HAPPENED": "als erfolgt berichtet",
    "UNDETERMINED": "Modalität unklar",
}


def store_path(service):
    manifest = getattr(service, "manifest_path", None)
    snapshot = getattr(getattr(service, "workbench_binding", None) or {}, "get", lambda *_: None)(
        "snapshot"
    )
    if not manifest:
        return None
    import json

    snapshot = snapshot or json.loads(Path(manifest).read_text()).get("snapshot_id", "")
    short = snapshot.split(":")[-1][:8]
    path = Path(manifest).resolve().parents[1] / "data" / "temporal" / f"events-{short}.sqlite"
    return path if path.exists() else None


def period(question):
    q = question.casefold()
    if m := re.search(r"zwischen ((?:19|20)\d{2}) und ((?:19|20)\d{2})", q):
        return m.group(1), m.group(2) + "-12-31", "BETWEEN"
    if m := re.search(r"seit ((?:19|20)\d{2})", q):
        return m.group(1), None, "SINCE"
    if m := re.search(
        r"(?:stand|stichtag) (?:am|zum|im|vom) (\d{1,2})\.(\d{1,2})\.((?:19|20)\d{2})", q
    ):
        return None, f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}", "AS_OF"
    if m := re.search(r"(?:stand|stichtag) (?:am|zum|im|vom) (?:ende |jahr )?((?:19|20)\d{2})", q):
        return None, m.group(1) + "-12-31", "AS_OF"
    return None, None, "ALL"


def window_label(start, end, kind):
    if kind == "SINCE":
        return f"seit {start}"
    if kind == "BETWEEN":
        return f"zwischen {start} und {end[:4]}"
    if kind == "AS_OF":
        return f"mit Ereigniszeit bis {end}"
    return "ohne Zeitfilter"


def events_for(path, ids, start, end, limit=40):
    with sqlite3.connect(f"file:{path}?immutable=1", uri=True) as c:
        c.row_factory = sqlite3.Row
        marks = ",".join("?" for _ in ids)
        hidden = "('STATUTORY_DEADLINE','LONG_TERM_TARGET')"  # not municipal events
        sql = f"SELECT * FROM events WHERE ags IN ({marks}) AND event_type NOT IN {hidden}"
        args = list(ids)
        if start:
            sql += " AND event_time >= ?"
            args.append(start)
        if end:
            sql += " AND substr(event_time,1,length(?)) <= ?"
            args += [end, end]
        sql += " ORDER BY event_time, event_type LIMIT ?"
        rows = [dict(r) for r in c.execute(sql, (*args, limit))]
    seen, unique = set(), []
    for r in rows:  # one row per sentence per municipality
        key = (r["ags"], r["sentence"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def anchor(row, snapshot):
    quote = row["sentence"]
    return dict(
        evidence_id="event:"
        + hashlib.sha256(f"{row['unit_id']}:{row['start_char']}:{row['ags']}".encode()).hexdigest()[
            :40
        ],
        document_id="source-version:" + row["sha256"],
        source_url=row["source_url"],
        source_id=row["sha256"],
        segment_id=row["unit_id"],
        chunk_id=row["unit_id"],
        extraction_run_ids=[],
        graph_artifact_ids=[],
        database_snapshot_id=snapshot,
        citation=row["source_url"],
        source_sha256=row["sha256"],
        source_sha256_status="DOCUMENT_VERSION_HASH",
        passage_sha256=hashlib.sha256(quote.encode()).hexdigest(),
        quote=quote,
        offset_start=row["start_char"],
        offset_end=row["end_char"],
        page=None,
        locator_kind="UNIT_SENTENCE_OFFSETS_NOT_ORIGINAL_PAGE",
        municipality_ids=[row["ags"]],
    )


def present(engine, owner, cid, data, parent, state, scope, labels):
    if not REQUEST.search(data.question) or not scope.get("municipality_ids"):
        return None
    path = store_path(engine.service)
    if path is None:
        return None
    start, end, kind = period(data.question)
    rows = events_for(path, scope["municipality_ids"], start, end)
    from crawler.web.general_assistant import answer

    turn = answer(engine, owner, cid, data, parent, "product", "TEMPORAL_EVENT_PATH", persist=False)
    snapshot = engine.store.snapshot
    claims, spec_rows = [], []
    names = {x["id"]: x["name"] for x in labels}
    for r in rows:
        a = anchor(r, snapshot)
        when = r["event_time"] + (
            {"DAY": "", "MONTH": " (nur Monat bekannt)", "YEAR": " (nur Jahr bekannt)"}.get(
                r["granularity"], ""
            )
        )
        text = (
            f"{when} · {names.get(r['ags'], r['ags'])} · {LABELS[r['event_type']]} "
            f"({MODALITY[r['modality']]}): {r['sentence']}"
        )
        claims.append(
            dict(
                claim_id="event-claim:" + a["evidence_id"][6:],
                text=text,
                evidence=[a],
                evidence_kind="TEMPORAL_EVENT_CANDIDATE",
                facts=dict(
                    event_type=r["event_type"],
                    event_time=r["event_time"],
                    granularity=r["granularity"],
                    modality=r["modality"],
                    acquisition_time=r["acquisition_time"],
                    document_publication_time=None,
                ),
                support_status="RULE_EXTRACTED_SENTENCE_NOT_INDEPENDENTLY_VALIDATED",
                validation_origin="TECHNICAL_NOT_HUMAN_VALIDATED",
            )
        )
        spec_rows.append(
            dict(
                ags=r["ags"],
                name=names.get(r["ags"], r["ags"]),
                event_type=r["event_type"],
                label=LABELS[r["event_type"]],
                event_time=r["event_time"],
                granularity=r["granularity"],
                modality=r["modality"],
                acquisition_time=r["acquisition_time"],
                evidence_ids=[a["evidence_id"]],
                evidence_status="BELEGSTELLE_GEFUNDEN",
                statement=r["sentence"][:300],
            )
        )
    where = ", ".join(names.values()) or "dem gewählten Bereich"
    window = window_label(start, end, kind)
    if claims:
        status = "PARTIAL"
        text = (
            f"Zeitlich datierte Aussagen zu {where} ({window}), chronologisch. Jede Zeile nennt "
            "Ereignisdatum, Ereignisart und ob das Ereignis als erfolgt berichtet oder nur "
            "geplant ist. Grundlage sind automatisch erkannte, noch nicht fachlich geprüfte "
            "Satzstellen; undatierte Ereignisse fehlen bewusst."
        )
        if kind == "AS_OF":
            acquired = sorted({(r["acquisition_time"] or "")[:10] for r in rows} - {""})
            when = f"ab {acquired[0]}" if acquired else "zu unbekanntem Zeitpunkt"
            text += (
                " Hinweis zum Stichtag: Gefiltert wird nach Ereigniszeit. Die Dokumente wurden "
                f"{when} erfasst (Erfassungszeit laut Ledger) – was damals öffentlich bekannt "
                "war, lässt sich daraus nicht sicher ableiten."
            )
    else:
        status = "INSUFFICIENT_EVIDENCE"
        text = (
            f"Für {where} ({window}) habe ich keine Satzstelle gefunden, die ein Ereignis der "
            "Wärmeplanung mit einem konkreten Datum nennt. Ohne datierte Belege erstelle ich "
            "keine Zeitleiste und schätze keine Zeitpunkte."
        )
    spec = dict(
        schema="klima-visual-spec-v1",
        kind="timeline",
        alternatives=["comparison_table"],
        title="Zeitleiste: " + where,
        analytic_question="Welche datierten Ereignisse sind belegt?",
        source_turn_id=None,
        dataset_snapshot=snapshot,
        selection_rule=window,
        measure=None,
        rows=spec_rows,
        caveats=[
            "Ereigniszeit stammt aus dem Satz; Veröffentlichungszeit der Dokumente unbekannt.",
            "Geplante Ereignisse (z. B. Fristen) sind kein Nachweis eines erfolgten Ereignisses.",
            "Automatisch erkannte Kandidaten, fachlich ungeprüft; fehlende Ereignisse sind Lücken.",
        ],
        rendering="DETERMINISTIC_FRONTEND_RENDERER_NO_GENERATED_CODE",
    )
    turn.update(
        answer_status=status,
        answer=text,
        claims=claims,
        context_scope=copy.deepcopy(scope),
        context_labels=labels,
        inherited_scope=bool(parent),
        generation_provider="deterministic_temporal_events",
        model_version="none",
        prompt_version=VERSION,
        generation_label="Zeitliche Ereigniskandidaten · keine Modellgenerierung",
        query_plan=dict(method="temporal_events", intent="TEMPORAL", selection=kind),
        missing_aspects=[] if claims else ["datierte Ereignisse"],
        diagnostics=dict(
            retrieval="TEMPORAL_EVENT_STORE",
            store=path.name,
            events=len(rows),
            period=dict(start=start, end=end, kind=kind),
        ),
    )
    if claims:
        turn["visualization_spec"] = spec
    turn["conversation_state"] = copy.deepcopy(state)
    turn["conversation_state"].setdefault("events", []).append(
        dict(kind="TEMPORAL_PATH", period=kind, events=len(rows))
    )
    engine.store.save(owner, cid, turn)
    return turn
