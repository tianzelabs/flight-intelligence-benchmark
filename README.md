# Can a small intelligence product answer operational questions from a warehouse?

A blind benchmark of **seven local Qwen deployments** against **four DuckDB data products**, scored on 24 airline-operations questions (28 scored items) derived from US DOT / BTS public data.

The question behind it: when a model has to answer a real business question, how much of the outcome comes from the **model**, and how much from the **semantics you hand it**?

> **Status note (2026-12-08).** The matrix below is a **one-shot** benchmark: one model call, one SELECT per question. That measures single-shot SQL generation, not the workspace product this project is about. The interactive evaluation is now in place (see “Interactive workspace” below): the model can query up to eight times, build temporary intermediate state, read errors and iterate before submitting. One-shot numbers stay as a baseline.

## Interactive workspace

The product gives the model a DuckDB workspace instead of a single-shot prompt: up to 8 SQL executions per question, `CREATE TEMP TABLE/VIEW` for intermediate state, exact error messages fed back, then one final answer query that is graded.

Star v4 was designed by the analytics-engineering route — business processes, grain, conformed and role-playing dimensions, facts and MetricFlow semantics taken from the official report and field dictionary, with the design frozen before any result was seen. On the official Strata Balanced tier:

| Product | Passes / 28 | Median | Tokens per correct | GPU seconds per correct |
|---|---:|---:|---:|---:|
| **star v4 (Kimball + MetricFlow)** | **22** | 31 s | **34,019** | **39.9** |
| raw_semantic (control) | 19 | 43 s | 51,684 | 91.6 |
| star v3.2 (best one-shot) | 18 | 8 s | — | — |
| star v3.1 (one-shot) | 15 | 11 s | — | — |

Interaction changes the measurement: the same model gains four correct answers over the best one-shot star and is ~34% cheaper per correct answer in tokens and ~56% cheaper in GPU time when the model is the star. The remaining failures are model-side SQL choices, not missing warehouse objects. Caveat: 28 items per product, so ±5 passes is noise; the cost gap is the clearer signal. Design, parity and per-item reports: [experiments/star_v4](dot/round2/experiments/star_v4/REPORT-RUNS.md).

## Headline results

784 attempts, one question at a time, temperature 0, high reasoning, identical frozen prompts.

| Deployment | Weight | As-run | Guard-corrected | Median latency |
|---|---|---:|---:|---:|
| Qwen3.8 Flash Next, Strata | UD-IQ4_XS | 55/112 | **60/112** | 172 s |
| Unsloth IQ3_XXS | UD-IQ3_XXS | 46/112 | 51/112 | 24 s |
| Unsloth Q6_K_XL | UD-Q6_K_XL | 48/112 | 50/112 | 23 s |
| Unsloth Q4_K_XL | UD-Q4_K_XL | 42/112 | 46/112 | 15 s |
| Unsloth IQ4_XS | UD-IQ4_XS | 41/112 | 44/112 | 12 s |
| Unsloth Q5_K_XL | UD-Q5_K_XL | 38/112 | 44/112 | 20 s |
| Qwen4 PolyStrata | UD-IQ4_XS | 37/112 | 40/112 | 7 s |

\* As first built. A follow-up with the same star structure but an unambiguous interface scored 86/196 — see below and [the experiment](dot/round2/experiments/star_v2/RESULT.md).

“Guard-corrected” re-executes only the attempts the frozen SQL allowlist rejected for harmless read-only functions (`EXISTS`, `REGEXP_EXTRACT`, `LPAD`, …); everything else is identical.

**What moved the score more: the product, not the model.**

| Product | What the model can see | Corrected accuracy |
|---|---|---:|
| Raw detail only | tables, column names, types | 87/196 (44%) |
| Raw + full column dictionary | + 228 official field descriptions | 77/196 (39%) |
| Raw + MetricFlow semantics | + 16 metric formulas, no star schema | **94/196 (48%)** |
| Star schema + MetricFlow | pre-joined star, materialized `on_time`, metric catalog | 77/196 (39%)* |

Two findings worth arguing about:

1. **A column dictionary changed nothing; metric definitions did.** Telling the model what a column *means* did not help. Telling it the denominator and aggregation — `on_time_rate = sum(on_time) / sum(1)` — helped every model.
2. **The physical star schema did not add accuracy on top of the semantics.** As built, it was below “raw + MetricFlow” for all seven deployments. That turned out to be an interface problem, not a structural one: a follow-up rebuilt the star with explicit `arr_on_time`/`dep_on_time`, `TIME` clocks, block labels and unambiguous carrier/network names, and it moved from **71/196 to 86/196** (raw + MetricFlow: 85/196), with the gain concentrated in the direction/time questions (Q23 0→7, Q07 1→6). Modelling the tables is still not the same as modelling the question — but a star is not inherently worse, it was under-specified. See [the interface experiment](dot/round2/experiments/star_v2/RESULT.md).

Also: Qwen4 was ~23× faster than Qwen3.8 but 20 items worse; it produced roughly one-twelfth as much reasoning text at the same requested `reasoning_effort: high`, and that was not truncation (all completions ended normally). On multi-step definitional questions, “parity” did not reproduce.

### Same tiers, different engine

Five Qwen4 tiers were rerun on PolyStrata (generic GGUF build, same prompts, 112 attempts per tier, 65k context, experts auto-placed on the CPU):

| Tier | Strata | llama.cpp | Strata median / p95 | llama.cpp median / p95 |
|---|---:|---:|---:|---:|
| Q5_K_XL | 39 | 38 | 11.0 / 28.7 s | 19.7 / 61.0 s |
| Q6_K_XL | 39 | 48 | 12.3 / 34.5 s | 22.9 / 63.8 s |
| Q4_K_XL | 47 | 42 | 11.1 / 33.8 s | 15.3 / 56.3 s |
| IQ3_XXS | 42 | 46 | 7.9 / 23.1 s | 24.3 / 73.6 s |
| IQ4_XS | 46 | 41 | 7.1 / 19.5 s | 12.3 / 29.0 s |

Accuracy does not change with the engine: no tier differs significantly (paired McNemar p from 0.10 to 1.00; the Q6 gap of 9 passes is p=0.095). What changes is speed — every tier is 1.6–3× faster on Strata, and the tail latency roughly halves. Full evidence: [STRATA-MATRIX.md](dot/round2/evidence/strata/STRATA-MATRIX.md).

### Star v3: Kimball design and MetricFlow

The star was rebuilt a third time as a proper Kimball dimensional warehouse: explicit grain, conformed dimensions, role-playing origin/destination and departure/arrival time-block dimensions, a junk disruption dimension, and a flight × cause **delay-equivalents fact** so the report's proportional allocation is materialised instead of left to the model. MetricFlow was rebuilt over it with role-playing entities, explicit ratio metrics and two saved queries that compile and execute.

On the official Strata 0.2.28 engine with the official Balanced pack (28 items per product):

| Product | Passes | Median latency |
|---|---:|---:|
| **star v3.1 (Kimball + MetricFlow)** | **15/28** | 11.0 s |
| star v3 (first build) | 8/28 | 12.5 s |
| raw_semantic | 12/28 | 8.3 s |
| raw_metadata | 12/28 | 14.4 s |
| raw_only | 10/28 | 13.1 s |
| star_semantic (v1 star) | 6/28 | 10.1 s |

The equivalents fact moved Q13/Q14, the role-playing time-block views moved Q07/Q08, and a short-network/component label fix moved Q01/Q02/Q04/Q11/Q16. This is one tier and 28 items, so the +3 over raw_semantic is inside noise; the +9 over the original star is the clearer signal. [Design](dot/round2/experiments/star_v3/DESIGN.md) · [Result](dot/round2/experiments/star_v3/RESULT.md)

### Engine upgrade and the Loop

Strata 0.2.29 upgraded the stack in place: control 0.1.77, Qwen3.8 engine 0.1.73, Qwen4 engine 0.1.76 (newest AMD build), refreshed Qwen4 MTP. On the production preset the new engine measured 71.5 vs 69.0 tok/s decode and **93.3 vs 51.3 tok/s prefill** with identical VRAM, and production was switched to it with 0.1.69 kept for rollback.

The Qwen4 Loop (2 passes, official `Qwen4-35B-A3B-Loop.safetensors`) was measured on the same 28 items: **23/28 vs 22/28**, at **2.2× wall-clock and 2.4× GPU seconds per correct answer**. Three items gained and two lost. One caveat: control 0.1.77 drops the MTP drafter while the Loop is active, so the Loop arm also lost speculative decoding — the speed penalty is not purely the Loop's. The accuracy difference is inside the 28-item noise band, so the Loop is not enabled by default.

### The workbench vs one-shot, and the Loop

Same warehouse (star v4), same engine, same 28 items — only the protocol differs:

| Protocol | Passes / 28 | GPU s / correct | Output tok/s | Completion tokens / correct |
|---|---:|---:|---:|---:|
| Workbench (up to 8 queries, temp state, error feedback) | **21–22** | **36.3** | — | 35,822 |
| One-shot (one request, one SQL) | 17 | 37.5 | 131.5 | 4,928 |

The workbench buys **+4–5 correct answers at essentially the same GPU seconds per correct answer**, at roughly seven times the completion-token volume (it re-reads context and retries). One-shot is faster per question (8.5 s median vs 31 s) and cheaper in tokens; the workbench converts tokens into accuracy.

Loop sweep (same tier, same 28 items):

| Configuration | Passes | GPU s / correct | Notes |
|---|---:|---:|---|
| no-loop + MTP | 21–22 | 36–40 | Pareto front |
| Loop 2 | **23** | 97–102 | +1, inside ±5 noise |
| Loop 2 compact | 21 | 86 | dominated |
| Loop 3 | 21 | 135 | dominated |
| Loop 2 + MTP | — | — | **refused by the engine** (compiled gate) |

MTP-only shows 73.6% draft acceptance at 124–128 tok/s. On the official 0.1.76 AMD build the Loop/MTP exclusion is compiled into `strata-q4-lite` (gate `main+0x24ae`, forced `loop_passes=2`, zero accepted drafts in a full run), so the community RDNA4 result is not transferable to this card. Full table and evidence: [experiments/loop_tune/PARETO.md](dot/round2/experiments/loop_tune/PARETO.md).

### Twelve deployment arms on the workbench

Same warehouse (star v4.1), same 28 items, same workbench, different deployments. Full table: [experiments/pareto/REPORT.md](dot/round2/experiments/pareto/REPORT.md).

| Arm | Passes | GPU-s / correct | Median |
|---|---:|---:|---:|
| **llama.cpp IQ4_XS** | **24/28** | 37.1 | 27.5 s |
| llama.cpp IQ3_XXS | 22/28 | 69.3 | 40.7 s |
| llama.cpp Q4_K_XL | 22/28 | 50.6 | 34.2 s |
| **PolyStrata IQ3_XXS** | 21/28 | **25.4** | 13.8 s |
| PolyStrata Q4_K_XL | 21/28 | 43.2 | 21.1 s |
| PolyStrata Q5_K_XL | 21/28 | 42.4 | 23.1 s |
| PolyStrata Q6_K_XL | 20/28 | 49.2 | 21.3 s |
| llama.cpp Q5_K_XL | 21/28 | 86.6 | 45.8 s |
| llama.cpp Q6_K_XL | 21/28 | 106.9 | 58.2 s |
| Qwen4 Balanced (official) | 19/28 | 43.0 | 25.9 s |
| PolyStrata IQ4_XS | 18/28 | 29.5 | 17.9 s |
| Qwen3.8 Flash Next (production) | 18/28 | 159.6 | 108.1 s |

Every accuracy difference sits inside the ±5-item band, so the robust ordering is **cost**, not accuracy: the two cheapest correct answers cost 25 and 37 GPU seconds; everything else costs 42–160. The Pareto front is PolyStrata IQ3_XXS (cheapest) and llama.cpp IQ4_XS (highest score). Q24 failed on all twelve arms because the models returned a carrier name where the question asks for a code and added extra columns; Qwen3.8 also recorded one production engine fault on Q02.

### Multi-source POC: when integration is the job

The single-fact benchmark cannot test Kimball integration, because the two flight universes share keys and the dimensions are tiny. This POC adds two genuinely different sources for July 2024 and nine questions that need at least two of them:

- **NOAA ISD/ASOS** hourly weather: 17,212 reports → 11,156 station-hours across 15 airports, 271 thunderstorm hours.
- **BTS T-100** domestic segments: 38,032 segments, 790,376 departures, 94.4 M seats.
- Flights as before; a first-class IATA ↔ ICAO ↔ USAF/WBAN ↔ DOT mapping.

Star v5 adds `dim_weather_station` plus a bridge, conformed `dim_airport`/`dim_carrier`/`dim_date`, and two new facts at native grains; flight facts are measure-identical to v4.1 and both new sources reconcile exactly. MetricFlow validates clean with two cross-source saved queries.

Two semantic scenarios on the workbench, same nine questions:

| Tier | star_semantic | raw_semantic_v5 | Tokens per correct (star / raw) |
|---|---:|---:|---:|
| PolyStrata IQ4_XS | **4/9** | 1/9 | 77,742 / 601,669 |
| llama.cpp IQ4_XS | **6/9** | 4/9 | 47,241 / 141,822 |

The raw product spends turns rebuilding the station→airport and UTC→local bridges and still mis-joins them (Q01, Q02, Q04, Q05, Q09). The star separates by 2–3 items and costs 3–7.7× fewer tokens per correct answer. Nine items cannot establish significance — this is a directional result — but the failure pattern is exactly the integration work the star exists to remove. [Report](dot/round2/experiments/multisource/REPORT.md)

## The four products

All four read the same 24 months of BTS On-Time Performance data (13,926,960 operating rows; 14,825,707 marketing rows; 2023-01 to 2024-12) through DuckDB, call a local Qwen endpoint from SQL (`ai_provider_call`), and execute the returned SQL behind a read-only guard.

| Product | Exposes | Semantic layer |
|---|---|---|
| `raw_only` | `bts.flights`, `bts.marketing_flights` | none |
| `raw_metadata` | same + official field dictionary + carrier table | none |
| `raw_semantic` | same + metric formulas and definitions | MetricFlow metrics, no star schema |
| `star_semantic` | dbt star (`fct_flights`, `flights_wide`, dimensions) + metric catalog | MetricFlow + star |

Metric definitions live in dbt/MetricFlow YAML and are compiled and executed on ClickHouse; a compact catalog (metric → formula → description, plus validated joins) is shipped into DuckDB and injected into the model prompt. Nothing else about the warehouse crosses over.

## Scoring

- Gold answers come from an independent reference implementation over the raw snapshots, reconciled against the DOT Air Travel Consumer Report (11 official control groups, all passing).
- A second, independent implementation reproduces **28/28 items and 223/223 cells**, and 24/24 primary items were checked cell-by-cell against the published report PDFs.
- Grading checks value, business grain, denominator witness, and follow-up continuity, and records an error type per failure.
- The model never sees gold, and the prompt contains no report values (audited).

Full method: [docs/METHOD.md](docs/METHOD.md). Caveats and known ambiguities: [docs/LIMITATIONS.md](docs/LIMITATIONS.md). Per-attempt records: `dot/round2/runs/*/*/results.jsonl` (SQL, status, verdicts, latency, usage).

## Reproduce

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python dot/shared/install_extensions.py          # DuckDB httpfs + ai
.venv/bin/python dot/round2/shared/download.py --expanded  # 24 months, SHA-checked
# build ClickHouse schemas + DuckDB snapshots, then:
DOT_UNSLOTH_API_KEY=... .venv/bin/python dot/round2/shared/run.py \
  --profile unsloth_q6kxl --products raw_semantic \
  --destination dot/round2/runs/unsloth_q6kxl/b3-raw-semantic
```

Model endpoints are loopback-only and configured by environment variables; see `dot/round2/shared/model-config.example.json`. Raw BTS archives, model weights and DuckDB databases are not committed — `dot/round2/evidence/source.json` holds every URL and SHA-256.

## Data and licence

Code: MIT. Data: US government public domain (BTS On-Time Performance; DOT Air Travel Consumer Report). See [DATA.md](DATA.md). Model weights are not redistributed; quantizations come from Unsloth’s GGUF releases and are identified by hash in `dot/round2/evidence/reproducibility.json`.

The questions and gold answers are published in full. This set is therefore a one-off benchmark, not a reusable blind test.
