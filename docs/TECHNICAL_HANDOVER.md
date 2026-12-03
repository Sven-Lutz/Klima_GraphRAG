# Technical handover — 3 December 2026

For the prospective infrastructure partner. KlimaRAG makes municipal climate-policy documents searchable with traceable sources and compares retrieval architectures.

**Current infrastructure.** One Apple M3 laptop, 8 GB RAM: Python/FastAPI, SQLite, local Qwen3 0.6B/4B (Ollama). No server, cloud, or verified off-machine corpus backup. The runtime is loopback-only.

**Data storage and volume.** Current snapshot 6.0 GB (originals 4.3 GB compressed, ledgers 0.5 GB, indexes 1.2 GB, graph 10 MB); whole directory 13.1 GB.

**Corpus coverage.** 2,056 municipalities in frame; 2,055 requested; 1,863 with documents; 1,853 with text; 1,590 with a rule-detected climate statement. 18,956 document versions; 581,063 passages. No acquisition is running.

**Indexing approach.** Passage-level SQLite FTS5 (BM25); 342,306 unique 384-d vectors; rule-extracted graph (4,067 source-bound edges, none human-verified). Immutable, hash-bound snapshots. No training or fine-tuning.

**GPU requirements.** None for hosting or current indexing. A 24 GB (8B) to 48 GB (32B, quantized) GPU on demand; A100/H100-class batch access for LLM-based extraction. Benchmark 1,000 passages before requesting hours.

**Recommended infrastructure.** Hybrid: VM with 8 vCPU, 32 GB RAM, 250 GB SSD, HTTPS and university SSO; 200 GB versioned object storage; BayernKI batch GPU allocation (application by the PI). [Comparison](../INFRASTRUCTURE_REQUIREMENTS.md).

**Research status.** The application and its retrieval methods run. Answer quality, retrieval quality and the frontier-LLM baselines (ChatGPT, Claude, Gemini) have **not** been evaluated independently; no superiority is claimed. On the previous snapshot a locally generated synthesis passed the automatic checks for only 1–4 of 31 questions; other answers show verbatim source text or state that evidence is insufficient.

**GitHub.** https://github.com/Sven-Lutz/Klima_GraphRAG (branch `research-preview/2026-12`). Code only, no corpus.

**Tested research preview URL.** None yet. The real preview is tested on the project machine. External access waits for (1) a decision on displaying municipal texts to named researchers, (2) an access-controlled endpoint (university proxy/SSO or Cloudflare Access), (3) a data-protection review. [Details](../RESEARCH_PREVIEW.md).

**Decisions requested.** Who may view the municipal texts and on what basis? Which institution provides the VM and backup? Who applies to BayernKI as PI? Who can act as two independent reviewers?
