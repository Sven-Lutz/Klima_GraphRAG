# Storage estimate for Bavaria-wide acquisition and snapshots (2026-11-30, measured basis)

Measured on the four adaptive waves (257 municipalities; `./klima wave-status`):

| Quantity | Measured | Basis |
|---|---|---|
| Ledger (originals + SQLite) per municipality | ≈ 7.0 MB (1,789 MB / 257) | wave1a/1b/1c (pop ≥ 5k, budget 30–50) + 17 cities (budget 80) |
| Units per municipality | ≈ 720 (185,821 / 257) | same |
| Dense index per unit | 1.75 KB (327 MB / 186,503) | `indexes-reparse-20261120/semantic-v1` |
| Term index per unit | 0.40 KB (73 MB / 186,503) | `terms-v1.sqlite` |

## Projections (upper bounds; small municipalities use budgets 15–20, so real values are lower)

| Step | Additional disk |
|---|---|
| Integrate current waves (+185,821 units, ≈ doubling the corpus) | new snapshot index ≈ 0.8 GB (full copy seeded from parent: dense ≈ 0.65 GB, terms ≈ 0.15 GB); parent kept |
| Remaining ≈ 1,800 municipalities, one adaptive pass | acquisition ≤ 12.6 GB (7 MB each); likely ≈ 5–7 GB |
| Snapshot after full pass (≈ 0.9–1.0 M units) | dense ≈ 1.7 GB + terms ≈ 0.4 GB per snapshot |
| **Peak during the last snapshot build** | acquisition ≤ 12.6 GB + parent and child index ≈ 4 GB ≈ **17 GB** |

With the unchanged 15 GiB storage reserve, the full programme needs ≈ 32 GiB free at its peak;
58 GiB were free on 2026-11-30.

## Duplication and its control

* Each snapshot copies the full dense vector file (seeded, only new units embedded). Older snapshot
  index directories (`indexes-recovery-*`, `indexes-reparse-20261120` once superseded) are
  candidates for pruning; deleting them is an owner decision (reproduction of historical runs
  needs them or a documented rebuild).
* Originals are content-addressed by SHA256 within a ledger; cross-ledger duplicates are possible
  when waves revisit a host and are not yet deduplicated on disk (measurement pending).
* Integration cadence: one snapshot per completed wave group, not per municipality.
