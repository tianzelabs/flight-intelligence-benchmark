# star v4 — interactive run report and production window

Date: 2026-12-08. One production stop, one official-engine window, two
interactive 28-item matrices, one verified restore. One engine at a time.

## Order of work

1. **Design freeze** before any v4 model call — `DESIGN-V4.md`,
   `REPORT-DESIGN.md`, `PROFILE.json`.
2. **Build + parity gate** before any v4 model call — `build.py`,
   `source/star-v4.duckdb`, `parity.json`, `REPORT-PARITY.md` (PASS, 0 failures).
3. **MetricFlow v4** — `star-product/warehouse-v4`, `mf validate-configs`
   0/0/0, three saved queries compiled and executed (`METRICFLOW-V4.md`).
4. **Interactive run 1** — star v4, 28 items (`REPORT-STAR-V4.md`).
5. **Interactive run 2** — raw_semantic control, same 28 items
   (`REPORT-RAW-SEMANTIC.md`).
6. **Restore + verify** production.

## Result

| Product | Passes / 28 | Accuracy | Median | p95 | Tokens / correct | GPU s / correct |
|---|---:|---:|---:|---:|---:|---:|
| **star v4** | **22** | **0.786** | 31.2 s | 56.8 s | **34,019** | **39.9 s** |
| raw_semantic | 19 | 0.679 | 43.4 s | 196.9 s | 51,684 | 91.6 s |
| star v3.2 (one-shot, prior best) | 18 | 0.643 | 8.1 s | 13.8 s | — | — |
| star v3.1 (one-shot) | 15 | 0.536 | 11.0 s | 38.8 s | — | — |
| star_semantic v1 (one-shot) | 6 | 0.214 | 10.1 s | 31.9 s | — | — |

The interaction budget is shared by both products, so the star-vs-raw comparison
is like-for-like. The v3.2 rows are one-shot and are shown for context only.

## Production window

| Event | Evidence |
|---|---|
| production captured and stopped once | `window.log` 00:06:51; stage2 capture |
| official engine launched (Balanced .strata) | gate 00:07:35, model listed, high reasoning |
| gate smoke | HTTP 200 in 12.64 s, 1,227 reasoning tokens |
| engine argv | `--model Qwen4-35B-A3B-Balanced.strata --ple-gguf …PLE-Q4.gguf --max-ctx 65536 --kv int8 --vram-reserve 1024 --mtp …MTP.strata --spec 4` |
| monitor | 2,624 samples, VRAM peak 25,045,168,128 B, min MemAvailable 237,396,540 B |
| star v4 run | 889.4 s wall, 28/28 records |
| raw_semantic run | 1,752.6 s wall, 28/28 records |
| engine stopped, production restored | 00:51:40 → 00:52:18 |
| restore verified | `stage2.restore` runs `verify_production`: model listed + real completion |

After the window: production service `active`, engine state `null`, GPU
24.77 GB used by the restored production, 0% busy.

## Findings

- The interactive workspace changes the measurement: the model can inspect the
  schema, create temp state, see exact errors and retry. Star v4 gains four
  correct answers over the best one-shot star (18 → 22) at the cost of more
  steps and latency.
- Star v4 beats the raw_semantic control by 3 items and is ~34% cheaper in
  tokens per correct answer and ~56% cheaper in GPU seconds per correct answer.
- The remaining star failures are model-side SQL choices: output shape
  (Q07F, Q11, Q15), a cause-label grain choice (Q12), a DuckDB GROUP BY binder
  error (Q18), and an over-formatted location string (Q24). None is a missing
  warehouse object.
- The Table 8 fact is honest about its 66-vs-75 July gap; all four anchored
  incidents reconstruct exactly.

## Files

New only (no frozen input, gold, question, v1/v2/v3 artefact or published run
was modified):

- `source/star-v4.duckdb`, `source/star-v4-semantic.duckdb`
- `experiments/star_v4/` — build, profile, design, reports, parity, MetricFlow
  SQL/CSV, window scripts, model config
- `star-product/warehouse-v4/` — dbt project
- `star-v4-product/` — product shell and UI state
- `runs/strata_balanced_v4/{star_v4,raw_semantic}/` — audit records
- `experiments/workspace/` — finished multi-turn session harness and runner
