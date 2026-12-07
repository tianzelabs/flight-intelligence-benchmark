# star-v2 interface experiment

Two controlled variants of the star product were rerun against the frozen 28 items. **A (primary)** keeps the v1 star structure (fact tables with dimension foreign keys, four dimensions, and wide views that join fact to dimension) and applies only the interface fixes: explicit `arr_on_time`/`dep_on_time`, `TIME` clock columns plus HHMM block labels, `operating_carrier_code`/`marketing_network_code` naming, cause-minute columns, and `semantic.column_notes`. **B (secondary)** is the earlier single denormalised wide table with no fact/dimension joins. The published v1 matrix, gold, questions and runs are untouched.

**Verdict:** Variant A closes the gap to raw_semantic: A 86 vs raw 85 over 196 attempts (v1 star 71).

| Profile | v1 star | A (true star) | B (wide table) | raw_semantic |
|---|---|---|---|---|
| qwen38 | 14/28 | 17/28 | 18/28 | 18/28 |
| qwen4 | 9/28 | 10/28 | — | 13/28 |
| unsloth_iq4xs | 8/28 | 12/28 | — | 10/28 |
| unsloth_iq3xxs | 11/28 | 12/28 | — | 12/28 |
| unsloth_q4kxl | 11/28 | 10/28 | — | 12/28 |
| unsloth_q5kxl | 8/28 | 14/28 | — | 9/28 |
| unsloth_q6kxl | 10/28 | 11/28 | 14/28 | 11/28 |

**Totals (completed profiles):** v1 star 71, A 86, raw_semantic 85 over 196 attempts. B over its two profiles: 32 vs v1 star 24 and raw 29.

**Interpretation.** A's margin over raw_semantic is one pass, which is within run-to-run noise, but it reverses the 14-pass v1 deficit. On the two profiles where both variants ran, B is stronger than A (32 vs 28 passes), so the denormalised wide table still helps some models; the true-star interface fix is nevertheless enough to lift the full seven-profile total above raw_semantic. B/qwen38 was produced before the A/B naming split against the identical B database (`source/star-v2.duckdb`); its results are reused unchanged.

## Parity and controls

- A parity: **PASS** (195db2823d93…); rows {'fct_flights': 13926960, 'fct_marketing_flights': 14825707, 'flights_wide': 13926960, 'marketing_flights_wide': 14825707}.
- B parity: **PASS** (ccf556e411bd…); rows {'flights_wide': 13926960, 'marketing_flights_wide': 14825707}.
- A metric-formula evaluations: 42 checks, all pass; official controls 11/11.
- B metric-formula evaluations: 42 checks, all pass; official controls 11/11.

## Mechanism test: where the A-vs-v1 delta sits

The net A-vs-v1 delta is **+11** in the direction/time/network set (Q01, Q08, Q09-Q11, Q23) and **+4** in the remaining items. It is therefore concentrated in the time/direction questions, not spread evenly. Q23 alone moves from 0/7 to 7/7; Q07 adds +5 and Q08/Q10 add +2 each, while Q01, Q09 and Q11 do not move at all.

| Item | v1 passes | A passes | Delta |
|---|---|---|---|
| Q01 | 1 | 1 | +0 |
| Q02 | 1 | 3 | +2 |
| Q03 | 3 | 1 | -2 |
| Q04 | 6 | 7 | +1 |
| Q04F | 6 | 4 | -2 |
| Q05 | 2 | 2 | +0 |
| Q06 | 1 | 2 | +1 |
| Q07 | 1 | 6 | +5 |
| Q07F | 0 | 1 | +1 |
| Q08 | 0 | 2 | +2 |
| Q09 | 0 | 0 | +0 |
| Q10 | 0 | 2 | +2 |
| Q11 | 0 | 0 | +0 |
| Q12 | 0 | 0 | +0 |
| Q13 | 0 | 0 | +0 |
| Q14 | 0 | 0 | +0 |
| Q15 | 0 | 0 | +0 |
| Q16 | 5 | 2 | -3 |
| Q17 | 6 | 6 | +0 |
| Q18 | 7 | 7 | +0 |
| Q18F | 6 | 6 | +0 |
| Q19 | 6 | 6 | +0 |
| Q20 | 1 | 3 | +2 |
| Q21 | 1 | 0 | -1 |
| Q21F | 6 | 6 | +0 |
| Q22 | 7 | 7 | +0 |
| Q23 | 0 | 7 | +7 |
| Q24 | 5 | 5 | +0 |

## Discarded first A pass

The first A build accidentally renamed `marketing_flight_number` to `flight_number` and `taxi_in`/`taxi_out`/`longest_origin_return`/`div*_longest` to `*_minutes`. That caused binder failures on Q17/Q19/Q24 and their follow-ups in several profiles. Those batches are preserved under `dot/round2/runs/<profile>/star-v2a-prefix*` and are excluded from every number above. The rebuilt A restores the v1 names (keeping `flight_number` as an alias) and passes the same parity gate.

## Binding confirmation on the rebuilt A (Q17/Q19/Q24)

- Q17: the qwen38 A model SQL binds and returns 1 row(s).
- Q19: the qwen38 A model SQL binds and returns 2 row(s).
- Q24: the qwen38 A model SQL binds and returns 1 row(s).

## qwen38

- A: **17/28**; median 150.2 s, p95 175.7 s, max 179.7 s; transport failures 0
- B: **18/28**; median 112.0 s, p95 176.5 s, max 180.3 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q06 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q07F | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

### B vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q06 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival |
| Q07F | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q19 | pass | fail | 0 rows: added an origin_state = destination_state filter, excluding both cross-state incidents |
| Q21 | fail | pass | correct; uses marketing_network_code |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

### A vs B (structure only)

| Item | before | after | Reason |
|---|---|---|---|
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q19 | pass | fail | 0 rows: added an origin_state = destination_state filter, excluding both cross-state incidents |
| Q21 | fail | pass | correct; uses marketing_network_code |

## qwen4

- A: **10/28**; median 6.4 s, p95 30.8 s, max 50.9 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q02 | fail | pass | correct; uses arr_on_time, marketing_network_code |
| Q03 | pass | fail | wrong shape (0 rows) |
| Q04 | fail | pass | correct |
| Q04F | pass | fail | wrong shape (1 rows) |
| Q07 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q16 | pass | fail | wrong shape (15 rows) |
| Q19 | pass | fail | failed: Binder Error: Referenced column "dest_code" not found in FROM clause! Candidate bindings: "dest_id", "destination_code", "destination_city", "dep_on_time", "ori |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q24 | fail | pass | correct; uses marketing_network_code, operating_carrier_code |

## unsloth_iq4xs

- A: **12/28**; median 12.2 s, p95 38.7 s, max 68.9 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q05 | fail | pass | correct; uses arr_on_time, marketing_network_code |
| Q06 | pass | fail | failed: Binder Error: Referenced column "dest_code" not found in FROM clause! Candidate bindings: "dest_id", "destination_code", "dep_on_time", "origin_code", "distance |
| Q07 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q20 | fail | pass | correct; uses marketing_network_code, operating_carrier_code |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

## unsloth_iq3xxs

- A: **12/28**; median 24.7 s, p95 103.0 s, max 148.9 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q05 | pass | fail | wrong denominator |
| Q06 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q07 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q16 | pass | fail | wrong shape (15 rows) |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q24 | pass | fail | rejected: External sources and table functions are disabled. |

## unsloth_q4kxl

- A: **10/28**; median 14.5 s, p95 87.6 s, max 91.6 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q03 | pass | fail | rejected: Function is outside the analytical allowlist: TIMESTAMP_TRUNC |
| Q04F | pass | fail | follow-up lost parent context |
| Q08 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q16 | pass | fail | wrong shape (15 rows) |
| Q20 | fail | pass | correct; uses marketing_network_code, operating_carrier_code |
| Q21 | pass | fail | wrong shape (0 rows) |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

## unsloth_q5kxl

- A: **14/28**; median 21.6 s, p95 70.0 s, max 93.3 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q02 | fail | pass | correct; uses arr_on_time, marketing_network_code |
| Q05 | fail | pass | correct; uses operating_carrier_code |
| Q07 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q08 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q19 | fail | pass | correct; uses marketing_network_code |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

## unsloth_q6kxl

- A: **11/28**; median 18.4 s, p95 48.8 s, max 54.9 s; transport failures 0
- B: **14/28**; median 21.5 s, p95 93.5 s, max 106.1 s; transport failures 0

### A vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q05 | pass | fail | wrong denominator |
| Q07 | fail | pass | correct; uses scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

### B vs v1 star

| Item | before | after | Reason |
|---|---|---|---|
| Q04F | pass | fail | wrong shape (1 rows) |
| Q07 | fail | pass | correct; uses arr_on_time, dep_on_time, scheduled_departure, scheduled_arrival, departure_block, arrival_block |
| Q08 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q20 | fail | pass | correct; uses marketing_network_code, operating_carrier_code |
| Q21 | fail | pass | correct; uses marketing_network_code |
| Q22 | pass | fail | rejected: Function is outside the analytical allowlist: TIMESTAMP_TRUNC |
| Q23 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |

### A vs B (structure only)

| Item | before | after | Reason |
|---|---|---|---|
| Q04F | pass | fail | wrong shape (1 rows) |
| Q05 | fail | pass | correct; uses arr_on_time, marketing_network_code, operating_carrier_code |
| Q08 | fail | pass | correct; uses arr_on_time, dep_on_time, departure_block, arrival_block |
| Q10 | fail | pass | correct; uses arr_on_time, arrival_block |
| Q20 | fail | pass | correct; uses marketing_network_code, operating_carrier_code |
| Q21 | fail | pass | correct; uses marketing_network_code |
| Q22 | pass | fail | rejected: Function is outside the analytical allowlist: TIMESTAMP_TRUNC |

