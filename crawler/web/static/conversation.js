/* Source text is always textContent, never interpreted as DOM or instructions. */
"use strict";
const $ = (id) => document.getElementById(id),
  el = (tag, text) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    return n;
  };
let activeRequest = null;
let workspaceGraph = null;
let csrf = "",
  cid = null,
  turns = [],
  controller = null,
  epoch = 0,
  graph = null;
const labels = {
  GENERAL_ANSWER: "Allgemeine Antwort · kein kommunaler Quellenbefund",
  ANSWERED: "Antwort mit Quellen",
  PARTIAL: "Teilantwort · offene Aspekte",
  INSUFFICIENT_EVIDENCE: "Evidenzlücke",
  CLARIFICATION_REQUIRED: "Rückfrage nötig",
  ERROR: "Kontrollierter Fehler",
};
let recovery = null;
async function renewSession() {
  if (!recovery) recovery = (async () => {
    const r = await fetch("/api/chat/session", {cache: "no-store"});
    if (!r.ok) throw Error(r.status === 507
      ? "Die sichere Speicherreserve ist unterschritten. Bitte Speicherplatz bereitstellen; der Server läuft weiter."
      : "Die lokale Sitzung ist derzeit nicht verfügbar. Bitte erneut versuchen.");
    const session = await r.json();
    session.recovered = session.recovered || (session.created && Boolean(csrf));
    csrf = session.csrf;
    if (session.recovered) {
      epoch++; cid = null; turns = []; render();
      $("main").classList.remove("comparing"); $("comparison-panel").hidden = true;
      $("comparison-results").replaceChildren();
      $("evidence-dialog").close(); $("quote").textContent="";
      $("provenance").replaceChildren(); $("original-access").replaceChildren(); $("graph-accessible").replaceChildren();
      if(graph)graph.destroy();graph=null;
      $("workspace-content").replaceChildren(); $("workspace-controls").replaceChildren();
      if (workspaceGraph) workspaceGraph.destroy(); workspaceGraph = null;
      $("chats").replaceChildren();
      message("Neue lokale Sitzung gestartet. Der abgelaufene Verlauf wurde gemäß Aufbewahrungsregel gelöscht.");
    }
    return session;
  })().finally(() => { recovery = null; });
  return recovery;
}
async function api(path, method = "GET", body, signal, retried = false) {
  const r = await fetch("/api/chat/" + path, {
    method, signal,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let d;
  try { d = await r.json(); }
  catch { throw Error("Die lokale Anwendung hat keine lesbare Antwort geliefert. Ihr bisheriger Verlauf bleibt erhalten. Bitte erneut versuchen."); }
  if (!r.ok && !retried && (r.status === 401 ||
      (r.status === 403 && d.error === "csrf_or_session_required"))) {
    const session = await renewSession();
    if (session.recovered && (path.startsWith("conversations/") || path === "scientific-evaluation/notes")) {
      const error = Error("Die Sitzung wurde erneuert. Eine neue Unterhaltung ist bereit.");
      error.sessionRenewed = true; throw error;
    }
    return api(path, method, body, signal, true);
  }
  if (!r.ok && r.status === 507) throw Error("Die sichere lokale Speicherreserve reicht gerade nicht aus. Die Anfrage konnte nicht sicher ausgeführt oder gespeichert werden. Ihr vorhandener Verlauf bleibt erhalten. Bitte lassen Sie ausreichend Platz bereitstellen und versuchen Sie es erneut.");
  if (!r.ok && r.status === 499) throw new DOMException("Generation cancelled", "AbortError");
  if (!r.ok && r.status === 504) throw Error("Das lokale Modell hat das Zeitlimit erreicht. Bitte erneut versuchen oder die Frage eingrenzen.");
  if (!r.ok) throw Error(r.status === 429
    ? "Die Recherche ist noch beschäftigt. Bitte gleich erneut versuchen."
    : r.status === 404 || r.status === 410
      ? "Dieser lokale Verlauf ist nicht mehr verfügbar. Bitte eine neue Unterhaltung starten."
      : "Die Anfrage konnte nicht abgeschlossen werden. Bitte Eingabe und verfügbare Methode prüfen.");
  return d;
}
function message(text) {
  $("status").textContent = text;
}
function download(name, value) {
  const u = URL.createObjectURL(
      new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
    ),
    a = el("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 500);
}
function action(text, run) {
  const b = el("button", text);
  b.type = "button";
  b.addEventListener("click", () =>
    Promise.resolve()
      .then(run)
      .catch((e) => message(e.message)),
  );
  return b;
}
async function list() {
  const chats = await api("conversations");
  $("chats").replaceChildren(
    ...chats.map((c, i) => {
      const li = el("li");
      const button = action(c.title || "Unterhaltung " + (chats.length - i), () => open(c.id));
      if (c.id === cid) button.setAttribute("aria-current", "true");
      li.append(button);
      return li;
    }),
  );
}
async function open(id) {
  epoch++;
  await cancelActive();
  cid = id;
  const version = epoch;
  const history = await api("conversations/" + id);
  if (version !== epoch) return;
  turns = history;
  render();
  if (!["/", "/research", "/compare"].includes(location.pathname)) await workspace();
  if (location.pathname === "/compare") await restoreComparison();
  else { $("main").classList.remove("comparing"); $("comparison-panel").hidden = true; }
  $("question").focus();
}
async function create() {
  epoch++;
  await cancelActive();
  const c = await api("conversations", "POST");
  cid = c.id;
  turns = [];
  $("main").classList.remove("comparing"); $("comparison-panel").hidden = true;
  render();
  await list();
  if (document.body.classList.contains("workbench")) await workspace();
  $("question").focus();
}
function render() {
  const target = $("turns");
  target.replaceChildren();
  if (!turns.length) {
    const welcome = el("section"); welcome.className = "empty-research";
    welcome.append(el("p", "KLIMA ASSISTANT"), el("h1", "Was möchten Sie verstehen?"),
      el("p", "Klimawissen erklären, kommunale Quellen recherchieren, Zusammenhänge entdecken."));
    const ideas = el("div"); ideas.className = "welcome-ideas";
    for (const [title, question] of [["Einfach erklärt", "Erkläre mir kommunale Wärmeplanung."],
      ["Mit Quellen recherchieren", "Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?"],
      ["Möglichkeiten entdecken", "Was kannst du mir denn sagen?"]]) {
      const button = action(title, () => { $("question").value = question; $("question").focus(); });
      button.append(el("span", question)); ideas.append(button);
    }
    welcome.append(ideas);
    target.append(welcome);
  }
  for (const t of turns) {
    const article = el("article");
    article.append(
      el("p", t.question),
      el("span", labels[t.answer_status] || t.answer_status),
    );
    article.append(el("p", `${t.generation_label || "Extraktive Baseline"} · ${t.query_plan?.method || "unbekannt"} · UNVALIDATED · ${Number(t.elapsed_seconds || 0).toFixed(3)} s`));
    article.firstChild.className = "question";
    article.children[1].className = "badge";
    article.children[1].dataset.state = t.answer_status;
    article.children[2].className = "turn-meta";
    if (!t.claims.length) {
      const prose=el("div"); prose.className="claim";
      const md=window.markdownit?.({html:false,linkify:false});
      if(md){md.disable("image");prose.innerHTML=md.render(t.answer);}else prose.textContent=t.answer;
      article.append(prose);
    }

    if (t.visualization_spec) article.append(renderVisualSpec(t, t.visualization_spec));

    if(t.general_background){
      const background=el("details");background.append(el("summary","Allgemeine fachliche Einordnung · Modellwissen"),el("p",t.general_background.answer));article.append(background);
    }
    for (const c of t.claims) {
      const p = el("div");
      const markdown = window.markdownit?.({html:false, linkify:false, typographer:false});
      if (markdown) {
        // HTML disabled; library validates dangerous URL protocols. Sources stay textContent.
        markdown.disable("image");
        p.innerHTML = markdown.render(c.text);
        p.querySelectorAll("a").forEach(a => a.rel = "noreferrer noopener");
      } else p.textContent = c.text;
      p.className = "claim";
      for (const e of c.evidence) {
        const b = action("Beleg prüfen ↗", () => inspect(t, e));
        b.className = "citation";
        p.append(b);
      }
      article.append(p);
    }
    for (const m of t.missing_aspects) article.append(el("p", "Offen: " + m));
    article.append(
      el(
        "p",
        "Geltungsbereich: " +
          ((t.context_labels || []).map(p=>p.name).join(", ") || "nicht festgelegt") +
          " · " +
          (t.context_scope.reference_year || "kein Bezugsjahr") +
          (t.inherited_scope ? " · aus vorheriger Frage übernommen" : ""),
      ),
    );
    article.lastChild.classList.add("turn-scope");
    const tools = el("div");
    tools.className = "tools";
    tools.append(
      action("Kopieren", () => navigator.clipboard.writeText(t.answer)),
      action("Export", () => download("research-turn.json", t)),
      action("Graph öffnen", () => location.assign(`/graph?chat=${cid}&turn=${t.turn_id}`)),
      action("Diagramm / Daten", () => location.assign(`/visualizations?chat=${cid}&turn=${t.turn_id}`)),
      action("Bearbeiten / neue Version", () => {
        $("question").value = t.question;
        $("question").dataset.parent = t.turn_id;
        $("question").focus();
        message("Neue abgeleitete Version; alter Turn bleibt erhalten.");
      }),
      action("Erneut versuchen", () => send(t.question, t.turn_id)),
      action("Feedback geben", () => openFeedback(t)),
      action("Unklar melden", () =>
        api(
          `conversations/${cid}/feedback/${t.turn_id}`,
          "POST",
          "unclear",
        ).then(() => message("Produktfeedback gespeichert; kein Human Gold.")),
      ),
    );
    if(t.answer_status === "ERROR" && t.diagnostics?.generation) tools.append(action(
      "Quellenbaseline erneut abrufen",async()=>{
        const before=$("answer-mode").value,oldMethod=$("method").value;
        $("answer-mode").value="extractive";
        $("method").value=t.query_plan.method === "graphrag" ? "graph" : t.query_plan.method;
        try { await send(t.question,t.turn_id); }
        finally { $("answer-mode").value=before; $("method").value=oldMethod; }
      }));
    const trace = el("details");
    trace.append(el("summary", "Research-Trace und Provenienz"));
    trace.append(
      el(
        "p",
        "Snapshot: " +
          t.dataset_snapshot +
          " · " +
          t.generation_provider +
          " · " +
          t.model_version,
      ),
      action("Maschinenlesbaren Trace herunterladen", () =>
        download("research-trace.json", t.trace),
      ),
    );
    if (t.query_plan) trace.append(el("p", `Query Plan: ${t.query_plan.intent} · ${t.query_plan.method} · ${t.query_plan.selection}`));
    trace.append(el("p", `Prompt: ${t.prompt_version} · Evidenzbudget: 8 Elemente / 24000 Zeichen · Claimprüfung: technische Spannen-/Scopeprüfung; kein semantischer Wahrheitsnachweis.`));
    if (t.claims.some(c => c.evidence_kind === "PLAN")) tools.append(action("Welche wurden bereits umgesetzt?", () => send("Welche wurden bereits umgesetzt?", t.turn_id)));
    const more=el("details"),moreTitle=el("summary","Mehr");more.className="message-more";more.append(moreTitle);
    for(const control of [...tools.children]) {
      const name=control.textContent;
      if(name==="Graph öffnen" && !t.graph?.edges?.length){control.remove();continue;}
      if(name==="Diagramm / Daten" && !t.claims.some(c=>c.facts?.quantities?.length)){control.remove();continue;}
      if(!["Kopieren","Erneut versuchen","Graph öffnen","Quellenbaseline erneut abrufen"].includes(name))more.append(control);
    }
    if(t.claims[0]?.evidence[0])tools.append(action("Quellen",()=>inspect(t,t.claims[0].evidence[0])));
    if(more.children.length>1)tools.append(more);
    more.append(trace);
    article.append(tools);
    target.append(article);
  }
  target.lastElementChild?.scrollIntoView({ block: "nearest" });
}
async function inspect(t, e) {
  const activeChat = cid, version = epoch;
  const current = await api(
    `conversations/${cid}/evidence/${t.turn_id}/${encodeURIComponent(e.evidence_id)}`,
  );
  if (cid !== activeChat || version !== epoch) return;
  const sourceDocument = t.graph?.nodes.find(n => n.document_id === current.document_id);
  $("evidence-title").textContent = sourceDocument?.label || "Originalgebundene Belegstelle";
  $("quote").textContent = current.quote;
  $("evidence-notice").textContent =
    "Extrahierte Passage, nicht unabhängig fachlich validiert. Original-Bodyhash/Seite nur anzeigen, wenn tatsächlich vorhanden.";
  $("provenance").replaceChildren(); $("original-access").replaceChildren();
  for (const [k, v] of Object.entries({
    Beleg: current.evidence_id,
    Dokument: current.document_id || "NOT_KNOWN",
    Unit: current.segment_id || "NOT_KNOWN",
    Chunk: current.chunk_id || "NOT_AVAILABLE",
    Extraktionsläufe: (current.extraction_run_ids || []).join(", ") || "NOT_KNOWN",
    Passagenhash: current.passage_sha256,
    Originalhash: current.source_sha256 || "NOT_KNOWN",
    Fundstelle: current.locator_kind,
    Gemeinde: current.municipality_ids.join(", "),
  }))
    $("provenance").append(el("dt", k), el("dd", v));
  if (current.source_sha256) {
    const archive = el("a", "Archiviertes Original öffnen");
    archive.href = `/api/chat/conversations/${cid}/original/${t.turn_id}/${encodeURIComponent(e.evidence_id)}`;
    archive.target = "_blank"; archive.rel = "noreferrer noopener";
    $("original-access").append(archive);
  }
  $("graph-accessible").replaceChildren();
  const g = t.graph || { nodes: [], edges: [] };
  $("graph-accessible").append(
    el(
      "p",
      `Begrenzter Antwortgraph: ${g.nodes.length} Knoten, ${g.edges.length} Kanten. Keine Vollständigkeitsbehauptung.`,
    ),
  );
  for (const edge of g.edges.slice(0, 24))
    $("graph-accessible").append(
      action(
        (edge.label || edge.relation_type || edge.kind || "Evidenzbindung") +
          " · EXTRACTED_UNVERIFIED",
        () => {
          const anchor = t.claims
            .flatMap((c) => c.evidence)
            .find((a) => (edge.evidence_ids || []).includes(a.evidence_id));
          if (anchor) return inspect(t, anchor);
        },
      ),
    );
  if (!$("evidence-dialog").open) $("evidence-dialog").showModal();
  if (graph) graph.destroy();
  if (window.cytoscape) {
    graph = cytoscape({
      container: $("graph-canvas"),
      elements: [
        ...g.nodes.slice(0, 32).map((n) => ({ data: { ...n, id: n.id,
          label: n.kind === "evidence" ? "Quellenpassage" :
            String(n.label || "Entität").length > 70 ? String(n.label).slice(0,67) + "…" : n.label,
        } })),
        ...g.edges.slice(0, 24).map((n) => ({ data: { ...n, id: n.id } })),
      ],
      layout: { name: "circle" },
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "#165941",
            "font-size": 12,
            "text-wrap": "wrap", "text-max-width": 120,
          },
        },
        {
          selector: "edge",
          style: {
            "line-color": "#879b8b",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
          },
        },
      ],
    });
    graph.on("tap", "edge", () =>
      message("Originalgebundene Belegstelle oben; Kantenstatus unverified."),
    );
  }
}
async function send(question, parent, retried = false) {
  if (controller) return;
  $("expert").open = false;
  $("main").classList.remove("comparing"); $("comparison-panel").hidden = true;
  if (!cid) await create();
  const id = cid,
    version = ++epoch;
  controller = new AbortController();
  activeRequest = {id: crypto.randomUUID(), chat: id};
  $("send").disabled = true;
  $("cancel").hidden = false;
  message("Antwort wird vorbereitet …");
  $("composer").setAttribute("aria-busy", "true"); $("status").dataset.busy = "true";
  let retryRecovered = false;
  try {
    const d = await api(
      `conversations/${id}/turns`,
      "POST",
      {
        question,
        request_id: activeRequest.id,
        parent_turn_id: parent || null,
        municipality_ids: $("scope")
          .value.split(",")
          .map((x) => x.trim())
          .filter(Boolean),
        reference_year: Number($("year").value) || null,
        mode: $("method").value || null,
        ...generationControls(),
        chat_mode: $("chat-mode").value,
        diagnostic_capture: $("diagnostic-capture").checked,
      },
      controller.signal,
    );
    if (version !== epoch) return;
    turns.push(d);
    render();
    $("question").value = "";
    delete $("question").dataset.parent;
    message(
      d.answer_status === "GENERAL_ANSWER" ? "Antwort abgeschlossen" : "Antwort abgeschlossen · Quellen sind einzeln prüfbar",
    );
  } catch (e) {
    retryRecovered = e.sessionRenewed === true;
    message(
      e.name === "AbortError"
        ? "Antwort abgebrochen. Der Server wurde zum Beenden der Generierung aufgefordert."
        : e.message,
    );
  } finally {
    controller = null;
    activeRequest = null;
    $("send").disabled = false;
    $("composer").setAttribute("aria-busy", "false"); $("status").dataset.busy = "false";
    $("cancel").hidden = true;
  }
  if (retryRecovered && !retried) await send(question, null, true);
}
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send(
    $("question").value,
    $("question").dataset.parent || turns.at(-1)?.turn_id,
  );
});
$("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    $("composer").requestSubmit();
  }
});
$("new-chat").addEventListener("click", () =>
  create().catch((e) => message(e.message)),
);
async function cancelActive() {
  if (!controller) return;
  const request = activeRequest;
  if (request) {
    try {
      await api(`conversations/${request.chat}/cancel/${request.id}`, "POST", {});
    } catch (e) { message("Abbruch konnte nicht bestätigt werden: " + e.message); }
  }
  controller?.abort();
}
$("cancel").addEventListener("click", async () => {
  epoch++;
  await cancelActive();
});
$("close-evidence").addEventListener("click", () =>
  $("evidence-dialog").close(),
);
$("delete-chat").addEventListener("click", async () => {
  if (
    cid &&
    confirm(
      "Diese lokale Unterhaltung und ihr Produktfeedback löschen? Lokale Notizen und Vergleichsbelege bleiben separat gespeichert.",
    )
  ) {
    const deletedChat = cid;
    epoch++; await cancelActive();
    await api("conversations/" + deletedChat, "DELETE");
    if (cid !== deletedChat) return;
    cid = null;
    turns = [];
    render();
    await list();
    if (document.body.classList.contains("workbench")) await workspace();
  }
});
document.querySelectorAll("[data-question]").forEach((b) =>
  b.addEventListener("click", () => {
    $("question").value = b.dataset.question;
    $("question").focus();
  }),
);
renewSession()
  .then(async (s) => {
    csrf = s.csrf;
    $("dataset-notice").textContent = s.fixture
      ? "Synthetische Forschungsumgebung · keine echten kommunalen Quellen."
      : s.notice || "Gebundener lokaler Bestand";
    if (!s.fixture) {
      $("question").placeholder = "Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?";
      const starters = document.querySelectorAll("[data-question]");
      if (starters[0]) { starters[0].dataset.question = $("question").placeholder; starters[0].textContent = "Reale Wärmeplanung untersuchen"; }
      if (starters[1]) { starters[1].dataset.question = "Welche Hitzeinformationen sind in München dokumentiert?"; starters[1].textContent = "Hitzeinformationen München recherchieren"; }
    }
    $("answer-mode").options[0].disabled = s.provider === "deterministic_extractive";
    $("answer-mode").value = s.provider === "deterministic_extractive" ? "extractive" : "configured";
    $("snapshot").textContent = s.snapshot;
    $("provider-notice").textContent = `Assistant: ${s.assistant_model || s.provider} · Allgemeine Erklärung: ${s.general_model || "Baseline / nicht verfügbar"} · Forschungsbaseline separat unter Einstellungen. Keine Qualitätsrangfolge.`;
    if (location.pathname === "/compare") $("expert").open = true;
    if (location.pathname === "/research") {
      $("expert").open = true;
      document
        .querySelector("nav [aria-current]")
        .removeAttribute("aria-current");
      document
        .querySelector('nav a[href="/research"]')
        .setAttribute("aria-current", "page");
    }
    await loadMethods();
    await list();
    if (["/", "/research", "/compare"].includes(location.pathname)) {
      const chats = await api("conversations");
      if (chats.length) await open(chats[0].id); else render();
    }
    if (!["/", "/research", "/compare"].includes(location.pathname)) {
      document.body.classList.add("workbench");
      document.querySelector("nav [aria-current]")?.removeAttribute("aria-current");
      document.querySelector(`nav a[href="${location.pathname}"]`)?.setAttribute("aria-current", "page");
      const requested = new URLSearchParams(location.search).get("chat");
      const chats = await api("conversations");
      if (requested || chats.length) await open(requested || chats[0].id);
      else await workspace();
    }
  })
  .catch((e) => { render(); message(e.message); });

let searchEpoch = 0;
$("chat-search").addEventListener("input", async () => {
  const version = ++searchEpoch;
  try {
    const chats = await api("conversations?q=" + encodeURIComponent($("chat-search").value));
    if(version !== searchEpoch) return;
    $("chats").replaceChildren(...chats.map(c => {
      const li = el("li"); li.append(action(c.title || c.at, () => open(c.id))); return li;
    }));
  } catch(e) { message(e.message); }
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key === "k") {
    e.preventDefault(); $("question").focus();
  }
});
// Plain-language feedback (klima-feedback-v2); never changes sources or gold labels.
const FEEDBACK_CATEGORIES = [
  ["CORRECT", "Antwort ist richtig"], ["WRONG", "Antwort ist falsch"],
  ["MISSING_INFORMATION", "Es fehlt etwas"], ["WRONG_SOURCE", "Quelle passt nicht"],
  ["WRONG_MUNICIPALITY", "Falsche Gemeinde"], ["WRONG_TIME", "Falscher Zeitpunkt"],
  ["MISLEADING_VISUALIZATION", "Diagramm ist irreführend"], ["UNCLEAR", "Unverständlich"],
  ["POOR_CONVERSATION", "Hat mich falsch verstanden"], ["TECHNICAL_PROBLEM", "Technisches Problem"],
];
function openFeedback(t) {
  const dialog = el("dialog"); dialog.setAttribute("aria-label", "Feedback zur Antwort");
  const form = el("form"); form.method = "dialog";
  const category = el("select"); category.setAttribute("aria-label", "Was stimmt nicht?");
  FEEDBACK_CATEGORIES.forEach(([v, l]) => category.append(new Option(l, v)));
  const target = el("select"); target.setAttribute("aria-label", "Bezieht sich auf");
  target.append(new Option("die ganze Antwort", "answer|"));
  t.claims.forEach((c, i) => target.append(new Option("Aussage " + (i + 1) + ": " + c.text.slice(0, 60), "claim|" + c.claim_id)));
  if (t.visualization_spec) target.append(new Option("die Visualisierung", "visualization|" + t.turn_id));
  const comment = el("textarea"); comment.rows = 4; comment.maxLength = 2000;
  comment.setAttribute("aria-label", "Was sollte anders sein? (optional)");
  comment.placeholder = "Was sollte anders sein? (optional)";
  const send = el("button", "Feedback senden"); send.type = "submit";
  const cancel = el("button", "Abbrechen"); cancel.type = "button"; cancel.addEventListener("click", () => dialog.close());
  form.append(el("h3", "Feedback zur Antwort"), el("p", "Ihr Hinweis wird geprüft. Er ändert keine Quellen automatisch."),
    el("label", "Was stimmt nicht?"), category, el("label", "Bezieht sich auf"), target, comment, send, cancel);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const [kind, id] = target.value.split("|");
    try {
      await api(`conversations/${cid}/feedback-v2/${t.turn_id}`, "POST",
        { category: category.value, target_kind: kind, target_id: id || null, comment: comment.value });
      dialog.close(); message("Danke – Ihr Feedback wurde gespeichert und wird geprüft.");
    } catch { message("Feedback konnte nicht gespeichert werden. Bitte später erneut versuchen."); }
  });
  dialog.append(form); document.body.append(dialog); dialog.addEventListener("close", () => dialog.remove());
  dialog.showModal(); category.focus();
}

// Deterministic renderer for klima-visual-spec-v1: data only, no generated code (PRD R6).
function renderTimeline(t, spec) {
  const box = el("section"); box.className = "visual-spec";
  box.setAttribute("aria-label", spec.title);
  box.append(el("h4", spec.title), el("p", "Zeitraum: " + spec.selection_rule));
  const anchors = t.claims.flatMap(c => c.evidence);
  const list = el("ol"); list.className = "visual-timeline";
  for (const r of spec.rows) {
    const item = el("li"); item.dataset.modality = r.modality;
    const when = el("time", r.event_time + ({DAY: "", MONTH: " (nur Monat bekannt)", YEAR: " (nur Jahr bekannt)"}[r.granularity] ?? ""));
    when.dateTime = r.event_time;
    const head = el("div"); head.append(when, el("strong", " " + r.label), el("span", " · " + r.name + " · " + (r.modality === "PLANNED_OR_REQUIRED" ? "geplant/vorgeschrieben" : r.modality === "REPORTED_AS_HAPPENED" ? "als erfolgt berichtet" : "Modalität unklar")));
    item.append(head, el("p", r.statement));
    const anchor = anchors.find(a => r.evidence_ids.includes(a.evidence_id));
    if (anchor) item.append(action("Beleg prüfen ↗", () => inspect(t, anchor)));
    list.append(item);
  }
  const caveats = el("ul"); caveats.className = "visual-caveats";
  spec.caveats.forEach(c => caveats.append(el("li", c)));
  box.append(list, caveats, action("Daten exportieren (JSON)", () => download("timeline-spec.json", spec)));
  return box;
}

const SVGNS = "http://www.w3.org/2000/svg";
function svgEl(name, attrs = {}) {
  const node = document.createElementNS(SVGNS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}
const STATUS_CLASS = {"abgeschlossen": "st-done", "im Prozess": "st-progress", "Stand unbekannt": "st-unknown", "kein Eintrag": "st-none"};

function specFrame(spec) {
  const box = el("section"); box.className = "visual-spec"; box.setAttribute("aria-label", spec.title);
  box.append(el("h4", spec.title), el("p", "Analysefrage: " + spec.analytic_question));
  if (spec.external_dataset?.citation) box.append(el("p", "Quelle: " + spec.external_dataset.citation + " (Stand " + spec.external_dataset.dataset_date + ")"));
  return box;
}
function caveatList(spec) {
  const list = el("ul"); list.className = "visual-caveats"; spec.caveats.forEach(c => list.append(el("li", c))); return list;
}

function renderMap(t, spec) {
  const box = specFrame(spec);
  const pts = spec.rows.filter(r => r.lon !== null && r.lat !== null);
  const k = 120, cos = Math.cos(49 * Math.PI / 180);
  const x = lon => (lon - 8.9) * cos * k, y = lat => (50.6 - lat) * k;
  const svg = svgEl("svg", {viewBox: `0 0 ${Math.ceil(5 * cos * k)} ${Math.ceil(3.4 * k)}`, class: "visual-map", role: "img",
    "aria-label": `Punktkarte mit ${pts.length} Gemeinden; Kategorien: ` + spec.categories.map(c => `${c} ${spec.rows.filter(r => r.category === c).length}`).join(", ")});
  const detail = el("p", "Punkt anklicken oder mit Tab ansteuern, um Details zu sehen."); detail.className = "visual-detail"; detail.setAttribute("aria-live", "polite");
  for (const r of pts) {
    const c = svgEl("circle", {cx: x(r.lon).toFixed(1), cy: y(r.lat).toFixed(1), r: pts.length > 300 ? 2.2 : 5, class: "map-point " + (STATUS_CLASS[r.category] || "st-none"), tabindex: 0});
    const title = svgEl("title"); title.textContent = `${r.name}: ${r.category}`; c.append(title);
    const show = () => { detail.textContent = `${r.name} (AGS ${r.ags}, ${r.district || "Landkreis unbekannt"}) · KWW-Status: ${r.category} · eigene Quellen: ${r.coverage_level || "unbekannt"}${r.coordinate_ambiguous ? " · Koordinate mehrdeutig" : ""}`; };
    c.addEventListener("click", show); c.addEventListener("focus", show);
    svg.append(c);
  }
  const legend = el("ul"); legend.className = "visual-legend";
  for (const cat of spec.categories) { const li = el("li", `${cat} (${spec.rows.filter(r => r.category === cat).length})`); li.className = STATUS_CLASS[cat]; legend.append(li); }
  const table = el("details"); table.append(el("summary", "Als Tabelle anzeigen"),
    dataTable(["Gemeinde", "AGS", "Landkreis", "KWW-Status", "Eigene Quellen"], spec.rows.slice(0, 500).map(r => [r.name, r.ags, r.district || "—", r.category, r.coverage_level || "—"])));
  box.append(svg, legend, detail, table, caveatList(spec), action("Daten exportieren (JSON)", () => download("map-spec.json", spec)));
  return box;
}

function renderLine(t, spec) {
  const box = specFrame(spec);
  const W = 640, H = 260, P = 40, xs = spec.series.map(p => p.x), ys = spec.series.map(p => p.y);
  const maxY = Math.max(1, ...ys), minX = Math.min(...xs), maxX = Math.max(...xs, minX + 1);
  const px = v => P + (v - minX) / (maxX - minX) * (W - 2 * P), py = v => H - P - v / maxY * (H - 2 * P);
  const svg = svgEl("svg", {viewBox: `0 0 ${W} ${H}`, class: "visual-line", role: "img",
    "aria-label": spec.measure.label + ": " + spec.series.map(p => `${p.x}: ${p.y}`).join(", ")});
  svg.append(svgEl("line", {x1: P, y1: H - P, x2: W - P, y2: H - P, class: "axis"}), svgEl("line", {x1: P, y1: P, x2: P, y2: H - P, class: "axis"}));
  svg.append(svgEl("polyline", {points: spec.series.map(p => `${px(p.x)},${py(p.y)}`).join(" "), class: "series"}));
  for (const p of spec.series) {
    const c = svgEl("circle", {cx: px(p.x), cy: py(p.y), r: 4, class: "series-point", tabindex: 0});
    const ti = svgEl("title"); ti.textContent = `${p.x}: ${p.y} (+${p.added})`; c.append(ti); svg.append(c);
    const lab = svgEl("text", {x: px(p.x), y: H - P + 16, class: "axis-label", "text-anchor": "middle"}); lab.textContent = p.x; svg.append(lab);
  }
  const top = svgEl("text", {x: P - 6, y: P + 4, class: "axis-label", "text-anchor": "end"}); top.textContent = maxY; svg.append(top);
  const zero = svgEl("text", {x: P - 6, y: H - P, class: "axis-label", "text-anchor": "end"}); zero.textContent = "0"; svg.append(zero);
  box.append(svg, el("p", "Berechnung: " + spec.computation),
    dataTable(["Jahr", "Neu", "Kumuliert"], spec.series.map(p => [p.x, p.added, p.y])), caveatList(spec),
    action("Daten exportieren (JSON)", () => download("line-spec.json", spec)));
  return box;
}

function renderAggregate(t, spec) {
  const box = specFrame(spec);
  const cats = ["abgeschlossen", "im Prozess", "Stand unbekannt", "kein Eintrag"];
  box.append(el("p", "Berechnung: " + spec.computation));
  const wrap = el("div"); wrap.className = "visual-table";
  wrap.append(dataTable([spec.group_by === "district" ? "Landkreis" : "Regierungsbezirk", "Gemeinden", ...cats, "Anteil abgeschlossen"],
    spec.rows.map(r => [r.name, r.municipalities, ...cats.map(c => r.counts[c]), r.share_completed === null ? "—" : (100 * r.share_completed).toFixed(1) + " %"])));
  box.append(wrap, caveatList(spec), action("Daten exportieren (JSON)", () => download("aggregate-spec.json", spec)));
  return box;
}

function renderNetwork(t, spec) {
  const box = specFrame(spec);
  const holder = el("div"); holder.className = "visual-network"; holder.setAttribute("role", "img");
  holder.setAttribute("aria-label", `Netzwerk mit ${spec.nodes.length} Knoten und ${spec.edges.length} Kanten`);
  const detail = el("p", "Kante oder Knoten anklicken für Herkunft."); detail.className = "visual-detail"; detail.setAttribute("aria-live", "polite");
  box.append(holder, detail);
  const table = el("details"); table.append(el("summary", "Als Tabelle anzeigen"),
    dataTable(["Von", "Beziehung", "Zu", "Evidenzklasse", "Status"], spec.edges.map(e => [
      spec.nodes.find(n => n.id === e.source)?.label || e.source, e.label,
      spec.nodes.find(n => n.id === e.target)?.label || e.target, e.evidence_class, e.status])));
  box.append(table, caveatList(spec), action("Daten exportieren (JSON)", () => download("network-spec.json", spec)));
  setTimeout(() => {
    if (!window.cytoscape || !holder.isConnected) return;
    const cy = cytoscape({container: holder, elements: [
      ...spec.nodes.map(n => ({data: {id: n.id, label: n.label, kind: n.kind}})),
      ...spec.edges.map((e, i) => ({data: {id: "e" + i, source: e.source, target: e.target, label: e.label, cls: e.evidence_class}}))],
      layout: {name: "cose", animate: false},
      style: [
        {selector: "node", style: {label: "data(label)", "font-size": 10, "background-color": "#2f6f8f", color: "#123"}},
        {selector: "node[kind='association']", style: {"background-color": "#d08a1c", shape: "round-rectangle"}},
        {selector: "node[kind='organization']", style: {"background-color": "#8c97a3", shape: "diamond"}},
        {selector: "node[kind='status']", style: {"background-color": "#5a8f4e", shape: "round-tag"}},
        {selector: "edge", style: {label: "data(label)", "font-size": 8, width: 1.5, "curve-style": "bezier", "target-arrow-shape": "triangle"}},
        {selector: "edge[cls='CANDIDATE_RELATION']", style: {"line-style": "dashed"}},
      ]});
    cy.on("tap", "edge", ev => { const e = spec.edges[Number(ev.target.id().slice(1))];
      const p = e.provenance || {};
      const where = p.quote ? ` · Beleg: „${p.quote}“` : p.kww_row_sha256 ? ` · KWW-Zeile ${String(p.kww_row_sha256).slice(0, 12)}…` : "";
      const src = p.source_sha256 ? ` · Quelle ${String(p.source_sha256).slice(0, 12)}… · Relation ${String(p.relation_id || "").slice(0, 12)}…` : "";
      detail.textContent = `${e.label} · ${e.evidence_class} · ${e.status}` + where + src; });
    cy.on("tap", "node", ev => { detail.textContent = `${ev.target.data("label")} (${ev.target.data("kind")})`; });
  }, 0);
  return box;
}

function renderVisualSpec(t, spec) {
  if (spec.kind === "network") return renderNetwork(t, spec);
  if (spec.kind === "timeline") return renderTimeline(t, spec);
  if (spec.kind === "map") return renderMap(t, spec);
  if (spec.kind === "line") return renderLine(t, spec);
  if (spec.kind === "aggregate_table") return renderAggregate(t, spec);
  const box = el("section"); box.className = "visual-spec";
  box.setAttribute("aria-label", spec.title);
  box.append(el("h4", spec.title), el("p", "Analysefrage: " + spec.analytic_question));
  if (spec.selection_rule) box.append(el("p", "Auswahlregel: " + spec.selection_rule));
  const switcher = el("div"); switcher.className = "visual-switch"; switcher.setAttribute("role", "group");
  switcher.setAttribute("aria-label", "Darstellung wählen");
  const view = el("div");
  const anchors = t.claims.flatMap(c => c.evidence);
  const sourceButtons = row => {
    const cell = el("span");
    row.evidence_ids.forEach((id, i) => {
      const anchor = anchors.find(a => a.evidence_id === id);
      if (anchor) cell.append(action("Beleg " + (i + 1), () => inspect(t, anchor)));
    });
    if (!row.evidence_ids.length) cell.append(document.createTextNode("Lücke – keine passende Belegstelle"));
    return cell;
  };
  let sortKey = null, ascending = true;
  const columns = [
    ["Gemeinde", r => r.name], ["Landkreis", r => r.district || "unbekannt"],
    ["Einwohner*", r => r.population?.value ?? "unbekannt"],
    [spec.measure.label, r => r[spec.measure.field]],
    ["Belegte Aussage", r => {
      const text = r.statement || "—", short = text.length > 240 ? text.slice(0, 240) + " …" : text;
      return short + (r.shared_source_with.length ? " (Quelle geteilt mit " + r.shared_source_with.join(", ") + ")" : "");
    }],
  ];
  const table = () => {
    const rows = [...spec.rows];
    if (sortKey !== null) rows.sort((a, b) => {
      const x = columns[sortKey][1](a), y = columns[sortKey][1](b);
      return (x > y ? 1 : x < y ? -1 : 0) * (ascending ? 1 : -1);
    });
    const tableEl = dataTable([...columns.map(c => c[0]), "Quellen"], rows.map(r => [...columns.map(c => c[1](r)), sourceButtons(r)]));
    tableEl.querySelectorAll("th").forEach((th, i) => {
      if (i >= columns.length) return;
      const sorter = action(th.textContent, () => { ascending = sortKey === i ? !ascending : true; sortKey = i; draw("table"); });
      th.textContent = ""; th.append(sorter);
      th.setAttribute("aria-sort", sortKey === i ? (ascending ? "ascending" : "descending") : "none");
    });
    const wrap = el("div"); wrap.className = "visual-table"; wrap.append(tableEl); return wrap;
  };
  const bars = () => {
    const figure = el("figure"), max = Math.max(1, ...spec.rows.map(r => r[spec.measure.field]));
    const W = 560, rowH = 26, L = 150;
    const svg = svgEl("svg", {viewBox: `0 0 ${W} ${spec.rows.length * rowH + 10}`, class: "visual-bars", role: "img",
      "aria-label": spec.measure.label + ": " + spec.rows.map(r => `${r.name} ${r[spec.measure.field]}`).join(", ")});
    spec.rows.forEach((r, i) => {
      const v = r[spec.measure.field], y = i * rowH + 5;
      const name = svgEl("text", {x: 0, y: y + 15, class: "axis-label"}); name.textContent = r.name; svg.append(name);
      svg.append(svgEl("rect", {x: L, y, width: Math.max(1, (W - L - 50) * v / max), height: 16, class: "bar"}));
      const val = svgEl("text", {x: L + Math.max(1, (W - L - 50) * v / max) + 6, y: y + 13, class: "axis-label"}); val.textContent = v; svg.append(val);
    });
    figure.append(svg, el("figcaption", `${spec.measure.label} (${spec.measure.unit}); Achse beginnt bei 0.`));
    return figure;
  };
  const draw = kind => {
    view.replaceChildren(kind === "bar" ? bars() : table());
    switcher.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kind === kind)));
  };
  for (const [kind, label] of [["table", "Tabelle"], ["bar", "Balken"]]) {
    const b = action(label, () => draw(kind)); b.dataset.kind = kind; switcher.append(b);
  }
  const caveats = el("ul"); caveats.className = "visual-caveats";
  spec.caveats.forEach(c => caveats.append(el("li", c)));
  box.append(switcher, view, caveats,
    action("Daten exportieren (JSON)", () => download("visualization-spec.json", spec)));
  draw("table");
  return box;
}

function dataTable(headers, rows) {
  const table = el("table"), head = el("thead"), tr = el("tr"), body = el("tbody");
  for (const name of headers) { const th = el("th", name); th.scope = "col"; tr.append(th); }
  head.append(tr); table.append(head, body);
  for (const row of rows) {
    const line = el("tr");
    for (const value of row) {
      const td = el("td"); td.append(value instanceof Node ? value : document.createTextNode(String(value ?? "UNKNOWN"))); line.append(td);
    }
    body.append(line);
  }
  return table;
}
async function workspace() {
  const path = location.pathname, workspaceVersion = epoch, workspaceChat = cid;
  if (workspaceGraph) workspaceGraph.destroy(); workspaceGraph = null;
  $("workspace-graph").replaceChildren();
  const content = $("workspace-content"), controls = $("workspace-controls");
  content.replaceChildren(); controls.replaceChildren();
  $("workspace-panel").hidden = false;
  const wanted = new URLSearchParams(location.search).get("turn");
  const t = turns.find(t => t.turn_id === wanted) || turns.at(-1);
  $("workspace-notice").textContent = "Gebundener Antwortstand; keine unabhängig geprüfte Vollständigkeit.";
  if (path === "/experiments") {
    $("workspace-title").textContent = "Experimente und Evaluationsgrenzen";
    const overview = await api("experiments");
    if (workspaceVersion !== epoch || workspaceChat !== cid) return;
    content.append(el("p", "UNVALIDATED · gemessene Ausführung ist keine fachliche Validierung. Historische Studien werden hier nicht zusammengeführt."));
    controls.append(action("Experimentübersicht exportieren", () => download("experiments.json", overview)));
    content.append(dataTable(["Versuch", "Snapshot", "Methoden", "Laufzeit", "Fehler"], overview.experiments.map(r=>[
      r.id, r.configuration.snapshot, r.order.join(", "),
      r.results.map(a=>a.method+": "+a.elapsed_seconds.toFixed(3)+" s").join(" · "),
      r.results.filter(a=>a.status==="ERROR").length
    ])));
    content.append(dataTable(["Metrik", "Wert", "Referenzstatus"],Object.entries(overview.quality_metrics).map(([name,m])=>[name,"Nicht ausgewertet",m.reason])));
    await scientificDashboard(content, controls);
    content.append(el("p", overview.timing_limits),el("p", "GraphRAG-Überlegenheit: nicht nachgewiesen. Gleiche SQL-/Graphrelationen bleiben ein begrenzender historischer Befund."));
    return;
  }
  if (path === "/settings") {
    $("workspace-title").textContent = "Aktive Methoden und Modelle";
    const config = await api("settings");
    if (workspaceVersion !== epoch || workspaceChat !== cid) return;
    const names = {answer_generation:"Antwortmodell", information_extraction:"Information Extraction und aktiver Index", retrieval_ranking:"Retrieval und Ranking", verification_evaluation:"Verifikation und Evaluation"};
    content.append(el("p", "Snapshot: " + config.snapshot));
    if(config.model_roles)content.append(dataTable(["Modellrolle","Modell","Status"],Object.entries(config.model_roles).map(([role,m])=>[role,m?.model || "Nicht verfügbar",m?.qualification || "Nicht freigegeben"])));
    for (const [key, title] of Object.entries(names)) {
      const section = el("section"); section.append(el("h3", title));
      section.append(dataTable(["Einstellung", "Aktiver Wert"], Object.entries(config[key]).map(([field, value]) => [field, value === null ? "Nicht bekannt" : typeof value === "object" ? JSON.stringify(value) : String(value)])));
      content.append(section);
    }
    content.append(el("p", "Modelländerungen sind erst nach expliziter Qualifikation verfügbar. Derzeit keine interaktive Modellfreigabe; Konfiguration über den dokumentierten lokalen Providervertrag."));
    content.append(el("p", "IE-Modellwechsel erfordern einen separaten qualifizierten Lauf. Bestehende Indizes werden niemals durch diese Ansicht verändert."));
    return;
  }
  if (path === "/coverage") {
    $("workspace-title").textContent = "Datenabdeckung";
    const coverageConfig = await api("settings");
    if (workspaceVersion !== epoch || workspaceChat !== cid) return;
    if (coverageConfig.fixture) content.append(el("p", "Der aktive synthetische Bestand erlaubt keine Aussage über Bayern."));
    let cov = null;
    try { cov = await api("../coverage/summary"); } catch { cov = null; }
    if (workspaceVersion !== epoch || workspaceChat !== cid) return;
    if (!cov) {
      content.append(el("p", "Für den aktiven Snapshot ist keine Coverage-Matrix eingebunden."));
      return;
    }
    content.append(el("p", `${cov.municipalities} Gemeinden im Verzeichnis, ${cov.identity_from_official_list} mit amtlicher Identität. ${cov.semantics}`));
    content.append(dataTable(["Erschließungsstufe", "Gemeinden"], cov.levels.map(l => [l.label, l.count])));
    content.append(el("h3", "Nach Regierungsbezirk"));
    content.append(dataTable(["Regierungsbezirk", ...cov.levels.map(l => l.label)], cov.by_region.map(r => [r.region, ...cov.levels.map(l => r[l.id])])));
    content.append(el("p", "Gesperrt: " + Object.entries(cov.blocked).map(([k, v]) => `${k === "ROBOTS_OR_ACCESS_RULES" ? "robots.txt/Zugriffsregeln" : "Domain nicht amtlich bestätigt"}: ${v}`).join(" · ")));
    const search = el("input"); search.placeholder = "Gemeinde oder AGS suchen"; search.setAttribute("aria-label", "Gemeinde oder AGS suchen");
    const results = el("div");
    const find = async () => {
      const d = await api("../coverage/municipalities?q=" + encodeURIComponent(search.value) + "&limit=25");
      const label = Object.fromEntries(cov.levels.map(l => [l.id, l.label]));
      results.replaceChildren(dataTable(["Gemeinde", "AGS", "Landkreis", "Stufe", "Dokumente", "Wärmeplanungsstellen", "Erwähnungen anderswo", "Sperrgrund", "Letzter Abruf"],
        d.items.map(r => [r.name, r.ags, r.district, label[r.level] || r.level, r.documents, r.topic_passages, r.mentions_in_other_frames, r.blocking || "—", (r.last_request_at || "—").slice(0, 10)])));
    };
    search.addEventListener("input", () => { clearTimeout(search.timer); search.timer = setTimeout(find, 250); });
    content.append(el("h3", "Gemeinde nachschlagen"), search, results);
    find();
    return;
  }
  $("workspace-title").textContent = path === "/graph" ? "Knowledge Graph" : "Visualizations";
  if (!t) { content.append(el("p", "Noch keine Antwort vorhanden. Stellen Sie im Chat eine Frage und öffnen Sie deren Graph oder Daten.")); return; }
  if (path === "/visualizations") {
    const spec = await api(`conversations/${cid}/visualization/${t.turn_id}`);
    if (workspaceVersion !== epoch || workspaceChat !== cid) return;
    content.append(el("h3", spec.title), el("p", `${spec.status} · Snapshot ${spec.snapshot} · Zeitraum ${spec.period} · Aggregation ${spec.aggregation}`));
    controls.append(action("Datensatz exportieren", () => download("visualization.json", spec)));
    if (spec.chart_allowed) {
      const row = spec.rows[0], chart = el("figure"), bar = el("div");
      bar.className = "observation-bar"; bar.setAttribute("role", "img");
      bar.setAttribute("aria-label", "Einzelwert: " + row.original_value);
      chart.append(bar, el("figcaption", `${row.original_value} · ${row.modality} · Einzelbeobachtung, keine Vergleichsskala`)); content.append(chart);
    }
    content.append(dataTable(["Wert", "Einheit", "Modalität", "Gemeinde", "Beleg"], spec.rows.map(row => [
      row.value, row.unit, row.modality, row.municipality_ids.join(", "),
      action("Originalspanne", () => inspect(t, t.claims.flatMap(c => c.evidence).find(e => e.evidence_id === row.evidence_id)))
    ])));
    if (!spec.rows.length) content.append(el("p", "Keine sicher typisierten Zahlen in den qualifizierten Passagen. Keine Zeitreihe erzeugt."));
    spec.caveats.forEach(c => content.append(el("p", c)));
    return;
  }
  const relationNames = {COMMISSIONED_FOR:"beauftragt für", FUNDS:"finanziert", AUTHORS:"erstellt", ADOPTED_ON:"beschlossen am", FUNDING_DURING:"Förderzeitraum", TARGETS:"Zielbezug", IMPLEMENTS:"setzt um"};
  const originalGraph = t.graph || {nodes: [], edges: []};
  const anchors = t.claims.flatMap(c => c.evidence);
  const anchorFor = edge => anchors.find(a => (edge.evidence_ids || []).includes(a.evidence_id));
  const g = { ...originalGraph,
    nodes: originalGraph.nodes.map((n, i) => ({...n, label: n.kind === "evidence" ? "Quellenpassage " + (i + 1) : n.label || "Entität " + (i + 1)})),
    edges: originalGraph.edges.filter(e => e.evidence_ids?.length && e.evidence_ids.every(id => anchors.some(a => a.evidence_id === id)))
      .map(e => ({...e, label: relationNames[e.label || e.relation_type] || e.label || e.relation_type || (e.kind === "evidence_link" ? "Quellenherkunft" : e.kind)}))
  };
  const search = el("input"); search.placeholder = "Knoten suchen"; search.setAttribute("aria-label", "Knoten suchen");
  const relation = el("select"); relation.setAttribute("aria-label", "Relationstyp");
  for (const name of ["Alle Relationen", ...new Set(g.edges.map(e => e.label || e.kind))]) relation.append(el("option", name));
  const layout = el("select"); layout.setAttribute("aria-label", "Graphlayout");
  for (const name of ["circle", "grid", "breadthfirst"]) layout.append(el("option", name));
  const focus = el("select"); focus.setAttribute("aria-label", "Nachbarschaft einer Entität"); focus.append(new Option("Gesamter Antwortgraph", ""));
  g.nodes.forEach(n => focus.append(new Option(n.label, n.id)));
  const depth = el("select"); depth.setAttribute("aria-label", "Nachbarschaftstiefe");
  [1,2,3].forEach(d => depth.append(new Option(d + " Beziehungsschritte", String(d))));
  const type = el("select"); type.setAttribute("aria-label", "Knotentyp"); type.append(new Option("Alle Knotentypen", ""));
  [...new Set(g.nodes.map(n => n.kind))].filter(Boolean).forEach(k => type.append(new Option(k,k)));
  const municipality = el("select"); municipality.setAttribute("aria-label", "Gemeindegrenze"); municipality.append(new Option("Alle belegten Gemeinden", ""));
  [...new Set(anchors.flatMap(a=>a.municipality_ids))].forEach(k=>municipality.append(new Option(k,k)));
  const year = el("select"); year.setAttribute("aria-label", "Jahresnennung im Beleg"); year.append(new Option("Alle Zeitbezüge", ""));
  [...new Set(anchors.flatMap(a=>a.quote.match(/\b(?:19|20)\d{2}\b/g)||[]))].sort().forEach(y=>year.append(new Option(y,y)));
  const filters = el("details"), filterTitle = el("summary", "Filter und Nachbarschaft");
  filters.append(filterTitle, relation, type, municipality, year, focus, depth);
  const graphTools=el("div"); graphTools.className="graph-zoom";
  graphTools.append(action("Vergrößern",()=>workspaceGraph?.zoom(workspaceGraph.zoom()*1.25)),action("Verkleinern",()=>workspaceGraph?.zoom(workspaceGraph.zoom()/1.25)),action("Einpassen",()=>workspaceGraph?.fit(undefined,50)));
  controls.append(search, layout, filters, graphTools,
    action("Graph exportieren", () => download("answer-graph.json", {...g, active_filters:{search:search.value,relation:relation.value,type:type.value,municipality:municipality.value,year:year.value,root:focus.value,depth:depth.value}})),
    action("PNG exportieren", () => { if (!workspaceGraph) return; const u=URL.createObjectURL(workspaceGraph.png({output:"blob",bg:"#ffffff",full:true,maxWidth:2048,maxHeight:2048})); const a=el("a");a.href=u;a.download="answer-graph.png";a.click();setTimeout(()=>URL.revokeObjectURL(u),500); }));

  const corpusRoot = g.nodes.find(n => n.entity_id)?.entity_id;
  if (corpusRoot) controls.append(action("Im Korpus erweitern", () => {
    const params = new URLSearchParams({root:corpusRoot});
    if(t.context_scope.municipality_ids.length===1)params.set('municipality',t.context_scope.municipality_ids[0]);
    if(t.context_scope.reference_year)params.set('year',t.context_scope.reference_year);
    location.assign('/corpus-graph?'+params);
  }));
  const redraw = () => {
    const matching = new Set(g.nodes.filter(n => String(n.label || n.id).toLocaleLowerCase().includes(search.value.toLocaleLowerCase())).map(n => n.id));
    let edges = g.edges.filter(e => (matching.has(e.source) || matching.has(e.target)) && (relation.selectedIndex === 0 || (e.label || e.kind) === relation.value));
    edges = edges.filter(e => {
      const a = anchorFor(e);
      return a && (!municipality.value || a.municipality_ids.includes(municipality.value)) &&
        (!year.value || (a.quote.match(/\b(?:19|20)\d{2}\b/g)||[]).includes(year.value)) &&
        (!type.value || [e.source,e.target].some(id=>g.nodes.find(n=>n.id===id)?.kind===type.value));
    });
    if (focus.value) {
      const visited = new Set([focus.value]);
      for (let step=0;step<Number(depth.value);step++) {
        const next = new Set(visited);
        edges.forEach(e=>{if(visited.has(e.source)||visited.has(e.target)){next.add(e.source);next.add(e.target);}});
        next.forEach(n=>visited.add(n));
      }
      edges = edges.filter(e=>visited.has(e.source)&&visited.has(e.target));
    }
    const ids = new Set(edges.flatMap(e => [e.source, e.target]));
    const nodes = g.nodes.filter(n => ids.has(n.id));
    if (workspaceGraph) workspaceGraph.destroy(); workspaceGraph = null;
    if (window.cytoscape && nodes.length) workspaceGraph = cytoscape({container: $("workspace-graph"),
      elements: [...nodes.map(n => ({data:n})), ...edges.map(e => ({data:e}))],
      layout: {name:layout.value,padding:50,spacingFactor:1.4,animate:false}, style:[{selector:"node",style:{label:"data(label)","background-color":"#165941","font-size":14,"text-wrap":"wrap","text-max-width":160,"text-valign":"bottom","text-margin-y":10,"width":40,"height":40}},{selector:'node[kind="evidence"]',style:{"background-color":"#7150a0",shape:"roundrectangle"}},{selector:'node[kind="document"]',style:{"background-color":"#365e91",shape:"rectangle"}},{selector:"edge",style:{label:"data(label)","font-size":11,"text-background-color":"#fcfdff","text-background-opacity":.95,"text-background-padding":"4px","target-arrow-shape":"triangle","curve-style":"bezier","line-color":"#879b8b"}}]});
    if (workspaceGraph && nodes.length) workspaceGraph.on("tap", "edge", event => {
      const edge = event.target.data();
      const anchor = t.claims.flatMap(c=>c.evidence).find(a => (edge.evidence_ids || []).includes(a.evidence_id));
      if (anchor) inspect(t, anchor).catch(e => message(e.message));
    });
    content.replaceChildren(el("p", `${nodes.length} Knoten · ${edges.length} Kanten · ${g.cutoff ? "Cutoff aktiv" : "nur dieser Antwortstand"}. Pan/Zoom im Graph. Keine Kausalitätsinferenz.`));
    content.append(el("p", "Legende: Blau = Dokument · Violett = Quellenpassage · Grün = extrahierte Entität. Farben zeigen Typen, keine fachliche Validierung. Nachbarschaft nur innerhalb dieses Antwortstands; Jahresfilter = Textnennung, keine gemessene Ereigniszeit."));
    content.append(dataTable(["Von", "Relation", "Nach", "Status", "Beleg"], edges.map(e => [
      nodes.find(n=>n.id===e.source)?.label || e.source, e.label || e.kind,
      nodes.find(n=>n.id===e.target)?.label || e.target, e.validation_status,
      action("Beleg prüfen", () => {
        const anchor = t.claims.flatMap(c=>c.evidence).find(a=>(e.evidence_ids||[]).includes(a.evidence_id));
        if(anchor) return inspect(t, anchor);
      })
    ])));
  };
  search.addEventListener("input", redraw); [relation,layout,type,municipality,year,focus,depth].forEach(control=>control.addEventListener("change",redraw)); redraw();
}

// Keep progressive answer graphs visible after responsive container changes.
new ResizeObserver(() => {
  if (workspaceGraph) { workspaceGraph.resize(); workspaceGraph.fit(undefined, 24); }
}).observe($("workspace-graph"));

let methodOptions = [];
async function loadMethods() {
  const config = await api("methods"); methodOptions = config.methods;
  const picker = $("method"); picker.replaceChildren(new Option("Automatisch", ""));
  const group = $("compare-methods"); group.replaceChildren();
  for (const method of methodOptions) {
    const option = new Option(method.label + (method.available ? "" : " · nicht verfügbar"), method.id);
    option.disabled = !method.available; option.title = method.reason; picker.append(option);
    const label = el("label"), check = el("input"); check.type = "checkbox"; check.value = method.id;
    check.disabled = !method.available; check.checked = method.available; check.name = "compare-method";
    label.append(check, document.createTextNode(method.label + " — " + method.reason)); group.append(label);
  }
  picker.addEventListener("change", () => {
    $("method-reason").textContent = methodOptions.find(m => m.id === picker.value)?.reason || "Automatische Auswahl unter tatsächlich verfügbaren Adaptern. Keine Qualitätsrangliste.";
  });
  picker.dispatchEvent(new Event("change"));
}
function renderComparison(record) {
  $("comparison-panel").hidden = false;
  $("main").classList.add("comparing");
  const target = $("comparison-results"); target.replaceChildren();
  target.append(el("p", "Systemvergleich · unterschiedliche Informationszugänge und Suchbudgets. Kein isolierter algorithmischer Vergleich. UNVALIDATED · technische Messung, keine unabhängig geprüfte Antwortqualität. Snapshot: " + record.configuration.snapshot));
  target.append(action("Zurück zum Gespräch", () => { $("main").classList.remove("comparing"); $("comparison-panel").hidden = true; }));
  target.append(action("Vergleich exportieren", () => download("method-comparison.json", record)));
  const grid = el("div"); grid.className = "comparison-grid";
  for (const arm of record.results) {
    const card = el("article"), t = arm.turn;
    card.append(el("h3", methodOptions.find(m => m.id === arm.method)?.label || arm.method));
    card.append(el("p", `${arm.status === "COMPLETED" ? "Ausgeführt" : "Fehler"} · ${t ? (labels[t.answer_status] || "Antwortstatus unbekannt") : "Keine Antwort"} · ${Number(arm.elapsed_seconds).toFixed(3)} s`));
    const advanced = el("details"); advanced.append(el("summary", "Konfiguration und Ressourcen"));
    if (t) {
      card.append(el("p", t.answer), el("p", t.generation_label || t.generation_provider));
      for (const claim of t.claims) for (const anchor of claim.evidence) card.append(action("Quelle: " + anchor.citation, () => inspect(t, anchor)));
      card.append(el("p", `${t.claims.length} Quellenclaims · keine Qualitätswertung aus der Anzahl.`));
      card.append(action("Graph untersuchen", () => location.assign(`/graph?chat=${cid}&turn=${t.turn_id}`)));
      card.append(action("Daten prüfen", () => location.assign(`/visualizations?chat=${cid}&turn=${t.turn_id}`)));
      advanced.append(el("p", `Antwortmodell: ${t.model_version} · Prompt: ${t.prompt_version}`));
      const embedding = t.research_composition?.embedding_model;
      if (embedding) advanced.append(el("p", `Retrievalmodell: ${embedding.repository} · ${embedding.revision}`));
    } else card.append(el("p", "Diese Methode konnte nicht sicher ausgeführt werden. Andere Ergebnisse bleiben sichtbar."));
    advanced.append(el("p", `CPU: ${arm.process_cpu_seconds == null ? "nicht gemessen" : arm.process_cpu_seconds.toFixed(3) + " s"} · RAM: je Arm nicht gemessen · Token: ${t?.generation_receipt?.total_tokens ?? "nicht gemessen / keine LLM-Generierung"} · Kosten: keine externen kostenpflichtigen Aufrufe`));
    card.append(advanced);
    grid.append(card);
  }
  target.append(grid);
  for (const caveat of record.limits) target.append(el("p", caveat));
}
async function restoreComparison() {
  if (!cid) { $("comparison-panel").hidden = true; return; }
  const current = cid, serial = epoch;
  const records = await api(`conversations/${cid}/comparisons`);
  if (current !== cid || serial !== epoch) return;
  const latest = records.at(-1);
  if (!latest) { $("comparison-panel").hidden = true; return; }
  renderComparison(latest);
}
$("run-compare").addEventListener("click", async () => {
  $("expert").open = false;
  if (controller) return;
  const question = $("question").value.trim() || turns.at(-1)?.question;
  if (!question) { message("Bitte zuerst eine Forschungsfrage eingeben."); return; }
  const methods = [...document.querySelectorAll('[name="compare-method"]:checked')].map(n => n.value);
  if (methods.length < 2) { message("Bitte mindestens zwei verfügbare Suchmethoden auswählen."); return; }
  $("run-compare").disabled = true;
  try {
    if (!cid) await create();
    const comparisonChat = cid, comparisonEpoch = epoch;
    const record = await api(`conversations/${comparisonChat}/compare`, "POST", {question, methods,
      ...generationControls(),
      parent_turn_id: question === turns.at(-1)?.question ? turns.at(-1).parent_turn_id : turns.at(-1)?.turn_id || null,
      municipality_ids: $("scope").value.split(",").map(x=>x.trim()).filter(Boolean), reference_year:Number($("year").value)||null});
    if (cid !== comparisonChat || epoch !== comparisonEpoch) return;
    const history = await api("conversations/" + comparisonChat);
    if (cid !== comparisonChat || epoch !== comparisonEpoch) return;
    turns = history; render(); renderComparison(record);
    $("research-results").scrollTop = 0;
    message("Methodenvergleich abgeschlossen. Qualität bleibt UNVALIDATED.");
  } catch (e) { message(e.message); }
  finally { $("run-compare").disabled = false; }
});

function generationControls() {
  return {answer_mode:$("answer-mode").value, max_tokens:Number($("max-tokens").value),
    temperature:Number($("temperature").value),seed:Number($("generation-seed").value),
    top_k:Number($("top-k").value),allow_extractive_fallback:$("generation-fallback").checked};
}
$("answer-mode").addEventListener("change", () => {
  const baseline = $("answer-mode").value === "extractive";
  for (const option of $("method").options) if (option.value === "graphrag") option.disabled = baseline || !methodOptions.find(m=>m.id==='graphrag')?.available;
  const check = document.querySelector('[name="compare-method"][value="graphrag"]');
  if (check) {check.disabled = baseline || !methodOptions.find(m=>m.id==='graphrag')?.available;if(baseline)check.checked=false;}
  if (baseline && $("method").value === "graphrag") $("method").value = "graph";
});

async function scientificDashboard(content, controls) {
  const evaluationEpoch = epoch;
  const state = await api("scientific-evaluation");
  if (evaluationEpoch !== epoch) return;
  const section = el("section"); section.append(el("h2", "Wissenschaftliche Evaluation"));
  content.append(section);
  if (!state.available) {
    section.append(el("p", "Noch kein gebundener Evaluationslauf konfiguriert. Qualitätswerte bleiben nicht ausgewertet."));
    return;
  }
  const report = state.report, benchmark = report.benchmark;
  if(state.human_pilot_available)controls.append(action("Human-Pilot öffnen",()=>location.assign("/human-review")));
  controls.append(action("Evaluationslauf exportieren", () => download("scientific-evaluation.json", state)));
  section.append(el("p", "SCIENTIFIC_REVIEW_REQUIRED · reale Quellen, unvalidierte Fragenkandidaten. Automatische Ausführung ist keine fachliche Freigabe."));
  section.append(el("p", `${benchmark.tasks.length} Fragenkandidaten · ${report.attempts} Ausführungen · ${report.errors} kontrollierte Fehler. Referenzantworten erst nach unabhängiger Annotation.`));
  const type = el("select");type.setAttribute("aria-label", "Fragetyp filtern");
  type.append(new Option("Alle Fragetypen", "ALL"));
  for(const kind of [...new Set(benchmark.tasks.map(t=>t.question_type))])type.append(new Option(kind,kind));
  const results=el("div"); section.append(type,results);
  const draw=()=>{
    const rows=report.aggregates.filter(r=>r.question_type===type.value);
    results.replaceChildren(dataTable(["Methode", "Versuche", "Fehler", "p50 Sekunden", "p95 Sekunden"],rows.map(r=>[r.arm,r.attempts,r.errors,r.p50_seconds.toFixed(3),r.p95_seconds.toFixed(3)])));
    results.append(dataTable(["Methode", "Qualitätsmetrik", "Wert", "Bewertet / Versuche"],rows.flatMap(r=>Object.entries(r.metrics).map(([name,m])=>[r.arm,name,m.value===null?"Nicht ausgewertet":String(m.value),`${m.evaluated} / ${m.total}`]))));
    results.append(el("p", "Qualität versus Laufzeit: Ohne unabhängige Qualitätslabels ist keine belastbare Qualitätsachse darstellbar. p50/p95 sind technische Stichprobenwerte, keine Überlegenheitsbelege."));
  };type.onchange=draw;draw();
  section.append(el("h3","Fragen und Originale sichten"));
  const picker=el("select");picker.setAttribute("aria-label","Benchmarkfrage auswählen");
  benchmark.tasks.forEach(t=>picker.append(new Option(t.question,t.task_id)));
  const taskView=el("div"), decision=el("select"), comment=el("textarea"), status=el("p");
  decision.setAttribute("aria-label","Lokale Eignungsprüfung");comment.setAttribute("aria-label","Optionaler Annotationskommentar");status.setAttribute("role","status");
  for(const [value,label] of [["pending","Noch ungeprüft"],["suitable","Geeignet — lokales Urteil"],["revise","Überarbeiten"],["exclude","Ausschließen"]])decision.append(new Option(label,value));
  let timer=null,version=0;
  const showTask=()=>{
    version++;clearTimeout(timer);
    const t=benchmark.tasks.find(t=>t.task_id===picker.value);
    taskView.replaceChildren(el("h4",t.question),el("p",`${t.question_type} · ${t.annotation_status} · ${t.suitability}`),el("p",t.evidence_requirement),el("p","Referenzantwort: nicht unabhängig annotiert."));
    for(const e of t.evidence_candidates){
      const a=el("a","Archiviertes Original öffnen");a.href=`/api/chat/scientific-evaluation/original/${encodeURIComponent(t.task_id)}/${encodeURIComponent(e.source_sha256)}`;a.target="_blank";a.rel="noopener noreferrer";
      taskView.append(el("blockquote",e.quote),el("p",`Unit: ${e.unit_id} · Originalhash: ${e.source_sha256}`),a);
    }
    for(const run of (report.cases||[]).filter(r=>r.task_id===t.task_id)){
      const detail=el("details");detail.append(el("summary",`${run.arm} · Wiederholung ${run.repeat+1} · ${run.output.answer_status} · ${run.seconds.toFixed(3)} s`),el("p",run.output.answer||"Keine Antwort freigegeben."));
      for(const c of run.output.claims||[])for(const e of c.evidence||[])detail.append(el("blockquote",e.quote));
      taskView.append(detail);
    }
    const prior=state.notes.filter(n=>n.task_id===t.task_id).at(-1);
    decision.value=prior?.decision||"pending";comment.value=prior?.comment||"";status.textContent="Lokale Notizen werden versioniert gespeichert; kein unabhängiges Human Gold.";
  };
  const autosave=()=>{const selected=picker.value,v=version;clearTimeout(timer);timer=setTimeout(async()=>{
    if (evaluationEpoch !== epoch) return;
    try{const note=await api("scientific-evaluation/notes","POST",{task_id:selected,dataset_sha256:benchmark.tasks_sha256,decision:decision.value,comment:comment.value});state.notes.push(note);if(v===version)status.textContent="Lokale Notiz gespeichert · nicht unabhängig validiert.";}catch(_){if(v===version)status.textContent="Notiz nicht gespeichert. Bitte erneut versuchen.";}
  },500);};
  picker.onchange=showTask;decision.onchange=autosave;comment.oninput=autosave;
  section.append(picker,taskView,decision,comment,status);showTask();
}

// Graph-to-question handoff is explicit text prefill, never automatic execution.
const handoffQuestion = new URLSearchParams(location.search).get("question");
if (handoffQuestion && handoffQuestion.length <= 4000) $("question").value = handoffQuestion;
// Keep focus in the evidence sheet, excluding collapsed provenance/graph descendants.
$('evidence-dialog').addEventListener('keydown', event => {
  if(event.key !== 'Tab' || event.ctrlKey || event.metaKey || event.altKey) return;
  const items = [...$('evidence-dialog').querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary')].filter(n=>{
    const collapsed=n.closest('details:not([open])');
    return n.getClientRects().length && (!collapsed || (n.tagName==='SUMMARY' && n.parentElement===collapsed));
  });
  if(!items.length) return;
  const index=items.indexOf(document.activeElement);
  event.preventDefault();
  items[(index+(event.shiftKey?-1:1)+items.length)%items.length].focus();
});
new ResizeObserver(()=>{if(graph){graph.resize();graph.fit(undefined,30);}}).observe($('graph-canvas'));

$('question').addEventListener('input',()=>{
  $('question').style.height='auto';
  $('question').style.height=Math.min($('question').scrollHeight,120)+'px';
});

function growComposer() {
  const input = $("question");
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}
$("question").addEventListener("input", growComposer);
$("sidebar-toggle").addEventListener("click", () => {
  const shown = document.body.classList.toggle("sidebar-open");
  $("sidebar-toggle").setAttribute("aria-expanded", String(shown));
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    document.body.classList.remove("sidebar-open");
    $("sidebar-toggle").setAttribute("aria-expanded", "false");
    $("expert").open = false;
  }
});
