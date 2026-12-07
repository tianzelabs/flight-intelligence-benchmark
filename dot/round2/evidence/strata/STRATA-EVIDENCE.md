# Strata Qwen4 quant tiers

Owner direction ("别用 llamacpp 了"): the Qwen4 quant tiers are served by Strata/PolyStrata; the published llama.cpp rows remain history and are compared, not rewritten.

## Result

| Tier | Strata passes | Strata acc | llama.cpp passes | llama.cpp acc | Strata median/p95 s | llama.cpp median/p95 s | Strata reasoning chars / completion tokens | llama.cpp reasoning chars / completion tokens | Strata transport | llama.cpp transport |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Q5_K_XL | 39/112 | 0.3482 | 38/112 | 0.3393 | 11.0/28.7 | 19.7/61.0 | 3442/1240 | 3461/1304 | 0 | 0 |
| Q6_K_XL | 39/112 | 0.3482 | 48/112 | 0.4286 | 12.3/34.5 | 22.9/63.8 | 3577/1363 | 3763/1353 | 0 | 0 |
| Q4_K_XL | 47/112 | 0.4196 | 42/112 | 0.3750 | 11.1/33.8 | 15.3/56.3 | 4135/1358 | 3613/1325 | 0 | 0 |
| IQ3_XXS | 42/112 | 0.3750 | 46/112 | 0.4107 | 7.9/23.1 | 24.3/73.6 | 3293/1286 | 3535/1362 | 0 | 0 |
| IQ4_XS | 46/112 | 0.4107 | 41/112 | 0.3661 | 7.1/19.5 | 12.3/29.0 | 3036/1162 | 3618/1304 | 0 | 0 |

Per-product passes:

| Tier | raw_only | raw_metadata | raw_semantic | star_semantic |
|---|---:|---:|---:|---:|
| Q5_K_XL | 10/28 (llama.cpp 11/28) | 9/28 (llama.cpp 10/28) | 13/28 (llama.cpp 9/28) | 7/28 (llama.cpp 8/28) |
| Q6_K_XL | 12/28 (llama.cpp 12/28) | 7/28 (llama.cpp 15/28) | 11/28 (llama.cpp 11/28) | 9/28 (llama.cpp 10/28) |
| Q4_K_XL | 11/28 (llama.cpp 10/28) | 14/28 (llama.cpp 9/28) | 11/28 (llama.cpp 12/28) | 11/28 (llama.cpp 11/28) |
| IQ3_XXS | 12/28 (llama.cpp 10/28) | 12/28 (llama.cpp 13/28) | 10/28 (llama.cpp 12/28) | 8/28 (llama.cpp 11/28) |
| IQ4_XS | 11/28 (llama.cpp 13/28) | 13/28 (llama.cpp 10/28) | 15/28 (llama.cpp 10/28) | 7/28 (llama.cpp 8/28) |

Strata's best tier is Q4_K_XL (47/112); llama.cpp's best is Q6_K_XL (48/112). Every Strata tier ran 112 formal attempts with 0 transport failures; all latencies are the harness-measured request wall time at temperature 0, top-p 1, max_tokens 16384, reasoning_effort high on the same 28 frozen items and four products.

## Engine and deployment

- Engine: `/home/user/.local/share/poly-eval/src/terminal/engine-poly/strata-poly`, sha256 `472e96d19c99eb3262f7f2cf2bad1582eb0e3dae031f0538914c079ca176629f` (the PolyStrata build that served the published qwen4 row), behind `serve/server.py` from the same tree.
- The task named `/home/user/.local/share/poly-eval/engine/strata-poly` (BUILD.json version 0.1.66). That binary prints one GPU line and never reaches READY for these Qwen4 GGUFs: 880 s on UD-Q5_K_XL and 200 s on UD-Q4_K_XL, no weights-loaded line and no error. Log: `engine-logs/q5kxl-engine-0.1.66-failure.log`. The tail is recorded in `gates/strata_q5kxl.json`.
- Served loopback-only (`127.0.0.1:18497` for Q5, `18498/18499/18500/18501` for Q6/Q4/IQ3/IQ4) behind the established SSH tunnels; production stayed on its own listener.
- Identical engine argv per tier except `--model`: `--model <first shard>.gguf --max-context 65536 --conversation-cache-mib 0 --vram-reserve-mib 1500`. Experts are auto-placed: as many as fit in VRAM, the rest computed by 45 CPU threads; GPU runs attention.
- The server caps thinking at 12288 of max_tokens 16384 so the answer has room (log line present in every tier), matching the Unsloth recipe's 12288/16384 budget.

### Weights (sha256, match the published reproducibility manifest)

- Q5_K_XL: `Qwen4-35B-A3B-UD-Q5_K_XL-00001-of-00002.gguf` `763bd7a23d043d632ed6b98554fd29d9dfd9d2e89634c6bb805ddf1a3a4c954a`; `Qwen4-35B-A3B-UD-Q5_K_XL-00002-of-00002.gguf` `936673997e4764f046df6db5b59875c26b2b7cd0dfeb4e369458b02bb9c2f25e`
- Q6_K_XL: `Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf` `078773c03d4bbedf5461189204de507bb064c3b6e4cfab6b5b3a24a6d53e7b8d`; `Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf` `537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e`
- Q4_K_XL: `Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` `c70ce391c1a6bb464837e52c5c5648292cb48b7ab38fb01b2238ed0676b97cb8`; `Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4`
- IQ3_XXS: `Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf` `5dd9d1b30830d9573649aa1d2d2e5a6533e2f6c8eba27bd6e042c6a2adb50ecb`; `Qwen4-35B-A3B-UD-IQ3_XXS-00002-of-00002.gguf` `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4`
- IQ4_XS: `Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf` `513d029c8c267ee07c9d6742dd9958629bb73d4046604524ce3a6734b813120c`; `Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf` `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4`

### Engine version context (coordinator message, 2026-12-07)

- The dedicated Qwen4 component is `/home/user/.local/share/poly-eval/strata-components/shapes/q4_lite/engine/0.1.75.1-linux-x86_64-hip-rx7900`: BUILD.json `version 0.1.75.1`, source `f-amd-vision ecd2427a19c2`, variant `rx7900`, gfx1100/gfx1101/gfx1102, hipBLASLt 100200; `strata --version` prints `strata 0.1.75.1`. Recorded verbatim in `q4lite-0.1.75.1-build.txt`.
- That component is pack-based: `strata generate --pack DIR --tokens ...` (the installed preset passes `--pack`, `--native`, `--ple-gguf`), and it has no generic `--model FILE.gguf` server path. The only Qwen4 pack installed is `strata-data/packs/qwen4-35b-a3b-ud-iq3_xxs`; there is no pack for UD-Q5_K_XL, UD-Q6_K_XL, UD-Q4_K_XL or the IQ4_XS file. The five GGUF tiers therefore ran on the generic PolyStrata engine from the `src/terminal` tree (product 0.2.20 source, binary sha `472e96d...`), which is the PolyStrata build that served the published qwen4 row - not on any engine under `~/.local/share/strata/components`.
- The 0.1.66 binary named in the task (`poly-eval/engine/strata-poly`) is older than both and did not reach READY on Qwen4; its failure is recorded above.
- No `strata update` was run at any point; production was restored from its captured argv/env, not updated.
- Public caveat from Strata's own Qwen4 check: the RX 7900 XT passed 12 of 36 prompts. The accuracy numbers here are therefore card- and deployment-specific and should be read with that context, not as a general Qwen4 ranking.

## Feasibility gate (UD-Q5_K_XL)

- `/v1/models` lists `qwen4-q5kxl-strata`; one real high-reasoning completion returned HTTP 200 in 9.8 s, 943 completion tokens, 2762 reasoning characters.
- Engine-reported at the gate: prefill 240.0 tok/s, decode 101.2 tok/s, drafts accepted 438 of 600, expert-cache hit 97.0%.
- VRAM peak 22.53 GiB of 23.98; engine RSS peak 22.14 GiB; system MemAvailable floor 237.47 GiB.

## Per-tier resources and engine rates

| Tier | Load s | Experts in VRAM | Expert GiB | CPU threads | Engine RSS peak GiB | VRAM peak GiB | System RAM used peak GiB | MemAvailable floor GiB | Prefill median tok/s | Decode median tok/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Q5_K_XL | 23.4 | 8291/10496 | 18.3 | 45 | 25.46 | 22.53 | 14.73 | 236.83 | 1355.6 | 129.1 |
| Q6_K_XL | 16.8 | 7550/10496 | 18.3 | 45 | 36.63 | 22.53 | 14.91 | 236.65 | 1163.7 | 121.8 |
| Q4_K_XL | 11.7 | 9477/10496 | 18.5 | 45 | 16.21 | 22.52 | 14.58 | 236.98 | 1748.2 | 130.8 |
| IQ3_XXS | 22.1 | 10496/10496 | 13.7 | 45 | 11.91 | 18.9 | 14.14 | 237.42 | 3358.2 | 175.3 |
| IQ4_XS | 7.3 | 10496/10496 | 16.8 | 45 | 11.88 | 21.84 | 14.07 | 237.49 | 3341.3 | 176.2 |

Engine rates are medians over the router-logged requests of that tier (113-114 lines including the smoke). System RAM used peak is `MemTotal - MemAvailable`; the remainder of the weights sits in reclaimable page cache, which is why engine RSS (VmHWM) is the better per-process figure.

## Reading the comparison

- Both sides ran the same 28 items x 4 products with temperature 0, top-p 1, max_tokens 16384 and reasoning_effort high. The request contract and the 12288 thinking cap are the same.
- The deployments differ, so this is a deployment comparison, not a pure quantization effect: llama.cpp used MTP with one draft token and per-tier KV/expert recipes (the IQ3_XXS row used q8_0 KV and 24 CPU-expert layers); Strata used its block drafter (about 70% of drafts accepted), fp16 KV and automatic expert placement. Q5/Q6 keep about 7-8k of 10496 experts in VRAM and the rest on CPU; Q4 keeps 9477; IQ3/IQ4 fit every expert in VRAM.
- Strata was faster at every tier: median 7.1-12.3 s versus 12.3-24.3 s, p95 19.5-34.5 s versus 29.0-73.6 s.
- Accuracy ordering differs by engine: Strata Q4_K_XL (47) > IQ4_XS (46) > IQ3_XXS (42) > Q5_K_XL = Q6_K_XL (39); llama.cpp Q6_K_XL (48) > IQ3_XXS (46) > Q4_K_XL (42) > IQ4_XS (41) > Q5_K_XL (38). Q6 loses 9 passes on Strata versus llama.cpp and Q4 gains 5; that gap is larger than the per-tier noise seen in round 2 and is the main item to re-check before drawing a quant conclusion.
- No failed attempt was replaced or dropped: every row is the recorded outcome of its attempt.

## GPU window and recovery

- Production captured 2026-12-07T17:22:09Z (`argv sha256 7c8fb089f90a...`, preset `e7940f8e672b...`, 2 slots, 131072 context); stopped 17:25:23Z and restored 20:17:47Z.
- Downtime 2h 52m 24s (10,344 s). The restored launch matches the capture byte-for-byte (`argv sha256 7c8fb089f90a0cfb436df389ce0ead6e5c5cb7ad8cf955d8d7e32086571b21f6`, preset `e7940f8e672b19292336065801dd24527df515796f8016d5ad42c9ee23bf67d8`).
- Recovery verified with the authenticated `/v1/models` listing and a real inference that returned `test host-RESTORED` (22 prompt / 6 completion tokens).
- Experiment listeners 18497-18501 are stopped and the experiment tunnels 18797-18801 are closed. Only one engine ran on the GPU at a time.

## Evidence

- `runs/strata_<quant>/<product>/` - `results.jsonl` (per-item SQL, verdicts, latency, usage), `requests.jsonl` (audited request hash/settings/status), DuckDB state.
- `strata-summary.json`, `STRATA-MATRIX.md`, `tier-resources.json` - aggregated tiers.
- `gates/strata_<quant>.json` - endpoint/model listing and smoke; `gates/strata_<quant>-tier-facts.json` - load, expert placement, argv, VmHWM, peaks.
- `engine-logs/` - full engine logs; `monitor.csv` - 1 s samples of VRAM, GPU busy and system RAM for the whole window.
- `experiments/strata_qwen4/model-config.json` - experiment-local profiles; no frozen file was edited (`frozen-inputs.sha256` re-verified before every batch).
