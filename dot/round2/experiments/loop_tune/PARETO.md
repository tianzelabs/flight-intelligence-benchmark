| configuration | passes/28 | vs no-loop | GPU s | s / correct | median s | p95 s | tokens | tok / correct | VRAM peak GiB |
|---|---|---|---|---|---|---|---|---|---|
| no-loop (baseline) | 22 | +0 | 878 | 39.9 | 31.2 | 56.8 | 748426 | 34019 | - |
| loop2 official 0229 | 23 | +1 | 2230 | 96.9 | 61.1 | 285.5 | 772311 | 33579 | - |
| loop2_universal | 23 | +1 | 2340 | 101.7 | 64.2 | 283.8 | 738451 | 32107 | 22.67 |
| loop2_compact | 21 | -1 | 1802 | 85.8 | 60.9 | 143.9 | 686278 | 32680 | 22.79 |
| loop3 | 21 | -1 | 2826 | 134.6 | 87.6 | 280.3 | 790088 | 37623 | 22.93 |
| loop2_mtp | 22 | +0 | 2523 | 114.7 | 64.4 | 231.3 | 781973 | 35544 | 22.74 |

Pareto front (accuracy vs GPU seconds per correct): no_loop_baseline, loop2_official_0229, noloop_mtp_rerun

No-loop + MTP rerun (speed reference): 21/28, 762 GPU s, 36.3 s/correct, median 25.4 s, p95 45.8 s, 752255 tokens.

One-shot star v4 (same engine, one request per question): 17/28, 637 GPU s, 37.5 s/correct, median 8.5 s, p95 95.8 s, prompt 122715 / completion 83779 tokens, 131.5 output tok/s, 4928 completion tokens per correct.
