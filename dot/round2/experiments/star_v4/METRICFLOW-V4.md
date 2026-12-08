# star v4 — MetricFlow semantic layer

Project: `dot/round2/star-product/warehouse-v4`. It attaches
`source/star-v4.duckdb` read-only and materialises views only in
`source/star-v4-semantic.duckdb` (schema `semantic_v4`), so the star artefact is
never mutated by the metric layer.

- Adapter `dbt-duckdb` 1.11.1, dbt-core 1.11.17, MetricFlow 0.214.0 (`mf` 0.16.0).
- `dbt run`: PASS=24, WARN=0, ERROR=0.
- `mf validate-configs`: **ERRORS 0, FUTURE_ERRORS 0, WARNINGS 0** at manifest,
  semantic-model, dimension, entity, measure and metric level, including the
  data-warehouse checks.

## Semantic models

| Model | Grain | Source |
|---|---|---|
| `flight_operations` | one row per scheduled operation (reporting) | `fct_flight_operations` |
| `marketing_operations` | one row per scheduled operation (marketing) | `fct_marketing_operations` |
| `delay_equivalents` | one row per delayed operation × cause | `fct_delay_equivalents` |
| `marketing_delay_equivalents` | same at marketing grain | `fct_marketing_delay_equivalents` |
| `flight_equivalent_rates` | bridge, one row per operating flight | equivalents + scheduled |
| `marketing_equivalent_rates` | bridge, one row per marketing operation | equivalents + scheduled |
| `tarmac_incident` | one row per incident over 180 minutes | `fct_tarmac_incident` |
| dimension models | one per dimension / role view | see below |

### Dimensions and role-playing names

| Entity | Backing relation | Role |
|---|---|---|
| `carrier` | `dim_carrier` | operating carrier |
| `marketing_network` | `dim_marketing_network` | marketing carrier / network |
| `origin_airport` | `dim_origin_airport` | origin role |
| `destination_airport` | `dim_destination_airport` | destination role |
| `diversion_airport` | `dim_diversion_airport` | recorded diversion |
| `tarmac_airport` | `dim_tarmac_airport` | Table 8 longest interval |
| `scheduled_departure_block` | `dim_scheduled_departure_block` | departure role |
| `scheduled_arrival_block` | `dim_scheduled_arrival_block` | arrival role |
| `disruption` | `dim_disruption` | junk dimension |
| `marketing_component` | `dim_marketing_component` | mainline / partner |
| `delay_cause` | `dim_delay_cause` | Table 7/7A cause |
| `tarmac_type` | `dim_tarmac_type` | Origin / Destination / Diversion |

Role-playing attributes are role-prefixed (`origin_code`,
`arrival_block`, `tarmac_code`), so the two roles cannot be confused. Both
carrier roles are first-class entities: `carrier` (operating) and
`marketing_network` (marketing); the star also ships role-prefixed
`dim_operating_carrier` and `dim_marketing_carrier` views for direct SQL.

## Measures

Reporting: `scheduled_flights`, `arr_on_time_flights`, `dep_on_time_flights`,
`cancelled_flights`, `diverted_flights`, `arr_delayed_flights`, the five
`*_delay_minutes`, `distance_miles`.

Marketing: the `marketed_*` counterparts.

Equivalents: `equivalent_flights`, `attributed_delay_minutes`, and the
cause-specific `nas_/late_aircraft_/weather_equivalent_flights` (CASE
expressions, because this dbt version does not accept `filter:` on a measure).

Tarmac: `tarmac_incidents`, `longest_tarmac_minutes`.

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
| `marketed_cause_share_nas` | `marketed_nas_equivalent_flights` | `marketed_equivalent_flights` |
| `marketed_cause_share_late_aircraft` | `marketed_late_aircraft_equivalent_flights` | `marketed_equivalent_flights` |
| `marketed_nas_equivalent_rate` | `marketed_nas_equivalent_rate_flights` | `marketed_equivalent_rate_scheduled_flights` |
| `marketed_late_aircraft_equivalent_rate` | `marketed_late_aircraft_equivalent_rate_flights` | `marketed_equivalent_rate_scheduled_flights` |

The `*_equivalent_rate` metrics live on the two bridge models because
MetricFlow cannot join fact-to-fact; the bridges carry the five allocated
equivalents beside `scheduled_flights = 1` per operation. They are metric-layer
projections, not star tables.

## Saved queries — compiled and executed

All three were compiled with `mf query --saved-query … --explain` and executed
with `mf query --saved-query … --csv`. SQL and results are in
`experiments/star_v4/metricflow/`.

### `monthly_carrier_rate`
`arr_on_time_rate` + `scheduled_flights`, grouped by month and
`carrier__carrier_code`, Jan–Jul 2024.
SQL: `metricflow/monthly_carrier_rate.sql`; rows:
`metricflow/monthly_carrier_rate.csv`.

### `airport_block_comparison`
`dep_on_time_rate` + `scheduled_flights`, grouped by
`origin_airport__origin_code` and
`scheduled_departure_block__departure_block`, July 2024.
SQL: `metricflow/airport_block_comparison.sql`; rows:
`metricflow/airport_block_comparison.csv`.

### `tarmac_location_july`
`tarmac_incidents` + `longest_tarmac_minutes`, grouped by
`tarmac_type__tarmac_type_name` and `tarmac_airport__tarmac_code`, July 2024.
SQL: `metricflow/tarmac_location_july.sql`; rows:
`metricflow/tarmac_location_july.csv`.

## Reproduce

```sh
cd dot/round2/star-product/warehouse-v4
export STAR_V4_DB=$PWD/../../source/star-v4.duckdb
export STAR_V4_SEMANTIC_DB=$PWD/../../source/star-v4-semantic.duckdb
export DBT_PROFILES_DIR=$PWD
dbt run --no-version-check
mf validate-configs
mf query --saved-query tarmac_location_july --csv /tmp/tarmac.csv --quiet
```
