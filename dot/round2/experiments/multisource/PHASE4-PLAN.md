# Phase 4 plan — two semantic scenarios, PolyStrata IQ4_XS first

## Cells

| cell | product | scenario label | destination |
|---|---|---|---|
| 1 | `star_v5` | `star_semantic` | `runs/ms_poly_iq4xs__star_semantic` |
| 2 | `raw_semantic_v5` | `raw_semantic_v5` | `runs/ms_poly_iq4xs__raw_semantic_v5` |

Nine frozen questions (`questions.json` / `gold.json`, `FROZEN.sha256`).
Frozen protocol: one fresh connection per question, temp scratch allowed, 8 SQL
executions, one FINAL SELECT, positional grading.

## Lock protocol (hard wait)

1. Wait until `~/pareto-window/current.json` is gone; never touch the current
   engine, never relabel a tier.
2. Verify production is serving (`round2_stage_v2.py status`, `/v1/models` on
   8080) and no experiment engine is on 18415/18499/18501.
3. Claim: write `~/intelligence-product/MULTISOURCE-CLAIM.json` with this
   session id, start time and purpose.
4. `round2_stage_v2.py capture`, then `stop-production`; verify the port is
   closed.
5. `pareto_stage.py launch poly_iq4xs`; tunnel 18801 -> 18501; gate
   (`/v1/models` plus one completion).
6. Run cell 1, then cell 2, serially.
7. `pareto_stage.py stop-engine`; `round2_stage_v2.py restore`; verify
   (model list, completion, vision) and that production is the captured argv.
8. Remove the claim marker.

If any step fails, restore production first and leave the cells as they are.

## llama.cpp IQ4_XS trigger

The 6-9 item noise band comes from the 28-item matrix (21-32 %). The same
proportion on nine questions is 2-3 items, so confirmation runs only when the
star separates from raw by **3 or more items**; anything smaller is reported as
direction only. This is stated in the report either way.

## Aggregation

`scripts/aggregate.py` reads the two cells, writes `RESULTS.csv`, `RESULTS.json`
and `RESULTS.md` (per question pass/steps/tokens/latency; per scenario passes
and cost per correct; the delta).
