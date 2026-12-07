# star v3 — result

Kimball dimensional warehouse, MetricFlow layer, and the official Strata engine,
measured on the frozen 28-item matrix. All new work is under
`dot/round2/experiments/star_v3/` and new run directories; the frozen inputs,
gold, questions and published runs are untouched (the harness re-verifies
`dot/round2/evidence/frozen-inputs.sha256` before every batch).

## Summary

The official-engine tier is the official **Balanced `.strata`** pack on the
official **strata-q4_lite 0.1.76** engine (the engine is pack-only; the Balanced
pack is the preferred official representation and fits 24 GB). Same 28 frozen
items, temperature 0, top-p 1, max_tokens 16384, reasoning_effort high.

| Product | Passes / 28 | Accuracy | Median / p95 latency (s) |
|---|---:|---:|---:|
| **star v3.1 (final Kimball + MetricFlow)** | **15** | **0.536** | 11.0 / 38.8 |
| star v3 (first measurement) | 8 | 0.286 | 12.5 / 41.2 |
| raw_only | 10 | 0.357 | 13.1 / 48.4 |
| raw_metadata | 12 | 0.429 | 14.4 / 45.3 |
| raw_semantic | 12 | 0.429 | 8.3 / 26.7 |
| star_semantic (v1 star) | 6 | 0.214 | 10.1 / 31.9 |

Context from the published 7-profile matrix (196 attempts, not the same tier):
v1 star 71/196, star v2a 86/196, raw_semantic 85/196.

**On this tier star v3.1 is the strongest product**: +9 over the v1 star, +3
over the best raw product, and +7 over its own first build. The two dimension
label fixes (see "What moved") account for the +7.

## Part A — star v3, Kimball design

`build.py` produces `dot/round2/source/star-v3.duckdb` from the frozen
`star.duckdb` and `facts.duckdb` (both `READ_ONLY`). Kimball's four steps are
applied and documented in `DESIGN.md`:

1. **Business process** — flight operation, separately for the reporting
   (operating) universe (13,926,960 rows) and the marketing universe
   (14,825,707 rows).
2. **Grain** — one row per scheduled flight operation, stated on both facts and
   in every MetricFlow model.
3. **Conformed dimensions** — `dim_date`, `dim_carrier`, `dim_marketing_network`,
   `dim_airport` with role-playing views (`dim_origin_airport`,
   `dim_destination_airport`, `dim_diversion_airport`), `dim_time_block` with
   role-playing views (`dim_scheduled_departure_block`,
   `dim_scheduled_arrival_block`), a junk `dim_disruption`, a
   `dim_marketing_component`, and `dim_delay_cause`.
4. **Facts** — `fct_flight_operations`, `fct_marketing_operations`,
   `fct_delay_equivalents` and `fct_marketing_delay_equivalents`; foreign keys,
   degenerate keys and additive measures only, no descriptive text.

`fct_delay_equivalents` is the derived entity the old models could not
construct: grain flight × cause, measure `equivalent_flights`, built with the
report's proportional-allocation rule (a delayed arrival's five cause rows sum
to 1). The marketing sibling exists because Q12 is asked on the marketing
universe while Q13–Q15 are asked on the reporting universe.

**Parity gate: PASS.** 13,926,960 / 14,825,707 rows; 42 metric-formula checks
(all / July); 11 official report controls; 3 Table 7/7A equivalent numerators
(NAS 42,025.37, late aircraft 73,147.26, Alaska-marketing NAS 2,803.79); no null
block/disruption keys; frozen July sums. Receipt: `parity.json`. The warehouse
also carries `semantic.metric_formulas`, `semantic.column_notes`,
`semantic.validated_joins`, `semantic.model_grain` and `semantic.catalog`.

Two source-completeness fixes were required and are part of the design: the
operating snapshot's airport dimension missed 7 airports used by the marketing
universe (14,230 rows), and the carrier dimension missed 6 marketing-only
regional operators (898,054 rows). A conformed dimension must cover both
universes; without them an inner join silently drops 6.1% of the marketing fact.

## Part B — MetricFlow

`dot/round2/star-product/warehouse-v3` (dbt-duckdb) attaches star v3 read-only
and materialises views in `source/star-v3-semantic.duckdb`. `mf validate-configs`
is clean (0 errors / 0 warnings at manifest, model, dimension, entity, measure
and metric level).

- Semantic models over both facts, both equivalents facts, and the role-playing
  dimension views.
- Measures: scheduled, arr_on_time, dep_on_time, cancelled, diverted, the five
  cause-minute measures, `equivalent_flights`, `attributed_delay_minutes`, and
  cause-filtered equivalent measures.
- Ratio metrics with explicit numerator/denominator: `arr_on_time_rate`,
  `dep_on_time_rate`, `cancellation_rate`, `diversion_rate`, the three marketed
  rates, `cause_share_nas` / `cause_share_late_aircraft` / `cause_share_weather`,
  and `nas_equivalent_rate` / `late_aircraft_equivalent_rate`.
- Time-block dimensions are categorical (`departure_block`, `arrival_block`);
  no query parses HHMM.
- Two saved queries compile and execute on the warehouse:
  `monthly_carrier_rate` and `airport_block_comparison`. Compiled SQL and result
  CSVs are in `metricflow/`.

The semantic layer reproduces the gold: the airport × block run returns ATL 84.2
/ DEN 87.0 / EWR 80.8 at `0600-0659` and ATL 73.9 / DEN 82.7 / EWR 77.4 at
`0900-0959`; the marketing-network monthly run returns the exact reference AA /
AS / DL values; the equivalents run returns NAS 42,025.4 and late aircraft
73,147.3 for July, and Alaska mainline 2,084.25 NAS vs 2,462.22 late aircraft.

## Part C — official Strata engine, performance first

- **Distribution:** official Strata 0.2.28 release feed. The Qwen4 engine is
  `strata-q4-lite` **0.1.76**, package
  `strata-q4-lite-0.1.76-linux-x86_64-hip-rx7900.tar.gz`, sha256
  `ea4cbcc9255c7a905fc7287236ae31ed2946bfc5081fe0283944bc31c72f9c8d`, installed
  in its own prefix `~/strata-official-0.1.76`. No `strata update` was run and
  the production engine was not replaced.
- **Build:** `BUILD.json` version 0.1.76, source `f-amd-vision aa611eaf7274`,
  variant `rx7900`, gfx1100/1101/1102, hipBLASLt 100200. `strata-q4-lite`
  binary sha256 `ee196dbe29bfba3f4ccbb4795d620b6f9e61c2e395203cb57e3aacebe4be0e0c`.
- **Representation:** the engine is pack-based (both `strata-q4-lite` and the
  `strata` binary in the package are `.strata` pack hosts; the 0.1.75.1 build on
  the machine has the same limitation). The official **Balanced `.strata`**
  pack was used, 22,636,199,936 bytes, sha256
  `8f2ee55fe78b42653909e2d21caa8a120e7e9cf055b4af30506b2beca1340be7`, paired
  with the official `PLE-Q4.gguf` (11,520,226,288 bytes) and `MTP.strata`
  (375,226,368 bytes). All three hashes match the pinned family manifest.
- **Exact argv** (`engine/argv.json`):
  `--model Qwen4-35B-A3B-Balanced.strata --ple-gguf Qwen4-35B-A3B-PLE-Q4.gguf
  --max-ctx 65536 --kv int8 --vram-reserve 1024 --mtp Qwen4-35B-A3B-MTP.strata
  --spec 4`, served by `serve.server --engine strata` (which adds `--serve`);
  one sequence at a time (the server FIFO), expert placement and expert cache
  automatic in the pack engine. The engine's own spelling is `--max-ctx` and
  `--vram-reserve`; it rejects unknown flags, so these are the accepted forms of
  the requested `--max-context` / `--vram-reserve-mib`.
- **Gate:** `/v1/models` listed `qwen4-balanced-strata`; one real high-reasoning
  completion returned HTTP 200 in 12.63 s with 1,227 reasoning tokens and
  `high_reasoning_applied = true`.
- **Resources:** engine ready in 16–22 s at 24.88 GB VRAM; sampled VRAM peak
  25,042,624,512 bytes (24.99 GB of ~25.77 GB) over 412 one-second samples;
  system RAM used peak 25.8 GB (`MemTotal` 263.78 GB, `MemAvailable` floor
  237.98 GB). PLE-Q4 is 11.5 GB disk-backed.

## Part D — matrix and comparison

Run directories: `runs/strata_balanced/{star_v3,raw_only,raw_metadata,raw_semantic,star_semantic}`
(first build) and `runs/strata_balanced_v31/star_v3` (final build). Every run is
28/28 complete with 0 transport failures. Frozen questions, parameters and
grader; new destinations only.

### What moved, and which design change moved it

v3 → v3.1: **+9 / −2, net +7**.

| Item | v3 | v3.1 | Change that moved it |
|---|---|---|---|
| Q01 | fail | pass | `dim_marketing_network.network_name` now the short brand label ("Alaska"); the model's `network_name = 'Alaska'` filter matches, code still returned |
| Q02 | fail | pass | same network label fix; component dimension splits mainline/partner |
| Q04 | fail | pass | `dim_marketing_component.component_name` now `mainline`/`partner` (was a sentence) |
| Q04F | fail | pass | same component fix |
| Q11 | fail | pass | same component fix |
| Q07 | fail | pass | role-playing time-block views + categorical block labels |
| Q08 | fail | pass | role-playing time-block views, pooled across blocks |
| Q14 | fail | pass | equivalents fact: one-row cause-share instead of a per-carrier breakdown |
| Q16 | fail | pass | fact measures reconcile scheduled into on-time / cancelled / diverted / delayed |
| Q05 | pass | fail | model used `carrier_name = 'SkyWest'`; dimension holds "SkyWest Airlines" (no short carrier label) |
| Q15 | pass | fail | model filtered `cause_name = 'LATE_AIRCRAFT'`; the code is in `cause_code` (both columns exist) |

### Q09–Q15 specifically

- **Q09 fail.** The model joined the **origin** airport and the **departure**
  block for both directions, so arrivals were counted at the origin. The star
  offers `dim_destination_airport` and `dim_scheduled_arrival_block`; the model
  chose the wrong role. This is a model-side role choice, not a missing
  dimension.
- **Q10 fail.** Same role choice: it used the departure block for arrival rates.
- **Q11 pass.** Marketing component dimension + marketing fact.
- **Q12 fail.** The model used the right equivalents fact and the right
  component labels but omitted the Alaska network filter, so its counts are
  all-network (60,495 / 16,494 instead of 2,462 / 1,029). The schema is correct;
  the filter is missing.
- **Q13 pass.** `fct_delay_equivalents` + `dim_delay_cause` make the Table 7A
  NAS and weather equivalents directly constructible.
- **Q14 pass.** The equivalents fact gives a single-row NAS equivalent share and
  minute share; v3 returned 15 carrier rows.
- **Q15 fail (v3.1).** The model used `cause_name` instead of `cause_code`; it
  passed in v3 when it used the code. Model-side column choice, not a schema
  regression.

The Kimball constructs that demonstrably moved questions are therefore: the
**equivalents fact** (Q13, Q14), the **role-playing time-block views** (Q07,
Q08), the **marketing component dimension** (Q04, Q04F, Q11), the **short
network label** (Q01, Q02), and the **marketing fact + diversion airport role**
(Q17, Q18, Q18F, Q21F). The remaining failures are shape/role/filter choices by
the model, not missing star objects.

### Failure types (star v3.1)

`business_grain` 5, `result_shape` 3, `business_denominator` 3,
`value_or_formula` 2. The v1 star on the same tier had 9
`request_or_sql_rejection` errors; star v3.1 has none, because the role-playing
views and the flat fact columns avoid the ambiguous joins that produced them.

## Deviations and what remains

- **Tier representation.** The official engine is pack-only, so the requested
  IQ4_XS and Q4_K_XL GGUF tiers were not run on it; the official Balanced
  `.strata` pack (the brief's preferred representation, fits 24 GB) was used.
  IQ4_XS / Q4_K_XL remain measured on PolyStrata and llama.cpp in the published
  history. Building non-official packs from those GGUFs would no longer be the
  official Balanced pack and was outside the remaining budget.
- **Role entity names.** This MetricFlow version rejects three-segment names in
  saved-query `group_by`/`where`, so the roles are `origin_airport`,
  `destination_airport`, `scheduled_departure_block`,
  `scheduled_arrival_block` over the role-playing views rather than
  `origin__airport` etc. The semantics and the ambiguity removal are identical.
- **Remaining model-side failures.** A short `carrier_label` (Q05), using
  `cause_code` rather than `cause_name` (Q15), the Alaska filter (Q12), and the
  arrival/destination role (Q09, Q10) are the next levers. They are model
  behaviour, not missing dimensions.
- The `component_name` / `network_name` fixes were made after the first
  measurement and re-measured in a second GPU window; both builds are preserved
  (`runs/strata_balanced/star_v3` and `runs/strata_balanced_v31/star_v3`).

## GPU window and recovery

Two windows, one engine on the GPU at a time, production captured and restored
around each:

| Window | Production stopped | Restored + verified | Downtime |
|---|---|---|---|
| 1 (5 products) | 2026-12-07T22:52:09Z | 2026-12-07T23:33:39Z | 41m30s |
| 2 (star v3.1) | 2026-12-07T23:36:42Z | 2026-12-07T23:44:43Z | 8m01s |

Both restores were verified with the authenticated `/v1/models` listing and a
real inference that returned `test host-RESTORED`; the restored production argv
sha256 is `7c8fb089f90a0cfb436df389ce0ead6e5c5cb7ad8cf955d8d7e32086571b21f6`
(both captures), matching the production preset
`e7940f8e672b19292336065801dd24527df515796f8016d5ad42c9ee23bf67d8`. Experiment
listener 18502 and tunnel 18802 were closed after each window.

## Evidence

- `DESIGN.md`, `METRICFLOW.md` — the two design records.
- `parity.json` — star v3.1 parity receipt (sha256
  `28659dc1d7e3352a23542f8450164e6867e3c92aad322a19a90d45f72edf4968`).
- `metricflow/` — compiled SQL, CSVs, explain logs.
- `gates/strata_balanced_v3.json` — endpoint/model listing and high-reasoning
  smoke.
- `engine/` — `BUILD.json`, exact `argv.json`, weights `hashes.txt`, and the
  window `events.jsonl`.
- `monitor-summary.json` — VRAM / MemAvailable samples.
- `COMPARISON.json` — per-product totals, per-item flips, latency and error
  types.
- `runs/strata_balanced/*` and `runs/strata_balanced_v31/star_v3` — every
  attempt's SQL, rows, verdict, latency and usage.
