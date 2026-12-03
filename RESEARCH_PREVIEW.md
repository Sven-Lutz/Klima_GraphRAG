# Research preview

**State, 3 December 2026: the real-corpus preview runs and is tested on the project machine (http://127.0.0.1:8828). There is no external URL.** External reachability was not tested.

## Screenshots (real local application, 3 December 2026)

Selected views without municipal source text. They show function, not answer quality. The graph view reads a small provisional relation store, not the larger topic graph described in PROJECT_STATUS.

| Start | Method selection |
|---|---|
| ![Chat start](docs/product/screenshots/preview-2026-12/1-start.png) | ![Method options](docs/product/screenshots/preview-2026-12/2-methods.png) |
| **Graph** | **Data coverage (heat planning)** |
| ![Graph](docs/product/screenshots/preview-2026-12/6-graph.png) | ![Coverage](docs/product/screenshots/preview-2026-12/7-coverage.png) |

Answer, citation and comparison views contain municipal passages and are shown directly to the supervisor only.

## Try it without the corpus
Follow the README quickstart (invented data, clearly labelled).

## Five steps in the real preview
1. Ask: "Wer wurde mit der Wärmeplanung in Nennslingen beauftragt?" and open a citation and its archived original.
2. Choose a method, or open **Compare** and run BM25, dense, hybrid and graph side by side with timings.
3. Open **Graph** and expand an organisation; inspect the source of an edge.
4. Open **Coverage** to see which municipalities have which evidence, then **Visualizations** for tables and charts.
5. Ask about something not covered, and see how missing evidence is reported (known weakness: PROJECT_STATUS).

Tested 3 Dec on the real corpus: the pages chat, compare, graph, coverage, visualizations, validation and review studio return HTTP 200; BM25, dense, hybrid, graph and SQL turns; a four-method comparison; a Chrome journey with citation, hash-verified original and follow-up. `/evaluation` is not mounted in this composition. Answer quality was not assessed.

## Why no external URL
| Blocker | Evidence | Who resolves it |
|---|---|---|
| No source is cleared for display to others | `docs/pilot/evidence/RIGHTS_REGISTER.json` is empty; runtime config says `LOCAL_RESEARCH_ONLY_NO_REDISTRIBUTION`; the KWW table is local research only | Owner / university |
| No approved recipient list or provider review | `crawler/web/quick_gateway.py` requires provider-privacy evidence (processing agreement) before serving | Owner / data protection |
| No Cloudflare account, domain or Access policy on this machine | No tunnel credentials present | Owner / university IT |
| The application rejects non-loopback hosts by design | `crawler/web/conversation.py` | Small change after the decisions above; adds an allowed origin and hides review write routes |

These are deliberate guards and were not bypassed. Publishing the synthetic demo instead would not show the real system.

## Path to a controlled preview
1. Record the rights decision per source family and the named recipients.
2. Preferred: named Cloudflare Tunnel plus Access (email one-time PIN or university login), created **before** the hostname is published; or a university reverse proxy with SSO. Protected Quick Tunnels (`cloudflared tunnel --url … --allowed-mail …`, available in the installed 2026.11.0) are suitable for a short test only: no uptime guarantee, changing hostname, no server-sent events, browser-only PIN; not tested here.
3. Allow that origin, test from another network, then publish the URL here.

Access control sits in the infrastructure; no additional application accounts are needed. A laptop host sleeps and serves one inference at a time; use a server for continuous access.
