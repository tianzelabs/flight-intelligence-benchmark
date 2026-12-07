# DOT Round 2 — advanced BTS blind test

Four DuckDB data products are asked the same 28 frozen airline-operations questions
(24 primary items plus 4 follow-ups) by seven local Qwen deployments. Scoring is
independent of the model: gold answers, grain witnesses, denominator witnesses and
follow-up continuity are checked after the fact, so every attempt counts even when it
fails.

## Layout

| Path | Contents |
|---|---|
| `shared/questions.json` | 24 frozen questions plus 4 follow-ups, in dependency order |
| `shared/query.sql` | DuckDB workflow: schema context, model call, read-only guard, execution, trace |
| `shared/engine.py` | Product catalogs, SQL allowlist and fail-closed statement guard |
| `shared/model-config.example.json` | Seven profile endpoints, model IDs and frozen request parameters; copy to `model-config.json` |
| `shared/run.py` | Serial runner; one audit and one graded result record per attempt |
| `shared/source.py`, `shared/star.py` | ClickHouse round-2 build and DuckDB snapshot builders |
| `grader/gold.json` | Independent gold answers, grains and rubric |
| `grader/reference.py`, `grader/reconcile.py` | Independent recomputation and reconciliation |
| `raw-semantic/warehouse`, `star-product/warehouse` | dbt and MetricFlow definitions actually built |
| `evidence/frozen-inputs.sha256` | Hash manifest of every frozen input; `run.py` verifies it first |

Generated DuckDB files, BTS archives, UI state and run output are not committed.
`evidence/source.json` records every download URL, byte count and SHA-256 so the
24-month source can be refetched and verified.

## Reproduce

Requirements: Python 3.12 on macOS, DuckDB 2.0.1 with the `ai` and `httpfs`
extensions, a ClickHouse instance for the round-2 schemas, and a local Qwen endpoint
reachable only through a loopback SSH tunnel.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 1. Fetch and verify 24 months of BTS On-Time Performance archives.
.venv/bin/python dot/round2/shared/download.py --expanded

# 2. Build the isolated ClickHouse round-2 schemas and the DuckDB snapshots.
#    The loader password is read from the environment by profiles.yml.
DOT_LOADER_PASSWORD=... .venv/bin/python dot/round2/shared/source.py --expanded
DOT_LOADER_PASSWORD=... .venv/bin/python dot/round2/shared/star.py
```

Model endpoints and credentials are environment-only. Set the variable named by each
profile in your local `shared/model-config.json` (`DOT_QWEN38_API_KEY`, `DOT_QWEN4_API_KEY`,
`DOT_UNSLOTH_API_KEY`) and forward the endpoint to a loopback port, for example:

```sh
ssh -fNT -L 127.0.0.1:18780:127.0.0.1:8080 qwen-host
```

Run one batch at a time. The destination must not exist yet, and every follow-up must
stay in the same batch as its parent:

```sh
.venv/bin/python dot/round2/shared/run.py \
  --profile qwen38 --products raw_only \
  --destination dot/round2/runs/qwen38/b1-raw-only
```

Each batch writes `requests.jsonl` (question and body hashes, settings, HTTP status,
latency, model, reasoning presence) and `results.jsonl` (status, SQL, error type,
grain/denominator/continuity verdicts, rows, elapsed seconds, usage). The batch
manifest `batches.json` records why a batch was split, and `matrix-summary.json`
rebuilds the full matrix without a GPU.

## Freeze

`shasum -c dot/round2/evidence/frozen-inputs.sha256` must pass before any formal
attempt and no frozen file changes afterwards. Round 1 history under `dot/evidence/`
and the root product databases are not part of this matrix and are never modified.
