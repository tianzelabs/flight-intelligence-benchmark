# Round 2 hardened re-grade — sensitivity pass

Generated 2026-12-07T00:48:31Z from the batches that exist under `dot/round2/runs`. The official published matrix stays the as-run frozen score in each `results.jsonl`; this report is a post-hoc sensitivity check and never writes back to a batch.

## Verdict now

- 3 scored batch(es), 2 complete and 1 in progress; 77 graded records.
- All seen: as-run **35** / 77 (45.5%), hardened **38** (49.4%).
- Complete batches only: as-run **23** / 56 (41.1%), hardened **24** / 56 (42.9%).
- **3** verdict flip(s): qwen38/b1-raw-only Q11 (R4), qwen38/b3-raw-semantic Q05 (R5), qwen38/b3-raw-semantic Q11 (R4). Complete batches account for 1, in-progress batches for 2. Every current flip is fail→pass under R4/R5; no R3, R6 or R9 flip appears, so the as-run score is conservative by this many items in this snapshot.

## Rules implemented

| Rule | Hardened behaviour |
|---|---|
| R3 | two-decimal values compared in integer hundredths from the stored decimal representation (Decimal ROUND_HALF_UP, i.e. half away from zero), not the raw binary double |
| R4 | categorical strings trimmed and case-folded; digit strings stay exact |
| R5 | Q05 row order canonicalised by case-folded basis |
| R6 | explicit truncated/interrupted categories for status=truncated, status=validated, and interrupt errors |
| R9 | Q23/Q24 numeric columns 0..n-1 scored with width n or n+1; recommendation recorded only |


R5 is deliberately the strongest reading of "treat Q05 order case-insensitively": both sides are canonicalised by case-folded basis, so a Q05 row set with the right values is accepted regardless of the original mixed-case ordering. A stricter reading that accepts only the binary or only the case-insensitive order would leave `b3-raw-semantic` Q05 failing and is noted as a sensitivity boundary.

Rule self-tests: **27/27** pass (R3 boundary, R4 case/whitespace, R5 order, R6 truncated/interrupted, R9 numeric-only, and R10 rejection of a wrong system hash, wrong question hash or missing field).

The frozen baseline (`shared/run.py`) was reimplemented exactly and checked against every stored record including the pilot: **78 records, 0 mismatch(es)**. The hardened verdict is a separate field and does not replace `result_pass`.

## Baseline and R10 integrity

R10 is **clean**: every audit request carries the frozen system prompt hash and the frozen question hash. Use `.venv/bin/python dot/round2/grader/hardened.py --check` for a strict gate that exits non-zero on any mismatch or missing field. Expected system hashes:

| Product | context chars | expected `system_sha256` |
|---|---|---|
| raw_only | 5383 | `09d3ca1b4e25c133a283ee8253298ebeb45f758c0e7d62b10957c0ef5c5e94b2` |
| raw_metadata | 28530 | `82516a5fd01da83a8523a97c80e1b9b5b4fed85714efcead597edcb9f30a0ea3` |
| raw_semantic | 9018 | `724607f7993fc08e4985e6b1309eb679ccf188d3e8d9a799682aa2f764110347` |
| star_semantic | 8049 | `fec35e203de17d10f0ded3065f1afd6a3b4b940685affd3ef7da177dbec44fce` |

| Batch | Requests | Distinct system hashes | Question-hash failures | OK |
|---|---|---|---|---|
| `qwen38/b1-raw-only` | 28 | 1 | 0 | yes |
| `qwen38/b2-raw-metadata` | 28 | 1 | 0 | yes |
| `qwen38/b3-raw-semantic` | 21 | 1 | 0 | yes |
| `qwen38/pilot` | 1 | 1 | 0 | yes |

## Batch scores

| Profile / batch | Product | Records | As-run | Hardened | Δ | Flips |
|---|---|---|---|---|---|---|
| qwen38/b1-raw-only | raw_only | 28/28 | 11 (39.3%) | 12 (42.9%) | +1 | Q11 False→True (R4) |
| qwen38/b2-raw-metadata | raw_metadata | 28/28 | 12 (42.9%) | 12 (42.9%) | +0 | — |
| qwen38/b3-raw-semantic | raw_semantic | 21/28 * | 12 (57.1%) | 14 (66.7%) | +2 | Q05 False→True (R5), Q11 False→True (R4) |
| qwen38/pilot (pilot) | raw_only | 1/28 | 1 (100.0%) | 1 (100.0%) | +0 | — |

`*` in-progress batch: the score is over the records present, not the full 28. Pilot runs are shown but excluded from the totals.

## Every flipped verdict

- **Q11** in `qwen38/b1-raw-only`: False → True under **R4**. Stored category `business_grain` → `None`. categorical cell row 0 col 0: 'Mainline' vs 'mainline' (trim + case-fold).
- **Q05** in `qwen38/b3-raw-semantic`: False → True under **R5**. Stored category `business_grain` → `None`. row order ["operating", "DL", "UA"] canonicalised case-insensitively against ["DL", "UA", "operating"].
- **Q11** in `qwen38/b3-raw-semantic`: False → True under **R4**. Stored category `business_grain` → `None`. categorical cell row 0 col 0: 'Mainline' vs 'mainline' (trim + case-fold).

## Category changes (R6)

- No stored record carries `truncated` or an interrupt path, so R6 changes no current verdict. The self-test exercises the mapping (`truncated` → `truncated`, `validated` → `interrupted`, `INTERRUPT` error → `interrupted`); the rule will apply when the full matrix produces such a record.

## Diagnostic category shifts (not R6)

These items still fail; only the diagnostic label moved because R5 canonicalised the Q05 row order and exposed the next failing cell. They are not pass flips and not R6.

- `qwen38/b1-raw-only` Q05: `business_grain` → `value_or_formula`
- `qwen38/b2-raw-metadata` Q05: `business_grain` → `business_denominator`

## Two product notes for the final write-up

1. **Q16 is a lookup for the semantic products.** The July row of `semantic.monthly` contains the five Q16 counts (same values, different column order). A semantic model can answer Q16 without reconciling anything. Interpretation: treat Q16 on `raw_semantic`/`star_semantic` as a retrieval/formatting check, not as evidence of reconciliation reasoning; the Q16 signal comes from `raw_only`/`raw_metadata`, where the five buckets must be computed.
2. **The four follow-ups are value-identical to their standalone twins.** Q04F/Q07F/Q18F/Q21F use the same calculation and the same expected rows as Q04/Q07/Q18/Q21; only the prompt wording and the parent trace differ. Interpretation: report continuity as a *trace-linkage* result, not as evidence that the model used the parent answer. A value-level isolation break cannot be detected from these pairs; the 4 follow-up points should be read as an instruction-following/context-chain check, and any claim about resolving "that network" must rest on the trace, not on the duplicated values.

## Final pass over the complete matrix

When all seven profiles have finished, rerun:

```sh
.venv/bin/python dot/round2/grader/hardened.py --require-complete --expect-profiles 7
```

That command fails loudly unless every non-pilot batch has all 28 frozen questions with no duplicate or missing id, every R10 hash matches, and seven profiles have at least one complete batch. It rewrites `hardened.json` and this report.

## Scope and limitations

- Only the batches that exist at generation time are quantified; an in-progress batch is scored over the records present and marked `*`.
- The current data is one profile (`qwen38`) and contains no `truncated`, `validated` or interrupt record, so R6 is evidenced by the self-test rather than by a live flip; R3 and R9 likewise change no current verdict.
- The hardened layer reads `gold.json`, `questions.json`, `query.sql`, the frozen source snapshots and the batch JSONL files only. It writes only `hardened.json` and `hardened-report.md` under `dot/round2/grader/`; it never edits a frozen input, `gold.json`, `questions.json`, `shared/run.py`, or any file under `dot/round2/runs/`.

## Files

| File | Purpose |
|---|---|
| `dot/round2/grader/hardened.py` | this post-hoc re-grade and R10 audit |
| `dot/round2/grader/hardened.json` | machine-readable batches, flips, self-tests, R10 hashes |
| `dot/round2/grader/hardened-report.md` | this report |
