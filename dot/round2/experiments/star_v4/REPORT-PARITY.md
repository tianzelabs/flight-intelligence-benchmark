# Parity gate — star v4

The gate ran before any v4 model call and passed with **0 failures**. Receipt:
`parity.json`. Warehouse: `source/star-v4.duckdb`
sha256 `a00f4709fce6d879a94425d80c6c49de37d5e7537edf540019afb177883cfbb0`.

## 1. Row counts

| Fact | Rows |
|---|---:|
| `fct_flight_operations` | 13,926,960 |
| `fct_marketing_operations` | 14,825,707 |
| `fct_delay_equivalents` | 4,594,247 |
| `fct_marketing_delay_equivalents` | 4,849,561 |
| `fct_tarmac_incident` | 687 |

Both operation facts equal `facts.bts.flights` and `facts.bts.marketing_flights`.

## 2. July totals

| Fact | On time | Cancelled | Diverted |
|---|---:|---:|---:|
| reporting | 432,073 | 18,372 | 2,303 |
| marketing | 463,055 | 19,574 | 2,432 |

Both equal the frozen wide projections exactly.

## 3. Eleven official controls

All 11 control groups in `evidence/report-reconciliation.json` match:

| # | Control | Result |
|---:|---|---|
| 1 | marketing monthly Jan–Jul (scheduled, cancelled) | PASS |
| 2 | marketing Jun/Jul (scheduled, on time, cancelled, diverted) | PASS |
| 3 | Delta mainline/partner Jun/Jul | PASS |
| 4 | Table 1B network month + YTD (AA/AS/DL) | PASS |
| 5 | Table 1B Alaska components month + YTD | PASS |
| 6 | Tables 3/4 ATL/DEN/EWR 06:00 and 09:00 | PASS |
| 7 | Tables 3/4 ATL/DEN overnight 2300–0559 | PASS |
| 8 | Table 7 Alaska network and components | PASS |
| 9 | Table 7A total and all five causes | PASS |
| 10 | Table 8 four reconciliation records | PASS |
| 11 | Tables 1A/6A/7A all 15 operating carriers | PASS |

## 4. Table 7/7A numerators

| Numerator | Observed | Frozen | Result |
|---|---:|---:|---|
| operating NAS equivalents | 42,025.373660 | 42,025.373660 | PASS |
| operating late-aircraft equivalents | 73,147.261933 | 73,147.261933 | PASS |
| Alaska-marketing NAS equivalents | 2,803.791796 | 2,803.791796 | PASS |

## 5. No null keys

Every required foreign key is complete on all three facts. The only optional key
is `fct_marketing_operations.diversion_airport_key` (14,787,705 nulls = flights
that did not divert; every non-null key matches `dim_airport`). Tarmac and
equivalents facts have zero null keys.

## 6. Dimension coverage (no universe dropped)

For every fact × dimension join, `LEFT JOIN` + null-dimension-key count = 0:

- reporting fact: date, carrier, origin, destination, departure block, arrival
  block, disruption — all 0 unmatched;
- marketing fact: date, network, operating carrier, origin, destination,
  departure/arrival block, disruption, component, diversion — all 0 unmatched;
- tarmac fact: date, network, operating carrier, origin, destination, tarmac
  airport, tarmac type, component — all 0 unmatched.

This is the check that an inner join cannot silently drop the 6.1% of marketing
rows whose airports/carriers are absent from the reporting snapshot.

## 7. Grain

- operation keys are unique on both operation facts;
- the equivalents facts are at flight × cause, and each attributed delayed
  arrival’s equivalents sum to 1.0;
- one tarmac row per incident operation (the longest interval wins).

## 8. Known Table 8 gap (recorded, not hidden)

Table 8 lists 75 July domestic records. The public ASQP extract exposes a tarmac
field for 66. Nine records (for example six United/Allegiant origin holds) have
no `LongestAddGTime`, `TaxiIn` or `Div*LongestGTime` at all, so they cannot be
reconstructed from the frozen snapshot. All four reconciliation records
reconstruct exactly. The gap is in `parity.json` under `tarmac_table8`.
