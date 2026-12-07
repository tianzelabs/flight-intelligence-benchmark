# Round 2 Qwen deployment plan

## Measured Round 2 activity

The matrix is complete: 784 formal attempts (7 profiles x 4 products x 28 items) and 18
infrastructure retry requests. Scores as run, with the guard-corrected score in
parentheses: qwen38 55/112 (60), qwen4 37/112 (40), Unsloth IQ4_XS 41/112 (44),
IQ3_XXS 46/112 (51), Q4_K_XL 42/112 (46), Q5_K_XL 38/112 (44), Q6_K_XL 48/112 (50).
Medians and per-product splits are in [MATRIX.md](MATRIX.md).

`qwen38` ran first on the live production endpoint with no downtime: median 172.5 s,
p95 179.7 s, median 46,734 reasoning characters and 12,664 completion tokens, reasoning
present on all 112 attempts. Gate: 2 slots, 131,072-token context, MTP and batch MTP,
peak VRAM 24,760,164,352 of 25,753,026,560 bytes. Batch times were 4,005 s (raw_only),
4,311 s (raw_metadata), 3,982 s (raw_semantic) and 3,808 s (star_semantic).
[Gate](gates/qwen38.json)

The GPU window opened at 02:06:30Z and closed at 06:16:09Z on 2026-12-07, a measured
downtime of 4 h 9 m 39 s. Production was captured into a fresh mode-0600 launch file;
the restore took 33 s from launch attempt to the authenticated `test host-RESTORED`
inference and matched the captured argv hash `7c8fb089...` and preset hash `e7940f8e...`.
PolyStrata's original conversation cache began returning HTTP 400
`save idx_pool: invalid argument` after its batches; it was restarted with cache 0
(preset hash `43459f95...`), which changes reuse and latency only. A high/low parity
probe then showed 3,379 reasoning characters/1,033 tokens at high versus 1,427/556 at
low, confirming high reasoning was honoured. The 14 affected attempts were replayed as
infrastructure repeats. Q6_K_XL's memory minimum was 172.3 GiB available with a 2.2 MiB
swap peak. [Window facts](window-facts.json) · [Restart probe](gates/qwen4-restart.json)

## Configurations

All formal requests use high reasoning, temperature 0, top-p 1, and a 16,384-token output ceiling. Requests run one at a time. The five Unsloth configurations use the installed HIP build 12966, commit `8c5da94e7`, loopback port 18415, one 65,536-token slot, and a proposed 12,288-token reasoning budget for the request ceiling. The two retained profiles keep their respective 128K settings. Weight sizes, historical validation receipts, launch event data, and the Unsloth executable hash are in [deployment inventory](deployment-inventory.json).

| Profile | Engine and weight | Placement and draft | Readiness status |
|---|---|---|---|
| `qwen38` | Production Strata, Qwen3.8 UD-IQ4_XS | 131,072 context per slot, two engine slots and batch MTP | Current authenticated listing and running arguments match the approved Round 1 preset |
| `qwen4` | PolyStrata, Qwen4 UD-IQ4_XS | Approved 131,072-context preset and its original placement and draft settings | Installed and hash-matched, with successful Round 1 high-reasoning inference |
| `unsloth_iq3xxs` | Unsloth, Qwen4 UD-IQ3_XXS | 24 CPU-expert layers, 1,536 MiB cache, q8_0 KV, resident load, no lazy load, no draft | Both installed shards have GGUF headers. The owner previously ran four slots and a 3,072/4,096 budget. The one-slot 12,288/16,384 recipe needs a live gate |
| `unsloth_iq4xs` | Unsloth, Qwen4 UD-IQ4_XS | Auto placement, mmap, engine-default KV, one-token MTP | Installed weight receipt and historical successful `serve-fast` deployment. This is the Unsloth comparison anchor |
| `unsloth_q4kxl` | Unsloth, Qwen4 UD-Q4_K_XL | 10 CPU-expert layers, 1,024 MiB cache, resident load, one-token MTP | Installed receipt and historical same-recipe run, with an owner-reported 23.16 GiB peak |
| `unsloth_q5kxl` | Unsloth, Qwen4 UD-Q5_K_XL | 14 CPU-expert layers, 768 MiB cache, resident load, one-token MTP | Installed receipt and historical same-recipe run |
| `unsloth_q6kxl` | Unsloth, Qwen4 UD-Q6_K_XL | 17 CPU-expert layers, 1,024 MiB cache, resident load, one-token MTP | Installed receipt and historical same-recipe run, with an owner-reported 22.21 GiB peak |

Unsloth holds engine, Qwen4 architecture, request settings, and planned context constant. Expert placement, load policy, KV configuration, and MTP differences can affect speed and potentially inference. The five rows are same-engine deployment comparisons. The two 128K rows are deployment references across engines or architectures. [Profile settings](../shared/model-config.json) · [Read-only launch command formatter](../shared/deploy_plan.py)

On the one test host compute GPU, active Strata had 24,751,280,128 of 25,753,026,560 VRAM bytes allocated. The check found no queued or active broker work. The production process was the same PID and engine PID recorded after Round 1, still at 131,072 context, two slots and batch MTP. The one-shot restart file from Round 1 has been removed. The existing transient unit requires a fresh private launch capture for reliable recovery. [Production fingerprint](production-readonly.json) · [Round 1 real restoration record](../../evidence/final-high-production-recovery.jsonl)

## Time and segmentation

There are 96 primary attempts and 16 continuity attempts per profile. The seven-profile total is **672 primary and 112 continuity attempts**. The 56 recommendation rows are primary attempts with an additional expert review criterion. Anchored numeric and record fields contribute a separate result score.

Historical timings indicate the following planning envelopes. The Round 1 queries were easier, and Unsloth timings come from the owner's non-DOT capability checks. These are elapsed inference estimates for 112 attempts per profile. They exclude endpoint loads, recovery, and review.

| Profile | Planning seconds per attempt | Approximate serial time |
|---|---:|---:|
| Qwen3.8 Strata | 35–120 | 65–224 min |
| Qwen4 PolyStrata IQ4_XS | 8–60 | 15–112 min |
| Unsloth IQ3_XXS | 25–120 pending calibration | 47–224 min |
| Unsloth IQ4_XS | 20–100 | 37–187 min |
| Unsloth Q4_K_XL | 25–150 | 47–280 min |
| Unsloth Q5_K_XL | 30–185 | 56–345 min |
| Unsloth Q6_K_XL | 45–160 | 84–299 min |

The estimate is approximately **6–28 inference hours** before operational overhead. Four historical Unsloth data tasks took 23.4–47.3 seconds and their reasoning tasks took 97.2–182.0 seconds. A single whole matrix can therefore span multiple operating windows. The local runner requests a 330-second per-attempt interrupt, with a shorter upstream HTTP timeout. [Historical timings](deployment-inventory.json) · [Round 1 timing and request records](../../evidence/FINAL-HIGH-EVALUATION.md)

1. In a newly authorized window or on a compatible isolated GPU, verify each candidate lists the intended model. Send one non-benchmark native smoke prompt and record actual context, slots, peak VRAM, output reason, and effective reasoning-budget evidence. Gate IQ3_XXS on the proposed single-slot high configuration. Begin with the Unsloth anchor, then the lower and higher candidates.
2. Within each profile, use one product per batch and retain four fixed, disjoint slices of 8, 7, 5 and 8 questions. Keep each follow-up with its parent. The slices are `Q01 Q02 Q03 Q04F Q04 Q05 Q11 Q22`, `Q06 Q07F Q07 Q08 Q09 Q10 Q23`, `Q12 Q13 Q14 Q15 Q16`, and `Q17 Q18F Q18 Q19 Q20 Q21F Q21 Q24`. Adjust the number of slices per window using observed latencies. Subdivide long slices at session boundaries. Keep raw and star scenario counts balanced.
3. Before any authorized test host switch, recheck the broker, listener, preset, PID and free VRAM. Capture the current argv, environment and working directory in a fresh mode-0600 file, under a new watchdog with a deadline and independent recovery hook. Reserve up to five minutes for verified restoration. During rollback, close the experiment and SSH forward, restore the captured launch, compare the live launch and preset fingerprints, check the authenticated model list, and run a short authenticated production inference. Check GPU and broker status and record the recovery timing. The Round 1 restoration succeeded in 3 minutes 56 seconds.

Round 2 currently has no approved production maintenance window. The proposed IQ3_XXS high recipe and all formal scores are pending. The deployment commands generate no requests by themselves.
