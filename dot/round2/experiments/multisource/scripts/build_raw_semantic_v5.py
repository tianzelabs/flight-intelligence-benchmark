"""Build the raw-semantic v5 layer: the v5 dictionary mapped to raw keys.

Physical layer stays the three raw sources.  This database carries only the
semantic knowledge an analyst gets from the dictionary: metric formulas written
over raw columns, the documented join recipes, the station<->airport bridge with
the July offset, and the carrier code/name/DOT bridge.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
TARGET = ROOT / "source/raw-semantic-v5.duckdb"

METRICS = [
    ("scheduled_flights", "sum(1)",
     "One per scheduled flight row; denominator for rates (cancellations included)."),
    ("arr_on_time_flights",
     "sum(CASE WHEN Cancelled = 0 AND Diverted = 0 AND coalesce(ArrDel15, 1) = 0 THEN 1 ELSE 0 END)",
     "Operated, non-diverted arrivals under 15 minutes late."),
    ("dep_on_time_flights",
     "sum(CASE WHEN Cancelled = 0 AND coalesce(DepDel15, 1) = 0 THEN 1 ELSE 0 END)",
     "Non-cancelled departures under 15 minutes late."),
    ("arr_delayed_flights",
     "sum(CASE WHEN Cancelled = 0 AND Diverted = 0 AND coalesce(ArrDel15, 0) = 1 THEN 1 ELSE 0 END)",
     "Operated, non-diverted arrivals at least 15 minutes late."),
    ("cancelled_flights", "sum(Cancelled)", "Scheduled rows flagged cancelled."),
    ("diverted_flights", "sum(Diverted)", "Scheduled rows flagged diverted."),
    ("arr_delay_minutes", "sum(ArrDelay)",
     "Signed ArrDelay; early arrivals are negative."),
    ("weather_delay_minutes", "sum(coalesce(WeatherDelay, 0))",
     "Extreme-weather attributed delay minutes."),
    ("distance_miles", "sum(Distance)", "Scheduled distance in miles."),
    ("weather_hours",
     "sum(1) over observations grouped to one row per STATION and UTC hour",
     "Observed station-hours; aggregate the raw reports first."),
    ("thunderstorm_hours",
     "sum(CASE WHEN thunderstorm THEN 1 ELSE 0 END) per station-hour",
     "Station-hours with a thunderstorm; see the parsing note."),
    ("precipitation_hours",
     "sum(CASE WHEN precip_mm >= 0.2 THEN 1 ELSE 0 END) per station-hour",
     "Station-hours with measurable precipitation."),
    ("mean_temp_c", "avg(TMP/10) over valid reports", "Mean hourly temperature, Celsius."),
    ("segment_departures", "sum(DEPARTURES_PERFORMED)",
     "T-100 departures performed; monthly grain."),
    ("segment_seats", "sum(SEATS)", "T-100 seats offered; monthly grain."),
    ("segment_passengers", "sum(PASSENGERS)", "T-100 passengers carried."),
    ("seats_per_departure", "sum(SEATS) / sum(DEPARTURES_PERFORMED)",
     "Average aircraft gauge on T-100 segments."),
    ("segment_load_factor", "sum(PASSENGERS) / sum(SEATS)",
     "T-100 passengers divided by seats."),
]

JOINS = [
    ("bts.flights.Origin", "t100.segments.origin", "many-to-many IATA"),
    ("bts.flights.Dest", "t100.segments.dest", "many-to-many IATA"),
    ("bts.flights.Reporting_Airline", "t100.segments.carrier", "many-to-many two-letter code"),
    ("bts.flights.Reporting_Airline", "semantic.carrier_bridge.carrier_code", "many-to-one"),
    ("t100.segments.AIRLINE_ID", "semantic.carrier_bridge.dot_id", "many-to-one"),
    ("noaa.observations.STATION", "semantic.station_bridge.station_id", "many-to-one"),
    ("noaa.stations.USAF || noaa.stations.WBAN", "semantic.station_bridge.station_id", "many-to-one"),
    ("semantic.station_bridge.iata", "bts.flights.Origin", "one-to-many"),
]

GRAINS = [
    ("bts.flights", "one row per scheduled reporting flight"),
    ("noaa.observations", "one row per report; several reports share a clock hour"),
    ("t100.segments", "one row per carrier x origin x destination x aircraft x class x month"),
]

NOTES = [
    ("DATE", "noaa.observations",
     "UTC; local = DATE + station_bridge.utc_offset_hours (July; AZ no DST)."),
    ("TMP/DEW", "noaa.observations", "Tenths of Celsius: split_part(x, ',', 1) / 10.0; 9999 missing."),
    ("WND", "noaa.observations", "direction,quality,type,speed(m/s),quality; 9999 missing."),
    ("VIS", "noaa.observations", "Metres in group 1; 999999 missing."),
    ("CIG", "noaa.observations", "Metres in group 1; 99999 missing."),
    ("AA1", "noaa.observations", "Tenths of mm in group 1; 99 missing; >= 2 means 0.2 mm."),
    ("MW1/AW1/REM", "noaa.observations",
     "Thunderstorm when code 17/29/95/96/97 or REM has a TS token."),
    ("DepTimeBlk", "bts.flights",
     "Local 'HHMM-HHMM'; hour = split_part(x, '-', 1)::INTEGER / 100; 0001-0559 is hour 0."),
    ("ArrTimeBlk", "bts.flights", "Arrival block, parsed like DepTimeBlk."),
    ("ArrDel15", "bts.flights", "1 = at least 15 min late; NULL on cancelled/diverted rows."),
    ("FlightDate", "bts.flights", "Local scheduled date."),
    ("CARRIER_NAME", "t100.segments", "Legal name; join by code or DOT id."),
    ("AIRLINE_ID", "t100.segments", "DOT carrier id (durable)."),
    ("MONTH", "t100.segments", "July 2024 = 7."),
]

TABLES = [
    ("bts.flights", "BTS On-Time reporting universe, July 2024 rows are Year=2024 AND Month=7."),
    ("bts.marketing_flights", "BTS On-Time marketing universe."),
    ("noaa.observations", "ISD/ASOS hourly reports for 15 airport stations, packed strings, UTC."),
    ("noaa.stations", "ISD station catalogue rows (USAF, WBAN, ICAO, name, coordinates)."),
    ("t100.segments", "BTS T-100 domestic segment, all reporting U.S. carriers, July 2024."),
]


def main() -> None:
    TARGET.unlink(missing_ok=True)
    c = duckdb.connect(str(TARGET))
    c.execute("CREATE SCHEMA semantic")
    c.execute("CREATE TABLE semantic.metric_formulas(metric VARCHAR, formula VARCHAR, description VARCHAR)")
    c.executemany("INSERT INTO semantic.metric_formulas VALUES (?,?,?)", METRICS)
    c.execute("CREATE TABLE semantic.validated_joins(fact_key VARCHAR, dimension_key VARCHAR, cardinality VARCHAR)")
    c.executemany("INSERT INTO semantic.validated_joins VALUES (?,?,?)", JOINS)
    c.execute("CREATE TABLE semantic.model_grain(model VARCHAR, grain VARCHAR)")
    c.executemany("INSERT INTO semantic.model_grain VALUES (?,?)", GRAINS)
    c.execute("CREATE TABLE semantic.column_notes(relation VARCHAR, column_name VARCHAR, note VARCHAR)")
    c.executemany("INSERT INTO semantic.column_notes VALUES (?,?,?)",
                  [(relation, column, note) for column, relation, note in NOTES])
    c.execute("CREATE TABLE semantic.table_descriptions(relation VARCHAR, description VARCHAR)")
    c.executemany("INSERT INTO semantic.table_descriptions VALUES (?,?)", TABLES)

    c.execute("ATTACH ? AS raw (READ_ONLY)", [str(ROOT / "source/raw-multisource.duckdb")])
    c.execute("""
        CREATE TABLE semantic.station_bridge AS
        SELECT USAF || WBAN AS station_id, substr(ICAO, 2) AS iata, ICAO AS icao
        FROM raw.noaa.stations""")
    c.execute("ALTER TABLE semantic.station_bridge ADD COLUMN utc_offset_hours INTEGER")
    offsets = {
        "72219013874": -4, "72509014739": -4, "72314013881": -4, "72405013743": -4,
        "72503014732": -4, "72205012815": -4, "72565003017": -5, "72259003927": -5,
        "72658014922": -5, "72530094846": -5, "72386023169": -7, "72295023174": -7,
        "72278023183": -7, "72793024233": -7, "72494023234": -7,
    }
    for station, offset in offsets.items():
        c.execute("UPDATE semantic.station_bridge SET utc_offset_hours = ? WHERE station_id = ?",
                  [offset, station])
    c.execute("""
        CREATE TABLE semantic.carrier_bridge AS
        SELECT DISTINCT CARRIER AS carrier_code, AIRLINE_ID::INTEGER AS dot_id,
               UNIQUE_CARRIER_NAME AS legal_name
        FROM raw.t100.segments
        WHERE CARRIER IN ('AA','DL','UA','WN','AS','B6','F9','G4','NK','OO','MQ','YX')""")
    print({table: c.execute(f"SELECT count(*) FROM semantic.{table}").fetchone()[0]
           for table in ("metric_formulas", "validated_joins", "station_bridge", "carrier_bridge")})
    c.close()


if __name__ == "__main__":
    main()
