# Star v5 bus matrix

Star: `dot/round2/source/star-v5.duckdb`, schema `analytics`.
Conformed dimensions are shared; role-playing dimensions are separate views over one
physical dimension.

| dimension | fct_flight_operations | fct_marketing_operations | fct_delay_equivalents | fct_tarmac_incident | fct_hourly_weather | fct_segment_traffic |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| dim_date | ✓ | ✓ | ✓ | ✓ | ✓ (local date) | ✓ (month start) |
| dim_airport (origin role) | ✓ | ✓ | ✓ | ✓ | ✓ (bridged) | ✓ |
| dim_airport (destination role) | ✓ | ✓ | ✓ | | ✓ | ✓ |
| dim_airport (diversion role) | | ✓ | | ✓ | | |
| dim_airport (tarmac role) | | | | ✓ | | |
| dim_carrier | ✓ | ✓ (operating role) | ✓ | | | ✓ |
| dim_marketing_network | | ✓ | ✓ | ✓ | | |
| dim_marketing_component | | ✓ | ✓ | | | |
| dim_time_block (departure / arrival roles) | ✓ | ✓ | ✓ | | | |
| dim_disruption | ✓ | ✓ | ✓ | | | |
| dim_delay_cause | | | ✓ | | | |
| dim_tarmac_type | | | | ✓ | | |
| dim_weather_station | | | | | ✓ | |
| bridge_airport_weather | | | | | ✓ | |

## Grains

| fact | grain | keys | measures |
|---|---|---|---|
| `fct_flight_operations` | scheduled reporting flight | carrier, origin, destination, dep/arr block, disruption, date | scheduled, on-time, cancelled, diverted, delayed, delay minutes, distance |
| `fct_marketing_operations` | scheduled marketed flight | network, operating carrier, airports, blocks, component, date | as above, marketed basis |
| `fct_delay_equivalents` | delayed flight × cause | operation, cause, carrier, airports, date | equivalent flights, attributed minutes |
| `fct_tarmac_incident` | marketed operation with >180 min tarmac | marketing operation, tarmac location, date | longest tarmac minutes |
| `fct_hourly_weather` | weather station × clock hour | station, local date, local hour, UTC date/hour | observations, temperature, wind, visibility, ceiling, precipitation, thunderstorm flag |
| `fct_segment_traffic` | carrier × origin × destination × aircraft × class, month | carrier, airports, month start, aircraft type, service class | departures, seats, passengers, freight, mail, distance, air time |

## Bridges and role-playing

- `dim_weather_station` is bridged to `dim_airport` by `bridge_airport_weather`
  (`station_key` → `airport_key`). Each of the 15 stations maps to exactly one airport,
  but the bridge is modelled as a table so a multi-station airport is a data change, not
  a schema change.
- The weather fact carries both UTC (`date_key`, `hour_utc`) and derived local
  (`local_date_key`, `local_hour`) time, computed from `dim_weather_station.utc_offset_hours`
  (July 2024 civil offsets; Arizona has no DST). Flight facts carry local scheduled date
  and local scheduled block hour, so the join is on local date + local hour, not UTC.
- Airport roles are separate views (`dim_origin_airport`, `dim_destination_airport`,
  `dim_diversion_airport`, `dim_tarmac_airport`) over `dim_airport`, mirroring v4.1.

## Conformed key systems

| member | flights | T-100 | NOAA |
|---|---|---|---|
| airport | IATA `Origin`/`Dest` + DOT `airport_id` | IATA `ORIGIN`/`DEST` + DOT `ORIGIN_AIRPORT_ID` | USAF/WBAN `station_id` + ICAO |
| carrier | BTS `Reporting_Airline` + DOT id | `AIRLINE_ID` (DOT) + `CARRIER` | — |
| time | local scheduled date + block hour | month | UTC timestamp + station-local offset |

`dim_airport` carries `airport_code` (IATA), `icao_code`, `airport_id` (DOT), city,
state and coordinates; `dim_carrier` carries `dot_id`, `iata_code` and names;
`dim_weather_station` carries USAF, WBAN, ICAO, coordinates and the July UTC offset.

## MetricFlow

Project: `dot/round2/star-product/warehouse-v5` (profile `bts_star_v5`, target
`source/star-v5-semantic.duckdb`). `mf validate-configs` reports 0 errors, 0 warnings.
Two saved queries cross the source boundary: `origin_weather_on_time` (flights ×
weather by origin airport and month) and `carrier_traffic_and_on_time` (flights ×
T-100 seats/passengers by carrier and month).
