# Phases 1-3 deliverable — multi-source round

Everything below is built, verified and frozen (`FROZEN.sha256`, 43 files, all
verify). Nothing here depends on the GPU.

## 1. Sources (Phase 1)

July 2024, 15 airports — the busiest origins in the existing BTS data that have
a usable airport ASOS station — with a complete IATA <-> ICAO <-> USAF/WBAN
mapping. Details in `SOURCES.md`.

| source | content | rows | coverage |
|---|---|---|---|
| BTS On-Time (frozen) | reporting + marketing universes | 13,926,960 / 14,825,707 | 24 months; 634,613 July reporting rows |
| NOAA ISD/ASOS | 15 station files, packed strings, UTC | 17,212 reports -> 11,156 station-hours | >= 741/744 hours per airport; 271 thunderstorm hours |
| BTS T-100 Domestic Segment | all reporting U.S. carriers, July | 38,032 segments | 790,376 departures, 94,367,355 seats, 79,510,743 passengers |

Every file's URL, fetch date, byte size, row count and SHA-256 is in `SOURCES.md`
and `artifacts/data-files.json`; the airport/key artefact is
`artifacts/airports.json` (IATA, ICAO, USAF, WBAN, coordinates, July UTC offset,
DOT airport id, flight and T-100 counts, weather coverage). No panel airport was
dropped: the weakest is LAS at 741/744 hours and SFO at 743/744.

## 2. Raw product and star v5 (Phase 2)

`source/raw-multisource.duckdb` — three sources apart, published packed strings,
no joins: `noaa.observations`, `noaa.stations`, `t100.segments`.

`source/star-v5.duckdb` — bus matrix in `BUS-MATRIX.md`:
`dim_date`, `dim_airport` (974; IATA + ICAO + DOT id + coordinates),
`dim_carrier` (104; DOT id + IATA + name), `dim_weather_station` (15) with
`bridge_airport_weather`, the v4.1 junk/role-playing views, and facts at native
grains: the five flight facts unchanged, `fct_hourly_weather` (11,156 station
hours, UTC and local keys) and `fct_segment_traffic` (38,032 monthly segments).

Parity (`PARITY.md`, gate PASS):
- all five flight facts identical in row counts and measures to star v4.1;
- weather reconciles exactly: 17,212 reports, 11,156 station-hours, 271
  thunderstorm hours;
- T-100 reconciles exactly: 38,032 rows, 790,376 departures, 94,367,355 seats,
  79,510,743 passengers;
- zero unresolved foreign keys across every fact and conformed dimension.

MetricFlow (`star-product/warehouse-v5`): `dbt build` 165/165 pass;
`mf validate-configs` 0 errors, 0 warnings; two saved queries that cross the
source boundary (`origin_weather_on_time`, `carrier_traffic_and_on_time`).

## 3. Questions and gold (Phase 3)

Nine frozen questions, every one requiring at least two sources (Q09 uses all
three). Gold is reference SQL over the canonical sources; the star derivation
agrees on all nine (`SELFCHECK.md`).

| q | sources | skill |
|---|---|---|
| Q01 | flights+weather | origin time alignment (ATL TS vs dry departures) |
| Q02 | flights+weather | key resolution + worst departure gap across the panel |
| Q03 | flights+traffic | delay minutes per 1,000 T-100 seats by carrier |
| Q04 | weather+traffic | station->airport key resolution, precip exposure x departures |
| Q05 | flights+weather | destination time alignment (arrival on-time gap) |
| Q06 | flights+traffic | T-100 vs BTS departures reconciliation |
| Q07 | flights+traffic | gauge leader among the five largest T-100 carriers |
| Q08 | flights+traffic | DEN weather delay per 1,000 T-100 departures |
| Q09 | flights+weather+traffic | three-source storm-hour delay per 1,000 seats |

Answers are not readable from a monthly report: they combine hourly weather
flags, flight outcomes and monthly segment volume at keys that only the conformed
dimensions reconcile.

## 4. Phase 4 readiness

- Scenario products exist: `star_v5` (star + dictionary) and `raw_semantic_v5`
  (raw sources + the v5 dictionary mapped to raw keys; `source/raw-semantic-v5.duckdb`,
  context 11,995 chars).
- Harness: frozen protocol (8 executions, temp state, one FINAL), positional
  grader, endpoint gate, per-cell summary; smoke 6/6 on the POC subset and 9/9
  through a mock on the full set.
- Waiting only for exclusive `qwen-host` access; the current engine belongs to
  another window and will not be touched.
