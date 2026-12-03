# Infrastructure requirements

Runs 30 Nov–1 Dec 2026, receipts read 3 Dec; prices and provider pages 3 Dec. M = measured, E = estimate, V = verify with the provider.

## Measured baseline (Apple M3, 8 GB RAM)

| Workload | Type | Result |
|---|---|---|
| Training / fine-tuning | — | **None performed, none planned**; no resources requested |
| Embedding 342,306 vectors | Indexing, CPU | 103 min, ≈ 55/s, 571 MB peak RSS (M) |
| BM25 index | Indexing, CPU | 54 s (M) |
| Rule graph | Extraction, CPU | 62 s; no LLM (M) |
| Acquisition | Network | 31 (cities) to 135 requests/min; two waves with pauses excluded (M) |
| Qwen3 0.6B / 4B q4 | Inference | 0.98 / 3.0 GiB (M) |
| Retrieval p50 / p95 | CPU | 0.06–2.8 s / 0.9–8.9 s (M) |
| Snapshot / total data | Storage | 6.0 / 13.1 GB (M) |

The laptop swaps heavily (5 GB swap used, 3 Dec) and allows one inference at a time. RAM and model size are the bottleneck, not disk. The GPU is needed for larger models and LLM-based extraction, not for hosting, BM25, the current graph or the current embedding model.

## Perspective (E)

- Full Bavaria, ≈ 1 M passages: ≈ +3 GB compressed originals by linear scaling (earlier upper estimate 5–7 GB), ≈ 2 GB indexes per snapshot. Germany-wide (≈ 5× municipalities): ≈ 40–60 GB plus snapshots.
- Vectors at 1,024 d float32: 2.4 GB for 0.58 M, 41 GB for 10 M.
- LLM extraction: 0.6 M passages × ≈ 2 s ÷ 16 parallel ≈ 21 GPU-h; assumption, benchmark 1,000 passages first.
- VRAM working set q4 / fp16-vLLM: 8B 6–7 / 20–22 GB; 32B 22–26 / 77–84 GB; 70B 48–55 / 170–185 GB.

## Configurations

| | Minimal | Recommended | Scalable |
|---|---|---|---|
| Host | 4 vCPU, 16 GB RAM | 8 vCPU, 32 GB RAM | 16 vCPU, 64 GB RAM |
| Database SSD | 100 GB | 250 GB | 1 TB |
| Object storage (versioned) | 50 GB | 200 GB | 1–2 TB |
| GPU | None (4B on CPU, slow) or external API | On demand: one 24 GB (8B) or 48 GB (32B q4) GPU, or academic LLM API | Batch A100/H100 80–94 GB; permanent 48 GB GPU for a hosted 32B |
| Backup | Weekly, second site | Daily DB, immutable snapshots | 3-2-1 with restore drills |
| Suits | 1–3 users | ≈ 10–20 researchers | Germany-wide, several models |

Reasons: the live index is 1.2 GB and fits in page cache with 16 GB; 32 GB leaves room for a build beside the service; 250 GB holds several snapshots, all originals and growth.

## Scenarios

| Scenario | Good for | Limits |
|---|---|---|
| 1 Local laptop | Development (works today) | 8 GB, no availability, single user |
| 2 University CPU server / lab laptop | Dashboard, databases, indexing; data stay in-house | No larger LLM; a laptop is no server |
| 3 Academic cloud, separate compute | Persistent host plus batch compute | Prices on request; best effort |
| 4 University GPU | Extraction, embeddings, larger open models | Batch clusters do not host dashboards |
| 5 AWS Frankfurt | Immediate, flexible | Running cost, contract and DPA. List prices USD, on demand, ex VAT, Nov 2026, egress $0.09/GB: m7i.2xlarge ≈ $353/month, 200 GB gp3 ≈ $19, 300 GB S3 ≈ $7, g6.xlarge (24 GB) $1.01/h, g6e.xlarge (48 GB) $2.33/h; always-on g6e ≈ $1,699/month |
| **6 Hybrid** | **Recommended:** university/academic-cloud VM + on-demand academic GPU or API | Two access processes |

## Academic options

| Offer | Fit | Caveat |
|---|---|---|
| [BayernKI](https://doc.nhr.fau.de/bayernki-application/) (LRZ + NHR@FAU) | Free GPU batch for Bavarian universities, base quota ≥ 5,000 GPU-h, one application per group | No hosting offer found; PI applies |
| [LRZ AI Systems](https://doku.lrz.de/lrz-ai-systems-11484278.html) | H100/A100 batch, free | Max 2-day jobs; limited inference use |
| [LRZ Compute Cloud](https://doku.lrz.de/compute-cloud-10333232.html) | Service VM with public IP | Fee on request; best effort; default quota 200 GB / no GPU (our 250 GB needs an increase); some account types cannot log in |
| [LRZ DSS](https://doku.lrz.de/data-science-storage-10745685.html) | Large data | 20 TB minimum (standard); AI/cluster project grants are free and sufficient |
| NHR@FAU [Alex](https://doc.nhr.fau.de/clusters/alex/) / [Helma](https://doc.nhr.fau.de/clusters/helma/) | A40/A100, H100/H200 batch | 24 h jobs |
| [NHR@FAU LLM service](https://hpc.fau.de/request-llm-api-key) | OpenAI-compatible open models | Experimental; student eligibility and embeddings unclear (V) |
| [GWDG Chat AI / SAIA](https://docs.hpc.gwdg.de/services/ai-services/saia/index.html) | Open models and embeddings via API | Free tier for testing; documented example 400 requests/day, too low for corpus-scale extraction if it applies; paid from €1,000/year (30 users) plus contract |
| [GWDG Cloud Server](https://gwdg.de/en/services/server-services/gwdg-cloud-server/) | VM | Price, inbound HTTPS, institutional eligibility (V) |
| [KISSKI compute](https://docs.hpc.gwdg.de/start_here/kisski_application_process/index.html) | GPU batch | Sector fit (V) |

Some pages (NHR@FAU LLM service, KISSKI) were read through search excerpts only. Confirm terms before budgeting.

## Recommendation
Request one persistent VM (8 vCPU, 32 GB, 250 GB SSD) with HTTPS and university SSO, 200 GB versioned object storage, and a BayernKI allocation for batch work. Use an academic LLM API for interactive tests once data transfer is cleared. Do not buy a GPU before a 1,000-passage extraction benchmark.

Backups: versioned originals and manifests (hash-checked), daily SQLite backup, indexes rebuildable (≈ 2 h on the laptop), quarterly restore test. **Today there is no verified off-machine backup of the corpus**; this is the most urgent operational risk.
