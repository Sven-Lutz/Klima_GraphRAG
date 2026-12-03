# Offene Entscheidungen und Grenzen

| Gate | Status | Exakt notwendige Aktion |
|---|---|---|
| E1-Codeherkunft | OWNER_DECLARED_PROJECT_AI_ORIGIN_20261116 | Sechs unveränderte Projektquellen per Owner-Angabe und E1_CODE_ORIGIN.json gebunden; bei entgegenstehender Fremdherkunft neu prüfen. Keine pauschale Freigabe weiterer Kit-/Corpusartefakte |
| Kommunale Originale/Corpus | LOCAL_ONLY | Quellen-/Feld-/Archiv-/Exportumfang rechtlich bestätigen, bevor eine öffentliche/live Komposition erfolgt |
| Unabhängige Annotation | NOT_INDEPENDENTLY_VALIDATED | echte getrennte Personen, Einwilligung, Original-first-Review, Exposition, Adjudikation und Goldfreeze |
| Prospektive Studie | OWNER_REVIEW_REQUIRED | Endpunkte, zulässige Komponenten/Strata, Budgets und Kontraste genehmigen und vor neuen Testoutputs einfrieren |
| Externe OTP-/HTTPS-Abnahme | NOT_TESTED | freigegebene Research-Komposition, Provider-/Datenumfang, Konten und unabhängiges Netz; localhost zählt nicht |
| Modell-/Hardwarebudget | NO_MODEL_ENABLED | konkreten lokalen Modell-Footprint, Lizenz/Quantisierung, Speicherreserve und Laufbudget prüfen; kein Download im Sprint |
| Speicherreserve | VARIABLE | 15/16-GiB-Gates erhalten; vollständige Privat-/Exportläufe nur mit tatsächlich ausreichendem separatem Platz |
| Native Zoom / echte Nutzer | OPEN | native Browserzoom- und assistive Nutzung sowie unabhängige formative Nutzertests getrennt nachweisen |
| Paper-Submission | NOT_READY | wissenschaftliche Claimprüfung, Rechte, unabhängiges Gold und zulässige Reproduktionspakete vor Submission |

Diese Gates blockieren die jeweils betroffene Inferenz, Datenweitergabe oder Betriebsfreigabe. Sie verhindern nicht synthetische technische Verträge, Dossierpflege und öffentliche Codeprüfungen. Keine neue Forschungsphase automatisch anschließen.

V2 update (16.11.2026): existing Ollama manifests do not establish usable resident weights. All three observed model blobs had zero allocated blocks; the attempted 0.6B hash read was interrupted and a loopback tag query timed out. No inference qualification or model-blob hash PASS. A consciously approved materialization/footprint/qualification decision is required before enabling real generation. Independent semantic validation remains separate from mechanical span checks. Native browser access via CUA was attempted but its host was unavailable; no native zoom acceptance inferred from Playwright reflow checks. See [V2 separate acceptance statuses](../product/V2_QA_REPORT.md). Full graph-neighborhood backend integration, qualified time-series/comparison charts and scalable real-review workload acceptance remain incomplete, not implicitly accepted by synthetic tests.


Workbench-Nachtrag 16.11.2026: E1-Codeherkunft für die sechs unveränderten Algorithmusdateien anhand Owner-Angabe „In eigener KI-Unterhaltung erzeugt“ neu bewertet; konkrete Hashbindung in docs/product/E1_CODE_ORIGIN.json. Der bisherige BLOCKED-Eintrag ist der historische Ausgangsstand, kein weiterhin pauschal behauptetes Fremdcode-Verbot. Rechte an Originalarchiven/Weitergabe bleiben offen. Reale lokale Workbench nutzt bestehende Artefakte read-only; Ergebnisse sind UNVALIDATED, ohne unabhängige Qrels/Answerlabels, kein Graphformatvorteil. Unabhängige Humanvalidierung und externe Freigaben unverändert offen.

### V3 local technical integration (2026-11-17)

Actual local inference and bounded graph-assisted context now execute on the owner machine. This closes only the missing-inference implementation gap for that configuration. Independent semantic/model qualification, real user acceptance, wider hardware performance, municipal redistribution rights and confirmatory evaluation remain open. Community/global GraphRAG remains unimplemented. Public V3 clean-environment replay and CI are not yet evidenced. Technical receipts and known failures: [V3 report](../product/CONVERSATIONAL_V3.md).

### V3 evaluation quality gate (2026-11-17)

96 source-linked candidate tasks await independent suitability and reference review; no validated ground truth or quality ranking is released. Two eight-question/two-repeat technical pilots are retained (112 attempts each; first 28 errors, post-fix 14). The graph-context ablation had no active graph context in this sample and cannot establish utility. A separate graph-seeded diagnostic stopped after two of 42 planned attempts at the unchanged storage reserve, with no summary issued. Current full-suite and evaluation-dashboard browser acceptance are resource-gated. See [actual results](../product/V3_EVALUATION_RESULTS.json) and [protocol/gates](../product/V3_SCIENTIFIC_EVALUATION.md). Independent annotation and sufficient free local storage remain distinct blockers; neither is replaced by SOFTWARE_PASS.

### Stabilization follow-up, baseline 3973775

The owner-local reserve and technical dashboard/browser gates have now been exercised: full historical suite 712 passed / six explicit skips, nine protected hashes unchanged, six real native arms available. [Current acceptance](../product/V3_STABILIZATION_ACCEPTANCE.md) records cleanup, failed intermediate attempts and scope. Native 200% Chrome zoom passed for chat/graph/validation. Fresh dependency installation, live Neo4j, assistive technology and independent user acceptance are not inferred. RETRIEVAL_EVALUATED and ANSWER_QUALITY_EVALUATED remain NOT_EVALUATED; SCIENTIFIC_REVIEW_REQUIRED remains true. The 28-task reference-first proposal workflow needs actual separate people, source suitability decisions, independent references and adjudication through the existing protocol. Graph context reaches generation in selected diagnostics but has zero exposure in the neutral pilot; no quality benefit or six-arm ranking is established.

### Conversational product follow-up, baseline 706dad6

[Current local UI/context acceptance](../product/CONVERSATIONAL_UX_ACCEPTANCE.md) records safe external HTML entry, chat-first redesign, actor-reference and modality regressions, 723 owner tests / six explicit skips, real browser/zoom checks and private screenshot bindings. These bounded engineering gates do not establish independent UX acceptance, general conversational reasoning, semantic citation truth or retrieval/answer quality. The existing 28-task pilot still requires actual independent references and adjudication. No historical experiment, source/index or generation qualification was rewritten.

### Assistant recovery on baseline 4489d0f

[Current report](../product/ASSISTANT_MASTER_ACCEPTANCE.md) separates general/product/research routing and a new existing-weight 4B assistant profile from the preserved 0.6B experiments. Ten mechanical cases improved from 4/10 under direct prompt transfer to 10/10 with a separately versioned prompt; this is not independent quality evidence. A real PV false-negative claim and address-only activity answer were found and guarded, with failed runs retained. Nine protected hashes remain unchanged. An intermediate full replay was reserve-blocked (575 public passes, 87 failures, 31 setup errors, six skips; owner staging refused); subsequent bounded-retention results are reported below. Storage, independent UX/references and external distribution remain distinct gates. No historical exposure or gold is relabeled.

Final bounded-retention replay: 693 public tests passed / six skips. Owner full attempt: 733 passed / eight storage-export failures / six skips; exact eight passed on resource replay without assertion or gate changes (741 cases covered across runs, not one green Owner process). See [acceptance report](../product/ASSISTANT_MASTER_ACCEPTANCE.md). Stable storage capacity, independent UX and scientific quality acceptance remain open. No push or external release.

Subsequent final complete Owner replay: **741 passed / six skips in 23.83 s**, one process, all 263 temporary inputs removed and original hashes unchanged. Together with the final public 693/6 run, this closes the defined full-suite technical gate; capacity and independent quality remain separate.
