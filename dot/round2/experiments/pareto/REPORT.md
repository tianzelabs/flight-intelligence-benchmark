# Twelve-arm workbench comparison — star v4.1 Pareto dataset

Product: `source/star-v4.1.duckdb` / `star-product/warehouse-v4.1` (bounded semantic dictionary, 11397 chars of analyst context). Protocol: frozen 28 items, 8 SQL executions, 50 rows per inspection, 120 000 characters of tool output, 14 turns, one FINAL SELECT; request parameters temperature 0, top-p 1, max_tokens 16 384, reasoning_effort high.

Cost is measured as per-item request wall time on an otherwise idle card ("GPU seconds"), the same definition used for the star v4 baseline. Cost per correct answer = total GPU seconds / passes.

**Reading the comparison.** Every arm answers the same 28 frozen items with the same warehouse and the same workbench. The arms still differ in engine, quantisation, KV cache, drafting strategy and context window, so this is a **deployment comparison, not a controlled ablation**: no single difference is isolated, and the 28-item noise band is ±5 items (±17.9 pp).

## Arms

| arm | model | quant | engine | passes/28 | acc | median s | p95 s | out tok/s | tok/correct | GPU s | GPU-s/correct | VRAM GiB | Δ vs v4 no-loop |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `qwen38` | Qwen3.8 Flash Next | UD-IQ4_XS v31 (production pack) | Strata 0.1.73 (production endpoint) | 18 | 64.3% | 108.1 | 176.8 | 69.7 | 21582 | 2872 | 159.6 | 23.07 | -4 |
| `qwen4_balanced` | Qwen4 35B-A3B | Balanced (.strata pack) | official strata-q4-lite 0.1.76 | 19 | 67.9% | 25.9 | 61.6 | 115.7 | 33396 | 818 | 43.0 | 23.32 | -3 |
| `poly_iq3xxs` | Qwen4 35B-A3B | Unsloth UD-IQ3_XXS | PolyStrata 472e96d (generic GGUF) | 21 | 75.0% | 13.8 | 42.6 | 176.3 | 28383 | 533 | 25.4 | 18.90 | -1 |
| `poly_iq4xs` | Qwen4 35B-A3B | Unsloth UD-IQ4_XS | PolyStrata 472e96d (generic GGUF) | 18 | 64.3% | 17.9 | 44.5 | 174.1 | 30637 | 531 | 29.5 | 21.84 | -4 |
| `poly_q4kxl` | Qwen4 35B-A3B | Unsloth UD-Q4_K_XL | PolyStrata 472e96d (generic GGUF) | 21 | 75.0% | 21.1 | 95.1 | 136.5 | 25873 | 907 | 43.2 | 22.52 | -1 |
| `poly_q5kxl` | Qwen4 35B-A3B | Unsloth UD-Q5_K_XL | PolyStrata 472e96d (generic GGUF) | 21 | 75.0% | 23.1 | 99.7 | 131.5 | 25933 | 891 | 42.4 | 22.54 | -1 |
| `poly_q6kxl` | Qwen4 35B-A3B | Unsloth UD-Q6_K_XL | PolyStrata 472e96d (generic GGUF) | 20 | 71.4% | 21.3 | 117.7 | 118.9 | 26632 | 984 | 49.2 | 22.54 | -2 |
| `llama_iq3xxs` | Qwen4 35B-A3B | Unsloth UD-IQ3_XXS | llama.cpp Unsloth HIP 12966 | 22 | 78.6% | 40.7 | 166.7 | 53.7 | 23814 | 1525 | 69.3 | 12.15 | +0 |
| `llama_iq4xs` | Qwen4 35B-A3B | Unsloth UD-IQ4_XS | llama.cpp Unsloth HIP 12966 | 24 | 85.7% | 27.5 | 76.3 | 105.1 | 25014 | 891 | 37.1 | 22.30 | +2 |
| `llama_q4kxl` | Qwen4 35B-A3B | Unsloth UD-Q4_K_XL | llama.cpp Unsloth HIP 12966 | 22 | 78.6% | 34.2 | 103.8 | 83.2 | 27448 | 1114 | 50.6 | 22.97 | +0 |
| `llama_q5kxl` | Qwen4 35B-A3B | Unsloth UD-Q5_K_XL | llama.cpp Unsloth HIP 12966 | 21 | 75.0% | 45.8 | 211.5 | 65.3 | 22679 | 1820 | 86.6 | 22.46 | -1 |
| `llama_q6kxl` | Qwen4 35B-A3B | Unsloth UD-Q6_K_XL | llama.cpp Unsloth HIP 12966 | 21 | 75.0% | 58.2 | 217.8 | 57.9 | 26839 | 2244 | 106.9 | 22.05 | -1 |

Reference: the no-loop Qwen4 Balanced + MTP star v4 baseline (`runs/strata_balanced_v4/star_v4`) is **22/28**; it is the flip reference below. Qwen3.8 is measured on the live production endpoint and therefore also carries production's 131 072 context and two slots.

### What the numbers say

- Highest accuracy: `llama_iq4xs` at 24/28 (85.7%), 37.1 GPU-s per correct answer, median 27.5 s.
- Cheapest correct answer: `poly_iq3xxs` at 25.4 GPU-s per correct answer (21/28, median 13.8 s).
- Passed by every arm: Q15, Q16, Q20, Q21F, Q22.
- Passed by no arm: Q24.
- Most-often missed: Q11 (3/12), Q12 (3/12), Q02 (5/12).

Every accuracy difference in this table sits inside the ±5-item band. The robust ordering is cost, not accuracy: the two cheapest correct answers are ~25 and ~37 GPU-s, while the rest cost 42-160. Read the accuracies as a single draw of 28 items each, not as a resolved ranking.

**The flip reference is a star v4 run, the arms ran on star v4.1.** The v4.1 warehouse and bounded semantic dictionary changed the model context and some answers, so a flip is the combined effect of the arm and the v4 → v4.1 upgrade, not the arm alone. Q15 is passed by all twelve arms and Q18 by ten; both failed in the v4 baseline, which points at the product upgrade at least as much as at the engines.

## Engine variants, linked by quant tier

| tier | PolyStrata passes | PolyStrata GPU-s/correct | llama.cpp passes | llama.cpp GPU-s/correct |
|---|---:|---:|---:|---:|
| IQ3XXS | 21 | 25.4 | 22 | 69.3 |
| IQ4XS | 18 | 29.5 | 24 | 37.1 |
| Q4KXL | 21 | 43.2 | 22 | 50.6 |
| Q5KXL | 21 | 42.4 | 21 | 86.6 |
| Q6KXL | 20 | 49.2 | 21 | 106.9 |

## Per-item flips against the no-loop star v4 baseline

- `qwen38` (18/28, -4): gained Q07F, Q11, Q15; lost Q02, Q04, Q05, Q07, Q08, Q10, Q18F. Transport/engine failure on Q02.
- `qwen4_balanced` (19/28, -3): gained Q07F, Q15; lost Q02, Q03, Q04F, Q05, Q07.
- `poly_iq3xxs` (21/28, -1): gained Q12, Q15, Q18; lost Q02, Q04F, Q06, Q21.
- `poly_iq4xs` (18/28, -4): gained Q11, Q15, Q18; lost Q02, Q06, Q09, Q10, Q17, Q18F, Q23.
- `poly_q4kxl` (21/28, -1): gained Q15, Q18; lost Q02, Q03, Q04F.
- `poly_q5kxl` (21/28, -1): gained Q07F, Q15, Q18; lost Q04, Q09, Q10, Q21.
- `poly_q6kxl` (20/28, -2): gained Q12, Q15, Q18; lost Q03, Q05, Q07, Q13, Q18F.
- `llama_iq3xxs` (22/28, +0): gained Q11, Q15, Q18; lost Q02, Q07, Q19.
- `llama_iq4xs` (24/28, +2): gained Q07F, Q12, Q15, Q18; lost Q04F, Q07.
- `llama_q4kxl` (22/28, +0): gained Q07F, Q15, Q18; lost Q01, Q10, Q23.
- `llama_q5kxl` (21/28, -1): gained Q07F, Q15, Q18; lost Q03, Q04, Q07, Q14.
- `llama_q6kxl` (21/28, -1): gained Q07F, Q15, Q18; lost Q02, Q03, Q04F, Q21.

Within the ±5 noise band, flips of one or two items are not evidence of a real ordering; only differences that survive the band are.

## Pareto front

Maximise passes, minimise GPU seconds per correct answer. An arm is dominated when another arm is at least as accurate at no higher cost.

**Front:** `poly_iq3xxs`, `llama_iq4xs`.

- `qwen38` is dominated by `qwen4_balanced`, `poly_iq3xxs`, `poly_iq4xs`, `poly_q4kxl`, `poly_q5kxl`, `poly_q6kxl`, `llama_iq3xxs`, `llama_iq4xs`, `llama_q4kxl`, `llama_q5kxl`, `llama_q6kxl`.
- `qwen4_balanced` is dominated by `poly_iq3xxs`, `poly_q5kxl`, `llama_iq4xs`.
- `poly_iq3xxs` is on the front.
- `poly_iq4xs` is dominated by `poly_iq3xxs`.
- `poly_q4kxl` is dominated by `poly_iq3xxs`, `poly_q5kxl`, `llama_iq4xs`.
- `poly_q5kxl` is dominated by `poly_iq3xxs`, `llama_iq4xs`.
- `poly_q6kxl` is dominated by `poly_iq3xxs`, `poly_q4kxl`, `poly_q5kxl`, `llama_iq4xs`.
- `llama_iq3xxs` is dominated by `llama_iq4xs`, `llama_q4kxl`.
- `llama_iq4xs` is on the front.
- `llama_q4kxl` is dominated by `llama_iq4xs`.
- `llama_q5kxl` is dominated by `poly_iq3xxs`, `poly_q4kxl`, `poly_q5kxl`, `llama_iq3xxs`, `llama_iq4xs`, `llama_q4kxl`.
- `llama_q6kxl` is dominated by `poly_iq3xxs`, `poly_q4kxl`, `poly_q5kxl`, `llama_iq3xxs`, `llama_iq4xs`, `llama_q4kxl`, `llama_q5kxl`.

## Production windows

| window | arms | production stopped (UTC) | verified restored (UTC) | downtime |
|---|---|---|---:|---:|
| poly | 6 | 15:30:21 | 16:54:13 | 1h23m52s |
| llama | 5 | 16:54:24 | 19:08:31 | 2h14m07s |

Total planned downtime: 3h37m. Qwen3.8 ran on the live production endpoint and cost no downtime.


## Anomalies

- `qwen38`: transport/engine failure on Q02; the item is recorded as failed, not replaced.
- `poly_iq3xxs`: Q21 reached the 16 384-token completion cap on a reply and submitted no FINAL.
- `poly_q4kxl`: Q03 reached the 16 384-token completion cap on a reply and submitted no FINAL.
- `poly_q6kxl`: Q05 reached the 16 384-token completion cap on a reply and submitted no FINAL.
- `llama_q5kxl`: Q07 reached the 16 384-token completion cap on a reply and submitted no FINAL.
- `llama_q6kxl`: Q02 reached the 16 384-token completion cap on a reply and submitted no FINAL.

## Deployment notes

- GPU arms ran in two production windows; production was captured, stopped, restored and verified with a real inference around each window, and only one engine was on the card at a time (see `window-state.json`, `window.log`).
- Qwen3.8 ran against the live 0.1.73 production endpoint with no downtime.
- Engine builds: official `strata-q4-lite` 0.1.76 (sha in the gate files); PolyStrata generic GGUF binary sha256 `472e96d…`; llama.cpp Unsloth HIP build 12966 (commit `8c5da94e7`).
- PolyStrata ran with 65 536 ctx, conversation cache 0, 1 500 MiB VRAM reserve, experts auto-placed (VRAM first, remainder on 45 CPU threads). llama.cpp ran 65 536 ctx, one slot, the published per-tier CPU-expert recipes, MTP 1 where the tier had it.
- No frozen input, gold, question, grader, published run or public repository was edited; `frozen-inputs.sha256` was verified before every matrix.

## Evidence

- `ARMS.json` / `ARMS.csv` — the dataset.
- `gates/<arm>.json` — model listing, one real completion, engine argv/build.
- `facts-<arm>.json` — engine log lines, expert placement, VmHWM, VRAM/RAM peaks.
- `runs/pareto_<arm>/` — per-item results, requests, turns, summary.
- `window.log`, `window-state.json` — windows, capture/restore and verification.

