# 4B fallback causes and controlled budget requalification — 2026-11-19

Status: TECHNICAL MEASUREMENT. No human answer-quality judgement. Model unchanged
(`qwen3:4b`, digest `359d7dd4…`), no new weights, no paid calls.

## 1. The 18 verbatim fallbacks in `generated/claude-e2e-4b-04` (53 turns)

| Cause (recorded `generation_outcome`) | Turns | Class |
|---|---:|---|
| `INTEGRITY_REJECTED_VERBATIM_SHOWN` (ValueError in claim validation) | 10 | failed claim/source check |
| `MODEL_TIMEOUT_OR_UNAVAILABLE_VERBATIM_SHOWN` (TimeoutError, 15 s) | 7 | generation timeout |
| `MODEL_ANSWER_REJECTED_STATUS_NOT_IN_SOURCE_VERBATIM_SHOWN` | 1 | unsupported status claim (correct rejection) |
| byte limit / context budget / resource overload / intentional extractive | 0 | — |

The e2e receipt stores only the exception class. The offline study below reproduces the same 24 turn
payloads (`generated/claude-e2e-ext-08-turns.jsonl`) and records the message: the dominant
validation failure is **`Unresolved original span`**. The model paraphrases its `quote`, so the
claim cannot be bound to an exact source substring, although the sentence it supports is
in the supplied evidence. The other causes are “no substantive source overlap” (empty/placeholder
answers, a correct rejection) and one malformed JSON output.

## 2. Budget study (same 24 real turns, each configuration fresh)

| Study | Config | Accepted | Modal rej. | Validation rej. | wall p50 / p95 / max (s) |
|---|---|---:|---:|---:|---|
| 01 | Q0 current (2 threads, unload, 256 tok) | 10 | 1 | 13 | 12.2 / 17.7 / – |
| 01 | Q2 4 threads, warm 60 s, 256 | 10 | 1 | 13 | 8.2 / 17.3 / – |
| 01 | Q3 4 threads, warm, 160 | 10 | 1 | 13 | 8.0 / 11.4 / – |
| 02 | Q4 4 threads, warm, 384 | 13 | 2 | 9 | 7.7 / 16.8 / – |
| 02 | Q5 4 threads, warm, 512 | 10 | 2 | 12 | 9.5 / 17.5 / – |
| 03 | Q4 + prompt v2 (short quote) | 11 | 4 | 9 | 6.8 / 11.0 / 15.3 |
| **04** | **Q4 + supplied-span binding** | **18** | 4 | 2 | 7.2 / 14.5 / 15.4 |

Resources over all runs: swap max 4.4 GB, memory free min 14 %, SSD free ≥ 22.05 GB (reserve gate
15 GiB + 64 MiB untouched). Model reload p50 0.28 s when warm (5.7 s cold). TTFT p50 1.6–2.5 s.
p99 is not reported (n = 24 per configuration).

Conclusion: more output tokens or threads **do not** fix acceptance. The latency budget mainly
explains the 7 timeouts: Q0 has p95 ≈ 18 s against a 15 s limit, while Q4 keeps 23/24 within 15 s.
Span binding explains the validation failures.

## 3. Changes (requalified)

* `local_chat_provider.py`: profile `Q4_t4_ka60_n384`. num_thread 2→4 and keep_alive 0→60 s.
  The 2048-byte guard and 15 s timeout are unchanged. The product default is 384 output tokens.
* `assistant_research_prompt.py` (4B assistant only): `bind_quotes` binds each claim to an exact
  original span. It first resolves typography differences (whitespace, hyphenation, quote marks).
  If that fails, it binds to the **whole supplied sentence** for that label (coarser granularity,
  still an exact substring with offsets). Number, unit, qualifier, modality and overlap checks
  run unchanged against the bound span. The receipt records every binding
  (`quote_bindings`: MODEL_QUOTE_EXACT / TYPOGRAPHY_RESOLVED / SUPPLIED_WHOLE_SPAN).
* `conversation_generation.py` (shared with the frozen 0.6B research arm) is **unchanged**.
  The research arm's qualification stays valid and its behaviour is not silently altered.
* Mechanical qualification: `generated/master-4b-research-qualification-05` (9/10, threshold 8; 03–05 track the same profile across lint-only edits).
  Runtime config: `generated/local-workbench-q4-20261119.json` (snapshot d23b38c6 unchanged).
  Rollback: `./klima use generated/local-workbench-recovery-20261119.json` together with the previous
  code (qualification-02 is hash-bound to it).

Remaining correct rejections: in 4 of 24 turns the 4B model claimed “abgeschlossen”, which the
sources do not support. The modal guard catches these overclaims, and they are shown verbatim with a reason.
That is intended behaviour, not a defect.

## 4. Real end-to-end result after requalification (`generated/claude-e2e-4b-06`, qualification-05)

| Run | Scenarios | Turns | Verbatim fallback | thereof timeout | thereof check failure | thereof correct status rejection |
|---|---|---|---|---|---|---|
| 4b-04 (old profile) | 27/28 | 52/53 | 18/53 (34 %) | 7 | 10 | 1 |
| **4b-06 (Q4 + binding)** | 34/35 | 62/63 | **13/63 (21 %)** | **1** | 7 | 5 |

Server latency p50 9.6 s, p95 20.7 s, max 35.2 s (end-to-end turn, including retrieval; not only generation).
The single failure (S05 Amberg: the homonym qualified itself through its district name) was fixed after the run
(`resolve_ags` ignores the name's own occurrence). Re-check S05/S26/S31/S32: 4/4. Owner suite 855 passed, 6 skipped.
Still open: 7 check failures per 63 turns (paraphrase with altered modality/number, malformed JSON) and
end-to-end p95 above 15 s on multi-source turns.
