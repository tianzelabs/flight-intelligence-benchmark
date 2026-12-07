# Round 2 evidence index

Round 2 ran the same 24 primary questions plus 4 follow-ups against four DuckDB products (`raw_only`, `raw_metadata`, `raw_semantic`, `star_semantic`) on seven local Qwen deployments: 784 formal attempts, serial, one at a time. Scores are as run; a guard-corrected score is reported separately for attempts blocked only by the frozen function allowlist.

Start with [MATRIX.md](MATRIX.md). It contains the 7x4 summary, per-product splits, deployment caveats, transport failures, downtime and restore evidence.

| Document | Purpose |
|---|---|
| [MATRIX.md](MATRIX.md) | scores, latency, reasoning, VRAM, caveats, restore |
| [matrix-summary.json](matrix-summary.json) | machine-readable per-item results and SQL |
| [failure-matrix.json](failure-matrix.json) | per-question pass/fail by profile and product |
| [guardfix.json](guardfix.json) | allowlist-only rejections re-executed and regraded |
| [gates/](gates/) | per-profile endpoint gates and qwen4 restart probe |
| [window-facts.json](window-facts.json) | downtime, capture hashes, restore facts, memory peaks |
| [window-events.jsonl](window-events.jsonl) | raw GPU window event log |
| [reproducibility.json](reproducibility.json) | hosts, versions, weight hashes, batch commands |
| [frozen-inputs.sha256](frozen-inputs.sha256) | frozen input manifest |
| [DEPLOYMENT-PLAN.md](DEPLOYMENT-PLAN.md) | deployment plan updated with measured facts |

Raw batch records live under `dot/round2/runs/<profile>/` (`requests.jsonl`, `results.jsonl`, `batches.json`). Nothing under `dot/evidence/` or the root product databases was modified.
