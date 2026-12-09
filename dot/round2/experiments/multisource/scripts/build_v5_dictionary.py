"""Extend star v5 with the semantic catalogue the analyst-facing context is built from.

Reuses the v4.1 catalogue rows (metrics, join paths, notes) and adds the
multi-source members.  The catalogue is documentation only: no measure value
lives here.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
STAR = ROOT / "source/star-v5.duckdb"
V41 = ROOT / "source/star-v4.1.duckdb"

METRICS = [
    ("weather_hours", "sum(1)",
     "Observed station-hours at an airport's weather station; the denominator for "
     "thunderstorm and precipitation share."),
    ("thunderstorm_hours", "sum(CASE WHEN is_thunderstorm THEN 1 ELSE 0 END)",
     "Station-hours whose observation reports a thunderstorm (MW1/AW1 code 17/29/95/96/97 "
     "or a TS token in the ASOS remarks)."),
    ("precipitation_hours", "sum(CASE WHEN is_precipitation THEN 1 ELSE 0 END)",
     "Station-hours with measurable precipitation (hourly depth of at least 0.2 mm)."),
    ("weather_precip_mm", "sum(precip_mm)", "Hourly liquid precipitation depth in mm."),
    ("mean_temp_c", "avg(temp_c)", "Mean hourly air temperature, degrees Celsius."),
    ("segment_departures", "sum(departures_performed)",
     "T-100 domestic segment departures performed, all reporting U.S. carriers."),
    ("segment_seats", "sum(seats)", "T-100 domestic segment seats offered."),
    ("segment_passengers", "sum(passengers)", "T-100 domestic segment passengers carried."),
    ("segment_distance_miles", "sum(distance_miles)", "T-100 segment aircraft-miles."),
    ("segment_load_factor", "sum(passengers) / sum(seats)",
     "Passengers divided by seats on T-100 domestic segments."),
    ("seats_per_departure", "sum(seats) / sum(departures_performed)",
     "Average aircraft gauge: T-100 seats per departure performed."),
]

JOINS = [
    ("fct_hourly_weather.station_key", "dim_weather_station.station_key", "many-to-one"),
    ("fct_hourly_weather.local_date_key", "dim_date.date_key", "many-to-one"),
    ("bridge_airport_weather.station_key", "dim_weather_station.station_key", "many-to-one"),
    ("bridge_airport_weather.airport_key", "dim_airport.airport_key", "many-to-one"),
    ("fct_segment_traffic.carrier_key", "dim_carrier.carrier_key", "many-to-one carrier"),
    ("fct_segment_traffic.origin_airport_key", "dim_airport.airport_key", "many-to-one origin role"),
    ("fct_segment_traffic.destination_airport_key", "dim_airport.airport_key",
     "many-to-one destination role"),
    ("fct_segment_traffic.date_key", "dim_date.date_key", "many-to-one month start"),
]

GRAINS = [
    ("fct_hourly_weather", "one row per weather station x clock hour; UTC timestamp plus derived "
                           "local date/hour"),
    ("fct_segment_traffic", "one row per carrier x origin x destination x aircraft type x "
                            "service class x month; date_key is the first day of the month"),
]

NOTES = [
    ("local_hour", "fct_hourly_weather",
     "Station-local clock hour derived from the UTC observation and the station offset; join "
     "this and local_date_key to flight dates and scheduled block hours."),
    ("is_thunderstorm", "fct_hourly_weather",
     "TRUE only when a report in that hour carried a thunderstorm; NULL hours have no report."),
    ("utc_offset_hours", "dim_weather_station",
     "July 2024 civil offset from UTC used to derive local time; Arizona does not observe DST."),
    ("station_id", "dim_weather_station",
     "USAF+WBAN natural key (11 digits). The airport bridge is bridge_airport_weather."),
    ("airport_id", "dim_airport",
     "Durable DOT airport id, the conformed key across BTS On-Time and T-100."),
    ("icao_code", "dim_airport", "ICAO code, identical to the NOAA station ICAO for the 15 panel airports."),
    ("month_key", "fct_segment_traffic", "YYYYMM; the fact is monthly, not daily."),
    ("arr_delay_minutes", "fct_flight_operations",
     "Signed ArrDelay: early arrivals are negative. Sums reconcile to the raw BTS field."),
    ("scheduled_flights", "fct_flight_operations",
     "One per scheduled operation; denominator for rates, cancellations included."),
]

TABLES = [
    ("dim_weather_station", "One row per NOAA airport station with USAF/WBAN, ICAO, coordinates and July UTC offset."),
    ("bridge_airport_weather", "Bridge from airport_key to station_key."),
    ("fct_hourly_weather", "Hourly weather at the bridged airport: temperature, wind, visibility, ceiling, precipitation, thunderstorm."),
    ("fct_segment_traffic", "Monthly T-100 domestic segment traffic by carrier, route, aircraft type and service class."),
]


def main() -> None:
    star = duckdb.connect(str(STAR))
    star.execute("ATTACH ? AS v41 (READ_ONLY)", [str(V41)])
    star.execute("CREATE SCHEMA IF NOT EXISTS semantic")
    for table in ("catalog", "column_descriptions", "column_notes", "metric_formulas",
                  "model_grain", "table_descriptions", "validated_joins"):
        star.execute(f"CREATE OR REPLACE TABLE semantic.{table} AS SELECT * FROM v41.semantic.{table}")

    star.executemany("INSERT INTO semantic.metric_formulas VALUES (?,?,?)", METRICS)
    star.executemany("INSERT INTO semantic.validated_joins VALUES (?,?,?)", JOINS)
    star.executemany("INSERT INTO semantic.model_grain VALUES (?,?)", GRAINS)
    star.executemany("INSERT INTO semantic.column_notes VALUES (?,?,?)",
                     [(name, relation, note) for name, relation, note in NOTES])
    star.executemany("INSERT INTO semantic.table_descriptions VALUES (?,?)", TABLES)
    star.execute("""
        INSERT INTO semantic.column_descriptions
        SELECT * FROM (VALUES
          ('analytics.fct_hourly_weather','temp_c','Mean hourly temperature, Celsius.'),
          ('analytics.fct_hourly_weather','precip_mm','Hourly precipitation depth, mm.'),
          ('analytics.fct_hourly_weather','is_thunderstorm','Thunderstorm reported in the hour.'),
          ('analytics.fct_segment_traffic','seats','T-100 seats offered.'),
          ('analytics.fct_segment_traffic','passengers','T-100 passengers carried.'),
          ('analytics.fct_segment_traffic','departures_performed','T-100 departures performed.')
        ) AS t(relation, column_name, description)
    """)
    print({table: star.execute(f"SELECT count(*) FROM semantic.{table}").fetchone()[0]
           for table in ("metric_formulas", "validated_joins", "model_grain", "column_notes",
                         "table_descriptions", "column_descriptions")})
    star.close()


if __name__ == "__main__":
    main()
