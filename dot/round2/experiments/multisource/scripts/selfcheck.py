"""Self-check: every gold answer must be computable from the star v5 exactly.

Recomputes the 9 frozen answers from `source/star-v5.duckdb` with star joins and
compares them to `gold.json`.  Both derivations are recorded: the reference SQL
lives in scripts/gold.py, the star SQL is stored in SELFCHECK.json alongside the
results.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
STAR = ROOT / "source/star-v5.duckdb"
PANEL_SQL = "('ATL','DFW','DEN','ORD','CLT','LAX','LAS','SEA','PHX','LGA','MCO','BOS','DCA','SFO','MSP')"
CARRIER_SQL = "('AA','DL','UA','WN')"

BLOCK = """
WITH f AS (
    SELECT fo.*, a.airport_code AS origin_code, b.departure_block_hour, b.departure_is_overnight
    FROM analytics.fct_flight_operations fo
    JOIN analytics.dim_scheduled_departure_block b
      ON b.scheduled_departure_block_key = fo.scheduled_departure_block_key
    JOIN analytics.dim_airport a ON a.airport_key = fo.origin_airport_key
    WHERE fo.date_key BETWEEN 20240701 AND 20240731),
origin_wx AS (
    SELECT f.*, w.is_thunderstorm
    FROM f JOIN analytics.bridge_airport_weather br ON br.airport_key = f.origin_airport_key
    JOIN analytics.fct_hourly_weather w ON w.station_key = br.station_key
      AND w.local_date_key = f.date_key AND w.local_hour = f.departure_block_hour)
"""

ARRL = """
WITH f AS (
    SELECT fo.*, a.airport_code AS dest_code, b.departure_block_hour, ab.arrival_block_hour,
           ab.arrival_is_overnight
    FROM analytics.fct_flight_operations fo
    JOIN analytics.dim_scheduled_departure_block b
      ON b.scheduled_departure_block_key = fo.scheduled_departure_block_key
    JOIN analytics.dim_scheduled_arrival_block ab
      ON ab.scheduled_arrival_block_key = fo.scheduled_arrival_block_key
    JOIN analytics.dim_airport a ON a.airport_key = fo.destination_airport_key
    WHERE fo.date_key BETWEEN 20240701 AND 20240731),
dest_wx AS (
    SELECT f.*, w.is_thunderstorm
    FROM f JOIN analytics.bridge_airport_weather br ON br.airport_key = f.destination_airport_key
    JOIN analytics.fct_hourly_weather w ON w.station_key = br.station_key
      AND w.local_date_key = f.date_key AND w.local_hour = f.arrival_block_hour)
"""

TRAFFIC = """
t AS (SELECT c.carrier_code AS carrier, o.airport_code AS origin,
             sum(s.seats) AS seats, sum(s.departures_performed) AS departures
      FROM analytics.fct_segment_traffic s
      JOIN analytics.dim_carrier c ON c.carrier_key = s.carrier_key
      JOIN analytics.dim_airport o ON o.airport_key = s.origin_airport_key
      GROUP BY 1, 2)
"""


def main() -> None:
    gold = json.loads((HERE / "gold.json").read_text())["answers"]
    star = duckdb.connect(str(STAR), read_only=True)
    sqls = {}
    got = {}

    sqls["Q01"] = BLOCK + f"""
    SELECT CASE WHEN is_thunderstorm THEN 'THUNDERSTORM' ELSE 'DRY' END AS basis,
           sum(scheduled_flights) AS scheduled_departures,
           sum(dep_on_time) AS on_time_departures,
           round(100.0 * sum(dep_on_time) / sum(scheduled_flights), 2) AS on_time_percent
    FROM origin_wx WHERE origin_code = 'ATL' AND departure_block_hour BETWEEN 6 AND 23
    GROUP BY 1 ORDER BY 1"""
    sqls["Q02"] = BLOCK + f"""
    , rates AS (
        SELECT origin_code AS airport,
               sum(CASE WHEN is_thunderstorm THEN scheduled_flights ELSE 0 END) AS ts_scheduled,
               round(100.0 * sum(CASE WHEN is_thunderstorm THEN dep_on_time ELSE 0 END)
                     / nullif(sum(CASE WHEN is_thunderstorm THEN scheduled_flights ELSE 0 END), 0), 2)
                   AS thunderstorm_rate,
               round(100.0 * sum(CASE WHEN NOT is_thunderstorm THEN dep_on_time ELSE 0 END)
                     / nullif(sum(CASE WHEN NOT is_thunderstorm THEN scheduled_flights ELSE 0 END), 0), 2)
                   AS dry_rate
        FROM origin_wx
        WHERE origin_code IN {PANEL_SQL} AND departure_block_hour BETWEEN 6 AND 23
            GROUP BY 1)
    SELECT airport, ts_scheduled AS thunderstorm_scheduled, thunderstorm_rate, dry_rate,
           round(dry_rate - thunderstorm_rate, 2) AS gap_points
    FROM rates WHERE ts_scheduled > 0 ORDER BY gap_points DESC, airport LIMIT 1"""
    sqls["Q03"] = f"""
    WITH f AS (SELECT c.carrier_code AS carrier, sum(fo.scheduled_flights) AS scheduled_flights,
                      sum(coalesce(fo.arr_delay_minutes, 0)) AS arrival_delay_minutes
               FROM analytics.fct_flight_operations fo
               JOIN analytics.dim_carrier c ON c.carrier_key = fo.carrier_key
               WHERE fo.date_key BETWEEN 20240701 AND 20240731
               GROUP BY 1),
    t AS (SELECT c.carrier_code AS carrier, sum(s.seats) AS seats
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_carrier c ON c.carrier_key = s.carrier_key GROUP BY 1)
    SELECT f.carrier, f.scheduled_flights,
           CAST(round(f.arrival_delay_minutes, 0) AS BIGINT) AS arrival_delay_minutes,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(f.arrival_delay_minutes / (t.seats / 1000.0), 2) AS minutes_per_1000_seats
    FROM f JOIN t USING (carrier) WHERE f.carrier IN {CARRIER_SQL} ORDER BY f.carrier"""
    sqls["Q04"] = f"""
    WITH wx AS (SELECT a.airport_code AS airport, count(*) AS hours,
                       sum(CASE WHEN w.is_precipitation THEN 1 ELSE 0 END) AS precipitation_hours
                FROM analytics.fct_hourly_weather w
                JOIN analytics.bridge_airport_weather br ON br.station_key = w.station_key
                JOIN analytics.dim_airport a ON a.airport_key = br.airport_key
                WHERE w.local_date_key BETWEEN 20240701 AND 20240731
                GROUP BY 1),
    t AS (SELECT a.airport_code AS airport, sum(s.departures_performed) AS departures
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_airport a ON a.airport_key = s.origin_airport_key GROUP BY 1)
    SELECT wx.airport,
           round(100.0 * wx.precipitation_hours / wx.hours, 1) AS precipitation_hour_percent,
           CAST(round(t.departures, 0) AS BIGINT) AS t100_departures,
           CAST(round(wx.precipitation_hours * 1.0 / wx.hours * t.departures, 0) AS BIGINT)
               AS exposed_departures
    FROM wx JOIN t USING (airport)
    ORDER BY exposed_departures DESC, airport LIMIT 5"""
    sqls["Q05"] = ARRL + f"""
    , rates AS (
        SELECT dest_code AS airport,
               sum(CASE WHEN is_thunderstorm THEN scheduled_flights ELSE 0 END) AS ts_scheduled,
               round(100.0 * sum(CASE WHEN is_thunderstorm THEN arr_on_time ELSE 0 END)
                     / nullif(sum(CASE WHEN is_thunderstorm THEN scheduled_flights ELSE 0 END), 0), 2)
                   AS thunderstorm_rate,
               round(100.0 * sum(CASE WHEN NOT is_thunderstorm THEN arr_on_time ELSE 0 END)
                     / nullif(sum(CASE WHEN NOT is_thunderstorm THEN scheduled_flights ELSE 0 END), 0), 2)
                   AS dry_rate
        FROM dest_wx
        WHERE dest_code IN {PANEL_SQL} AND arrival_block_hour BETWEEN 6 AND 23
        GROUP BY 1)
    SELECT airport, ts_scheduled AS thunderstorm_scheduled, thunderstorm_rate, dry_rate,
           round(dry_rate - thunderstorm_rate, 2) AS gap_points
    FROM rates WHERE ts_scheduled > 0 ORDER BY gap_points DESC, airport LIMIT 1"""
    sqls["Q06"] = f"""
    WITH b AS (SELECT a.airport_code AS airport, sum(fo.scheduled_flights) AS scheduled
               FROM analytics.fct_flight_operations fo
               JOIN analytics.dim_airport a ON a.airport_key = fo.origin_airport_key
               WHERE fo.date_key BETWEEN 20240701 AND 20240731 GROUP BY 1),
    t AS (SELECT a.airport_code AS airport, sum(s.departures_performed) AS departures
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_airport a ON a.airport_key = s.origin_airport_key GROUP BY 1)
    SELECT b.airport, b.scheduled AS bts_scheduled_departures,
           CAST(round(t.departures, 0) AS BIGINT) AS t100_departures,
           CAST(round(t.departures, 0) AS BIGINT) - b.scheduled AS difference,
           round(t.departures / b.scheduled, 3) AS ratio
    FROM b JOIN t USING (airport)
    WHERE b.airport IN {PANEL_SQL} ORDER BY ratio DESC, airport"""
    sqls["Q07"] = f"""
    WITH top AS (SELECT c.carrier_code AS carrier, sum(s.seats) AS seats,
                        sum(s.departures_performed) AS departures
                 FROM analytics.fct_segment_traffic s
                 JOIN analytics.dim_carrier c ON c.carrier_key = s.carrier_key
                 GROUP BY 1 ORDER BY seats DESC, carrier LIMIT 5),
    f AS (SELECT c.carrier_code AS carrier, sum(fo.scheduled_flights) AS scheduled,
                 sum(fo.arr_on_time) AS on_time
          FROM analytics.fct_flight_operations fo
          JOIN analytics.dim_carrier c ON c.carrier_key = fo.carrier_key
          WHERE fo.date_key BETWEEN 20240701 AND 20240731 GROUP BY 1)
    SELECT top.carrier, CAST(round(top.seats, 0) AS BIGINT) AS t100_seats,
           CAST(round(top.departures, 0) AS BIGINT) AS t100_departures,
           round(top.seats / top.departures, 2) AS seats_per_departure,
           round(100.0 * f.on_time / f.scheduled, 2) AS on_time_percent
    FROM top JOIN f USING (carrier)
    ORDER BY seats_per_departure DESC, top.carrier LIMIT 1"""
    sqls["Q08"] = """
    WITH f AS (SELECT sum(fo.weather_delay_minutes) AS minutes
               FROM analytics.fct_flight_operations fo
               JOIN analytics.dim_airport a ON a.airport_key = fo.origin_airport_key
               WHERE a.airport_code = 'DEN' AND fo.date_key BETWEEN 20240701 AND 20240731),
    t AS (SELECT sum(s.departures_performed) AS departures
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_airport a ON a.airport_key = s.origin_airport_key
          WHERE a.airport_code = 'DEN')
    SELECT 'DEN' AS airport, CAST(round(f.minutes, 0) AS BIGINT) AS weather_delay_minutes,
           CAST(round(t.departures, 0) AS BIGINT) AS t100_departures,
           round(f.minutes / (t.departures / 1000.0), 2) AS minutes_per_1000_departures
    FROM f CROSS JOIN t"""
    sqls["Q09"] = ARRL + f"""
    , agg AS (
        SELECT c.carrier_code AS carrier,
               CASE WHEN is_thunderstorm THEN 'THUNDERSTORM' ELSE 'DRY' END AS basis,
               sum(coalesce(arr_delay_minutes, 0)) AS delay_minutes
        FROM dest_wx
        JOIN analytics.dim_carrier c ON c.carrier_key = dest_wx.carrier_key
        WHERE dest_code IN {PANEL_SQL} AND arrival_block_hour BETWEEN 6 AND 23
          AND c.carrier_code IN {CARRIER_SQL}
        GROUP BY 1, 2),
    t AS (SELECT c.carrier_code AS carrier, sum(s.seats) AS seats
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_carrier c ON c.carrier_key = s.carrier_key GROUP BY 1)
    SELECT agg.carrier, agg.basis,
           CAST(round(agg.delay_minutes, 0) AS BIGINT) AS arrival_delay_minutes,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(agg.delay_minutes / (t.seats / 1000.0), 2) AS minutes_per_1000_monthly_seats
    FROM agg JOIN t USING (carrier) ORDER BY agg.carrier, agg.basis"""

    comparisons = {}
    for qid, sql in sqls.items():
        cursor = star.execute(sql)
        columns = [item[0] for item in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        got[qid] = rows
        expected = gold[qid]
        ok = len(rows) == len(expected)
        detail = []
        if ok:
            for got_row, want_row in zip(rows, expected):
                for key, want in want_row.items():
                    have = got_row.get(key)
                    if isinstance(want, (int, float)) and isinstance(have, (int, float)):
                        same = abs(float(have) - float(want)) <= 0.0051
                    else:
                        same = have == want
                    if not same:
                        ok = False
                        detail.append({"column": key, "star": have, "gold": want})
        comparisons[qid] = {"rows": len(rows), "matches_gold": ok, "differences": detail}

    star.close()
    record = {"questions": sqls, "star_results": got, "comparison": comparisons,
              "all_match": all(item["matches_gold"] for item in comparisons.values())}
    (HERE / "SELFCHECK.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({qid: item["matches_gold"] for qid, item in comparisons.items()}, indent=1))
    print("all_match", record["all_match"])


if __name__ == "__main__":
    main()
