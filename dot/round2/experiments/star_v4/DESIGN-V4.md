# star v4 — design record

**Status: design frozen before any v4 model call.** This document was written
from the business process, the frozen BTS snapshots, the BTS field dictionary
and the official Air Travel Consumer Report (ATCR). No per-question result,
failure matrix or gold detail was consulted. Correctness is checked only by
aggregate parity and the official control totals (§8).

Sources read for the design (kept in `official/`, never given to the model):

- **ATCR September 2024**, issued September 2024, Flight Delays = **July 2024**
  data. `official/atcr-2024-09.pdf`.
- **ATCR August 2024**, issued August 2024, Flight Delays = **June 2024** data.
  `official/atcr-2024-08.pdf`.
- **BTS On-Time Performance field dictionary**, the public data dictionary for
  the reporting and marketing tables (`source/catalog.duckdb`,
  `metadata.dictionary`; source page snapshot `source/marketing-fields.html`).
- Documented data profile: `profile.py` → `PROFILE.json`.

The model under test never sees any of these. It sees only the warehouse schema,
the semantic catalogue and its own query results.

---

## 1. Business processes

Two reporting business processes and two derived processes are modelled. They
are separate because the report itself publishes them as separate universes with
different membership and different grains.

| # | Process | Universe | Source | Grain |
|---|---|---|---|---|
| 1 | Reported flight operation | reporting / operating carrier | `bts.flights` | one row per scheduled flight operation filed by the reporting carrier |
| 2 | Marketed flight operation | marketing / ticketing network | `bts.marketing_flights` | one row per scheduled flight operation as marketed by a network |
| 3 | Delay attribution | derived from 1 and 2 | report Table 7/7A method | one row per delayed arrival × attributed cause |
| 4 | Domestic tarmac incident | derived from 2 | report Table 8 definition | one row per marketed operation whose longest tarmac interval exceeds 3 hours |

### Why two universes

ATCR p.4 defines the reporting population as the fifteen U.S. carriers with at
least 0.5% of domestic scheduled-service passenger revenues, reporting nonstop
operated and marketed flights within the United States. It then publishes two
parallel views of the same month:

- **Table 1 / 6 / 7** are by *reporting marketing carrier* (the brand that sold
  the ticket, including its branded codeshare partners);
- **Table 1A / 6A / 7A** are by *reporting operating carrier* (the certificate
  that flew the aircraft).

The marketing universe has 10 networks and references 21 operating carriers;
the reporting universe has 15 reporting carriers. One operated flight can be
marketed under more than one network (for example a SkyWest flight sold as DL
and as UA), so the two facts cannot share one table without fan-out. Kimball's
answer is the one used here: **conform the dimensions, keep each fact at its
true grain**.

---

## 2. Grain

The grain is declared in `semantic.model_grain`, in the MetricFlow semantic
models and in the comments of every build step.

- `fct_flight_operations` — **one row per scheduled flight operation** in the
  reporting universe. Cancelled operations are included: they were scheduled and
  are the denominator of cancellation rates. Diverted operations are included.
- `fct_marketing_operations` — **one row per scheduled marketed operation**.
  `Duplicate` is `N` for every row in the frozen snapshot (profile), so no
  duplicate marketed record is collapsed or expanded.
- `fct_delay_equivalents` / `fct_marketing_delay_equivalents` — **one row per
  delayed arrival × attributed cause**. A cause with zero attributed minutes is
  not materialised.
- `fct_tarmac_incident` — **one row per marketed operation at the location of
  its longest recorded tarmac interval**, restricted to intervals over 180
  minutes (ATCR Table 8).

No fact row is aggregated from more than one source operation.

---

## 3. Conformed dimensions

| Dimension | Grain | Conformed across | Report / dictionary basis |
|---|---|---|---|
| `dim_date` | one calendar day | both facts, both equivalents facts, tarmac | ATCR monthly and YTD tables (1B, 6B/6C); BTS `FlightDate` |
| `dim_carrier` | one carrier certificate | operating role in both facts; marketing universe operators | BTS `DOT_ID_*` (unique airline under one certificate); `Reporting_Airline` / `Operating_Airline` unique code |
| `dim_marketing_network` | one marketing network | marketing fact, marketing equivalents, tarmac | BTS `Marketing_Airline_Network`; ATCR Tables 1/6/7 network rows |
| `dim_marketing_component` | mainline vs branded partner | marketing fact, tarmac | ATCR p.5 “Branded Codeshare Partners”; BTS `Operated_or_Branded_Code_Share_Partners` |
| `dim_airport` | one airport | origin, destination, diversion, tarmac roles | BTS `OriginAirportID` / `DestAirportID` (stable ID; code can be reused); ATCR Appendix |
| `dim_time_block` | one DOT local scheduled block | departure and arrival roles | BTS `DepTimeBlk` / `ArrTimeBlk`; ATCR Tables 3/4 |
| `dim_disruption` (junk) | one cancellation/divert combination | both facts | BTS `Cancelled`, `Diverted`, `CancellationCode`; ATCR Table 7 footnote |
| `dim_delay_cause` | one attributed cause | both equivalents facts | ATCR Table 7/7A cause footnotes |
| `dim_tarmac_type` | one Table 8 location type | tarmac fact | ATCR Table 8 “Location of Longest Tarmac Time” |

### 3.1 `dim_date`

`date_key` (YYYYMMDD), `date_day`, `year`, `quarter`, `month`, `month_name`,
`month_start`, `day_of_month`, `day_of_week` (ISO), `day_name`, `iso_week`,
`iso_year`, `is_weekend`. Built from a dense calendar over the snapshot range so
a fact row can never miss its date.

### 3.2 `dim_carrier` and `dim_marketing_network` — both carrier roles

The BTS dictionary defines the carrier identity twice: a **unique carrier code**
(`Reporting_Airline`, `Operating_Airline`) that is stable for analysis, and a
**DOT ID** that identifies one airline under one certificate regardless of code,
name or holding company. `dim_carrier` uses the DOT ID as its key and carries:

- `carrier_code` (unique carrier code)
- `iata_code` (the code commonly used by the industry; the dictionary warns it
  is not unique across years)
- `dot_id`
- `carrier_name` — the legal reporting name (“SkyWest Airlines”)
- `carrier_short_name` — the brand label (“SkyWest”)

Both names are legitimate report vocabulary: Table 1A prints the legal name and
the airline’s own brand is the short name. The short name is **not** a column
invented for a prompt; it is the same identity presented at the granularity a
consumer uses. All 21 carriers have a distinct non-blank short name (parity
check).

`dim_marketing_network` is the marketing carrier role. It carries `network_code`
(`AA`, `AS`, `DL`, …), `network_name` (short brand “Alaska”), `network_legal_name`
(“Alaska Airlines”) and `network_label` (a uniform display label, “Alaska
Airlines Network”). The report prints the “Network” wording only for the four
networks that hold out branded partners (AA, AS, DL, UA) and the airline name
for the rest; the label is presentation only and is not used in any measure.
The marketing and operating roles are exposed as role-playing views with
role-prefixed columns:

- `dim_operating_carrier` — `operating_carrier_key`, `_code`, `_name`, `_short_name`
- `dim_marketing_carrier` — `marketing_carrier_key`, `_code`, `_name`, `_legal_name`

### 3.3 `dim_airport` and role-playing airport views

`dim_airport` carries `airport_key` (DOT airport ID), `airport_code`, `city`,
`state`. The dictionary explains why the stable ID is the key: airport codes can
change and be reused, while the ID is the cross-year identity.

The dimension is used in four roles, each a view with role-prefixed columns:

- `dim_origin_airport` — origin role
- `dim_destination_airport` — destination role
- `dim_diversion_airport` — recorded diversion airport (`Div1Airport`)
- `dim_tarmac_airport` — airport of the longest Table 8 tarmac interval

An origin attribute can only be selected from the origin view; there is no
ambiguous `airport_code` in any role.

### 3.4 `dim_time_block`

One row per DOT local scheduled block. BTS `DepTimeBlk`/`ArrTimeBlk` are the
“CRS … Time Block, Hourly Intervals”; the report publishes the same buckets in
Tables 3 and 4. The data has 19 buckets: the six-hour overnight bucket
`0001-0559` plus 18 one-hour buckets `0600-0659` … `2300-2359`. `2400` does not
appear (profile).

The one vocabulary difference is deliberate and documented:

- `block_label` — the source value `0001-0559`
- `report_label` — the ATCR value `2300-0559`

Both label the same bucket. The fact joins on `block_key`, never on a string.
Attributes: `start_minute`, `end_minute`, `start_time`, `end_time`,
`block_hour`, `is_overnight`. Role views rename them to `departure_*` and
`arrival_*`.

### 3.5 `dim_disruption` — the junk dimension

BTS cancellation is three related fields: `Cancelled`, `Diverted` and
`CancellationCode` (A carrier, B weather, C national air system, D security).
Those plus `disruption_type` (`cancelled` / `diverted` / `completed`) collapse
into one small junk row per observed combination. Both facts carry
`disruption_key`; no fact stores the descriptive text.

### 3.6 `dim_delay_cause`

Five rows, one per Table 7/7A cause, with the report’s definition:

| key | `cause_code` | `cause` | report definition |
|---:|---|---|---|
| 1 | `CARRIER` | Carrier | circumstances within the airline’s control (maintenance, crew) |
| 2 | `WEATHER` | Extreme weather | significant meteorological conditions that delay or prevent the flight |
| 3 | `NAS` | National Air System | non-extreme weather, airport operations, traffic volume, ATC |
| 4 | `SECURITY` | Security | terminal evacuation, re-boarding after a breach, screening or queues |
| 5 | `LATE_AIRCRAFT` | Late aircraft | the previous flight with the same aircraft arrived late |

### 3.7 `dim_marketing_component`

Two rows: `mainline` and `partner`. The source field
`Operated_or_Branded_Code_Share_Partners` is the carrier code (`AA`) for a
mainline operation and `AA_CODESHARE` for a branded partner. ATCR p.5 lists the
partner carriers behind each network. `component_name` carries the report
wording “Branded codeshare partner”; `component_code` carries the analyst label
`partner`/`mainline`.

### 3.8 `dim_tarmac_type`

Three rows, exactly the Table 8 location labels: `ORIGIN` (“Origin Airport”),
`DESTINATION` (“Destination Airport”), `DIVERSION` (“Diversion Airport”).

---

## 4. Junk and degenerate keys

- **Junk dimension**: `dim_disruption` (§3.5).
- **Degenerate keys** stay in the fact, not in a dimension: `operation_key`
  (source row identity), `flight_number` (reporting), `marketing_flight_number`,
  `operating_flight_number`, `marketing_operation_key`.
- The grain key of the equivalents facts is (`operation_key`, `cause_key`);
  `equivalent_flights` is the only measure that needs both.

---

## 5. Facts, measures and additivity

All facts contain only foreign keys, degenerate keys and additive measures. No
descriptive text is stored in a fact.

### 5.1 `fct_flight_operations`

Keys: `date_key`, `carrier_key`, origin/destination airport keys, scheduled
departure/arrival block keys, `disruption_key`.

Measures:

| measure | definition | additivity |
|---|---|---|
| `scheduled_flights` | constant 1 per row | fully additive; = `count(*)` |
| `arr_on_time` | 1 when operated arrival < 15 min late | additive count |
| `dep_on_time` | 1 when departure `DepDel15 = 0` | additive count |
| `arr_delayed_15` | 1 when `ArrDel15 = 1` | additive count |
| `cancelled`, `diverted` | status flags | additive counts |
| `arr_delay_minutes`, `dep_delay_minutes` | delay minutes | additive within scope |
| five cause-minute measures | attributed minutes | additive within a cause; the five sum to the flight’s attributed delay |
| `distance_miles` | BTS `Distance` | additive |

### 5.2 `fct_marketing_operations`

Same measures at the marketing grain, plus `taxi_out_minutes`,
`taxi_in_minutes`, `longest_origin_return_minutes`, `diversion_longest_minutes`,
and the keys `network_key`, `operating_carrier_key`, `component_key`,
`diversion_airport_key`.

### 5.3 `fct_delay_equivalents` — the report’s own flight-equivalent method

This fact is **kept because the report’s numbers are not raw minutes**. Table 7A
prints, for July 2024:

| cause | column value | % of total records |
|---|---:|---:|
| Air carrier | 59,376 | 9.36 |
| Extreme weather | 6,869 | 1.08 |
| National Air System | 42,025 | 6.62 |
| Security | 445 | 0.07 |
| Late arriving aircraft | 73,147 | 11.53 |
| **sum** | **181,862** | **28.66** |

The five columns sum to 181,862, which equals the 181,865 delayed arrivals
within rounding, and each percent is the column divided by 634,613 total
records. The columns are therefore **flight equivalents**, not delay minutes:
each delayed arrival contributes exactly one equivalent, allocated across its
attributed causes in proportion to imported minutes. The denominator is the
flight’s total attributed minutes. A cause with zero minutes contributes nothing.
`equivalent_flights = delay_minutes / total_attributed_minutes` on the
flight × cause grain. `delay_minutes` is carried alongside so minute sums and
equivalent sums live on the same fact.

The marketing sibling exists because Table 7 is a marketing-universe table while
Table 7A is an operating-universe table; the two grains cannot be mixed.

### 5.4 `fct_tarmac_incident`

Derived only from fields the report itself names. Table 8 publishes three
location types and a length:

| Table 8 location | BTS field |
|---|---|
| Origin Airport | `LongestAddGTime` (“Longest Time Away from Gate for Gate Return or Cancelled Flight”) |
| Destination Airport | `TaxiIn` (“Taxi In Time, in minutes”) |
| Diversion Airport | `Div1..Div5LongestGTime` |

The fact takes the greatest of those intervals for a marketed operation,
resolves the airport of that interval, and keeps rows where the interval is
greater than 180 minutes — the report’s “more than 3 hours on any domestic
flight” (Table 8 note). This reproduces all four reconciliation records exactly,
including `UA/YV 6162 RIC–IAH` at IAH 202 minutes via `TaxiIn`.

**Known gap.** Table 8 lists 75 July records; the frozen public extract exposes
fields for 66. Nine records (for example six United/Allegiant origin holds) have
no `LongestAddGTime`, `TaxiIn` or `Div*LongestGTime` value at all. The fact is a
faithful model of what the public data contains, not a claim to reproduce the
printed table one-for-one. This is recorded in the parity receipt.

---

## 6. Slowly changing behaviour

The warehouse is **Type 1** for every dimension. The frozen observation window
is 2023-01-01 to 2024-12-31; carrier certificates, airport IDs and the DOT block
set are stable within it. The source carries no attribute history (no effective
dates, no SCD columns), so inventing Type 2 rows would be fabrication. The DOT ID
and airport ID are used as durable keys precisely so a later Type 2 upgrade can
add history without changing fact keys. `dim_date` is the only dimension that
changes by design, and it is a static calendar.

---

## 7. What this warehouse is and is not meant to answer

**It is meant to answer** questions about the two report universes:

- scheduled, on-time, cancelled and diverted operations by reporting carrier,
  marketing network, component, airport, date and DOT scheduled block;
- the same rates for arrivals at a destination, departures from an origin, and
  the role-playing difference between the two;
- delay-cause minutes and the Table 7/7A flight-equivalent shares;
- domestic tarmac incidents over 3 hours and their recorded location;
- marketed-versus-operated reconciliation for a flight number, route and date.

**It is not meant to answer**:

- passenger counts, fares, revenue, baggage, wheelchair, oversales or complaint
  questions — those ATCR sections use different BTS products;
- aircraft maintenance or crew records — not in ASQP;
- international tarmac (Table 8A) — the frozen snapshot is domestic only;
- sub-hourly scheduled-time analysis — the report publishes hourly blocks;
- a full reconstruction of every printed Table 8 row — see §5.4;
- causal claims about why a delay happened beyond the carrier’s own attribution.

---

## 8. Parity gate

`parity.json` is produced before any model call. It checks:

1. **row counts** — 13,926,960 reporting; 14,825,707 marketing; 4,594,247 and
   4,849,561 equivalents; cross-checked against `facts.bts.*`;
2. **July totals** — on-time, cancelled and diverted for both universes against
   the frozen wide projections;
3. **11 official control groups** from `evidence/report-reconciliation.json`
   (marketing monthly, Delta components, Table 1B networks and Alaska
   components, Tables 3/4 hour and overnight, Table 7 Alaska, Table 7A causes,
   Table 8 records, and all 15 operating carriers for July from Tables 1A/6A/7A);
4. **Table 7/7A numerators** — NAS 42,025.37, late aircraft 73,147.26,
   Alaska-marketing NAS 2,803.79, exact to floating tolerance;
5. **no null keys** on every required foreign key (only `diversion_airport_key`
   is optional, because only diverted operations have one);
6. **dimension coverage** — for every fact × dimension join, `LEFT JOIN` leaves
   zero unmatched rows, proving no join silently drops a universe;
7. **grain** — operation keys unique, five causes at most per delayed flight,
   and the equivalents sum to one per attributed delayed arrival.

Result: **PASS**, 0 failures.

---

## 9. Justification table

| Object | Type | Justification | Citation |
|---|---|---|---|
| reporting fact | fact | report’s operating-carrier universe | ATCR Sep 2024 p.4; Tables 1A/6A/7A pp.7, 27, 29 |
| marketing fact | fact | report’s marketing-carrier universe and branded partners | ATCR Sep 2024 pp.4–5; Tables 1/6/7 pp.6, 26, 28 |
| one row per operation | grain | “number of … flight operations”; BTS scheduled-flight row | ATCR Tables 1/6/7; BTS `Flights` |
| `dim_date` | dimension | monthly, YTD and date-bounded report tables | ATCR Tables 1B/6B/6C; BTS `FlightDate` |
| `dim_carrier.dot_id` | attribute | unique airline under one certificate | BTS `DOT_ID_*` |
| `dim_carrier.carrier_code` | attribute | stable unique carrier code | BTS `Reporting_Airline`, `Operating_Airline` |
| `dim_carrier.iata_code` | attribute | industry code, not unique over time | BTS `IATA_CODE_*` |
| `dim_carrier.carrier_name` | attribute | legal reporting name | ATCR Tables 1A/6A/7A |
| `dim_carrier.carrier_short_name` | attribute | brand label used by the airline/consumer | BTS airline names; ATCR carrier lists |
| `dim_marketing_network` | dimension | network rows in marketing tables | ATCR Tables 1/6/7; BTS `Marketing_Airline_Network` |
| `dim_marketing_component` | dimension | mainline vs branded partner | ATCR p.5; BTS `Operated_or_Branded_Code_Share_Partners` |
| `dim_airport` | dimension | airport identity and Appendix codes | BTS `OriginAirportID`, `DestAirportID`; ATCR Appendix p.35 |
| origin role | role view | arrival/departure tables are airport-role specific | ATCR Tables 2/3/4 pp.9–20 |
| destination role | role view | same | ATCR Tables 2/3/4 |
| diversion role | role view | diverted flights are a published category | ATCR Table 7 footnote p.28; BTS `Div1Airport` |
| tarmac role | role view | Table 8 location of longest tarmac time | ATCR Table 8 p.31 |
| `dim_time_block` | dimension | hourly CRS time blocks printed in Tables 3/4 | ATCR Tables 3/4 pp.17, 19; BTS `DepTimeBlk`/`ArrTimeBlk` |
| `dim_time_block.report_label` | attribute | report prints the overnight bucket as 2300-0559 | ATCR Tables 3/4 pp.17, 19 |
| departure role | role view | Table 4 is departure-side | ATCR Table 4 p.19 |
| arrival role | role view | all other tables are gate-arrival-side | ATCR p.4; Table 3 p.17 |
| `dim_disruption` | junk dimension | cancellation/diverted status and reason | ATCR Table 7 footnote p.28; BTS `Cancelled`, `Diverted`, `CancellationCode` |
| `dim_delay_cause` | dimension | five published cause categories | ATCR Table 7/7A footnotes pp.28–29 |
| `dim_tarmac_type` | dimension | three published location labels | ATCR Table 8 p.31 |
| `arr_on_time` | measure | “less than 15 minutes after the scheduled time” | ATCR p.4; BTS `ArrDel15` |
| `dep_on_time` | measure | departure on-time convention / Table 4 gate departure | ATCR p.4; BTS `DepDel15` |
| `cancelled` | measure | “not operated but in the CRS within 7 days” | ATCR Table 7 footnote p.28; BTS `Cancelled` |
| `diverted` | measure | operated to a point other than scheduled destination | ATCR Table 7 footnote p.28; BTS `Diverted` |
| `arr_delayed_15` | measure | delayed-arrival population for cause attribution | ATCR Table 7/7A; BTS `ArrDel15` |
| five cause minutes | measures | cause attribution inputs | ATCR Table 7/7A; BTS `CarrierDelay` etc. |
| `equivalent_flights` | measure | Table 7/7A columns are flight equivalents | ATCR Table 7A p.29 arithmetic; BTS cause minutes |
| equivalents facts | facts | Table 7 is marketing, 7A operating | ATCR pp.28–29 |
| `taxi_in_minutes` | measure | destination tarmac interval | BTS `TaxiIn`; ATCR Table 8 p.31 |
| `longest_origin_return_minutes` | measure | origin tarmac interval | BTS `LongestAddGTime`; ATCR Table 8 |
| `diversion_longest_minutes` | measure | diversion tarmac interval | BTS `Div1LongestGTime`; ATCR Table 8 |
| tarmac fact | fact | Table 8 publishes the incident population | ATCR Table 8 p.31 |
| 180-minute threshold | rule | “more than 3 hours on any domestic flight” | ATCR Table 8 note p.31 |
| `distance_miles` | measure | published flight distance | BTS `Distance` |
| Type 1 dimensions | SCD | no attribute history in source | BTS dictionary; `PROFILE.json` |

---

## 10. Self-review: what feels answer-shaped

I reviewed every object against the line “a medium analytics engineer ships a
clean, general-purpose model; a column invented to match one prompt is not.”

- **`analytics.arrivals` / `analytics.departures`** — the closest call. These are
  direction marts over the canonical role-playing dimensions. They exist because
  operational reporting is routinely direction-first, not because a prompt
  needed them; but a reviewer could reasonably call them an affordance. The
  canonical path stays the role-playing views, and both marts are proved to
  cover the fact exactly (13,926,960 rows, no null keys, identical sums).
- **`report_label`** — not a second meaning, just the report’s printed label for
  the same DOT bucket. The source and the report genuinely use different strings
  (`0001-0559` vs `2300-0559`); exposing both is data-dictionary work.
- **`carrier_short_name`** — a real brand label, not a prompt synonym. It is
  present for all 21 carriers, and the legal name is kept beside it.
- **`network_label`** — the report’s own “Alaska Airlines Network” wording;
  derived mechanically from the legal name, not hand-mapped to a question.
- **`component_code` = `mainline`/`partner`** — analyst labels for a real
  two-valued source attribute; `component_name` carries the report wording.
- **`tarmac_incident` fact** — justified by Table 8, not by a question; its
  threshold is the report’s own. Its 66-vs-75 gap is documented rather than
  papered over.
- **Not present at all**: any column, flag or view whose only justification was
  a question shape (e.g. a “Q12 winner” column, a pre-joined brand filter, a
  pre-rounded percentage). The model must do that work.

---

## 11. Build and reproduce

```sh
cd intelligence-product
.venv/bin/python dot/round2/experiments/star_v4/profile.py    # PROFILE.json
.venv/bin/python dot/round2/experiments/star_v4/build.py      # source/star-v4.duckdb + parity.json
```

The build opens `source/star.duckdb` and `source/facts.duckdb` `READ_ONLY`,
writes a temporary file, checks every gate, then atomically replaces
`source/star-v4.duckdb`. Frozen inputs, gold, questions and published runs are
untouched.
