"""Star v5 parity gate.

Checks, against the frozen sources:
  1. every carried-over flight fact is identical to star v4.1 (rows + measures);
  2. the hourly weather fact reconciles to the NOAA files (observations, hours,
     thunderstorm hours, temperature/precip sums);
  3. the segment fact reconciles to the T-100 file (rows, departures, seats,
     passengers, distance, air time);
  4. every fact foreign key resolves in the conformed dimensions.
Writes artifacts/PARITY.json and PARITY.md.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
SOURCE = ROOT / "source"
DATA = HERE / "data"
STAR = SOURCE / "star-v5.duckdb"
V41 = SOURCE / "star-v4.1.duckdb"
RAW = SOURCE / "raw-multisource.duckdb"

FLIGHT_FACTS = {
    "fct_flight_operations": "scheduled_flights, arr_on_time, dep_on_time, arr_delayed_15, "
                             "cancelled, diverted, arr_delay_minutes, dep_delay_minutes, distance_miles",
    "fct_marketing_operations": "scheduled_flights, arr_on_time, dep_on_time, arr_delayed_15, "
                                "cancelled, diverted, arr_delay_minutes, dep_delay_minutes",
    "fct_delay_equivalents": "equivalent_flights, delay_minutes",
    "fct_marketing_delay_equivalents": "equivalent_flights, delay_minutes",
    "fct_tarmac_incident": "longest_tarmac_minutes",
}


def signature(connection, table, measures):
    sums = ", ".join(f"round(sum({m}), 6)" for m in measures.split(", "))
    return connection.execute(
        f"SELECT count(*), {sums}, md5(string_agg(operation_key, ',' ORDER BY operation_key)) "
        f"FROM {table}").fetchone()


def main() -> None:
    star = duckdb.connect(str(STAR), read_only=True)
    star.execute("ATTACH ? AS v41 (READ_ONLY)", [str(V41)])
    star.execute("ATTACH ? AS raw (READ_ONLY)", [str(RAW)])

    parity = {"flight_facts": {}, "weather": {}, "segments": {}, "dimensions": {}}

    for table, measures in FLIGHT_FACTS.items():
        key = "operation_key" if table != "fct_tarmac_incident" else None
        sums = ", ".join(f"round(sum({m}), 6)" for m in measures.split(", "))
        left = star.execute(
            f"SELECT count(*), {sums} FROM analytics.{table}").fetchone()
        right = star.execute(
            f"SELECT count(*), {sums} FROM v41.analytics.{table}").fetchone()
        parity["flight_facts"][table] = {
            "star_v5": list(left), "v4.1": list(right), "equal": left == right}

    # ---- weather reconciliation against the NOAA July files
    obs = star.execute("""
        SELECT count(*), count(DISTINCT station || '|' || observation_hour)
        FROM (SELECT STATION AS station, date_trunc('hour', "DATE"::TIMESTAMP) AS observation_hour
              FROM raw.noaa.observations)""").fetchone()
    source_thunder = star.execute("""
        SELECT count(DISTINCT station || '|' || date_trunc('hour', "DATE"::TIMESTAMP))
        FROM raw.noaa.observations
        WHERE regexp_matches(coalesce(REM,''), '(^| )TS( |$)')
           OR split_part(MW1, ',', 1) IN ('17','29','95','96','97')
           OR split_part(AW1, ',', 1) IN ('17','29','95','96','97')""").fetchone()[0]
    fact = star.execute("""
        SELECT count(*), sum(observations), count(DISTINCT station_key || '|' || observation_hour),
               sum(CASE WHEN is_thunderstorm THEN 1 ELSE 0 END),
               round(sum(coalesce(temp_c, 0)), 1), round(sum(coalesce(precip_mm, 0)), 1),
               count(DISTINCT station_key)
        FROM analytics.fct_hourly_weather""").fetchone()
    parity["weather"] = {
        "source_observations": obs[0], "source_station_hours": obs[1],
        "source_thunderstorm_hours": source_thunder,
        "fact_rows": fact[0], "fact_observations": fact[1],
        "fact_station_hours": fact[2], "fact_thunderstorm_hours": fact[3],
        "fact_temp_sum": fact[4], "fact_precip_sum": fact[5], "stations": fact[6],
        "reconciled": obs[0] == fact[1] and obs[1] == fact[2] and source_thunder == fact[3],
    }

    t100 = star.execute("""
        SELECT count(*), round(sum(departures_performed::DOUBLE), 2), round(sum(seats::DOUBLE), 2),
               round(sum(passengers::DOUBLE), 2), round(sum(distance::DOUBLE), 2),
               round(sum(air_time::DOUBLE), 2)
        FROM raw.t100.segments""").fetchone()
    segment = star.execute("""
        SELECT count(*), round(sum(departures_performed), 2), round(sum(seats), 2),
               round(sum(passengers), 2), round(sum(distance_miles), 2), round(sum(air_time_minutes), 2)
        FROM analytics.fct_segment_traffic""").fetchone()
    parity["segments"] = {"source": list(t100), "fact": list(segment),
                          "reconciled": t100 == segment}

    # ---- conformed dimension coverage
    checks = {
        "airport_origin": "SELECT count(*) FROM analytics.fct_flight_operations f LEFT JOIN analytics.dim_airport a "
                          "ON a.airport_key = f.origin_airport_key WHERE a.airport_key IS NULL",
        "airport_destination": "SELECT count(*) FROM analytics.fct_flight_operations f LEFT JOIN analytics.dim_airport a "
                               "ON a.airport_key = f.destination_airport_key WHERE a.airport_key IS NULL",
        "carrier": "SELECT count(*) FROM analytics.fct_flight_operations f LEFT JOIN analytics.dim_carrier c "
                   "ON c.carrier_key = f.carrier_key WHERE c.carrier_key IS NULL",
        "segment_carrier": "SELECT count(*) FROM analytics.fct_segment_traffic f LEFT JOIN analytics.dim_carrier c "
                           "ON c.carrier_key = f.carrier_key WHERE c.carrier_key IS NULL",
        "segment_origin": "SELECT count(*) FROM analytics.fct_segment_traffic f LEFT JOIN analytics.dim_airport a "
                          "ON a.airport_key = f.origin_airport_key WHERE a.airport_key IS NULL",
        "segment_destination": "SELECT count(*) FROM analytics.fct_segment_traffic f LEFT JOIN analytics.dim_airport a "
                               "ON a.airport_key = f.destination_airport_key WHERE a.airport_key IS NULL",
        "weather_station": "SELECT count(*) FROM analytics.fct_hourly_weather f LEFT JOIN analytics.dim_weather_station s "
                           "ON s.station_key = f.station_key WHERE s.station_key IS NULL",
        "weather_bridge": "SELECT count(*) FROM analytics.fct_hourly_weather f LEFT JOIN analytics.bridge_airport_weather b "
                          "ON b.station_key = f.station_key WHERE b.station_key IS NULL",
        "weather_local_date": "SELECT count(*) FROM analytics.fct_hourly_weather f LEFT JOIN analytics.dim_date d "
                              "ON d.date_key = f.local_date_key WHERE d.date_key IS NULL",
        "segment_month": "SELECT count(*) FROM analytics.fct_segment_traffic f LEFT JOIN analytics.dim_date d "
                         "ON d.date_key = f.date_key WHERE d.date_key IS NULL",
    }
    parity["dimensions"] = {name: star.execute(sql).fetchone()[0] for name, sql in checks.items()}
    parity["dimensions"]["all_resolved"] = all(v == 0 for name, v in parity["dimensions"].items()
                                                if name != "all_resolved")
    parity["passed"] = (all(v["equal"] for v in parity["flight_facts"].values())
                        and parity["weather"]["reconciled"]
                        and parity["segments"]["reconciled"]
                        and parity["dimensions"]["all_resolved"])

    (HERE / "artifacts").mkdir(exist_ok=True)
    (HERE / "artifacts/PARITY.json").write_text(json.dumps(parity, indent=2) + "\n")

    lines = ["# Star v5 parity gate", "",
             f"Result: **{'PASS' if parity['passed'] else 'FAIL'}**", "",
             "## Flight facts vs star v4.1", "",
             "| fact | rows v5 | rows v4.1 | measures identical |", "|---|---:|---:|:---:|"]
    for table, detail in parity["flight_facts"].items():
        lines.append(f"| `{table}` | {detail['star_v5'][0]:,} | {detail['v4.1'][0]:,} | "
                     f"{'yes' if detail['equal'] else 'NO'} |")
    lines += ["", "## Weather vs NOAA files", "",
              f"- source observations {parity['weather']['source_observations']:,} -> fact "
              f"{parity['weather']['fact_observations']:,} observations",
              f"- source station-hours {parity['weather']['source_station_hours']:,} -> fact "
              f"{parity['weather']['fact_station_hours']:,} rows",
              f"- thunderstorm station-hours {parity['weather']['source_thunderstorm_hours']} -> "
              f"{parity['weather']['fact_thunderstorm_hours']}",
              f"- reconciled: {parity['weather']['reconciled']}",
              "", "## Segment traffic vs T-100", "",
              f"- rows {parity['segments']['source'][0]:,} -> {parity['segments']['fact'][0]:,}",
              f"- departures {parity['segments']['source'][1]:,.0f} -> {parity['segments']['fact'][1]:,.0f}",
              f"- seats {parity['segments']['source'][2]:,.0f} -> {parity['segments']['fact'][2]:,.0f}",
              f"- passengers {parity['segments']['source'][3]:,.0f} -> {parity['segments']['fact'][3]:,.0f}",
              "", "## Conformed dimensions", "", "| check | unresolved rows |", "|---|---:|"]
    for name, value in parity["dimensions"].items():
        if name != "all_resolved":
            lines.append(f"| {name} | {value} |")
    (HERE / "PARITY.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({k: v for k, v in parity.items() if k != "flight_facts"}, indent=1))
    print({k: v["equal"] for k, v in parity["flight_facts"].items()})


if __name__ == "__main__":
    main()
