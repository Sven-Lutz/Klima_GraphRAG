# Klima_GraphRAG (KlimaRAG)

Research software for finding and checking municipal climate-policy information in Bavaria (2,056 municipalities). It compares information-extraction and retrieval architectures: BM25, dense, hybrid, SQL, graph and graph-supported generation. **GraphRAG is one alternative under test, not the assumed winner.** No independent human evaluation has been completed, so no architecture is claimed to be better than another, or than ChatGPT, Claude or Gemini.

| Read | For |
|---|---|
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Measured figures, evaluations, limitations |
| [ARCHITECTURE.md](ARCHITECTURE.md) | What the code actually does |
| [RESEARCH_PREVIEW.md](RESEARCH_PREVIEW.md) | Trying it; state of external access |
| [INFRASTRUCTURE_REQUIREMENTS.md](INFRASTRUCTURE_REQUIREMENTS.md) | Resources, hosting comparison |
| [RESEARCH_VISION.md](RESEARCH_VISION.md) | Research question, dimensions, baselines |
| [docs/TECHNICAL_HANDOVER.md](docs/TECHNICAL_HANDOVER.md) | Two-page handover |
| [RESEARCH_METHODOLOGY.md](RESEARCH_METHODOLOGY.md), [REPRODUCING.md](REPRODUCING.md), [DATA_POLICY.md](DATA_POLICY.md), [CONTRIBUTING.md](CONTRIBUTING.md) | Method (RQ1–RQ8, H1–H6), reproduction, data rights |

## Quickstart (no corpus, no API key)

Python 3.11; Node.js 22 for the JavaScript contract tests; 15 GiB free disk plus a small margin (fixed storage reserve).

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-publication.lock
TIKTOKEN_CACHE_DIR="$PWD/.venv/tokenizer-cache" .venv/bin/python -c 'import tiktoken; tiktoken.get_encoding("cl100k_base")'
.venv/bin/python -m pytest @tests/public-tests.txt -ra
.venv/bin/python -m crawler.web --fixture --directory generated/chat-demo --port 8825
```

Open http://127.0.0.1:8825. The fixture contains **invented** texts for trying the interface; nothing it shows is a finding about a municipality. The real corpus, indexes, model weights and review data are not distributed ([DATA_POLICY.md](DATA_POLICY.md)). With owner-provided artefacts, `./klima start` runs the full application on loopback.

Earlier documents under `docs/` are dated records; where they differ, PROJECT_STATUS.md is current. Code: MIT ([LICENSE](LICENSE)). This does not license municipal texts.
