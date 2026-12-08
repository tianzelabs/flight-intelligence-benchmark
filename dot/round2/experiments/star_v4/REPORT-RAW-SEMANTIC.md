# Interactive run — raw_semantic control

Same frozen 28 items, same official Strata Balanced tier, same engine argv,
same interactive workspace as the star v4 run: 8 SQL executions, 50 rows per
inspection, 120,000 characters of tool output, TEMP tables/views, exact error
feedback, one FINAL SELECT. Product: `raw_semantic` (`bts.flights` +
`bts.marketing_flights` + the compiled semantic tables). Run:
`runs/strata_balanced_v4/raw_semantic/`.

## Totals

| Metric | Value |
|---|---:|
| Passes | **19 / 28** |
| Accuracy | **0.679** |
| Mean SQL steps per item | 3.36 |
| Median latency | 43.4 s |
| p95 latency | 196.9 s |
| Total tokens | 981,986 |
| Tokens per correct answer | **51,684** |
| Total GPU-visible item time | 1,740.1 s |
| GPU seconds per correct answer | **91.6 s** |

## Per item

| # | Pass | Steps | Tokens | Latency (s) | Failure class |
|---|---|---:|---:|---:|---|
| Q01 | ✅ | 1 | 9,107 | 8.5 | — |
| Q02 | ✅ | 3 | 17,691 | 25.3 | — |
| Q03 | ❌ | 1 | 9,808 | 31.6 | result_shape |
| Q04F | ✅ | 3 | 16,073 | 15.3 | — |
| Q04 | ✅ | 1 | 6,195 | 7.6 | — |
| Q05 | ✅ | 6 | 30,160 | 77.0 | — |
| Q06 | ✅ | 6 | 55,856 | 183.4 | — |
| Q07F | ✅ | 1 | 7,882 | 11.8 | — |
| Q07 | ✅ | 7 | 98,944 | 127.5 | — |
| Q08 | ❌ | 4 | 27,242 | 94.0 | value_or_formula |
| Q09 | ❌ | 6 | 77,261 | 134.8 | value_or_formula |
| Q10 | ❌ | 5 | 40,429 | 59.2 | business_grain |
| Q11 | ❌ | 4 | 19,316 | 18.8 | business_grain |
| Q12 | ❌ | 7 | 159,005 | 273.6 | result_shape |
| Q13 | ❌ | 7 | 156,957 | 196.9 | value_or_formula |
| Q14 | ❌ | 3 | 53,114 | 88.6 | result_shape |
| Q15 | ❌ | 7 | 39,487 | 48.6 | value_or_formula |
| Q16 | ✅ | 1 | 8,640 | 27.6 | — |
| Q17 | ✅ | 1 | 9,964 | 15.0 | — |
| Q18F | ✅ | 0 | 3,309 | 5.2 | — |
| Q18 | ✅ | 1 | 8,586 | 7.2 | — |
| Q19 | ✅ | 1 | 6,910 | 10.7 | — |
| Q20 | ✅ | 2 | 13,925 | 43.4 | — |
| Q21F | ✅ | 1 | 8,185 | 12.8 | — |
| Q21 | ✅ | 1 | 12,599 | 59.3 | — |
| Q22 | ✅ | 2 | 14,743 | 29.7 | — |
| Q23 | ✅ | 4 | 26,239 | 57.2 | — |
| Q24 | ✅ | 8 | 44,359 | 69.3 | — |

## Head-to-head

| | star v4 | raw_semantic |
|---|---:|---:|
| Passes / 28 | **22** | 19 |
| Accuracy | 0.786 | 0.679 |
| Mean steps | 3.18 | 3.36 |
| Median latency | 31.2 s | 43.4 s |
| p95 latency | 56.8 s | 196.9 s |
| Total tokens | 748,426 | 981,986 |
| Tokens per correct | **34,019** | 51,684 |
| GPU seconds per correct | **39.9 s** | 91.6 s |

Star v4 wins by three correct answers and is materially cheaper per correct
answer. The difference concentrates on the delay-cause/equivalents items
(Q12–Q15) and on the role-playing airport/block items, where the star ships the
allocation and the roles as first-class objects.

Raw's late items (Q18–Q24) are cheap and correct because the compiled semantic
tables and raw columns are enough once the question is a simple lookup; the
star's advantage is in the items that need a defined grain or a derived measure.
