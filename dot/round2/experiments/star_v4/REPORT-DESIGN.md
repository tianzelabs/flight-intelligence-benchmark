# Design freeze report — star v4

**Frozen:** 2026-12-08, before any v4 model call. No per-question result,
failure matrix or gold detail was consulted. The full record is `DESIGN-V4.md`;
this note is the report the task asks for at the freeze point.

## What was read

| Source | Use |
|---|---|
| ATCR September 2024 (`official/atcr-2024-09.pdf`) | July 2024 data: universes, on-time/cancel/divert definitions, Tables 1/1A/3/4/6/6A/7/7A/8 |
| ATCR August 2024 (`official/atcr-2024-08.pdf`) | June 2024 data: same tables, month-over-month controls |
| BTS On-Time field dictionary (`source/catalog.duckdb`, 228 fields) | carrier/airport identity, time blocks, delay minutes, tarmac fields |
| `profile.py` → `PROFILE.json` | row counts, key uniqueness, null rates, block vocabulary, tarmac population |

The model under test sees none of these.

## Business definitions encoded

1. **Reporting vs marketing universe.** The reporting universe is the 15 U.S.
   carriers at or above 0.5% of domestic scheduled-service passenger revenue
   (ATCR Sep 2024 p.4); the marketing universe is the 10 ticketing networks plus
   their branded partners (pp.4–5; Tables 1/6/7). They do not share a grain.
2. **On-time.** “Less than 15 minutes after the scheduled time shown in the
   carriers’ CRS” (p.4). Arrival tables use gate arrival; Table 4 uses gate
   departure. Encoded as `arr_on_time` / `dep_on_time` over a scheduled
   denominator that keeps cancelled and diverted operations.
3. **Cancelled / diverted.** Cancelled = not operated but in the CRS within 7
   days of scheduled departure; diverted = operated to a point other than the
   scheduled destination (Table 7 footnote, p.28). Both are flags on the
   scheduled-operation fact, never removed from the denominator.
4. **Delay-cause attribution and the flight-equivalent method.** The five cause
   columns are flight equivalents, not raw minutes: they sum to the delayed
   arrivals (Table 7A p.29), and each percent is the column over all records.
   `equivalent_flights = delay_minutes / total_attributed_minutes` per flight ×
   cause, so every delayed arrival contributes 1.0 across causes.
5. **Domestic tarmac threshold.** “Tarmac delays of more than 3 hours on any
   domestic flight” (Table 8 note, p.31). Encoded as > 180 minutes using
   `LongestAddGTime` (origin), `TaxiIn` (destination) and `Div*LongestGTime`
   (diversion).
6. **Scheduled time blocks.** BTS `DepTimeBlk`/`ArrTimeBlk`, the CRS hourly
   intervals printed in Tables 3/4 (pp.17, 19). The source calls the overnight
   bucket `0001-0559`; the report prints `2300-0559`; both labels are shipped.
7. **Airport and carrier identity.** BTS airport ID and DOT carrier ID are the
   durable keys (codes can be reused); the dictionary warns the IATA code is not
   unique over time. Legal and short carrier names are both legitimate.

## Justification summary

Every object in `DESIGN-V4.md` §9 is justified by (a) the ATCR, (b) the BTS
field dictionary, or (c) `PROFILE.json`. The full table has 40 rows; the
headline justifications are:

| Object | Why it exists | Citation |
|---|---|---|
| reporting fact | operating-carrier universe | ATCR p.4; 1A/6A/7A |
| marketing fact | marketing universe + branded partners | ATCR pp.4–5; 1/6/7 |
| `dim_carrier` (legal + short + DOT ID + IATA) | carrier identity | BTS `DOT_ID_*`, `Reporting_Airline`; 1A |
| `dim_marketing_network` | network rows | BTS `Marketing_Airline_Network`; 1/6/7 |
| `dim_marketing_component` | mainline vs partner | ATCR p.5; BTS partner field |
| `dim_airport` + 4 roles | airport identity, origin/destination/diversion/tarmac | BTS airport IDs; Tables 2/3/4/8 |
| `dim_time_block` + 2 roles | hourly scheduled blocks | BTS time blocks; Tables 3/4 |
| `dim_disruption` (junk) | cancel/divert status + reason | Table 7 footnote; BTS flags |
| `dim_delay_cause` | five causes | Table 7/7A footnotes |
| `dim_tarmac_type` | three Table 8 locations | Table 8 |
| equivalents facts | Table 7 vs 7A grain difference | Tables 7/7A |
| tarmac fact | Table 8 incident population | Table 8 |

## Self-review

The answer-shaped review is `DESIGN-V4.md` §10. The only borderline objects are
the `arrivals`/`departures` direction marts; they are proved to cover the fact
exactly and the canonical path remains the role-playing dimensions. No column,
flag or view exists only because a question needed it.

## Reports filed

- full design + justification: `DESIGN-V4.md`
- data profile: `PROFILE.json`
- build: `build.py` → `source/star-v4.duckdb`
- parity: `parity.json` / `REPORT-PARITY.md`
