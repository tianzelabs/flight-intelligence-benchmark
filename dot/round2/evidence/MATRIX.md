# Round 2 matrix

784 formal attempts: 7 profiles x 4 products x 28 scored items. Each attempt was one native DuckDB request at temperature 0, top-p 1, max_tokens 16,384 and reasoning_effort high. Scores are as run; the guard-corrected column re-executes only attempts rejected by the frozen SQL function allowlist and grades them with the same grader.

| Profile | As-run passes | As-run accuracy | Guard-corrected | Median s | p95 s | Median reasoning chars | Median completion tokens | Transport failures | VRAM peak GiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| qwen38 | 55/112 | 0.4911 | 60/112 | 172.5 | 179.7 | 46734 | 12664 | 0 | 23.06 |
| qwen4 | 37/112 | 0.3304 | 40/112 | 7.3 | 19.9 | 3722 | 1231 | 14 | 20.66 |
| unsloth_iq4xs | 41/112 | 0.3661 | 44/112 | 12.3 | 29.0 | 3618 | 1304 | 0 | 22.3 |
| unsloth_iq3xxs | 46/112 | 0.4107 | 51/112 | 24.3 | 73.6 | 3535 | 1362 | 0 | 12.14 |
| unsloth_q4kxl | 42/112 | 0.375 | 46/112 | 15.3 | 56.3 | 3613 | 1325 | 0 | 22.96 |
| unsloth_q5kxl | 38/112 | 0.3393 | 44/112 | 19.7 | 61.0 | 3461 | 1304 | 0 | 22.44 |
| unsloth_q6kxl | 48/112 | 0.4286 | 50/112 | 22.9 | 63.8 | 3763 | 1353 | 0 | 22.03 |

## Per-product passes (as run)

| Profile | raw_only | raw_metadata | raw_semantic | star_semantic |
|---|---:|---:|---:|---:|
| qwen38 | 11/28 | 12/28 | 18/28 | 14/28 |
| qwen4 | 10/28 | 5/28 | 13/28 | 9/28 |
| unsloth_iq4xs | 13/28 | 10/28 | 10/28 | 8/28 |
| unsloth_iq3xxs | 10/28 | 13/28 | 12/28 | 11/28 |
| unsloth_q4kxl | 10/28 | 9/28 | 12/28 | 11/28 |
| unsloth_q5kxl | 11/28 | 10/28 | 9/28 | 8/28 |
| unsloth_q6kxl | 12/28 | 15/28 | 11/28 | 10/28 |

## Deployment facts and caveats

| Profile | Deployment | Context | Slots | MTP | VRAM peak GiB |
|---|---|---:|---:|---|---:|
| qwen38 | Strata, IQ4_XS, 2 slots, 131072 ctx, MTP + batch MTP, all GPU | 131072 | 2 | yes | 23.06 |
| qwen4 | PolyStrata, IQ4_XS, 1 seq, 131072 ctx, no MTP, VRAM reserve 2500, conversation cache 0 | 131072 | 1 | no | 20.66 |
| unsloth_iq4xs | llama.cpp HIP, IQ4_XS, 65536 ctx, 1 slot, MTP1, default KV, mmap, auto placement | 65536 | 1 | yes | 22.3 |
| unsloth_iq3xxs | llama.cpp HIP, IQ3_XXS, 65536 ctx, 1 slot, no MTP, q8_0 KV, 24 CPU-expert layers, 1536 MiB cache, resident | 65536 | 1 | no | 12.14 |
| unsloth_q4kxl | llama.cpp HIP, Q4_K_XL, 65536 ctx, 1 slot, MTP1, default KV, 10 CPU-expert layers, 1024 MiB cache, resident | 65536 | 1 | yes | 22.96 |
| unsloth_q5kxl | llama.cpp HIP, Q5_K_XL, 65536 ctx, 1 slot, MTP1, default KV, 14 CPU-expert layers, 768 MiB cache, resident | 65536 | 1 | yes | 22.44 |
| unsloth_q6kxl | llama.cpp HIP, Q6_K_XL, 65536 ctx, 1 slot, MTP1, default KV, 17 CPU-expert layers, 1024 MiB cache, resident | 65536 | 1 | yes | 22.03 |

The Unsloth rows are deployment comparisons, not pure quantization effects: IQ3_XXS differs from IQ4_XS in KV type (q8_0 versus default), MTP (none versus 1 token), expert placement (24 CPU-expert layers versus auto) and load mode (resident versus mmap). IQ3_XXS scoring 46 against IQ4_XS at 41 therefore does not mean 3-bit beats 4-bit in general; Q4_K_XL lands between them at 42, and Q6_K_XL at 48. The qwen4 endpoint was restarted with conversation cache 0 after the original cache produced HTTP 400 `save idx_pool: invalid argument`; that changes reuse and latency only, not model, context, VRAM reserve or reasoning.

## Star versus raw semantic

- **qwen38**: star_semantic adds failures on Q06, Q07F, Q08, Q16, Q21, Q23 relative to raw_semantic.
- **qwen4**: star_semantic adds failures on Q01, Q04, Q05, Q06, Q07, Q24 relative to raw_semantic.
- **unsloth_iq4xs**: star_semantic adds failures on Q01, Q04F, Q17, Q18F relative to raw_semantic.
- **unsloth_iq3xxs**: star_semantic adds failures on Q01, Q07 relative to raw_semantic.
- **unsloth_q4kxl**: star_semantic adds failures on Q07, Q20, Q23, Q24 relative to raw_semantic.
- **unsloth_q5kxl**: star_semantic adds failures on Q01, Q05, Q19, Q21F, Q23 relative to raw_semantic.
- **unsloth_q6kxl**: star_semantic adds failures on Q01, Q07, Q16, Q23 relative to raw_semantic.

## Transport failures and retries

qwen4 b2-raw-metadata lost 14 of 28 attempts to HTTP 400 before producing any token. Those rows remain in the matrix as recorded. The 14 question x product attempts plus their four required parents were replayed on the restarted cache-0 endpoint into `dot/round2/runs/qwen4/retry-raw-metadata-2`; all 18 produced model responses (retry 1 was an intermediate replay that still hit the broken endpoint and produced 7 responses). Retries are infrastructure repeats, not extra scoring attempts. No other profile had a transport failure.

## GPU window and recovery

- Window opened 2026-12-07T02:06:30Z and closed 2026-12-07T06:16:09Z.
- Total production downtime: 4h 9m 39s (14979 s).
- Restore took 37 s and was verified with the authenticated model list plus a real inference returning `PRODUCTION-RESTORED`.
- Restored launch matches the capture (argv sha 7c8fb089f90a..., preset sha e7940f8e672b..., 2 slots, 131072 context, MTP and batch MTP).
- Q6_K_XL memory minimum 172.3 GiB available, swap peak 2.2 MiB.
- Experiment listener 18415 and tunnels [18715, 18797] are closed.

## Evidence

- `matrix-summary.json` — per-item SQL, verdicts, latency, usage for every attempt
- `failure-matrix.json` — per-question pass/fail by profile and product
- `guardfix.json` — every rejected candidate, blocking function, re-execution result
- `gates/<profile>.json` — endpoint gate, model listing, reasoning evidence, VRAM peak
- `gates/qwen4-restart.json` — cache change and reasoning-parity probe
- `reproducibility.json` — hosts, versions, weight hashes, deployment settings, batch commands
- `frozen-inputs.sha256` — frozen input manifest (passes `shasum -c`)
