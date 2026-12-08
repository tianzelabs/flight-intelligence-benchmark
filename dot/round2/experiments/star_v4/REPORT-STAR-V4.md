# Interactive run — star v4 product

Official Strata **Balanced** tier, frozen 28 items, performance-first argv
(`--model Qwen4-35B-A3B-Balanced.strata --ple-gguf …PLE-Q4.gguf --max-ctx 65536
--kv int8 --vram-reserve 1024 --mtp …MTP.strata --spec 4`), one engine at a
time, high reasoning. Product: `star_v4` (the v4 successor of the star semantic
product) over `source/star-v4.duckdb`.

Interactive workspace: 8 SQL executions, 50 rows per inspection, 120,000
characters of tool output, session-local TEMP tables/views, exact error feedback,
one FINAL SELECT. Raw run: `runs/strata_balanced_v4/star_v4/`.

## Totals

| Metric | Value |
|---|---:|
| Passes | **22 / 28** |
| Accuracy | **0.786** |
| Mean SQL steps per item | 3.18 |
| Median latency | 31.2 s |
| p95 latency | 56.8 s |
| Total tokens | 748,426 |
| Tokens per correct answer | **34,019** |
| Total GPU-visible item time | 878.3 s |
| GPU seconds per correct answer | **39.9 s** |

(The engine is local; there is no per-token price in the frozen config. Cost is
reported as tokens and GPU seconds per correct answer.)

## Per item

| # | Pass | Steps | Tokens | Latency (s) | Failure class |
|---|---|---:|---:|---:|---|
| Q01 | ✅ | 7 | 60,095 | 56.8 | — |
| Q02 | ✅ | 3 | 25,480 | 22.2 | — |
| Q03 | ✅ | 2 | 21,114 | 24.1 | — |
| Q04F | ✅ | 2 | 16,486 | 15.4 | — |
| Q04 | ✅ | 4 | 31,051 | 25.6 | — |
| Q05 | ✅ | 5 | 31,642 | 37.6 | — |
| Q06 | ✅ | 6 | 41,302 | 46.9 | — |
| Q07F | ❌ | 1 | 11,292 | 10.9 | result_shape |
| Q07 | ✅ | 5 | 36,425 | 31.2 | — |
| Q08 | ✅ | 4 | 30,443 | 39.8 | — |
| Q09 | ✅ | 4 | 33,630 | 50.5 | — |
| Q10 | ✅ | 3 | 31,297 | 25.8 | — |
| Q11 | ❌ | 1 | 15,691 | 17.2 | result_shape |
| Q12 | ❌ | 6 | 42,268 | 52.4 | business_grain |
| Q13 | ✅ | 4 | 38,395 | 41.3 | — |
| Q14 | ✅ | 4 | 28,065 | 33.1 | — |
| Q15 | ❌ | 0 | 5,066 | 7.8 | result_shape |
| Q16 | ✅ | 2 | 17,461 | 34.9 | — |
| Q17 | ✅ | 4 | 33,238 | 32.9 | — |
| Q18F | ✅ | 3 | 25,864 | 21.8 | — |
| Q18 | ❌ | 3 | 19,484 | 16.8 | query_execution |
| Q19 | ✅ | 3 | 26,857 | 35.2 | — |
| Q20 | ✅ | 3 | 30,168 | 77.3 | — |
| Q21F | ✅ | 1 | 12,959 | 20.6 | — |
| Q21 | ✅ | 3 | 29,586 | 40.4 | — |
| Q22 | ✅ | 1 | 15,284 | 17.7 | — |
| Q23 | ✅ | 1 | 10,751 | 16.6 | — |
| Q24 | ❌ | 4 | 27,032 | 25.6 | business_grain |

## Failure review (model-side, not design gaps)

- **Q07F** — selected the right airport and 09:00 block with correct values, but
  returned an extra `airport` column beyond the five requested; output shape
  fails.
- **Q11** — returned `component_name` “Mainline” instead of the requested
  component label and only one row; the warehouse has both, the model chose the
  display column.
- **Q12** — joined the equivalents fact to the network and component correctly,
  but grouped on the display label (“Late arriving aircraft”) instead of the
  request’s cause code; grain witness fails.
- **Q15** — answered with a `clarification` literal despite American, Delta and
  United being named; a model-side refusal, zero inspections.
- **Q18** — final SQL grouped by `c.carrier_code` but selected it without
  grouping; DuckDB binder error, no retry left.
- **Q24** — found the right incident (IAH, 202 min) but formatted the location
  as “IAH (Houston, TX, TX)”, which fails the grain witness.

No failure requires a new column or fact. The warehouse exposed the right
objects; the failures are SQL shape, grouping or label choices.

## Comparison

| Product | Passes / 28 | Accuracy | Median latency |
|---|---:|---:|---:|
| **star v4 (interactive)** | **22** | **0.786** | 31.2 s |
| star v3.2 (one-shot, previous best) | 18 | 0.643 | 8.1 s |
| star v3.1 (one-shot) | 15 | 0.536 | 11.0 s |
| star v3 (one-shot) | 8 | 0.286 | 12.5 s |
| star_semantic v1 (one-shot) | 6 | 0.214 | 10.1 s |

The interactive workspace costs more steps and latency per item, but it buys
four additional correct answers over the best one-shot star. The comparison is
not like-for-like: v3.2 was one-shot, v4 is allowed to inspect and iterate.
