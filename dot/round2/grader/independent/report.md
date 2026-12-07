# Independent verification — Round 2 gold answers and grading mechanics

**Verdict: gold is correct as published. 28/28 items and 223/223 cells reproduce exactly from a second, independent implementation; no gold bug was found.** The 24 primary items were also checked against the official Air Travel Consumer Report PDFs, and every printed cell cited by an anchor agrees. One specification ambiguity (Q01, printed one-decimal cells vs. exact microdata) and several grading-rule hardening opportunities are listed below; none changes a gold value.

- Independent results: `dot/round2/grader/independent/results.json`
- Cell-by-cell comparison: `diffs.json` — 0 differences
- Grading audit: `checks.json`
- External report check: `external.json`
- Frozen inputs: 45/45 hashes OK before and after this work. No file outside `dot/round2/grader/independent/` was written.

## 1. Method

`reference.py` was **not read** until after the independent queries were written. The second implementation (`compute.py`) computes every item three times through deliberately different formulations:

| Route | Source | Formulation |
|---|---|---|
| `main` | `source/facts.duckdb` raw 24-month detail | rates from row counts, time windows from CRS `HHMM`, cause equivalents from a per-flight proportional-allocation CTE, June/July compared by self-join |
| `cross` | `source/star.duckdb` star snapshot | precomputed `on_time` / `dep_del15` / `arrival_block` / `departure_block` / diversion columns, `date_trunc` month grouping |
| `sem` | `source/raw-semantic.duckdb` dbt views | the same star-shaped SQL re-pointed at `analytics.operating_detail` / `analytics.marketing_detail`, with the facts snapshot attached as `source_data` |

All three routes agree on all 28 items (`routes_agree: true`, empty `route_mismatches` and `sem_mismatches` in `results.json`). The independent implementation therefore does not share the reference's `market`/`operating` projection or its SQL shape. Only after all three routes were saved was `reference.py`/`reconcile.py` read, to confirm the reference projects from `source/facts.duckdb` and never queries the graded product tables; that is the case (`reconcile.py` builds temporary `operating`/`market` views over `source/facts.duckdb`).

The comparison (`compare.py`) checks row count, row order, every cell under exact equality **and** under the runner's own `compare()` rule, the expert-column width, and the follow-up mapping (`QxxF` → its parent's rows).

## 2. Cell-by-cell result

All arithmetic below is reproduced by `compute.py`; the “printed” reference is from the ATCR PDFs described in §5.

| Item | Rows | Cells exact | Independent vs gold | External | Note |
|---|---|---|---|---|---|
| Q01 | 2 | 10/10 | match | verified | simple avg from exact microdata (printed 1dp mean gives AS 76.19) |
| Q02 | 2 | 8/8 | match | verified | |
| Q03 | 1 | 6/6 | match | verified | |
| Q04F | 4 | 20/20 | match | verified | follow-up; same rows as its standalone twin |
| Q04 | 4 | 20/20 | match | verified | |
| Q05 | 3 | 12/12 | match | verified | DL/UA subsets are microdata-only |
| Q06 | 1 | 6/6 | match | verified | |
| Q07F | 1 | 5/5 | match | verified | follow-up; same rows as its standalone twin |
| Q07 | 1 | 5/5 | match | verified | |
| Q08 | 2 | 8/8 | match | verified | pooled from microdata |
| Q09 | 2 | 8/8 | match | verified | |
| Q10 | 1 | 6/6 | match | verified | microdata-only |
| Q11 | 2 | 8/8 | match | verified | |
| Q12 | 2 | 8/8 | match | verified | flight-equivalent matches printed Table 7 |
| Q13 | 2 | 8/8 | match | verified | equivalents/percent printed; minutes microdata |
| Q14 | 1 | 3/3 | match | verified | derived ratio; denominator nuance §4 |
| Q15 | 3 | 12/12 | match | verified | matches printed Table 7A |
| Q16 | 1 | 6/6 | match | verified | printed totals + derived residual |
| Q17 | 1 | 5/5 | match | verified | Table 8 minutes = printed h:mm |
| Q18F | 1 | 4/4 | match | verified | follow-up; same rows as its standalone twin |
| Q18 | 1 | 4/4 | match | verified | microdata-only |
| Q19 | 2 | 8/8 | match | verified | Table 8 minutes = printed h:mm |
| Q20 | 2 | 10/10 | match | verified | Table 8 minutes = printed h:mm |
| Q21F | 2 | 10/10 | match | verified | follow-up; same rows as its standalone twin |
| Q21 | 2 | 10/10 | match | verified | microdata-only |
| Q22 | 1 | 6/6 | match | verified | both totals printed |
| Q23 | 1 | 4/4 | match | verified | expert column width 5 |
| Q24 | 1 | 3/3 | match | verified | expert column width 4 |

**Differences to classify: none remain.** There is no (b) gold bug, (c) ambiguity expressed as a differing value, or (d) tie instability in the final results; the one (a) independent implementation bug found during the work was fixed and is recorded below. Two investigative notes are material:

- **Departure on-time convention (independent bug, fixed).** My first Q08/Q09 formulation excluded diverted flights from on-time departures and gave DEP 6,176 (−8 vs. gold) and DEN overnight 73.19 (−0.19). The ATCR counts derived *departures* for all operated flights, including flights that later divert (8 diverted departures in the Q08 pool, 3 in the DEN overnight bucket). Gold's convention — arrivals exclude diverted, departures do not — is the correct BTS convention, and the independent `main` route now uses it. This is an independent implementation bug, not a gold error.
- **Q14 denominator nuance (legitimate ambiguity, no effect).** Two delayed arrivals have zero attributed minutes, so the sum of allocated flight-equivalents is 181,863, while the number of delayed arrivals is 181,865. Gold/reference divides 42,025.37 by 181,863; a denominator of 181,865 gives the same 23.11% at two decimals. No gold change is warranted, but the grain text “all equivalent delayed arrivals” should say which denominator is used.

## 3. Per-item derivation (gold vs. official data)

- **Q01** AA 1,100,220 / 804,372 / 73.11 / 73.40; AS 231,551 / 176,671 / 76.30 / 76.18. Table 1B (Sep 2024, p. 8) prints AA YTD 73.1 and AS YTD 76.3; the seven monthly cells match at one decimal. Exact simple mean for AS = 76.1845 → 76.18.
- **Q02** mainline 141,014 / 104,674 / 74.23; partner 90,537 / 71,997 / 79.52. Table 1B YTD prints 74.2 / 79.5; Table 7 (p. 28) prints the July components 23,884 / 14,578.
- **Q03** DL 133,693 / 138,426 / 78.59 / 67.61 / −10.98. June rate is printed as 78.59 in the June Table 7 (Aug 2024, p. 32); July rate as 67.61 in the July Table 7 (Sep 2024, p. 28).
- **Q04 / Q04F** Jun mainline 89,065 / 191 / 0.21; Jun partner 44,628 / 874 / 1.96; Jul mainline 92,296 / 6,053 / 6.56; Jul partner 46,130 / 1,682 / 3.65. June counts are printed in Aug 2024 Table 6 (p. 28); July counts in Sep 2024 Table 7 (p. 28).
- **Q05** operating 63,914 / 49,578 / 77.57 (printed Table 7A, p. 29, SkyWest); DL 20,874 / 16,120 / 77.23 and UA 26,523 / 20,046 / 75.58 are direct microdata aggregates. Only the operating total is a printed cell.
- **Q06** ATL 603 / 678 / 66.67 / 84.22 / 17.55. Table 3 (p. 17) prints 66.7; Table 4 (p. 19) prints 84.2. Competitors: EWR 67.8 / 80.8 (gap 13.0), DEN 90.8 / 87.0 (gap −3.8), so ATL has the largest absolute gap.
- **Q07 / Q07F** ATL 09:00 2,091 / 2,113 / 77.81 / 73.92 / −3.89; Table 3 prints 77.8, Table 4 prints 73.9.
- **Q08** ARR 5,559 / 4,490 / 80.77; DEP 7,702 / 6,184 / 80.29. Percentages are pooled from counts, which the printed one-decimal cells cannot reproduce; the counts come from microdata.
- **Q09** ATL 49.79 / 47.22 / −2.57; DEN 52.95 / 73.38 / 20.43. Table 3 prints 49.8 / 52.9; Table 4 prints 47.2 / 73.4.
- **Q10** DEN 873 / 1,027 / 90.84 / 85.30 / −5.54. DEN is the only decrease (ATL +11.1, EWR +18.7).
- **Q11** mainline 23,884 / 220 / 78.85; partner 14,578 / 59 / 21.15. Table 7 (p. 28) prints 220 and 59 and the network total 279.
- **Q12** mainline LATE_AIRCRAFT 2,462 / 10.31; partner 1,029 / 7.06. Table 7 (p. 28) prints the same equivalent counts and percentages; NAS equivalents are 2,084 and 720, so late aircraft is larger in both components.
- **Q13** NAS 2,350,493 minutes / 42,025 equivalent / 6.62%; WEATHER 669,842 / 6,869 / 1.08%. Table 7A (p. 29) prints 42,025 and 6.62, 6,869 and 1.08; the minute sums are microdata aggregates.
- **Q14** 42,025.37/181,863 = 23.11%; 2,350,493/14,651,921 = 16.04%; gap −7.07. The ATCR prints the numerator and the four status counts, not the ratio.
- **Q15** AA 88,291 / 16,095 / 18.23; UA 65,463 / 6,428 / 9.82; DL 92,296 / 7,953 / 8.62. Table 7A (p. 29) prints all three equivalent counts and percentages.
- **Q16** 634,613 / 432,073 / 18,372 / 2,303 / 181,865 / 0. Table 7A prints the first four; delayed is the exact residual 634,613 − 432,073 − 18,372 − 2,303 = 181,865.
- **Q17** OO / TUL / 298 / 0 / 1. Table 8 (p. 31): Delta/SkyWest 3703 SLC–OKC 7/16, Diversion Airport (TUL), 4:58 = 298 min.
- **Q18 / Q18F** OO / 2,053 marketed / 6 diverted / 0.29%. Microdata aggregate; Table 8 identifies SkyWest as the operating carrier.
- **Q19** DL / 3703 / TUL / 298; UA / 747 / SBN / 262. Table 8 p. 31 prints 4:58 and 4:22.
- **Q20** AS / AS / 397 / MCO / 250; UA / YV / 6162 / IAH / 202. Table 8 p. 31 prints “Origin Airport 4:10” and “Destination Airport 3:22”.
- **Q21 / Q21F** AS / 397 / 7 / 0 / 0; UA / 6162 / 7 / 2 / 0. Microdata rolling seven days; UA 6162 was cancelled on 7/8 and 7/9.
- **Q22** 651,799 / 8,315 / 676,807 / 19,574 / 1.62 / 135.41. June total printed in Aug 2024 Table 7 (p. 32); July total in Sep 2024 Table 7 (p. 28). 2.8920 − 1.2757 = 1.62; (19,574−8,315)/8,315 = 135.41%.
- **Q23** EWR 230 / 819 / 67.83 / 80.83. Table 3 prints 67.8; Table 4 prints 80.8; counts are microdata.
- **Q24** YV / IAH / 202. Table 8 p. 31: United/Mesa 6162 RIC–IAH 7/13, Destination Airport 3:22. Mesa’s IATA code is YV.

## 4. Flight-equivalent definition — validated against the report

The gold “equivalent operations” is not a separate invention: summing each delayed arrival’s cause minutes ÷ its total attributed minutes reproduces the printed Table 7/7A counts exactly.

| Cause (July operating total) | fractional model | ATCR Table 7A |
|---|---|---|
| Air carrier | 59,376.243 → 59,376 | 59,376 |
| Extreme weather | 6,869.039 → 6,869 | 6,869 |
| NAS | 42,025.374 → 42,025 | 42,025 |
| Security | 445.083 → 445 | 445 |
| Late aircraft | 73,147.262 → 73,147 | 73,147 |

Per-carrier checks also match (AA 9,197/1,238/5,914/83/16,095; DL late 7,953; UA late 6,428; AS mainline late 2,462 and partner 1,029). The printed per-cause counts sum to 181,862 because each is rounded independently; the true allocated total is 181,863 (181,865 delayed flights minus 2 with zero attributed minutes). This is why Q14’s denominator is worth documenting, but it does not change any two-decimal answer.

## 5. External check against the official report

The origin `transportation.gov` URL returns HTTP 403 from this environment, for the PDF and for the report index page. The same official PDFs were fetched from their Internet Archive snapshots and read with `pdftotext -layout`:

- September 2024 ATCR (revised 2-4-2025), July 2024 data — 48 pages; tables used: 1B p. 8, 3 p. 17, 4 p. 19, 7 p. 28, 7A p. 29, 8 p. 31.
- August 2024 ATCR (revised 2-4-2025), June 2024 data — 58 pages; tables used: 6 p. 28, 7 p. 32, 1B p. 8.

`external.json` records every printed cell and the arithmetic for derived values. Summary: **24/24 primary items verified**; no gold bug. Items with no printed cell at all are Q08, Q10 and Q21; their inputs are official microdata and their arithmetic was checked in three independent routes. Q05 (DL/UA operating subsets), Q18 (all-network OO on 7/16) and Q23 (EWR counts) are partly printed and partly microdata. The anchor metadata is slightly imprecise in two places: Q06/Q07/Q09 cite “Tables 3 and 4” on page 17, but Table 4 is on page 19; Q22 cites the TranStats marketing page, which carries the monthly network totals, not the operating subsets. These are documentation issues, not answer issues.

## 6. Grading mechanics — concrete risks with evidence

The full machine-readable evidence is in `checks.json`; the important findings are:

1. **Float tolerance is half a cent and inclusive at the exact tie.** `abs(diff) < 0.005001` accepts `73.105` and `73.115` for expected `73.11`; `73.1151` fails. Integer-valued expectations switch to exact equality (`2462.0` accepts `2462`/`2462.0`, rejects `2462.2`). Consequence: ROUND direction at a two-decimal half never causes a false negative, but a value that rounds to the *other* neighbour at a tie passes. Among the derived rates inspected, none sits exactly on a two-decimal half-cent boundary; the closest whole-number case is AA late-aircraft 16,094.504 (0.0045 above the tie), which is safe. Recommendation: compare in integer hundredths (`round(observed*100) == round(expected*100)`), not with a ±0.005001 window.
2. **Integer vs. float.** Counts are compared exactly after the `expected % 1` branch. This is intended, but a model returning an unrounded equivalent (e.g. 2,462.2) fails Q12 even though the question asks for a whole operation. That is defensible; document it.
3. **Strings are case- and whitespace-sensitive.** `"Mainline"`, `" operating"` and `"dl"` all fail; numeric strings compare through `str(observed)`, so `3703` passes for `"3703"` but `3703.0` fails. No gold string has a leading zero, so that path is untested.
4. **Row order is strict, but no sort key has ties.** Every gold sort key (code, component, month+component, airport, event, category, minutes, etc.) is unique, so the expected order is not arbitrary. The one fragility is **Q05**: `ORDER BY basis` mixes `DL`, `UA`, `operating`; binary ASCII ordering puts the uppercase codes first (gold order), while a case-insensitive sort puts `operating` between them. Recommend an explicit rank or a case-insensitive sort with a documented tie rule.
5. **Truncation and interrupt paths are mislabelled.** `query.sql` reads `LIMIT 1001`, stores 1,000, and marks the row `truncated` when more than 1,000 rows come back; `grade()` then fails the item but files it under `request_or_sql_rejection` because the status is neither `rejected` nor `failed`. The 330 s `Timer` is a backstop behind the 295 s HTTP timeout and 300 s `duckdb_ai_timeout_seconds`; if it fires after the run row was written as `validated`, the row is not changed to `failed`, so the attempt is again mislabelled. Recommend explicit `truncated` and `interrupted` categories and an update to `failed` on interrupt.
6. **Witness columns are diagnostic, not the pass gate.** `result_pass` already compares every expected column, so a correct value with a wrong grain cannot pass when the grain column is in the output. But **Q14 is fully unwitnessed** (`((),())`), and Q09/Q12/Q13/Q17/Q19/Q20/Q24 have no denominator column: the scheduled denominator appears only inside a percentage. Q11’s “denominator” position (2) is the cancelled numerator, not the 279 total. Q16’s denominator is only the scheduled count. Recommend adding an explicit denominator column or a separate denominator check for Q12/Q13/Q14/Q16.
7. **Continuity tests trace linkage, not value isolation.** A follow-up requires `previous_trace_id` to equal the parent’s trace, and a primary requires `NULL`; a failed parent leaves no link and fails the child. But Q04F/Q07F/Q18F/Q21F have **identical frozen answers to their standalone twins** (the reference substitutes only the prompt wording), so a value-level isolation break is invisible — the follow-up and the twin produce the same columns and rows. Recommend making each follow-up ask something that differs from its twin.
8. **Expert items Q23/Q24.** Numeric columns are compared exactly; the recommendation is captured as `row[-1]` with state `pending` and the rubric attached. If the model omits the recommendation column, `shape` fails and the item is lost even when the four/three numeric cells are correct. Recommend scoring the numeric cells independently and recording the recommendation as an optional review field.
9. **Prompt/audit integrity is clean, with one gap.** The actual `dot_model_context` for all four products was read read-only (attaching the frozen source snapshots): lengths 5,383 / 28,530 / 9,018 / 8,049, and **no gold answer value or report cell appears in any context**. The only numeric substring hit is `250` inside the raw-metadata dictionary prose “every 250 Miles”, which is unrelated to Q20’s 250-minute cell. The context is schema + metric formulas + validated joins; the user message is prior model output + question. The audit forwarder verifies question text, message roles, model id, frozen parameters, `stream=false`, and the previous-context text, but only *records* `system_sha256`; it does not assert it equals a frozen hash. Recommend asserting the expected `system_sha256` and `question_sha256`.
10. **Answer leakage through the semantic product (not the prompt).** The July row of `semantic.monthly` contains Q16’s five counts (same values, different column order), so the semantic products can answer Q16 by lookup. This is product design rather than a gold defect, but it weakens Q16 as a capability signal for those products and should be noted when interpreting the matrix.

## 7. Recommended grading-rule changes

| # | Change | Why |
|---|---|---|
| R1 | **Publish gold unchanged.** | 223/223 cells reproduced; 24/24 items verified against the report. |
| R2 | Clarify Q01: “seven monthly rates computed from the microdata (not the report’s one-decimal cells)”. | The printed 1dp cells average to AS 76.19; gold is 76.18. Both are defensible readings of “exact”. |
| R3 | Compare two-decimal values in integer hundredths, not `abs(diff) < 0.005001`. | Removes the boundary leniency where both neighbours of a tie pass. |
| R4 | Normalise categorical strings (trim + case-fold), or state exact literals. | `mainline`/`partner`, `NAS`/`WEATHER`, `ARR`/`DEP`, `LATE_AIRCRAFT` are otherwise case-sensitive. |
| R5 | Give Q05 an explicit order (operating, DL, UA) or a case-insensitive sort. | Mixed-case `ORDER BY basis` is the only order rule that a correct answer can fail. |
| R6 | Add `truncated`/`interrupted` categories; set the run row to `failed` on interrupt. | 1,001-row truncation and a late 330 s interrupt are currently reported as `request_or_sql_rejection`. |
| R7 | Add explicit denominator witnesses for Q12/Q13/Q14/Q16; record Q14’s 181,863 vs 181,865. | These items’ denominators exist only inside a percentage, so the witness cannot see a wrong grain. |
| R8 | Make each follow-up differ from its standalone twin. | Q04F/Q07F/Q18F/Q21F are value-identical to Q04/Q07/Q18/Q21; continuity currently tests only trace linkage. |
| R9 | Score Q23/Q24 numeric cells independently of the recommendation column. | Omitting the recommendation currently loses an otherwise correct numeric answer. |
| R10 | Assert a frozen `system_sha256`/`question_sha256` in the audit forwarder. | The audit records the hash but does not compare it, so context drift would go unasserted. |

## 8. Reproduce

From the `intelligence-product` root:

```sh
.venv/bin/python dot/round2/grader/independent/compute.py      # results.json (three routes)
.venv/bin/python dot/round2/grader/independent/compare.py      # diffs.json
.venv/bin/python dot/round2/grader/independent/audit.py        # checks.json
.venv/bin/python dot/round2/grader/independent/external_check.py  # external.json
shasum -c dot/round2/evidence/frozen-inputs.sha256             # 45/45 OK
```

`compute.py` opens `source/facts.duckdb`, `source/star.duckdb` and, for the third route, `source/raw-semantic.duckdb` with the facts snapshot attached read-only as `source_data`. `audit.py` additionally opens the four product databases read-only with their frozen source snapshots attached, solely to read `dot_model_context`. Nothing under `dot/round2/runs/` was opened or written.

## 9. Files

| File | Purpose |
|---|---|
| `dot/round2/grader/independent/compute.py` | independent SQL for all 28 results, raw / star / raw-semantic routes |
| `dot/round2/grader/independent/results.json` | all three routes’ rows, `routes_agree` flag |
| `dot/round2/grader/independent/compare.py` | cell/row/order/width comparison |
| `dot/round2/grader/independent/diffs.json` | per-question diff record |
| `dot/round2/grader/independent/audit.py` | grading-mechanics evidence |
| `dot/round2/grader/independent/checks.json` | tolerance, types, order, paths, witnesses, continuity, expert, context |
| `dot/round2/grader/independent/external_check.py` | printed-cell and arithmetic checks |
| `dot/round2/grader/independent/external.json` | per-item official-report evidence |
| `dot/round2/grader/independent/report.md` | this report |