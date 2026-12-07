# star v3 — MetricFlow semantic layer

The semantic layer is a parallel dbt project over the star v3 warehouse:
`dot/round2/star-product/warehouse-v3`. It attaches `source/star-v3.duckdb`
read-only and materialises only views in `source/star-v3-semantic.duckdb`, so
the star artefact is not mutated by the metric layer.

- Adapter: `dbt-duckdb` 1.11.1, dbt-core 1.11.17, MetricFlow 0.214.0 (`mf` 0.16.0).
- Project: `bts_star_v3`, profile `bts_star_v3`, schema `semantic_v3`.
- Environment: `STAR_V3_DB`, `STAR_V3_SEMANTIC_DB`, `DBT_PROFILES_DIR`.
- Validation: `mf validate-configs` — 0 errors, 0 future errors, 0 warnings at
  manifest, semantic-model, dimension, entity, measure and metric level.

## Semantic models

| Semantic model | Grain | Source |
|---|---|---|
| `flight_operations` | one row per scheduled flight operation (reporting) | `fct_flight_operations` |
| `marketing_operations` | one row per scheduled flight operation (marketing) | `fct_marketing_operations` |
| `delay_equivalents` | one row per delayed flight x cause | `fct_delay_equivalents` |
| `marketing_delay_equivalents` | one row per delayed marketing operation x cause | `fct_marketing_delay_equivalents` |
| `flight_equivalent_rates` | one row per operating flight (metric bridge) | `fct_flight_operations` + equivalents |
| `marketing_equivalent_rates` | one row per marketing operation (metric bridge) | `fct_marketing_operations` + equivalents |
| `carrier`, `origin_airport`, `destination_airport`, `diversion_airport` | dimensions | role-playing airport views |
| `scheduled_departure_block`, `scheduled_arrival_block` | dimensions | role-playing time-block views |
| `disruption`, `marketing_component`, `marketing_network`, `delay_cause` | dimensions | star dimensions |

The grain is stated in every model's `description:`.

### Role-playing dimensions

The star exposes one `dim_airport` and one `dim_time_block`, plus role-playing
views whose columns are role-prefixed. The metric layer models each role as its
own semantic dimension over that view:

- `origin_airport` → `origin_code`, `origin_city`, `origin_state`
- `destination_airport` → `destination_code`, …
- `diversion_airport` → `diversion_code`, …
- `scheduled_departure_block` → `departure_block`, `departure_start_minute`, …
- `scheduled_arrival_block` → `arrival_block`, `arrival_start_minute`, …

This is the intended join path: a fact row joins `origin_airport__origin_code`
for the origin role and `destination_airport__destination_code` for the
destination role, and the two can never be confused. The time-block dimensions
are categorical labels, so no query parses `HHMM` strings.

*Naming note.* The brief named the role entities `origin__airport`,
`destination__airport`, `scheduled_departure__time_block`. This MetricFlow
version (dbt-semantic-interfaces 0.9.0) rejects three-segment dundered names in
saved-query `group_by` and `where` (`Name is in an incorrect format: ... It
should be of the form: <primary entity name>__<dimension_name>`). The role is
therefore carried by the entity/model name (`origin_airport`,
`scheduled_departure_block`) and by the role-prefixed view columns. The
semantics are identical and the ambiguity the brief wanted removed is removed.

## Measures

Reporting fact: `scheduled_flights`, `arr_on_time_flights`,
`dep_on_time_flights`, `cancelled_flights`, `diverted_flights`,
`arr_delayed_flights`, `carrier_delay_minutes`, `weather_delay_minutes`,
`nas_delay_minutes`, `security_delay_minutes`, `late_aircraft_delay_minutes`,
`distance_miles`.

Marketing fact: the `marketed_*` counterparts plus `taxi_out_minutes`,
`taxi_in_minutes`, `longest_origin_return_minutes`,
`diversion_longest_minutes`.

Equivalents fact: `equivalent_flights`, `attributed_delay_minutes`, and the
cause-specific `nas_equivalent_flights`, `late_aircraft_equivalent_flights`,
`weather_equivalent_flights` (implemented as `CASE` expressions because this
dbt version does not accept a `filter:` on a measure).

## Ratio metrics (explicit numerator / denominator)

| Metric | Numerator | Denominator |
|---|---|---|
| `arr_on_time_rate` | `arr_on_time_flights` | `scheduled_flights` |
| `dep_on_time_rate` | `dep_on_time_flights` | `scheduled_flights` |
| `cancellation_rate` | `cancelled_flights` | `scheduled_flights` |
| `diversion_rate` | `diverted_flights` | `scheduled_flights` |
| `marketed_arr_on_time_rate` | `marketed_arr_on_time_flights` | `marketed_flights` |
| `marketed_cancellation_rate` | `marketed_cancelled_flights` | `marketed_flights` |
| `marketed_diversion_rate` | `marketed_diverted_flights` | `marketed_flights` |
| `cause_share_nas` | `nas_equivalent_flights` | `equivalent_flights` |
| `cause_share_late_aircraft` | `late_aircraft_equivalent_flights` | `equivalent_flights` |
| `cause_share_weather` | `weather_equivalent_flights` | `equivalent_flights` |
| `nas_equivalent_rate` | `flight_nas_equivalent_flights` | `equivalent_rate_scheduled_flights` |
| `late_aircraft_equivalent_rate` | `flight_late_aircraft_equivalent_flights` | `equivalent_rate_scheduled_flights` |

The two `*_equivalent_rate` metrics are the metric-layer expression of Q12, Q13
and Q15 ("equivalent percent of scheduled operations"). They need the scheduled
denominator in the same semantic model as the equivalents, which MetricFlow
cannot join fact-to-fact, so the two `*_equivalent_rates` bridge models carry
the five allocated equivalent measures beside `scheduled_flights = 1` per
flight. The bridges are metric-layer projections of the equivalents fact, not
star views; the star itself ships no wide tables.

## Saved queries

Both are declared in `models/semantic_models.yml` and were compiled and executed
against `star-v3-semantic.duckdb`.

### `monthly_carrier_rate`
Metrics `arr_on_time_rate`, `scheduled_flights`; group by
`TimeDimension('metric_time', 'month')` and `Dimension('carrier__carrier_code')`;
January–July 2024. Compiled SQL: `metricflow/monthly_carrier_rate.sql`.
Executed rows: `metricflow/monthly_carrier_rate.csv` (one row per carrier-month).

### `airport_block_comparison`
Metrics `dep_on_time_rate`, `scheduled_flights`; group by
`Dimension('origin_airport__origin_code')` and
`Dimension('scheduled_departure_block__departure_block')`; July 2024.
Compiled SQL: `metricflow/airport_block_comparison.sql`.
Executed rows: `metricflow/airport_block_comparison.csv`.

## Proof the semantic layer reproduces the gold

- **Airport × block (Q06/Q07/Q23 basis).** The `airport_block_comparison` run
  returns ATL 84.2 / DEN 87.0 / EWR 80.8 at `0600-0659` and ATL 73.9 / DEN 82.7 /
  EWR 77.4 at `0900-0959`, exactly the reference control values.
- **Marketing network monthly rate (Q01/Q03 basis).** An ad-hoc MetricFlow query
  (`marketing_network_month_rate.csv`) returns the reference 1B-monthly values
  for AA, AS and DL to one decimal place: AA 70.5, 84.1, 77.5, 78.1, 66.3, 71.6,
  65.7; AS 64.7, 80.6, 77.6, 79.2, 78.0, 76.8, 76.4; DL 77.8, 88.4, 84.8, 84.8,
  79.8, 78.6, 67.6.
- **Equivalents (Q12–Q15 basis).** MetricFlow over the equivalents fact returns
  NAS 42,025.4 and late-aircraft 73,147.3 equivalents for July (reference
  42,025.37 and 73,147.26), and for Alaska marketing mainline 2,084.25 NAS vs
  2,462.22 late aircraft and partner 719.54 vs 1,028.73 — the reference Table 7
  allocation. `late_aircraft_equivalent_rate` for AA is 0.182289.

## Reproduce

```sh
cd dot/round2/star-product/warehouse-v3
export STAR_V3_DB=$PWD/../../source/star-v3.duckdb
export STAR_V3_SEMANTIC_DB=$PWD/../../source/star-v3-semantic.duckdb
export DBT_PROFILES_DIR=$PWD
dbt run --no-version-check
mf validate-configs
mf query --saved-query monthly_carrier_rate --explain --quiet
mf query --saved-query airport_block_comparison --csv /tmp/abc.csv --quiet
```
