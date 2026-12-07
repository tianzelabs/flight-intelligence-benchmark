# Method

## 1. Questions

24 primary questions plus 4 follow-ups, authored for this test and frozen before any model ran. They are anchored to the public US DOT Air Travel Consumer Report (ATCR) tables 1B, 3, 4, 6, 7, 7A and 8, and to the BTS On-Time Performance microdata for January–July 2024, with 2023 data used for cross-month comparisons.

They cover:

- weighted year-to-date rates versus a simple average of monthly rates
- marketing network versus operating carrier, including branded partners
- scheduled departure versus scheduled arrival blocks (two different denominators)
- delay-cause shares using the report’s flight-equivalent attribution
- individual tarmac-delay records and rolling seven-day context
- month-over-month changes and rankings

Each item has a frozen prompt, an expected result set (rows, order, rounding), a business-grain statement, and for two items an expert rubric for a free-text recommendation column.

## 2. Data

- BTS Reporting Carrier On-Time Performance: 13,926,960 rows, 2023-01 to 2024-12, 109 fields.
- BTS Marketing Carrier On-Time Performance: 14,825,707 rows, same period, 119 fields.
- Every monthly archive is pinned by URL and SHA-256 in `../evidence/source.json`; per-month row counts and key collisions are in `../evidence/monthly-facts.csv`.
- The 2024-01 to 2024-07 aggregates were reconciled to the official ATCR: 11 control groups, all passing (`../evidence/report-reconciliation.json`).

## 3. Products

All four products are separate DuckDB databases over the same snapshots; each exposes a different amount of semantics.

| Product | Relations | Semantics |
|---|---|---|
| `raw_only` | raw operating and marketing detail | none |
| `raw_metadata` | raw detail + 228-field official dictionary + carriers | column dictionary |
| `raw_semantic` | raw detail + metric formulas + validated joins | MetricFlow metrics, no star |
| `star_semantic` | dbt star (fact, dimensions, wide views) + metric catalog | MetricFlow + star |

Metric definitions live once, in `raw-semantic/warehouse/models/metrics.yml` and `star-product/warehouse/models/metrics.yml` (semantic models, measures, ratio metrics). MetricFlow compiles them to SQL, which is executed against ClickHouse during the build (see `../evidence/star-mf-clickhouse-sql.log`). A compact catalog is then published into DuckDB:

- `semantic.metric_formulas`: 16 rows of `metric, formula, description`
- `semantic.validated_joins`: join key, cardinality, role

The runner injects that catalog plus the physical schema into the system prompt. For `raw_semantic` the formulas are present but no physical `on_time` column and no join graph exists, so the model must translate the definition onto raw columns. For `star_semantic` the definition is materialized and pre-joined.

## 4. Execution path

```
question -> DuckDB SQL -> ai_provider_call -> local Qwen endpoint
         -> candidate SQL -> read-only guard -> execute -> trace -> grade
```

- One statement, `SELECT` only, whitelisted relations per product, function allowlist, no external files or table functions.
- The endpoint is a loopback address behind an SSH tunnel; credentials come from environment variables and are never written to evidence.
- Parameters are frozen: temperature 0, top-p 1, max_tokens 16384, `reasoning_effort: high`, non-streaming.
- Per attempt the runner writes an audit record (question and body hashes, settings, HTTP status, latency, model, reasoning presence) and a graded result (SQL, status, error type, grain/denominator/continuity verdicts, rows, elapsed seconds, usage).
- A 330-second interrupt bounds each attempt; the endpoint timeout is shorter.

A forwarder sits between DuckDB and the model and rejects any request whose prompt, model id, settings or prior-context text differs from the frozen expectations.

## 5. Gold and grading

Gold is produced by `../grader/reference.py`, an independent implementation that never reads the graded product tables. It is reconciled against the official report aggregates.

- Values: integers exact; two-decimal values compared with a 0.005 window.
- Shape: row count, column order and requested sort order must match.
- Business grain and denominator witnesses: separate verdicts, so a correct number with the wrong denominator is visible rather than silently passing.
- Continuity: a follow-up must reference its parent trace; a primary must not.
- Two items additionally carry a free-text recommendation column, scored against a rubric and recorded separately from the numeric result.

An independent reimplementation (`../grader/independent/`) recomputes all 28 items through three different routes (raw detail, star snapshot, dbt raw-semantic views) and reproduces 223/223 cells; 24/24 primary items were also checked against the published ATCR PDFs.

## 6. Profiles and windows

Seven deployments on one AMD RX 7900 XTX (24 GB), one at a time:

| Profile | Engine | Context | Slots | MTP | Placement |
|---|---|---:|---:|---|---|
| qwen38 | Strata HIP | 131072 | 2 | batch MTP | all GPU |
| qwen4 | PolyStrata HIP | 131072 | 1 | no | VRAM reserve 2500 MiB, cache off |
| unsloth_iq4xs | llama.cpp HIP | 65536 | 1 | 1 token | mmap, auto |
| unsloth_iq3xxs | llama.cpp HIP | 65536 | 1 | no | 24 CPU-expert layers, q8_0 KV |
| unsloth_q4kxl | llama.cpp HIP | 65536 | 1 | 1 token | 10 CPU-expert layers |
| unsloth_q5kxl | llama.cpp HIP | 65536 | 1 | 1 token | 14 CPU-expert layers |
| unsloth_q6kxl | llama.cpp HIP | 65536 | 1 | 1 token | 17 CPU-expert layers |

Engine builds, binary hashes and weight hashes are in `../evidence/reproducibility.json`; the production service was stopped for the Qwen4/Unsloth window, then restored from its captured launch and verified with an authenticated inference.

## 7. What is measured

Per profile and product: passes, accuracy, median and p95 latency, median reasoning characters and completion tokens, transport failures, peak VRAM. Per question: pass/fail by profile and product, so concept failures (all profiles fail) can be separated from schema or product failures.

`../evidence/MATRIX.md` is the generated summary; `../evidence/failure-matrix.json` has the per-question view; `../grader/hardened-report.md` and `../evidence/guardfix.json` contain the post-hoc sensitivity passes.
