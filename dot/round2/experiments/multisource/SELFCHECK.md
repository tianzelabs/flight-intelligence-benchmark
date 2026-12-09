# Question self-check: gold vs star

For every question the same answer is derived twice:

1. **Reference (gold).** SQL over the canonical sources in `scripts/gold.py`:
   frozen BTS `source/facts.duckdb`, the published ISD packed strings and the
   published T-100 strings in `source/raw-multisource.duckdb`. The airport <->
   station bridge is derived from `noaa.stations.ICAO` (IATA = ICAO without the
   leading K), not from the star.
2. **Star.** SQL over `source/star-v5.duckdb` in `scripts/selfcheck.py`:
   conformed dimensions, role views and the native-grain facts.

Both are compared cell by cell (numeric tolerance 0.005 for the stated rounding,
text case-insensitive) and the exact SQL of both derivations is stored in
`SELFCHECK.json`.

Result: **PASS** - 9/9 questions agree.

| question | sources | rows | reference = star |
|---|---|---:|:---:|
| Q01 | flights + weather | 2 | yes |
| Q02 | flights + weather | 1 | yes |
| Q03 | flights + traffic | 4 | yes |
| Q04 | weather + traffic | 5 | yes |
| Q05 | flights + weather | 1 | yes |
| Q06 | flights + traffic | 15 | yes |
| Q07 | flights + traffic | 1 | yes |
| Q08 | flights + traffic | 1 | yes |
| Q09 | flights + weather + traffic | 8 | yes |

## Reference totals

| total | value |
|---|---:|
| flights_july_rows | 634,613 |
| weather_observations | 17,212 |
| weather_station_hours | 11,156 |
| thunderstorm_station_hours | 271 |
| t100_rows | 38,032 |
| t100_departures | 790,376.00 |
| t100_seats | 94,367,355.00 |
| Q01_scheduled | 29,781 |
| Q03_scheduled | 373,692 |
| Q03_seats | 59,986,825 |
| Q05_scheduled | 455 |

## Answers

### Q01

| basis | scheduled_departures | on_time_departures | on_time_percent |
|---|---|---|---|
| DRY | 26345 | 16440 | 62.4 |
| THUNDERSTORM | 3436 | 1453 | 42.29 |

### Q02

| airport | thunderstorm_scheduled | thunderstorm_rate | dry_rate | gap_points |
|---|---|---|---|---|
| ORD | 363 | 23.69 | 71.37 | 47.68 |

### Q03

| carrier | scheduled_flights | arrival_delay_minutes | t100_seats | minutes_per_1000_seats |
|---|---|---|---|---|
| AA | 88291 | 2724206 | 14634588 | 186.15 |
| DL | 92296 | 1941657 | 14314077 | 135.65 |
| UA | 65463 | 1102166 | 10732164 | 102.7 |
| WN | 127642 | 1536360 | 20305996 | 75.66 |

### Q04

| airport | precipitation_hour_percent | t100_departures | exposed_departures |
|---|---|---|---|
| ATL | 15.1 | 28869 | 4369 |
| CLT | 15.5 | 22069 | 3430 |
| ORD | 10.7 | 28762 | 3075 |
| DFW | 8.0 | 29639 | 2366 |
| DEN | 6.4 | 29005 | 1845 |

### Q05

| airport | thunderstorm_scheduled | thunderstorm_rate | dry_rate | gap_points |
|---|---|---|---|---|
| ORD | 455 | 17.36 | 69.81 | 52.45 |

### Q06

| airport | bts_scheduled_departures | t100_departures | difference | ratio |
|---|---|---|---|---|
| ORD | 24531 | 28762 | 4231 | 1.172 |
| BOS | 12953 | 15113 | 2160 | 1.167 |
| CLT | 19043 | 22069 | 3026 | 1.159 |
| SEA | 16198 | 18729 | 2531 | 1.156 |
| MSP | 11786 | 13358 | 1572 | 1.133 |
| PHX | 15733 | 16695 | 962 | 1.061 |
| LAX | 17518 | 18325 | 807 | 1.046 |
| LAS | 16285 | 16994 | 709 | 1.044 |
| MCO | 13337 | 13887 | 550 | 1.041 |
| DEN | 28401 | 29005 | 604 | 1.021 |
| DFW | 29084 | 29639 | 555 | 1.019 |
| SFO | 11828 | 12013 | 185 | 1.016 |
| DCA | 11948 | 11834 | -114 | 0.99 |
| ATL | 30072 | 28869 | -1203 | 0.96 |
| LGA | 14343 | 13631 | -712 | 0.95 |

### Q07

| carrier | t100_seats | t100_departures | seats_per_departure | on_time_percent |
|---|---|---|---|---|
| NK | 4504846 | 23562 | 191.19 | 61.07 |

### Q08

| airport | weather_delay_minutes | t100_departures | minutes_per_1000_departures |
|---|---|---|---|
| DEN | 11368 | 29005 | 391.93 |

### Q09

| carrier | basis | arrival_delay_minutes | t100_seats | minutes_per_1000_monthly_seats |
|---|---|---|---|---|
| AA | DRY | 1276793 | 14634588 | 87.24 |
| AA | THUNDERSTORM | 104387 | 14634588 | 7.13 |
| DL | DRY | 876830 | 14314077 | 61.26 |
| DL | THUNDERSTORM | 120226 | 14314077 | 8.4 |
| UA | DRY | 409945 | 10732164 | 38.2 |
| UA | THUNDERSTORM | 31045 | 10732164 | 2.89 |
| WN | DRY | 343970 | 20305996 | 16.94 |
| WN | THUNDERSTORM | 47593 | 20305996 | 2.34 |

