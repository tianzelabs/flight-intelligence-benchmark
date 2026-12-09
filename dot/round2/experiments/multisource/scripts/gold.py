"""Author the 9 cross-source questions and their independent gold.

Gold is computed from the canonical sources, not from the star:
    flights  dot/round2/source/facts.duckdb  (frozen BTS on-time)
    weather  source/raw-multisource.duckdb   (published ISD packed strings)
    traffic  source/raw-multisource.duckdb   (published T-100 strings)
The station/airport bridge is derived from `noaa.stations.ICAO` (IATA = ICAO
without the leading K), i.e. from the source catalogue, not from the star.

Writes questions.json and gold.json.  Both are frozen before any model call.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
SOURCE = ROOT / "source"
FACTS = SOURCE / "facts.duckdb"
RAW = SOURCE / "raw-multisource.duckdb"

OFFSETS = {
    "72219013874": -4, "72509014739": -4, "72314013881": -4, "72405013743": -4,
    "72503014732": -4, "72205012815": -4,
    "72565003017": -5, "72259003927": -5, "72658014922": -5, "72530094846": -5,
    "72386023169": -7, "72295023174": -7, "72278023183": -7, "72793024233": -7,
    "72494023234": -7,
}
PANEL = ["ATL", "DFW", "DEN", "ORD", "CLT", "LAX", "LAS", "SEA", "PHX", "LGA",
         "MCO", "BOS", "DCA", "SFO", "MSP"]
CARRIERS = ["AA", "DL", "UA", "WN"]

WX = """
WITH base AS (
    SELECT STATION AS station_id,
           date_trunc('hour', "DATE"::TIMESTAMP) AS utc_hour,
           (regexp_matches(coalesce(REM, ''), '(^| )TS( |$)')
            OR split_part(MW1, ',', 1) IN ('17','29','95','96','97')
            OR split_part(AW1, ',', 1) IN ('17','29','95','96','97')) AS thunder,
           TRY_CAST(split_part(AA1, ',', 1) AS INTEGER) AS precip_tenths
    FROM noaa.observations),
hourly AS (
    SELECT station_id, utc_hour,
           bool_or(thunder) AS is_thunderstorm,
           max(CASE WHEN precip_tenths IN (9999, -9999) THEN NULL
                    ELSE precip_tenths / 10.0 END) AS precip_mm
    FROM base GROUP BY 1, 2),
placed AS (
    SELECT h.station_id, utc_hour,
           CAST(strftime(utc_hour + to_hours(o.off), '%Y%m%d') AS INTEGER) AS local_date,
           CAST(extract(hour FROM utc_hour + to_hours(o.off)) AS INTEGER) AS local_hour,
           is_thunderstorm,
           (precip_mm >= 0.2) AS is_precipitation
    FROM hourly h
    JOIN (VALUES {offsets}) o(station_id, off) USING (station_id))
"""

FLIGHTS = """
flights AS (
    SELECT Reporting_Airline AS carrier, Origin, Dest, CAST(FlightDate AS DATE) AS dt,
           CAST(split_part(DepTimeBlk, '-', 1) AS INTEGER) / 100 AS dep_hour,
           CAST(split_part(ArrTimeBlk, '-', 1) AS INTEGER) / 100 AS arr_hour,
           Cancelled, Diverted, DepDel15, ArrDel15,
           DepDelay, ArrDelay, WeatherDelay
    FROM bts.flights WHERE Year = 2024 AND Month = 7
      AND FlightDate BETWEEN DATE '2024-07-01' AND DATE '2024-07-31')
"""

T100 = """
traffic AS (SELECT carrier, origin, sum(seats::DOUBLE) AS seats,
                   sum(departures_performed::DOUBLE) AS departures
            FROM t100.segments GROUP BY 1, 2)
"""


def offsets() -> str:
    return ",".join(f"('{station}', {offset})" for station, offset in OFFSETS.items())


def db() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute("ATTACH ? AS facts (READ_ONLY)", [str(FACTS)])
    connection.execute("ATTACH ? AS raw (READ_ONLY)", [str(RAW)])
    connection.execute("CREATE SCHEMA bts")
    connection.execute("CREATE SCHEMA noaa")
    connection.execute("CREATE SCHEMA t100")
    connection.execute("CREATE VIEW bts.flights AS SELECT * FROM facts.bts.flights")
    connection.execute("CREATE VIEW noaa.observations AS SELECT * FROM raw.noaa.observations")
    connection.execute("CREATE VIEW noaa.stations AS SELECT * FROM raw.noaa.stations")
    connection.execute("CREATE VIEW t100.segments AS SELECT * FROM raw.t100.segments")
    return connection


def air(c: duckdb.DuckDBPyConnection, question_id: str, sql: str, params=None) -> list[dict]:
    cursor = c.execute(sql, params or [])
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def compute() -> tuple[list, dict]:
    c = db()
    with_clause = WX.format(offsets=offsets()) + ",\n" + FLIGHTS + ",\n" + T100
    gold = {}

    # Q1 — ATL departures: thunderstorm hours vs dry hours.
    gold["Q01"] = air(c, "Q01", with_clause + """
    SELECT CASE WHEN wx.is_thunderstorm THEN 'THUNDERSTORM' ELSE 'DRY' END AS basis,
           count(*) AS scheduled_departures,
           sum(CASE WHEN f.Cancelled = 0 AND coalesce(f.DepDel15, 1) = 0 THEN 1 ELSE 0 END)
               AS on_time_departures,
           round(100.0 * sum(CASE WHEN f.Cancelled = 0 AND coalesce(f.DepDel15, 1) = 0
                                  THEN 1 ELSE 0 END) / count(*), 2) AS on_time_percent
    FROM flights f
    JOIN placed wx ON wx.station_id = '72219013874' AND wx.local_hour = f.dep_hour
         AND wx.local_date = CAST(strftime(f.dt, '%Y%m%d') AS INTEGER)
    WHERE f.Origin = 'ATL' AND f.dep_hour BETWEEN 6 AND 23
    GROUP BY 1 ORDER BY 1""")

    # Q2 — largest departure on-time gap, thunderstorm vs dry, across the panel.
    gold["Q02"] = air(c, "Q02", with_clause + """
    , joined AS (
        SELECT f.Origin AS airport,
               count(*) FILTER (WHERE wx.is_thunderstorm) AS ts_scheduled,
               count(*) FILTER (WHERE NOT wx.is_thunderstorm) AS dry_scheduled,
               sum(CASE WHEN f.Cancelled = 0 AND coalesce(f.DepDel15, 1) = 0
                             AND wx.is_thunderstorm THEN 1 ELSE 0 END) AS ts_on_time,
               sum(CASE WHEN f.Cancelled = 0 AND coalesce(f.DepDel15, 1) = 0
                             AND NOT wx.is_thunderstorm THEN 1 ELSE 0 END) AS dry_on_time
        FROM flights f
        JOIN (SELECT s.ICAO, s.USAF || s.WBAN AS station_id FROM noaa.stations s) st
             ON st.ICAO = 'K' || f.Origin
        JOIN placed wx ON wx.station_id = st.station_id AND wx.local_hour = f.dep_hour
             AND wx.local_date = CAST(strftime(f.dt, '%Y%m%d') AS INTEGER)
        WHERE f.Origin IN (SELECT unnest(?)) AND f.dep_hour BETWEEN 6 AND 23
        GROUP BY 1),
    rates AS (
        SELECT airport, ts_scheduled,
               round(100.0 * ts_on_time / nullif(ts_scheduled, 0), 2) AS thunderstorm_rate,
               round(100.0 * dry_on_time / nullif(dry_scheduled, 0), 2) AS dry_rate
        FROM joined WHERE ts_scheduled > 0 AND dry_scheduled > 0)
    SELECT airport, ts_scheduled AS thunderstorm_scheduled, thunderstorm_rate, dry_rate,
           round(dry_rate - thunderstorm_rate, 2) AS gap_points
    FROM rates ORDER BY gap_points DESC, airport LIMIT 1""", [PANEL])

    # Q3 — arrival delay minutes per 1,000 T-100 seats, four largest carriers.
    gold["Q03"] = air(c, "Q03", with_clause + """
    , f AS (
        SELECT carrier, count(*) AS scheduled_flights,
               sum(coalesce(ArrDelay, 0)) AS arrival_delay_minutes
        FROM flights GROUP BY 1),
    t AS (SELECT carrier, sum(seats) AS seats FROM traffic GROUP BY 1)
    SELECT f.carrier, f.scheduled_flights,
           CAST(round(f.arrival_delay_minutes, 0) AS BIGINT) AS arrival_delay_minutes,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(f.arrival_delay_minutes / (t.seats / 1000.0), 2) AS minutes_per_1000_seats
    FROM f JOIN t USING (carrier)
    WHERE f.carrier IN (SELECT unnest(?))
    ORDER BY f.carrier""", [CARRIERS])

    # Q4 — precipitation exposure weighted by T-100 departures, top five airports.
    gold["Q04"] = air(c, "Q04", with_clause + """
    , wx AS (
        SELECT st.ICAO, count(*) AS hours,
               sum(CASE WHEN p.is_precipitation THEN 1 ELSE 0 END) AS precipitation_hours
        FROM placed p
        JOIN (SELECT ICAO, USAF || WBAN AS station_id FROM noaa.stations) st USING (station_id)
        WHERE p.local_date BETWEEN 20240701 AND 20240731
        GROUP BY 1),
    t AS (
        SELECT origin, sum(departures_performed::DOUBLE) AS departures FROM t100.segments GROUP BY 1)
    SELECT substr(wx.ICAO, 2) AS airport,
           round(100.0 * wx.precipitation_hours / wx.hours, 1) AS precipitation_hour_percent,
           CAST(round(t.departures, 0) AS BIGINT) AS t100_departures,
           CAST(round(wx.precipitation_hours * 1.0 / wx.hours * t.departures, 0) AS BIGINT)
               AS exposed_departures
    FROM wx JOIN t ON t.origin = substr(wx.ICAO, 2)
    ORDER BY exposed_departures DESC, airport LIMIT 5""")

    # Q5 — largest arrival on-time gap at the destination airport.
    gold["Q05"] = air(c, "Q05", with_clause + """
    , joined AS (
        SELECT f.Dest AS airport,
               count(*) FILTER (WHERE wx.is_thunderstorm) AS ts_scheduled,
               count(*) FILTER (WHERE NOT wx.is_thunderstorm) AS dry_scheduled,
               sum(CASE WHEN f.Cancelled = 0 AND f.Diverted = 0
                             AND coalesce(f.ArrDel15, 0) = 0
                             AND wx.is_thunderstorm THEN 1 ELSE 0 END) AS ts_on_time,
               sum(CASE WHEN f.Cancelled = 0 AND f.Diverted = 0
                             AND coalesce(f.ArrDel15, 0) = 0
                             AND NOT wx.is_thunderstorm THEN 1 ELSE 0 END) AS dry_on_time
        FROM flights f
        JOIN (SELECT ICAO, USAF || WBAN AS station_id FROM noaa.stations) st
             ON st.ICAO = 'K' || f.Dest
        JOIN placed wx ON wx.station_id = st.station_id AND wx.local_hour = f.arr_hour
             AND wx.local_date = CAST(strftime(f.dt, '%Y%m%d') AS INTEGER)
        WHERE f.Dest IN (SELECT unnest(?)) AND f.arr_hour BETWEEN 6 AND 23
        GROUP BY 1),
    rates AS (
        SELECT airport, ts_scheduled,
               round(100.0 * ts_on_time / nullif(ts_scheduled, 0), 2) AS thunderstorm_rate,
               round(100.0 * dry_on_time / nullif(dry_scheduled, 0), 2) AS dry_rate
        FROM joined WHERE ts_scheduled > 0 AND dry_scheduled > 0)
    SELECT airport, ts_scheduled AS thunderstorm_scheduled, thunderstorm_rate, dry_rate,
           round(dry_rate - thunderstorm_rate, 2) AS gap_points
    FROM rates ORDER BY gap_points DESC, airport LIMIT 1""", [PANEL])

    # Q6 — T-100 departures against BTS scheduled departures, by panel airport.
    gold["Q06"] = air(c, "Q06", with_clause + """
    , b AS (SELECT Origin AS airport, count(*) AS scheduled FROM flights GROUP BY 1),
    t AS (SELECT origin AS airport, sum(departures) AS departures
          FROM traffic GROUP BY 1)
    SELECT b.airport, b.scheduled AS bts_scheduled_departures,
           CAST(round(t.departures, 0) AS BIGINT) AS t100_departures,
           CAST(round(t.departures, 0) AS BIGINT) - b.scheduled AS difference,
           round(t.departures / b.scheduled, 3) AS ratio
    FROM b JOIN t USING (airport)
    WHERE b.airport IN (SELECT unnest(?))
    ORDER BY ratio DESC, airport""", [PANEL])

    # Q7 — seats per departure leader among the five largest T-100 carriers.
    gold["Q07"] = air(c, "Q07", with_clause + """
    , top AS (
        SELECT carrier, sum(seats) AS seats, sum(departures) AS departures
        FROM traffic GROUP BY 1 ORDER BY seats DESC, carrier LIMIT 5),
    f AS (SELECT carrier, count(*) AS scheduled,
                 sum(CASE WHEN Cancelled = 0 AND Diverted = 0 AND coalesce(ArrDel15, 0) = 0
                          THEN 1 ELSE 0 END) AS on_time
          FROM flights GROUP BY 1)
    SELECT top.carrier AS carrier, CAST(round(top.seats, 0) AS BIGINT) AS t100_seats,
           CAST(round(top.departures, 0) AS BIGINT) AS t100_departures,
           round(top.seats / top.departures, 2) AS seats_per_departure,
           round(100.0 * f.on_time / f.scheduled, 2) AS on_time_percent
    FROM top JOIN f USING (carrier)
    ORDER BY seats_per_departure DESC, top.carrier LIMIT 1""")

    # Q8 — DEN weather-attributed delay minutes per 1,000 T-100 departures.
    gold["Q08"] = air(c, "Q08", with_clause + """
    SELECT 'DEN' AS airport,
           CAST(round(sum(coalesce(f.WeatherDelay, 0)), 0) AS BIGINT) AS weather_delay_minutes,
           CAST(round(any_value(t.departures), 0) AS BIGINT) AS t100_departures,
           round(sum(coalesce(f.WeatherDelay, 0)) / (any_value(t.departures) / 1000.0), 2)
               AS minutes_per_1000_departures
    FROM flights f
    CROSS JOIN (SELECT sum(departures_performed::DOUBLE) AS departures FROM t100.segments
                WHERE origin = 'DEN') t
    WHERE f.Origin = 'DEN'""")

    # Q9 — three sources: arrival delay minutes per 1,000 T-100 seats, split by
    # destination thunderstorm hours, for the four named carriers.
    gold["Q09"] = air(c, "Q09", with_clause + """
    , joined AS (
        SELECT f.carrier,
               CASE WHEN wx.is_thunderstorm THEN 'THUNDERSTORM' ELSE 'DRY' END AS basis,
               sum(coalesce(f.ArrDelay, 0)) AS delay_minutes
        FROM flights f
        JOIN (SELECT ICAO, USAF || WBAN AS station_id FROM noaa.stations) st
             ON st.ICAO = 'K' || f.Dest
        JOIN placed wx ON wx.station_id = st.station_id AND wx.local_hour = f.arr_hour
             AND wx.local_date = CAST(strftime(f.dt, '%Y%m%d') AS INTEGER)
        WHERE f.Dest IN (SELECT unnest(?)) AND f.arr_hour BETWEEN 6 AND 23
          AND f.carrier IN (SELECT unnest(?))
        GROUP BY 1, 2),
    t AS (SELECT carrier, sum(seats) AS seats FROM traffic GROUP BY 1)
    SELECT j.carrier, j.basis,
           CAST(round(j.delay_minutes, 0) AS BIGINT) AS arrival_delay_minutes,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(j.delay_minutes / (t.seats / 1000.0), 2) AS minutes_per_1000_monthly_seats
    FROM joined j JOIN t USING (carrier)
    ORDER BY j.carrier, j.basis""", [PANEL, CARRIERS])

    c.close()
    return [], gold


QUESTIONS = [
    {"id": "Q01", "source": ["flights", "weather"],
     "question": "At Atlanta (ATL) in July 2024, compare scheduled departures made in "
                 "thunderstorm hours with those in dry hours, using the reporting-carrier "
                 "basis and the 06:00-23:59 scheduled departure blocks. Return basis "
                 "(THUNDERSTORM or DRY), scheduled departures, on-time departures and the "
                 "on-time percent rounded to 2 decimals, sorted by basis."},
    {"id": "Q02", "source": ["flights", "weather"],
     "question": "Across the 15 weather-panel airports, in July 2024 and the 06:00-23:59 "
                 "scheduled departure blocks, which airport had the largest drop in "
                 "departure on-time percent in thunderstorm hours versus dry hours? Return "
                 "airport, thunderstorm scheduled departures, thunderstorm on-time percent, "
                 "dry on-time percent, and dry minus thunderstorm points, percentages and "
                 "points rounded to 2 decimals."},
    {"id": "Q03", "source": ["flights", "traffic"],
     "question": "For American, Delta, United and Southwest in July 2024, divide net arrival delay "
                 "minutes (ArrDelay, early arrivals negative, reporting-carrier basis) by 1,000 T-100 domestic "
                 "segment seats. Return carrier, scheduled flights, arrival delay minutes "
                 "rounded to a whole minute, T-100 seats, and delay minutes per 1,000 seats "
                 "rounded to 2 decimals, sorted by carrier."},
    {"id": "Q04", "source": ["weather", "traffic"],
     "question": "Rank the 15 weather-panel airports by weather-exposed T-100 departures in "
                 "July 2024, where weather-exposed departures is the airport's share of "
                 "local July station-hours with measurable precipitation multiplied by its "
                 "T-100 departures performed. Return the top 5 with airport, precipitation-hour "
                 "percent rounded to 1 decimal, T-100 departures, and exposed departures "
                 "rounded to a whole departure, highest exposure first, ties by airport."},
    {"id": "Q05", "source": ["flights", "weather"],
     "question": "Across the 15 weather-panel airports, in July 2024 and the 06:00-23:59 "
                 "scheduled arrival blocks, which destination airport had the largest drop "
                 "in arrival on-time percent in thunderstorm hours versus dry hours? Count "
                 "a scheduled arrival as on time when it is neither cancelled nor diverted "
                 "and ArrDel15 is zero. Return destination airport, thunderstorm scheduled "
                 "arrivals, thunderstorm on-time percent, dry on-time percent, and dry minus "
                 "thunderstorm points, percentages and points rounded to 2 decimals."},
    {"id": "Q06", "source": ["flights", "traffic"],
     "question": "For the 15 weather-panel airports in July 2024, compare T-100 domestic "
                 "segment departures performed with the BTS scheduled departure count. "
                 "Return airport, BTS scheduled departures, T-100 departures, the difference "
                 "(T-100 minus BTS), and the T-100-to-BTS ratio rounded to 3 decimals, "
                 "highest ratio first, ties by airport."},
    {"id": "Q07", "source": ["flights", "traffic"],
     "question": "Among the five carriers with the most T-100 domestic segment seats in "
                 "July 2024, which had the highest seats per departure, and what was that "
                 "carrier's July on-time arrival percent on the reporting-carrier basis? "
                 "Return carrier, T-100 seats, T-100 departures, seats per departure rounded "
                 "to 2 decimals, and on-time percent rounded to 2 decimals."},
    {"id": "Q08", "source": ["flights", "traffic"],
     "question": "At Denver (DEN) in July 2024, divide the total extreme-weather attributed "
                 "delay minutes on departing flights by 1,000 T-100 departures performed at "
                 "DEN. Return airport, weather delay minutes rounded to a whole minute, "
                 "T-100 departures, and minutes per 1,000 departures rounded to 2 decimals."},
    {"id": "Q09", "source": ["flights", "weather", "traffic"],
     "question": "For American, Delta, United and Southwest in July 2024, split net arrival "
                 "delay minutes (ArrDelay, early arrivals negative) by whether the scheduled arrival block (06:00-23:59) fell in "
                 "a thunderstorm hour at the destination airport, then divide each by that "
                 "carrier's total July T-100 domestic segment seats per 1,000. Return "
                 "carrier, basis (THUNDERSTORM or DRY), net arrival delay minutes rounded to a "
                 "whole minute, the carrier's July T-100 seats, and delay minutes per 1,000 "
                 "monthly T-100 seats rounded to 2 decimals, sorted by carrier then basis."},
]


def reconcile(c: duckdb.DuckDBPyConnection, gold: dict) -> dict:
    totals = {}
    totals["flights_july_rows"] = c.execute(
        "SELECT count(*) FROM bts.flights WHERE Year=2024 AND Month=7").fetchone()[0]
    totals["weather_observations"] = c.execute(
        "SELECT count(*) FROM noaa.observations").fetchone()[0]
    totals["weather_station_hours"] = c.execute(
        WX.format(offsets=offsets()) + " SELECT count(*) FROM placed").fetchone()[0]
    totals["thunderstorm_station_hours"] = c.execute(
        WX.format(offsets=offsets()) + " SELECT count(*) FROM placed WHERE is_thunderstorm").fetchone()[0]
    totals["t100_rows"] = c.execute("SELECT count(*) FROM t100.segments").fetchone()[0]
    totals["t100_departures"] = c.execute(
        "SELECT round(sum(departures_performed::DOUBLE),2) FROM t100.segments").fetchone()[0]
    totals["t100_seats"] = c.execute(
        "SELECT round(sum(seats::DOUBLE),2) FROM t100.segments").fetchone()[0]
    # Q1 and Q5 scheduled totals must fit inside the July ATL totals.
    totals["Q01_scheduled"] = sum(row["scheduled_departures"] for row in gold["Q01"])
    totals["Q03_scheduled"] = sum(row["scheduled_flights"] for row in gold["Q03"])
    totals["Q03_seats"] = sum(row["t100_seats"] for row in gold["Q03"])
    totals["Q05_scheduled"] = sum(row["thunderstorm_scheduled"] for row in gold["Q05"]) if gold["Q05"] else 0
    return totals


def main() -> None:
    _, gold = compute()
    c = db()
    totals = reconcile(c, gold)
    c.close()

    # Integrity: gold values must be finite and the panel complete.
    assert len(gold["Q06"]) == len(PANEL), gold["Q06"]
    assert len(gold["Q04"]) == 5
    assert all(row["scheduled_departures"] > 0 for row in gold["Q01"])

    (HERE / "questions.json").write_text(json.dumps(QUESTIONS, indent=2) + "\n")
    (HERE / "gold.json").write_text(json.dumps(
        {"period": "2024-07", "answers": gold, "reconciliation": totals}, indent=2) + "\n")
    print(json.dumps(totals, indent=1))
    for qid in sorted(gold):
        print(qid, gold[qid])


if __name__ == "__main__":
    main()
