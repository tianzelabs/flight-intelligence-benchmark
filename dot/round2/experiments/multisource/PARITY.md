# Star v5 parity gate

Result: **PASS**

## Flight facts vs star v4.1

| fact | rows v5 | rows v4.1 | measures identical |
|---|---:|---:|:---:|
| `fct_flight_operations` | 13,926,960 | 13,926,960 | yes |
| `fct_marketing_operations` | 14,825,707 | 14,825,707 | yes |
| `fct_delay_equivalents` | 4,594,247 | 4,594,247 | yes |
| `fct_marketing_delay_equivalents` | 4,849,561 | 4,849,561 | yes |
| `fct_tarmac_incident` | 687 | 687 | yes |

## Weather vs NOAA files

- source observations 17,212 -> fact 17,212 observations
- source station-hours 11,156 -> fact 11,156 rows
- thunderstorm station-hours 271 -> 271
- reconciled: True

## Segment traffic vs T-100

- rows 38,032 -> 38,032
- departures 790,376 -> 790,376
- seats 94,367,355 -> 94,367,355
- passengers 79,510,743 -> 79,510,743

## Conformed dimensions

| check | unresolved rows |
|---|---:|
| airport_origin | 0 |
| airport_destination | 0 |
| carrier | 0 |
| segment_carrier | 0 |
| segment_origin | 0 |
| segment_destination | 0 |
| weather_station | 0 |
| weather_bridge | 0 |
| weather_local_date | 0 |
| segment_month | 0 |
