# star v3 — Kimball dimensional design

`build.py` produces `dot/round2/source/star-v3.duckdb` from the frozen snapshots
(`source/star.duckdb` and `source/facts.duckdb`, both opened `READ_ONLY`). The
frozen inputs, gold, questions, published runs and the public repository are not
touched. Every object below is new.

The parity gate (`parity.json`) passes: 13,926,960 operating rows, 14,825,707
marketing rows, 42 metric-formula checks, 11 official controls, three Table 7/7A
equivalence checks, complete foreign keys, and the frozen July control sums.

This is Kimball Group dimensional modelling applied in his four steps. The
decisions are recorded in the order the Kimball method asks for them.

## Step 1 — Business process

Two business processes are modelled, because the frozen questions ask about two
different universes and the two universes do not share a grain:

| Process | Universe | Source | Rows |
|---|---|---|---|
| Flight operation | reporting (operating carrier) | `bts.flights` | 13,926,960 |
| Flight operation | marketing (ticketing network) | `bts.marketing_flights` | 14,825,707 |

The operating universe answers "what did the reporting carrier do". The
marketing universe answers "what was sold, and by whom, including branded
partners". One operating flight can appear under several marketing networks, so
the two processes cannot share one fact table without fan-out. They share
conformed dimensions instead. This is the classic Kimball answer to a
heterogeneous source: conform the dimensions, keep the facts at their true grain.

## Step 2 — Grain

**One row per scheduled flight operation.** The grain is declared three times:

- in `semantic.model_grain`,
- in the `semantic.catalog` model entry,
- in the `description:` of every MetricFlow semantic model.

The reporting fact is one row per scheduled operation the reporting carrier
filed. The marketing fact is one row per scheduled operation sold by a marketing
network. Cancelled operations are included (they are scheduled operations and
are needed for cancellation rates); the measures `cancelled` and `diverted`
record their status. No fact row is aggregated from more than one source
operation.

The derived equivalents fact is a deliberate exception with its own declared
grain: **one row per delayed flight operation × attributed delay cause**. It is
derived from the operation facts by the report's proportional-allocation rule,
not a second source.

## Step 3 — Conformed dimensions

| Dimension | Grain | Conformed across |
|---|---|---|
| `dim_date` | one row per calendar day | both facts, both equivalents facts |
| `dim_carrier` | one row per carrier | operating `carrier_key`, marketing `operating_carrier_key` |
| `dim_marketing_network` | one row per marketing network | marketing fact |
| `dim_airport` | one row per airport | origin, destination and diversion roles |
| `dim_time_block` | one row per DOT local scheduled block | departure and arrival roles |
| `dim_disruption` (junk) | one row per cancellation/divert combination | both facts |
| `dim_marketing_component` | one row per mainline/partner | marketing fact |
| `dim_delay_cause` | one row per attributed cause | both equivalents facts |

### `dim_date`
`date_key` (YYYYMMDD), `date_day`, `year`, `quarter`, `month`, `month_name`,
`month_start`, `day_of_month`, `day_of_week` (ISO 1–7), `day_name`, `iso_week`,
`iso_year`, `is_weekend`. Built from a dense calendar so every date in the
frozen range is present even if no flight operated that day; a fact row can
never fail to find its date.

### `dim_carrier` and the marketing network
`dim_carrier` is the operating carrier. The marketing fact carries both
`network_key` (who sold the ticket) and `operating_carrier_key` (who flew it),
and both carrier keys point at the same `dim_carrier`. That is the conformed
join the task asks for: the marketing network is conformed to the carrier
through the operator key.

`dim_marketing_network` carries `network_code` (the code the questions and gold
use: AS, AA, DL), `network_name` (the short brand label: Alaska, American,
Delta) and `network_legal_name` (the full legal name). The short label exists
because the questions name networks by brand ("the Alaska marketing network");
the first measurement showed the model filtering `network_name = 'Alaska'` and
getting nothing when the column held "Alaska Airlines". Splitting label from
legal name fixed Q01 and Q02 without changing the code the answer must return.

Two source-driven completeness fixes were required and are part of the design:

- The operating snapshot's carrier dimension has 15 carriers. The marketing
  universe contains six further regional operators that never file as reporting
  carriers (QX, ZW, YV, PT, C5, G7). They are added from the marketing snapshot
  so the conformed `dim_carrier` covers both universes (21 carriers).
- The operating snapshot's airport dimension has 355 airports. The marketing
  universe references seven more (ART, EAT, FLO, LYH, PUW, SBY, YKM). They are
  added so `dim_airport` is complete for both universes (362 airports).

Without these additions an inner join silently drops 898,054 marketing rows
(6.1%), which is exactly the class of error Kimball's conformed-dimension
discipline exists to prevent.

### `dim_airport` and role-playing views
`dim_airport` holds `airport_key`, `airport_code`, `city`, `state`. The two
roles are exposed as views with role-prefixed column names so they cannot be
confused:

- `dim_origin_airport` → `origin_airport_key`, `origin_code`, `origin_city`, `origin_state`
- `dim_destination_airport` → `destination_airport_key`, `destination_code`, …
- `dim_diversion_airport` → `diversion_airport_key`, `diversion_code`, …

An origin attribute can only be selected from the origin view and a destination
attribute only from the destination view; there is no ambiguous `airport_code`
in either role.

### `dim_time_block`
One row per DOT local scheduled block, with `block_key`, `block_label`
(`HHMM-HHMM`), `start_minute`, `end_minute`, `start_time`, `end_time`,
`block_hour` and `is_overnight`. The 19 DOT buckets are materialised: the six-hour
overnight bucket `0001-0559` plus the 18 one-hour buckets `0600-0659` …
`2300-2359`. The fact references the dimension **twice**, as
`scheduled_departure_block_key` and `scheduled_arrival_block_key`; the
role-playing views rename the columns to `departure_block` /
`arrival_block` and their start/end minutes. This removes all `HHMM` string
parsing from the models: Q06–Q10 and Q23 join a key and filter a label.

### Junk dimension and degenerate keys
`dim_disruption` is the junk dimension: it collapses `cancellation_code`,
`cancellation_reason`, `cancelled_flag`, `diverted_flag` and `disruption_type`
into one small row per observed combination. Both facts carry
`disruption_key`. `flight_number` (and the marketing `marketing_flight_number`
and `operating_flight_number`) stay in the fact as degenerate dimensions.

### Added dimension: `dim_marketing_component`
Mainline versus branded partner is a real marketing attribute used by Q02, Q04,
Q11 and Q12. It is a two-row dimension rather than a flag column, so the
semantic layer can group by a named categorical dimension. `component_code` and
`component_name` both carry the business word the questions ask for
(`mainline`, `partner`), and `component_description` carries the sentence. The
first measurement showed the model selecting a descriptive `component_name`
and returning a sentence where the gold expects `mainline`/`partner`; making the
name the business word fixed Q04, Q04F and Q11.

## Step 4 — Facts

All three (four, counting the marketing equivalents sibling) facts contain only
foreign keys, degenerate keys and additive measures. No descriptive text is
stored in a fact.

### `fct_flight_operations`
Foreign keys: `date_key`, `carrier_key`, `origin_airport_key`,
`destination_airport_key`, `scheduled_departure_block_key`,
`scheduled_arrival_block_key`, `disruption_key`.
Degenerate keys: `operation_key`, `flight_number`.
Measures: `scheduled_flights`, `arr_on_time`, `dep_on_time`, `arr_delayed_15`,
`cancelled`, `diverted`, `arr_delay_minutes`, `dep_delay_minutes`, the five
cause-minute columns, `distance_miles`.

### `fct_marketing_operations`
Foreign keys: `date_key`, `network_key`, `operating_carrier_key`,
`origin_airport_key`, `destination_airport_key`, the two block keys,
`disruption_key`, `component_key`, `diversion_airport_key`.
Degenerate keys: `marketing_operation_key`, `marketing_flight_number`,
`operating_flight_number`.
Measures: the same set plus `taxi_out_minutes`, `taxi_in_minutes`,
`longest_origin_return_minutes`, `diversion_longest_minutes`.

### `fct_delay_equivalents` — the derived entity becomes a fact
The v1/v2 models could not construct Q12–Q15 because "equivalent flights" is not
a column in any source table: it is an allocation. Kimball's answer is to model
the derived entity as its own fact instead of asking the model to invent the
formula.

Grain: **one row per delayed flight operation × attributed cause**.
Measure: `equivalent_flights` = that flight's attributed minutes for the cause
divided by the flight's total attributed minutes, so the five cause rows for a
flight sum to 1. A cause with zero minutes is not materialised; a delayed
arrival with no attributed minutes contributes nothing, which is exactly the
reference's `count_if(cause_total > 0)` denominator. `delay_minutes` is carried
alongside so minute sums and equivalent sums live on the same fact.

`fct_marketing_delay_equivalents` is the marketing-grain sibling. Q12 is asked
on the marketing universe (Alaska mainline vs partner), while Q13–Q15 are asked
on the reporting universe; because the two universes have different grains, the
equivalents fact must exist in both. Both are conformed through `dim_date`,
`dim_carrier`, `dim_airport` and `dim_delay_cause`.

### No wide views
The v2 experiment's `flights_wide` / `marketing_flights_wide` are not shipped.
The intended join path is fact → role-playing dimension views. The only
additional relations are the five role-playing dimension views and the semantic
catalogue; the metric layer's own narrow bridge models live in dbt (see
`METRICFLOW.md`), not in the star schema.

## Semantic catalogue

The warehouse carries the same discoverability objects the earlier products had,
extended:

- `semantic.metric_formulas` — 14 metric definitions with formula and description.
- `semantic.column_notes` — 17 column notes covering grain, denominators,
  role-playing keys, junk dimension, equivalents allocation and network/operator
  conformance.
- `semantic.validated_joins` — 22 fact→dimension joins with cardinality.
- `semantic.model_grain` — the grain statement for every fact.
- `semantic.catalog` — JSON inventory of models, role-playing views, columns and
  metrics.

## Parity gate

`parity.json` records:

- row counts equal to the frozen snapshots and to `bts.*`;
- July `arr_on_time` / `cancelled` / `diverted` sums equal to the frozen wide
  projections for both universes;
- 42 metric-formula checks (21 metrics × all / July) equal to the frozen
  projections;
- no null block or disruption keys;
- the three Table 7/7A equivalent numerators equal to the frozen reference
  formula (operating NAS, operating late aircraft, Alaska-marketing NAS);
- all 11 official report controls equal to the frozen reconciliation.

## Known scope decisions

- `diversion_airport_key` uses the first recorded diversion (`Div1Airport`),
  which is the "recorded diversion airport" the frozen report and questions use.
  Diverting more than once is rare; the additional diversion legs are not part
  of the frozen question set.
- `dim_time_block` uses the DOT-published buckets rather than a derived
  hour-of-day, because the questions are phrased in DOT bucket terms ("06:00–06:59
  local scheduled time", "the DOT overnight bucket 23:00–05:59").
- Cause minutes are kept as separate additive measures as well as being unpivoted
  into the equivalents fact, because minute shares (Q13/Q14) and equivalent
  shares (Q12/Q14/Q15) are different numerators over the same population.
