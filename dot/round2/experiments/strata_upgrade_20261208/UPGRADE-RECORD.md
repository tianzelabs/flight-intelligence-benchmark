# Strata 0.2.29 upgrade + Loop re-run — record

Date: 2026-12-08 (UTC). Host: `ctec` (Debian 12, kernel 6.12.95), AMD RX 7900 XTX (gfx1100, 25,753,026,560 B VRAM), 252 GiB RAM.
Production served on `127.0.0.1:8080` (tailnet) by the transient unit `dot-strata-restored-q4-maint-20261206`
(`~/intelligence-product/round2_stage_v2.py exec-production`, replaying `round2-window-v2/captured-launch.json`).

## 1. Feed and downloads

Feed `strata-feed.json` (sequence **151**, generated 2026-12-08T05:37:48Z, app **0.2.29**, pub 2026-12-08T05:37:47Z,
control **0.1.77**) fetched from `https://github.com/Niko1221/Strata/releases/latest/download/strata-feed.json`
and its `.sig` verified with the trusted key `5d1bc23abbeffd0d` (control's `strata_control.signing.verify_bytes`):
`SIGNED OK by 5d1bc23abbeffd0d`.
`strata-feed.json` sha256 = `4d0c0e773cf3ad8f17bd5a9d1b62796fabf1e4d318b04da70cb832d7c8b125f3` (matches the release `SHA256SUMS.txt`).

All four artefacts downloaded to `~/strata-upgrade-20261208/downloads/` and verified with `sha256sum -c` (all OK):

| file | bytes | sha256 (feed) |
| --- | ---: | --- |
| `strata-control-0.1.77-linux-x86_64.tar.gz` | 96,666,553 | `211d41214fe31399e2e84acf320ce56c974bf5eb5c000853a5e55165f6c9bc82` |
| `strata-engine-0.1.73-linux-x86_64-hip-rx7900.tar.gz` | 277,724,395 | `710a34c254cd4e0e27b00650b4e54617ab3787726b68f5ac8f85af8c14e7b7ef` |
| `strata-q4-lite-0.1.76-linux-x86_64-hip-rx7900.tar.gz` | 222,300,287 | `ea4cbcc9255c7a905fc7287236ae31ed2946bfc5081fe0283944bc31c72f9c8d` |
| `Qwen4-35B-A3B-MTP-ptq-e45bb9529f2e.strata` | 375,226,368 | `33251c4b0d37c7f1daae070c85d27636310a097a7353f5595f6e9114a4632248` (HF LFS oid, see §5) |

The engine and q4-lite assets are hosted on the v0.2.25 / v0.2.28 releases (the feed points there); the control on v0.2.29.
The already-installed official q4-lite prefix was re-verified: `~/strata-official-0.1.76/engine.tar.gz`
= `ea4cbcc9255c7a905fc7287236ae31ed2946bfc5081fe0283944bc31c72f9c8d` (identical to the feed).

## 2. Engine 0.1.73 gate (production preset, A/B on the same prompt)

Staged at `~/strata-upgrade-20261208/stage/engine-0.1.73` and every one of the 594 files in
`engine-component.json` hash-checked (`files checked 594 bad 0`). Production captured and stopped
(08:26:59Z), then both arms launched through `strata.py serve --offline --profile <gate> --parallel 2`
— same control, same preset arguments, same model, differing only in `exe`:

```
--pack …/packs/unsloth-ud-iq4_xs-v31  --native …/Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00004.gguf
--expert-profile …/terminal/0.1.70/data/expert-profile.bin --expert-cache auto --prefill auto
--spec 4 --spec-min-p 0.5 --mtp …/Strata-data/mtp/rt --max-context 131072 --kv int8 --ple-io ram
--prompt-cache-spread --vram-reserve-mib 1024 --vision --batch-mtp --batch 2
```

Prompt (both arms, temperature 0, top_p 1, max_tokens 3000, reasoning_effort high): *"A rail operations desk
must decide whether 3,000 daily trains can share 41 tracks between 06:00 and 22:00. In at most four sentences,
name the single constraint that settles feasibility and how to check it…"*

| metric | 0.1.69 (baseline) | 0.1.73 (candidate) | delta |
| --- | --- | --- | --- |
| `/v1/models` | `qwen3.8-flash-next-unsloth-ud-iq4_xs-v31` | same | — |
| completion | 200, finish `stop` | 200, finish `stop` | — |
| reasoning tokens | 518 | 669 | — |
| load seconds | 35.1 | 33.1 | −2.0 s |
| decode (engine line) | 69.0 tok/s | **71.5 tok/s** | +3.6 % |
| prefill (engine line) | 51.3 tok/s | **93.3 tok/s** | +82 % |
| drafts accepted | 334 / 454 (73.6 %) | 428 / 545 (78.5 %) | +4.9 pp |
| VRAM peak | 24,774,647,808 B | 24,765,640,704 B | −9.0 MB |
| RAM available (min) | 161.3 GB | 160.9 GB | — |
| engine errors | none | none | — |

Engine rate lines:
- 0.1.69: `strata serve: prompt 119 tokens = 0 reused + 119 read in 2318 ms (51.3 tok/s), 630 generated in 9137 ms (69.0 tok/s), drafts accepted 334 of 454, 1 checkpoints`
- 0.1.73: `strata serve: prompt 119 tokens = 0 reused + 119 read in 1276 ms (93.3 tok/s), 775 generated in 10841 ms (71.5 tok/s), drafts accepted 428 of 545, 1 checkpoints`

Verdict: **pass** — no regression, materially faster prefill, slightly better decode and drafting, lower VRAM.

## 3. Production switch to engine 0.1.73

`resolve()` picks the newest usable engine, so the switch is the component folder itself:

```
mv stage/engine-0.1.73  ~/.local/share/strata/components/engine/0.1.73-linux-x86_64-hip-rx7900
# resolve(full=True) -> 0.1.73 …/0.1.73-linux-x86_64-hip-rx7900/strata  backend hip archs gfx1100/1101/1102
```

The preset's vision sidecars were repointed to the 0.1.73 package (`vision.exe` and `vision.cpu_exe`), backup at
`~/strata-upgrade-20261208/notes/v31-iq4-xs-2x128k-batch-mtp.json.pre-0.1.73`. The `exe` field stays
`component:strata-engine` (the run config is unchanged). Production restored through the unit's own path
(`round2_stage_v2.py restore` → `systemd-run … exec-production`), verified at 08:30:01Z with the authenticated
model list, a real completion (`test host-RESTORED`) and a real vision request (32×32 red PNG → `Red`, 200).
Running argv confirms `…/engine/0.1.73-…/strata --serve …` and the vision sidecar is 0.1.73's `strata-vision`.

**Rollback (engine):**
```
mv ~/.local/share/strata/components/engine/0.1.73-linux-x86_64-hip-rx7900 \
   ~/strata-upgrade-20261208/rollback/engine-0.1.73
cp ~/strata-upgrade-20261208/notes/v31-iq4-xs-2x128k-batch-mtp.json.pre-0.1.73 \
   ~/.local/state/strata/mi-presets/v31-iq4-xs-2x128k-batch-mtp.json
cd ~/intelligence-product && python3 round2_stage_v2.py restore
```
(0.1.69 was never deleted; `components engine` then reports 0.1.69 again.)

## 4. Control 0.1.77 (Strata 0.2.29)

- Backup of the old tree: `~/strata-upgrade-20261208/backups/terminal-0.1.70-tree.tar.gz`
  (98 MB, sha256 `980140734840162ddf63811f726a2f64eb72a2c8d06bcf4737ef16fa65c0edaf`); `terminal/0.1.70` still on disk.
- Unpacked into `terminal/0.1.77`; `terminal/current -> 0.1.77`.
- `strata --version` → `strata 0.2.29 (build 0.1.77; python 3.12.15 at …/terminal/0.1.77/python/bin/python3.12)`.
- `data/expert-profile.bin` is byte-identical in 0.1.70 and 0.1.77 (`8f59b4aa…`), so the preset's path was left alone.
- Production restarted on the new control at 08:31:17Z and verified at 08:31:55Z: unit `active`, process
  `…/terminal/0.1.77/python/bin/python3.12 …/strata.py serve --offline --profile … --parallel 2`, model list OK,
  real completion `CONTROL-0177-OK` (200, 9 completion tokens). The captured launch was re-recorded, so every later
  restore replays 0.1.77.

**Rollback (control):**
```
ln -sfn ~/.local/share/strata/terminal/0.1.70 ~/.local/share/strata/terminal/current
cd ~/intelligence-product && python3 round2_stage_v2.py capture   # re-record the 0.1.70 argv if it was re-captured
```
(full tree also restorable from the backup tarball.)

## 5. Qwen4 MTP refresh (2026-12-07 draft layer)

0.2.29 release notes: *"Qwen updated the MTP file of Qwen4-35B-A3B on 2026-12-07 … the Compact, Balanced and Ultra
builds (a new MTP file, downloaded once) now use it."* The refreshed file is the HF repo commit
`be0314cb` "Add Qwen4-35B-A3B-MTP-ptq-e45bb9529f2e.strata: the MTP sidecar for Qwen's update".

```
~/strata-official-0.1.76/models/
  Qwen4-35B-A3B-MTP.strata                     33251c4b0d37c7f1daae070c85d27636310a097a7353f5595f6e9114a4632248  (new, 375,226,368 B)
  rollback/Qwen4-35B-A3B-MTP.a88c15d2.strata   a88c15d27b271bb379ff03755c49bea761d5c17ec55ddb0b3ef36e1a3eebcbc2  (old, kept)
```

Hash provenance note: the repo's published `SHA256SUMS.txt` and the model card still list only the **old**
`Qwen4-35B-A3B-MTP.strata` (`a88c15d2…`); the new `-ptq-e45bb9529f2e` sidecar was added in the same commit but is not
in that checksum file yet, and the Strata `strata-feed.json` carries no model-file list. The new file's hash was
therefore verified against the Hugging Face LFS oid (`…/api/models/…?blobs=true` → `lfs.sha256`) and re-checked after
download (`sha256sum -c` OK). This is the one place the instruction "verify against the Strata feed" could not be met
literally.

**Rollback (MTP):**
```
mv ~/strata-official-0.1.76/models/rollback/Qwen4-35B-A3B-MTP.a88c15d2.strata \
   ~/strata-official-0.1.76/models/Qwen4-35B-A3B-MTP.strata
```

## 6. Loop window on the upgraded stack

Launch through the upgraded control (production serve path), config `~/strata-upgrade-20261208/loop/loop-config.json`:

```
~/.local/share/strata/terminal/0.1.77/python/bin/python3.12 …/0.1.77/strata.py serve --offline \
  --profile …/loop/loop-config.json --host 127.0.0.1 --port 18502 --parallel 1 --shutdown-timeout 5
```

Engine argv the control produced (from the engine's own start line):

```
…/strata-official-0.1.76/strata-q4-lite --serve
  --model …/models/Qwen4-35B-A3B-Balanced.strata --ple-gguf …/models/Qwen4-35B-A3B-PLE-Q4.gguf
  --max-ctx 65536 --kv int8 --vram-reserve 1024
  --loop-adapter …/models/Qwen4-35B-A3B-Loop.safetensors --loop-passes 2
```

and the engine's own loop line: `q4lite: loop T=2 core=[12,28) coda=12 (universal) mixer rank 56, 28 LoRA pairs`.

**Deviation from the requested argv, on purpose.** The task asked for `--loop 2 --loop-file … --spec 4`. The engine
accepts both spellings (`--loop`/`--loop-file` are aliases of `--loop-adapter`/`--loop-passes` in the control's
`STRATA_SERVE_FLAGS`), but the control deliberately **drops `--mtp`/`--spec` while Loop is on**:
`"[strata] Qwen4-35B-A3B: The draft layer is off while Loop (2 steps) is on."` (`qwen4_family.LOOP_MTP_NOTE`,
`loop_drops_mtp`). So on the official stack Loop 2 and MTP drafting are mutually exclusive; the run below is the
supported configuration (Loop 2, no drafter).

Gate (`loop/gate.json`): `/v1/models` lists `qwen4-balanced-strata`; one real high-reasoning completion 200 with
510 reasoning tokens; loop reported (lines above); decode 60.8 tok/s; VRAM peak 24,338,763,776 B; RAM available
min 243.2 GB.

### 6.1 The 28-item star v4 run

Same frozen questions, gold, grader and budget as the no-loop baseline (`LIMITS`: 8 SQL executions, 50 rows per
inspection, 120 000 characters of tool output, 14 turns); same frozen request parameters. Destination:
`dot/round2/runs/strata_balanced_loop_v4_0229/star_v4`. Baseline: `dot/round2/runs/strata_balanced_v4/star_v4`.

| metric | no-loop (Balanced, MTP drafting) | Loop 2 (no drafter) | delta |
| --- | --- | --- | --- |
| passes / 28 | 22 (78.6 %) | **23 (82.1 %)** | +1 |
| total tokens | 748,426 | 772,311 | +3.2 % |
| tokens per correct | 34,019.4 | 33,578.7 | −1.3 % |
| mean steps | 3.18 | 3.29 | +0.11 |
| median seconds | 31.19 | 61.08 | +95.9 % |
| p95 seconds | 56.77 | 285.46 | +403 % |
| GPU seconds | 878.3 | 2,229.8 | +153.9 % |
| GPU seconds per correct | 39.9 | 96.9 | +143 % |

Per-item (n = no-loop, l = loop; **flip** marks a changed verdict):

| item | no-loop | loop | steps n/l | tokens n/l | seconds n/l |
| --- | --- | --- | --- | --- | --- |
| Q01 | pass | pass | 7/5 | 60,095/38,595 | 56.8/78.9 |
| Q02 | pass | pass | 3/4 | 25,480/26,054 | 22.2/52.1 |
| Q03 | pass | pass | 2/3 | 21,114/26,048 | 24.1/55.6 |
| Q04F | pass | pass | 2/2 | 16,486/16,022 | 15.4/27.0 |
| Q04 | pass | pass | 4/3 | 31,051/24,147 | 25.6/34.0 |
| Q05 | pass | pass | 5/4 | 31,642/32,036 | 37.6/79.4 |
| Q06 | pass | pass | 6/4 | 41,302/26,182 | 46.9/50.8 |
| Q07F | FAIL | FAIL | 1/3 | 11,292/22,312 | 10.9/36.5 |
| Q07 | pass | pass | 5/4 | 36,425/29,197 | 31.2/64.9 |
| Q08 | pass | pass | 4/3 | 30,443/22,123 | 39.8/53.2 |
| Q09 | pass | pass | 4/5 | 33,630/57,979 | 50.5/317.0 |
| Q10 | pass **flip** | FAIL | 3/3 | 31,297/28,514 | 25.8/113.0 |
| Q11 | FAIL | FAIL | 1/1 | 15,691/10,070 | 17.2/24.1 |
| Q12 | FAIL **flip** | pass | 6/6 | 42,268/40,508 | 52.4/102.4 |
| Q13 | pass | pass | 4/2 | 38,395/15,253 | 41.3/36.3 |
| Q14 | pass | pass | 4/3 | 28,065/28,716 | 33.1/99.7 |
| Q15 | FAIL **flip** | pass | 0/3 | 5,066/25,053 | 7.8/74.6 |
| Q16 | pass **flip** | FAIL | 2/2 | 17,461/22,421 | 34.9/60.6 |
| Q17 | pass | pass | 4/2 | 33,238/16,206 | 32.9/39.6 |
| Q18F | pass | pass | 3/4 | 25,864/26,348 | 21.8/54.8 |
| Q18 | FAIL **flip** | pass | 3/4 | 19,484/30,697 | 16.8/63.8 |
| Q19 | pass | pass | 3/4 | 26,857/27,375 | 35.2/61.1 |
| Q20 | pass | pass | 3/4 | 30,168/57,996 | 77.3/285.5 |
| Q21F | pass | pass | 1/1 | 12,959/12,538 | 20.6/42.7 |
| Q21 | pass | pass | 3/3 | 29,586/33,265 | 40.4/145.4 |
| Q22 | pass | pass | 1/2 | 15,284/20,425 | 17.7/38.9 |
| Q23 | pass | pass | 1/4 | 10,751/28,433 | 16.6/69.4 |
| Q24 | FAIL | FAIL | 4/4 | 27,032/27,798 | 25.6/68.6 |

Flips: **gained Q12, Q15, Q18**; **lost Q10, Q16**. Both lost items are honest model failures, not transport
errors: status `rejected`, error `No product relation was referenced.` (the FINAL SELECT answered from a TEMP table
without touching a product view). Q07F is rejected the same way in both runs.

Reading: on 28 items one net item (+1) is inside noise (a single item is 3.6 pp; the same 22/28 baseline already
moved ±1 between runs), so the Loop does **not** demonstrate an accuracy gain here. It does show a clear cost:
≈2.2× wall-clock and ≈2.4× GPU seconds per correct answer, with p95 latency 5× worse. Two causes are entangled and
cannot be separated on this stack: (a) the Loop runs each token through two passes, and (b) the control switches the
MTP drafter **off** while Loop is on, so the loop arm loses the ~1.8× speculative-decoding speed-up the baseline had.

### 6.2 Restore and downtime

Loop engine stopped 09:12:47Z (VRAM back to 27.9 MB); production restored and verified 09:13:29Z
(`production_restored_verified`, `test host-RESTORED`, 24,777,531,392 B VRAM), unit `active`, control 0.1.77, engine 0.1.73.
Independent check after restore: authenticated `/v1/models` + a real high-reasoning completion (127 completion tokens,
78 reasoning, finish `stop`).

| window | stopped | verified back | downtime |
| --- | --- | --- | --- |
| engine 0.1.73 gate + switch | 08:26:59Z | 08:30:01Z | 3 m 02 s |
| control 0.1.77 | 08:31:17Z | 08:31:54Z | 37 s |
| Loop 2 window (incl. 28-item run) | 08:33:27Z | 09:13:29Z | 40 m 02 s |
| **total** | | | **43 m 41 s** |

## 7. Final state

- Strata control **0.1.77** (app 0.2.29), `terminal/current -> 0.1.77`, `terminal/0.1.70` kept.
- Production engine **0.1.73** (`components/engine/0.1.73-linux-x86_64-hip-rx7900`), `0.1.69` kept.
- Updater ledger `components/.updates/state.json`: `active 0.1.73`, `previous 0.1.69` (backup of the old file in `notes/`).
- Qwen4 official prefix `~/strata-official-0.1.76`: q4-lite **0.1.76** (feed hash re-verified), Balanced pack
  `8f2ee55f…`, PLE-Q4 `2d98fe1c…`, Loop `072faae7…`, MTP **33251c4b…** (old `a88c15d2…` in `models/rollback/`).
- Production serving on `127.0.0.1:8080`, verified after every window; nothing from the previous versions deleted.

### Evidence in this folder

`evidence/baseline-0.1.69.json`, `evidence/candidate-0.1.73.json` (+ both engine logs), `evidence/gate.json` (Loop gate),
`evidence/engine.log` (Loop engine start + `q4lite: loop T=2 …`), `evidence/loop-config.json`,
`evidence/plan-profile.json`, `evidence/switch-control.log`, `evidence/SHA256SUMS.downloaded`.
Run artefacts: `dot/round2/runs/strata_balanced_loop_v4_0229/star_v4/`,
`dot/round2/experiments/star_v4_loop_0229/{model-config.json,compare.py,comparison.json,run.log}`.
