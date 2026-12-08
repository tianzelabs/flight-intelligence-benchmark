# Qwen4 Loop — best configuration on the official Strata stack (2026-12-08)

Stack: Strata 0.2.29, control 0.1.77, official `strata-q4-lite` 0.1.76 (gfx1100 / RX 7900 XTX),
Balanced pack, refreshed MTP sidecar, `--max-ctx 65536 --kv int8 --vram-reserve 1024`.
Same 28 frozen star v4 items, same 8-step / 50-row / 120k interactive budget, frozen grader.
Production was captured, stopped, restored and verified with a real inference around every window.

## 1. Verdict

* **No Loop configuration beats the no-loop model beyond the 28-item noise band (±5).**
  Loop 2 universal is the best Loop arm at **23/28 (+1)**, and it costs **2.5× the GPU seconds per
  correct answer** (97–102 s vs 36–40 s). Loop 2 compact and Loop 3 are *below* no-loop (21/28 each).
* **MTP and Loop do not coexist on this engine.** It is not only control policy: control 0.1.77
  drops the drafter (patched copy shows `--mtp` reaching the engine), and the *engine* then turns it
  off itself — `q4lite: --loop: the MTP drafter is off while the Loop runs`. Gate: `strata-q4-lite`
  0.1.76, `main+0x24ae` (vaddr `0x3b8998e`), string at `0x3e480`, referenced once; in the serve setup
  it is reached when slots ≤ 1 and a loop file is set, it clears the drafter path and forces
  `loop_passes=2`. Nothing in that block reads an environment variable. `/metrics` confirms it:
  Loop arm `drafting: "off"`, `drafts_offered 0`; no-loop arm `drafting: "mtp"`,
  `drafts_accepted 1798 of 2442` (73.6 %).
* **Recommended profiles**
  - (a) *maximum accuracy regardless of cost* — **Loop 2, coda universal** (`--loop 2 --loop-file
    Qwen4-35B-A3B-Loop.safetensors`): 23/28, 97–102 s/correct, median 61–64 s, p95 284 s.
  - (b) *best accuracy per GPU second* — **no-loop Balanced + MTP + `--spec 4`**: 21–22/28 at
    36–40 s/correct, median 25–31 s, p95 46–57 s, 124–128 decode tok/s.
  - daily driver: no-loop MTP (b). Hard reasoning where +1 item matters: Loop 2 universal (a).
  - *Loop 2 + MTP*, the intended "modelling" profile, is **not available on 0.1.76**; the earliest
    fix is an official AMD build with the binary gate removed. The community +26 % result is on
    0.1.75.1 / RDNA4 (RX 9070), a different build and untested on RDNA3.

## 2. Pareto table (accuracy vs cost per correct answer)

| configuration | passes/28 | vs no-loop | GPU s | s / correct | median s | p95 s | tokens | tok / correct | VRAM peak |
|---|---|---|---|---|---|---|---|---|---|
| no-loop Balanced + MTP (baseline, 01:22) | 22 | — | 878 | 39.9 | 31.2 | 56.8 | 748,426 | 34,019 | 23.3 GiB |
| no-loop Balanced + MTP (rerun, 13:22) | 21 | −1 | 762 | 36.3 | 25.4 | 45.8 | 752,255 | 35,822 | 23.3 GiB |
| **Loop 2 universal** (official, 02:29) | **23** | **+1** | 2,230 | 96.9 | 61.1 | 285.5 | 772,311 | 33,579 | 22.7 GiB |
| **Loop 2 universal** (repeat, 10:20) | **23** | **+1** | 2,340 | 101.7 | 64.2 | 283.8 | 738,451 | 32,107 | 22.7 GiB |
| Loop 2 compact | 21 | −1 | 1,802 | 85.8 | 60.9 | 143.9 | 686,278 | 32,680 | 22.8 GiB |
| Loop 3 (universal) | 21 | −1 | 2,826 | 134.6 | 87.6 | 280.3 | 790,088 | 37,623 | 22.9 GiB |
| Loop 2 + MTP *requested* (refused) | 22 | 0 | 2,523 | 114.7 | 64.4 | 231.3 | 781,973 | 35,544 | 22.7 GiB |
| star v4 one-shot (no-loop MTP) | 17 | −5 | 637 | 37.5 | 8.5 | 95.8 | 206,494 (122,715 p / 83,779 c) | 4,928 c | 23.3 GiB |

Pareto front: no-loop MTP (21–22 @ 36–40 s) and Loop 2 universal (23 @ 97–102 s). Everything else
is dominated. Loop 2 + MTP is listed as a point that was **requested but refused**, not measured:
its 22/28 and 2,523 s are Loop 2 with the drafter's 1,555 MiB reserve taken out of the KV/experts
and no drafting at all.

## 3. Per-item flips versus no-loop 22/28

| arm | gained | lost |
|---|---|---|
| Loop 2 universal (02:29) | Q12, Q15, Q18 | Q10, Q16 |
| Loop 2 universal (10:20) | Q15, Q18 | Q03 |
| Loop 2 compact | Q15, Q18 | Q03, Q06, Q21 |
| Loop 3 | Q07F, Q18 | Q02, Q03, Q06, Q15 |
| Loop 2 + MTP (refused) | Q07F, Q15, Q18 | Q03, Q16, Q17 |
| one-shot | Q15, Q18 | Q02, Q03, Q06, Q18F, Q20, Q21F, Q21 |

The two Loop 2 universal runs agree on the total (23) but not on the composition (2 vs 3 flips), and
the no-loop rerun moved 21↔22. **Per-item churn is ±2–3 items at temperature 0**; only the total is
stable. Q15 and Q18 are the items the Loop gains reproducibly; Q03 is the item it loses reproducibly.

## 4. One-shot vs interactive on star v4 (warehouse held constant)

Same engine, same argv (no-loop Balanced + MTP + `--spec 4`), same 28 items, same grader; only the
protocol differs.

| | passes/28 | wall clock | output tok/s | completion tokens / correct | GPU s / correct |
|---|---|---|---|---|---|
| interactive (workbench) | 21 (22 on the 01:22 run) | 762 s | — | 35,822 | 36.3 |
| one-shot | 17 | 637 s | 131.5 | 4,928 | 37.5 |

**The workbench is worth +4 to +5 items** on the *same* star v4 warehouse. Most of the 15→22 gain
reported for star v4 is therefore the interactive workspace, not the redesign: the earlier one-shot
baseline was star v3.1, so the two effects were confounded. The one-shot failures are dominated by
`continuity` / `business_grain` (6 wrong-grain or unresolved-reference answers that a look at the
data would have caught), then `query_execution` (3 SQL statements that failed and that the workbench
lets the model correct) and 2 guard rejections; the workbench removes almost all of the latter two
classes and some of the first. One-shot is much cheaper in tokens
(206k vs 752k) and ~3× faster per item, but it loses ~15 points of accuracy.

## 5. Evidence

Per arm: `tune/<arm>/config.json` (argv), `engine.log` (engine's own start/loop/MTP lines),
`gate.json` (model listed, real completion, VRAM/RAM peaks), `console.log`, `monitor.csv`.
Mac side: `experiments/loop_tune/{gates,metrics-*,monitor-*,window.log}` and the run destinations
`runs/loop_tune_*`. Engine-level probes (direct binary, `--ids`): `tune/probe_*`.
Control shim (pristine hardlink copy, two env-gated argument writers, installed tree untouched):
`tune/control-shim`, built by `make_shim.py`.

## 6. Caveats

* 28 items, ±5 noise band; three Loop 2 universal runs span 23/23 and one no-loop pair spans 22/21.
* The MTP+Loop community result is on 0.1.75.1 / RDNA4 and was **not** reproduced here; RDNA3
  (gfx1100) + 0.1.76 is the only combination tested.
* Loop 2 compact's much better p95 (144 s vs 284 s) is real but it costs accuracy (21/28).
* Cost numbers are per-item wall clock (the harness's "GPU seconds"), measured on an otherwise idle
  card; production was stopped for every run.
