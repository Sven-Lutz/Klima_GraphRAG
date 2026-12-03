# Reproduktion des öffentlichen Snapshots

Python 3.11, Node.js 22 für die JS-Vertragstests. Frische isolierte Umgebung; keine produktiven Secrets oder Datenbankpfade übernehmen. Öffentliche Dependencies sind in requirements-publication.lock auf die tatsächlich installierten Versionen fixiert (keine Garantie identischer transitativer Wheels auf jeder Plattform).

```bash
git clone --branch sven-develop https://github.com/Sven-Lutz/Klima_GraphRAG.git
cd Klima_GraphRAG
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-publication.lock
TIKTOKEN_CACHE_DIR="$PWD/.venv/tokenizer-cache" .venv/bin/python -c 'import tiktoken; tiktoken.get_encoding("cl100k_base")'
.venv/bin/python -m ruff check crawler demo tests docs
.venv/bin/python -m compileall -q crawler research scripts deployment
.venv/bin/python -m pytest @tests/public-tests.txt -ra -o tmp_path_retention_policy=failed -o tmp_path_retention_count=1
.venv/bin/python scripts/qa/check_public_research.py
.venv/bin/python -m research.experiments.ds006.continuity --output generated/ds006-current
```

`generated/ds006-current` muss neu sein. Erst Tokenizer vorbereiten, danach verbieten die synthetischen Kontinuitätstests Netzwerkzugriff. Der Tokenizerdownload ist keine Inferenz. Seine Dateien werden nicht verteilt; Paket-/Tokenizer-/Codehashes stehen im Reproduktionsmanifest. Timingdaten dürfen zwischen Maschinen abweichen. Semantische Matrix und Zähler des Replays sind mit dem freigegebenen DS-006-Artefakt vergleichbar. Aktueller Replay: A 7/10 Entwicklungs-, 0/5 Challenge-Belege; B 10/10 und 4/5. A/B 13/29 Chunks und 3532/3841 Token. Die Abweichung gegenüber historischen 3/5 bzw. 28 Chunks bleibt offengelegt.

Die öffentliche Antwortdatei `tests/public-tests.txt` umfasst nur Fälle mit vorhandenen Inputs und geklärten Importabhängigkeiten. Sie senkt keine Produktgates und ändert keine Assertions. Die Ausschlussliste benennt private PACKET-/Quellen-/Katalogabhängigkeiten und E1-Lizenzgrenze. Mit `python -m pytest tests -ra` kann die komplette Owner-Suite versucht werden; im nackten öffentlichen Baum ist das **kein erfolgreicher Lauf**, weil die aufgeführten Eingaben/Importe fehlen. CI heißt deshalb Public snapshot CI.

Fünf Disposable-Neo4j-Tests sind opt-in und hier nicht live ausgeführt; zusätzlich fehlt ein optionales archiviertes Original. Keine Produktionsdatenbank verbinden. Eine externe OTP-/Browserabnahme oder unabhängige Humanannotation wird durch diesen Testpfad nicht ausgeführt.

Schreibende Produkt-/Workspace-/Studio-Tests verlangen weiterhin die ursprüngliche 15-GiB-Basisreserve plus Outputbudget (teilweise insgesamt 16 GiB). Vorher `df -h .` und den TMPDIR-Datenträger prüfen; auf anderem physischem Datenträger ausreichend Platz vorhalten. Ein weiterer APFS-Band im selben Container schafft keinen freien Platz. Keine Gates deaktivieren, Forschungsarchive löschen oder Ressourcenfehler als PASS zählen.

Die veröffentlichten historischen IE-/Retrievalaggregate erlauben Arithmetik-/Nennerprüfung. Originalinputs, vollständige qrels und teils damalige Code-SHAs fehlen öffentlich; vollständiger historischer Replay und unabhängige Qualität bleiben nicht nachgewiesen. Kein neues Modell, Crawl oder Retrievalbenchmark ist für den Contributor-Einstieg erforderlich.


V2: `scripts/qa/conversation_v2_browser.py --output generated/ci-v2-browser` prüft synthetische Arbeitsräume mit der vorhandenen CI-Version Playwright 1.65.2 und Chrome. Native Zoom-/Screenreader-/Humanabnahme wird nicht ausgeführt. V1-Dossierbindungen benötigen den expliziten Commit 0483eef9d8bb9c37559d8dcee0e0b06449d9a394 in der lokalen Git-Historie (CI fetch-depth 20); V2-Bindungen werden separat über `scripts/qa/refresh_v2_registers.py --code-commit <V2-code-SHA>` aktualisiert. Der alte Builder überschreibt eingefrorene V1-Zeilen nicht. Aktuelle Ressourcengrenzen, Fehlversuche und Startstatus: docs/product/V2_QA_REPORT.md.


## Local real research workbench

Public clean checks still use requirements-publication.lock and synthetic inputs. Optional local CPU-encoder dependencies: `python -m pip install -r requirements-workbench-local.lock`. This installs runtime packages, not weights. For the owner-provided already existing artifacts, run `python -m crawler.web --local-config /absolute/local-config.json --directory generated/real-workbench --port 8825`. No login/API key. Configuration schema: `local-research-workbench-v1`, `use=LOCAL_RESEARCH_ONLY_NO_REDISTRIBUTION`, explicit existing `workspace`, `terms_index`, `semantic_index`, `embedding_model`, and nonempty `original_roots` array. Missing paths, model/index/snapshot mismatches or partial dense index fail; no rebuild/fallback creation.

Owner-local browser check: `python scripts/qa/real_workbench_browser.py --output generated/real-check-new`. It produces private evidence/screenshots, so NEVER run/upload this step in public CI. Public CI instead runs research_workbench_browser.py on a synthetic server. Existing protocol browser checks now visit `/validation/protocol`; normal `/validation` is account-free. See WORKBENCH_REORIENTATION.md for provenance, retention, negative cases and evaluation limits.

### V3 owner-local composition

With the already configured local corpus and model artifacts, use `.venv/bin/python -m scripts.research.start_v3`; open http://127.0.0.1:8828 without login. This never downloads or rebuilds. Public checkout prerequisites, model digest, actual technical qualification, negative cases and separate validation gates are documented in [CONVERSATIONAL_V3.md](docs/product/CONVERSATIONAL_V3.md). Private configurations and originals are not distributed.

## V3 stabilization / human pilot

Current owner-local start, full historical input closure, exact-node public replay and browser commands are in [V3_STABILIZATION_ACCEPTANCE](docs/product/V3_STABILIZATION_ACCEPTANCE.md). Use the existing private `generated/local-workbench-v3-evaluation.json` and `.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json`; open localhost:8828. No login. The dashboard opens the optional bound human pilot; reviewer A/B use separate profiles and actual independent people. Proposals are not gold. Full owner-suite helper stages and removes only explicit ignored read-only fixtures; public tests require no municipal originals. No push/CI or fresh environment installation is implied by owner-local acceptance.

## General/Research Assistant follow-up

[ASSISTANT_MASTER_ACCEPTANCE](docs/product/ASSISTANT_MASTER_ACCEPTANCE.md) records the explicit local 4B assistant role, preserved 0.6B experiment baseline, light-only UI, exact rollback config and current resource gate. Start with `.venv/bin/python -m scripts.research.start_v3 --config generated/local-workbench-v3-evaluation.json` only with the unchanged reserve available. No downloads or API key. Browser/model QA must run sequentially. An intermediate full replay failed at reserve checks; final bounded-retention and exact resource replays are reported below. Public/private input and independent annotation boundaries remain unchanged.

Final bounded-retention replay: 693 public tests passed / six skips. Owner full attempt: 733 passed / eight storage-export failures / six skips; exact eight passed on resource replay without assertion or gate changes (741 cases covered across runs, not one green Owner process). See [acceptance report](docs/product/ASSISTANT_MASTER_ACCEPTANCE.md). Stable storage capacity, independent UX and scientific quality acceptance remain open. No push or external release.

Subsequent final complete Owner replay: **741 passed / six skips in 23.83 s**, one process, all 263 temporary inputs removed and original hashes unchanged. Together with the final public 693/6 run, this closes the defined full-suite technical gate; capacity and independent quality remain separate.
