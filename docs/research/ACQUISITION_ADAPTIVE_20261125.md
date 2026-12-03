# Adaptive topic acquisition — diagnosis and development comparison (25.11.2026)

**Status: exploratory development comparison (RQ1), n = 32 municipalities per arm. Topic hits
are category-level vocabulary in archived text, not verified answers; a miss is not evidence
of absence.** Registry rows and the pre-registered analysis note: `docs/paper/
EXPERIMENT_REGISTRY.csv`, `docs/research/PROSPECTIVE_AMENDMENTS.md` (PA-08).

## Diagnosis of the original pilot

In the first depth pilot (frozen wave, `max_docs=20`) 14 of 32 municipalities never left the
homepage. Their archived homepages had 17–93 same-host links (e.g. Feldafing 75, Weil 93,
Bayreuth 17), but none with a topic word in URL or anchor; the frozen wave only follows such
links. Climate pages sit behind navigation hubs ("Rathaus › Bauen & Umwelt › Klimaschutz").

## Intervention

`research/bavaria/adaptive_acquisition.py` (`9cc1d49`): sitemap discovery (robots
`Sitemap:` lines, `/sitemap.xml`, bounded index recursion), hub hops up to depth 2,
population-dependent document budget (15/20/30/50/80 by size class), marginal-gain stop
(8 stored documents without a new topical unit), robots crawl delay honoured by a smaller
budget, network circuit breaker. The frozen acquisition module is unchanged; each arm writes
its own ledger under `~/Library/Application Support/KlimaGraphRAG/data/ledgers/`.

## Runs

| Ledger | Sample | Policy | Note |
|---|---|---|---|
| `adaptive-dev-20261125-r2` | 32 unseen L4 (seed 20261126, first pilot excluded) | adaptive | 1 municipality network-deferred, resumed with `--retry-deferred` |
| `linkdepth20-dev-20261125-r2` | same 32 | frozen wave, `max_docs=20` | — |
| `adaptive-diag-20261125-r2` | first pilot's 32 (seed 20261125, exposed) | adaptive | diagnostic only |
| `depth-pilot-20261125` | first pilot's 32 | frozen wave, `max_docs=20` | — |
| `*-20261125` (no `-r2`) | — | — | **invalid**: DNS outage at 11:44 UTC; kept with `RUN_INVALID.txt` |

## Results (evaluation: `python -m research.bavaria.depth_pilot --pilot <ledger> --out …`)

| Arm | Heat-planning text | Any of 8 climate topics | Homepage only | Requests | Documents |
|---|---|---|---|---|---|
| Unseen, adaptive | 13/32 | 27/32 | 3 | 976 | 681 |
| Unseen, link depth 20 | 7/32 | 16/32 | 17 | 236 | 191 |
| Exposed, adaptive | 18/32 | 28/32 | 1 | 992 | 791 |
| Exposed, link depth 20 | 8/32 | 16/32 | 14 | 222 | 172 |

Paired on the unseen sample (exact McNemar, two-sided, exploratory): heat planning 7
adaptive-only vs 1 link-only discordant municipalities (p ≈ 0.07); any topic 11 vs 0
(p ≈ 0.001). By size class (unseen, heat planning): < 2k 0/8, 2–5k 1/8, 5–20k 6/8, ≥ 20k 6/8.

Cost: the adaptive arm used ~4× the requests. Topical unit hits per 100 requests were lower
(319 vs 429) and heat-planning municipalities per 100 requests 1.35 vs 2.97, i.e. the gain is
bought with budget and shows diminishing returns. Stop reasons (adaptive, unseen): marginal-gain
stall 15, budget reached 12, frontier exhausted 3, request cap 1, network-deferred 1.

## Interpretation and next steps

* Discovery, not only budget, was limiting: homepage-only cases fell from 17 to 3. The
  comparison does not separate discovery from budget; a budget-matched arm is required
  before claiming a discovery effect (PA-08).
* Municipalities under 2,000 inhabitants remain largely without topic text even after deep
  acquisition (0/8 unseen; 3/8 exposed). Probable causes: no own publication, documents at
  the Verwaltungsgemeinschaft/district level, council information systems — next targets.
* Scale-up order: municipalities ≥ 5,000 inhabitants with no topic statement first (largest
  expected gain per request), then VG/district sources for small municipalities. A new
  snapshot must be built from the new ledgers; the product snapshot `fa318438` is unchanged.
