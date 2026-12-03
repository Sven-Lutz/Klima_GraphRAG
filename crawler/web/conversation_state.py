"""Bounded dialogue state; explicit events are technical decisions, not human labels."""

import re

VERSION = "conversation-state-v3.2"


def resolve(question, parent, municipality_ids, reference_year, is_place=None):
    previous = parent.get("context_scope", {}) if parent else {}
    ids = list(municipality_ids)
    year = reference_year
    events = []
    clarification = None
    # Location names need an authoritative registry; never guess an ID from model knowledge.
    place = re.search(r"\b(?:in|für)\s+([A-ZÄÖÜ][a-zäöüß]+)", question)
    if place and place.group(1) in {
        "Betrieb",
        "Planung",
        "Umsetzung",
        "Entwurf",
        "Vergleich",
        "Prognose",
        "Rathaus",
        "Verwaltungsbetrieb",
    }:
        place = None
    # A capitalized word after "in/für" is a place only if the registry can support that
    # reading ("für Photovoltaik" is a topic, not a municipality).
    if place and is_place is not None and not is_place(place.group(1)):
        place = None
    if place and not ids and parent and previous.get("municipality_ids"):
        clarification = "Bitte die Gemeinde-ID für den genannten Ort bestätigen."
        events.append({"kind": "UNRESOLVED_PLACE", "value": place.group(1)})
    # "Und in einer anderen Gemeinde?" without a name needs a place; "Welche anderen Gemeinden
    # … wie <Ort>" names its anchor and asks for discovery of others, so no clarification.
    if re.search(r"ander\w* (?:gemeinde|ort)|anderswo", question, re.I) and not ids:
        clarification = "Welche Gemeinde meinen Sie? Bitte Gemeinde-ID angeben."
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", question))
    if reference_year and years and years != {str(reference_year)}:
        clarification = "Frage und eingestelltes Bezugsjahr widersprechen sich. Welches Jahr gilt?"
    if len(years) > 1:
        clarification = "Welcher Zeitraum und welche zeitlich vergleichbare Kennzahl sind gemeint?"
    if not year and len(years) == 1:
        year = int(next(iter(years)))
        events.append({"kind": "EXPLICIT_YEAR", "value": year})
    changed = bool(ids and ids != previous.get("municipality_ids", [])) or bool(place)
    if parent and not changed:
        ids = ids or list(previous.get("municipality_ids", []))
        year = year or previous.get("reference_year")
    if changed:
        events.append({"kind": "PLACE_CHANGED", "time_inheritance": "CLEARED"})
    deictic = bool(
        re.search(
            r"\bdort\b|\b(?:sie|davon|deren)\b|diese\w* (?:maßnahme|projekt|planung|förderung)"
            r"|welche wurden|wie viel leistung",
            question,
            re.I,
        )
    )
    effective = question
    topic = (
        parent.get("conversation_state", {}).get("topic_question", parent["question"])
        if parent
        else question
    )
    if year and year != previous.get("reference_year"):
        topic = re.sub(r"\b(?:19|20)\d{2}\b", "", topic)
    if deictic and parent and not changed:
        effective += " " + topic
        events.append({"kind": "TOPIC_INHERITED", "parent_turn_id": parent["turn_id"]})
    elif deictic and not parent:
        # In a first question
        # that names a place, a pronoun after a clause break refers back inside the sentence.
        pronoun = re.search(r"\b(?:sie|davon|deren)\b", question, re.I)
        if ids and pronoun and re.search(r"(?:,|\bund\b)", question[: pronoun.start()], re.I):
            events.append({"kind": "INTRA_SENTENCE_REFERENCE_ASSUMED"})
        else:
            clarification = "Auf welche Frage, Gemeinde oder Maßnahme beziehen Sie sich?"
    if not parent and (
        re.match(r"^(und\b|dazu\b|dort\b)", question, re.I)
        or question.casefold().strip(" ?.! ") in {"leistung", "jahr", "wann", "umfang"}
    ):
        clarification = "Auf welche Quelle, Gemeinde und vorherige Frage beziehen Sie sich?"
    if parent and re.search(r"diese\w* maßnahme|diese\w* förder", question, re.I):
        texts = {c["text"] for c in parent.get("claims", [])}
        if len(texts) > 1:
            clarification = "Welche der zuvor genannten Maßnahmen meinen Sie?"
    if re.search(r"emission", question, re.I) and not re.search(
        r"territorial|verwaltungsbetrieb|verwaltungsemission", question, re.I
    ):
        clarification = "Meinen Sie territoriale Emissionen oder den Verwaltungsbetrieb?"
    if re.search(r"erfolgreich|gewirkt", question, re.I):
        clarification = "Welche Maßnahme und welches gemessene Erfolgskriterium meinen Sie?"
    if (
        parent
        and parent.get("answer_status") == "CLARIFICATION_REQUIRED"
        and re.search(r"emission", parent["question"], re.I)
        and re.match(r"^(?:territorial|verwaltungsbetrieb|verwaltungsemission)", question, re.I)
    ):
        effective = parent["question"] + " " + question
        topic = effective
        deictic = True
        clarification = None
        events.append(
            {
                "kind": "CLARIFICATION_RESOLVED",
                "dimension": "EMISSIONS_BOUNDARY",
                "decision": question,
                "parent_turn_id": parent["turn_id"],
            }
        )
    entities = []
    if re.search(
        r"\b(?:diese\w* organisation|dieses unternehmen|dieser akteur|dieses institut)\b",
        question,
        re.I,
    ):
        evidence_ids = {
            e["evidence_id"]
            for c in (parent or {}).get("claims", [])
            for e in c.get("evidence", [])
        }
        graph = (parent or {}).get("graph", {})
        candidates = []
        for node in graph.get("nodes", []):
            if node.get("entity_type") != "Organization":
                continue
            anchors = sorted(
                {
                    eid
                    for edge in graph.get("edges", [])
                    if node["id"] in {edge.get("source"), edge.get("target")}
                    for eid in edge.get("evidence_ids", [])
                    if eid in evidence_ids
                }
            )
            if anchors and node.get("label"):
                candidates.append(dict(id=node["id"], label=node["label"], evidence_ids=anchors))
        if parent and not changed and len(candidates) == 1:
            entities = candidates
            deictic = True
            effective = re.sub(
                r"\b(?:diese\w* organisation|dieses unternehmen|dieser akteur|dieses institut)\b",
                lambda _: candidates[0]["label"],
                question,
                flags=re.I,
            )
            topic = effective
            events.append({"kind": "EVIDENCED_ORGANIZATION_REFERENCE", **candidates[0]})
            if (
                re.search(r"andere|weitere|sonst", question, re.I)
                and not re.search(
                    r"\bdort\b|\bhier\b|bisherig|dieser (?:kommune|gemeinde)", question, re.I
                )
                and not municipality_ids
            ):
                clarification = (
                    "Sollen weitere Projekte nur in der bisherigen Gemeinde "
                    "oder im gesamten Datenbestand gesucht werden?"
                )
                events.append(
                    {"kind": "CLARIFICATION_PENDING", "dimension": "ORGANIZATION_SEARCH_SCOPE"}
                )
        else:
            clarification = "Welche Organisation meinen Sie? Bitte den Namen nennen."
    previous_state = (parent or {}).get("conversation_state", {})
    scope_pending = any(
        e.get("dimension") == "ORGANIZATION_SEARCH_SCOPE" for e in previous_state.get("events", [])
    )
    if parent and parent.get("answer_status") == "CLARIFICATION_REQUIRED" and scope_pending:
        global_scope = bool(re.search(r"gesamten|gesamtbestand|bayernweit|überall", question, re.I))
        local_scope = bool(
            re.search(r"nur dort|bisherig|dieser gemeinde|dieser kommune", question, re.I)
        )
        if global_scope or local_scope:
            ids = [] if global_scope else previous.get("municipality_ids", [])
            entities = previous_state.get("entities", [])
            effective = previous_state["effective_question"]
            topic = effective
            deictic = True
            changed = False
            clarification = None
            events.append(
                {
                    "kind": "CLARIFICATION_RESOLVED",
                    "dimension": "ORGANIZATION_SEARCH_SCOPE",
                    "decision": "GLOBAL_CORPUS" if global_scope else "PREVIOUS_MUNICIPALITY",
                }
            )
    measures = []
    if parent and re.search(r"\b(?:das|dieses) projekt\b", question, re.I):
        project_nodes = [
            n
            for n in parent.get("graph", {}).get("nodes", [])
            if n.get("entity_type") == "Project" and n.get("label")
        ]
        if not changed and len(project_nodes) == 1:
            measures = [dict(id=project_nodes[0]["id"], label=project_nodes[0]["label"])]
            effective = re.sub(
                r"\b(?:das|dieses) projekt\b", lambda _: measures[0]["label"], question, flags=re.I
            )
            topic = effective
            deictic = True
            events.append({"kind": "PROJECT_REFERENCE_RESOLVED", "entity_id": measures[0]["id"]})
        else:
            clarification = "Welches der dokumentierten Projekte meinen Sie?"
    if re.search(r"(?:im|in dem) selben zeitraum", question, re.I) and not year:
        clarification = (
            "Welchen Zeitraum meinen Sie? Bisher ist kein eindeutiger Zeitraum festgelegt."
        )
    scope = {"municipality_ids": ids, "reference_year": year, "source_ids": []}
    state = {
        "version": VERSION,
        "research_question": question,
        "topic_question": topic if deictic and parent and not changed else question,
        "effective_question": effective,
        "scope": scope,
        "referenced_evidence_ids": previous.get("source_ids", [])
        if deictic and not changed
        else [],
        "relevant_turn_ids": [parent["turn_id"]] if parent and not changed else [],
        "events": events,
        "open_aspects": [clarification] if clarification else [],
        "topic_status": "INHERITED" if deictic and parent and not changed else "CURRENT_QUESTION",
        "intent": "RESEARCH",
        "unresolved_place": bool(place and not ids),
        "entities": entities,
        "measures": measures,
    }
    return state, clarification
