"""Build the star-v2 interface experiment variants and their parity receipts.

Two variants isolate structure from interface:

  A (primary)  true star: analytics.fct_flights / analytics.fct_marketing_flights
               at record grain with carrier_id / origin_id / dest_id / network_id
               foreign keys, the four dimensions, and flights_wide /
               marketing_flights_wide as VIEWS that join fact to dimension.
               Structure is held constant against v1; only the interface fixes
               (arr_on_time/dep_on_time, TIME clock columns, block labels,
               role-specific carrier/network names, cause-minute names,
               column_notes) are applied.
  B (secondary) one denormalised wide table per universe, no fact/dimension
               joins. It isolates "one wide table" from "star structure".

Inputs are the frozen DuckDB snapshots and are opened READ_ONLY:

  dot/round2/source/star.duckdb
  dot/round2/source/facts.duckdb

Outputs are new files only:

  dot/round2/source/star-v2a.duckdb   (A)
  dot/round2/source/star-v2.duckdb    (B, built once and kept)
  dot/round2/experiments/star_v2/parity-a.json
  dot/round2/experiments/star_v2/parity-b.json

Usage:
    .venv/bin/python dot/round2/experiments/star_v2/build.py --variant a
    .venv/bin/python dot/round2/experiments/star_v2/build.py --variant b --parity-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]          # dot/round2
PRODUCT_ROOT = ROOT.parent.parent                    # intelligence-product
SOURCE = ROOT / "source"
EXPERIMENT = ROOT / "experiments/star_v2"
FROZEN_STAR = SOURCE / "star.duckdb"
FROZEN_FACTS = SOURCE / "facts.duckdb"
RECONCILIATION = ROOT / "evidence/report-reconciliation.json"
REPORT_CONTROLS = ROOT.parent / "evidence/report-controls.json"

OUTPUTS = {"a": SOURCE / "star-v2a.duckdb", "b": SOURCE / "star-v2.duckdb"}
PARITIES = {"a": EXPERIMENT / "parity-a.json", "b": EXPERIMENT / "parity-b.json"}

JULY = "flight_date >= DATE '2024-07-01' AND flight_date < DATE '2024-08-01'"
CAUSE = ("carrier_delay_minutes + weather_delay_minutes + nas_delay_minutes"
         " + security_delay_minutes + late_aircraft_delay_minutes")


def clock(column: str) -> str:
    return (f"CAST(CASE WHEN {column} = '2400' THEN TIME '00:00:00' "
            f"ELSE CAST(try_strptime({column}, '%H%M') AS TIME) END AS TIME)")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def jsonable(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


METRICS = [
    ("arr_on_time_flights", "sum(arr_on_time)",
     "Count of operated, non-diverted arrivals less than 15 minutes late. Numerator of arr_on_time_rate. "
     "Denominator is scheduled_flights = count(*), which includes every scheduled operation. Cancelled and "
     "diverted operations are excluded from this numerator but stay in the denominator."),
    ("dep_on_time_flights", "sum(dep_on_time)",
     "Count of operated departures with DepDel15 = 0, treating a missing DepDel15 as 0. Operated departures "
     "that later divert are included, matching the DOT departure convention. Denominator is scheduled_flights; "
     "cancelled operations are excluded from the numerator but remain in the denominator."),
    ("scheduled_flights", "count(*)",
     "Every scheduled operation in flights_wide, one row per operating flight. Denominator for "
     "arr_on_time_rate, dep_on_time_rate, cancellation_rate and diversion_rate. No exclusions."),
    ("arr_on_time_rate", "sum(arr_on_time)::DOUBLE / nullif(count(*), 0)",
     "Share of all scheduled operations with an on-time arrival. Denominator is scheduled_flights = count(*). "
     "Cancelled and diverted operations are excluded from the numerator and retained in the denominator."),
    ("dep_on_time_rate", "sum(dep_on_time)::DOUBLE / nullif(count(*), 0)",
     "Share of all scheduled operations with an on-time departure. Denominator is scheduled_flights = count(*). "
     "Cancelled operations stay in the denominator and are never on time; later diversions stay in the numerator."),
    ("cancellation_rate", "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled operations cancelled. Denominator is scheduled_flights = count(*). No exclusions."),
    ("diversion_rate", "sum(diverted)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled operations diverted. Denominator is scheduled_flights = count(*). No exclusions."),
    ("delayed_arrivals_15", "sum(arr_delayed_15)",
     "Operated, non-diverted arrivals recorded at least 15 minutes late. Use scheduled_flights as the "
     "denominator for a rate; cancelled and diverted operations are excluded from the numerator."),
    ("carrier_delay_minutes", "sum(carrier_delay_minutes)",
     "Carrier-attributed delay minutes. The denominator for a share-of-minutes is the sum of the five "
     "cause-minute metrics over the same delayed-arrival filter; NULL cause minutes contribute zero."),
    ("weather_delay_minutes", "sum(weather_delay_minutes)",
     "Extreme-weather-attributed delay minutes. Denominator for a share-of-minutes is the sum of the five "
     "cause-minute metrics over the same delayed-arrival filter; NULL cause minutes contribute zero."),
    ("nas_delay_minutes", "sum(nas_delay_minutes)",
     "National Aviation System-attributed delay minutes. Denominator for a share-of-minutes is the sum of the "
     "five cause-minute metrics over the same delayed-arrival filter; NULL cause minutes contribute zero."),
    ("security_delay_minutes", "sum(security_delay_minutes)",
     "Security-attributed delay minutes. Denominator for a share-of-minutes is the sum of the five "
     "cause-minute metrics over the same delayed-arrival filter; NULL cause minutes contribute zero."),
    ("late_aircraft_delay_minutes", "sum(late_aircraft_delay_minutes)",
     "Late-aircraft-attributed delay minutes. Denominator for a share-of-minutes is the sum of the five "
     "cause-minute metrics over the same delayed-arrival filter; NULL cause minutes contribute zero."),
    ("marketed_flights", "count(*)",
     "Every scheduled marketing-network operation in marketing_flights_wide, one row per marketing record "
     "including branded partners. Denominator for all marketed rates. No exclusions."),
    ("marketed_arr_on_time_flights", "sum(arr_on_time)",
     "Marketed operations with an on-time arrival. Denominator is marketed_flights = count(*); cancelled and "
     "diverted operations are excluded from the numerator but retained in the denominator."),
    ("marketed_arr_on_time_rate", "sum(arr_on_time)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled marketed operations with an on-time arrival. Denominator is marketed_flights = "
     "count(*). Cancelled and diverted operations are excluded from the numerator and retained in the denominator."),
    ("marketed_dep_on_time_flights", "sum(dep_on_time)",
     "Marketed operations with an on-time departure, including operated departures that later divert. "
     "Denominator is marketed_flights; cancelled operations are excluded from the numerator but remain counted."),
    ("marketed_dep_on_time_rate", "sum(dep_on_time)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled marketed operations with an on-time departure. Denominator is marketed_flights = "
     "count(*). Cancelled operations stay in the denominator and are never on time."),
    ("marketed_cancelled_flights", "sum(cancelled)",
     "Cancelled marketed operations. Denominator for marketed_cancellation_rate is marketed_flights = count(*)."),
    ("marketed_cancellation_rate", "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled marketed operations cancelled. Denominator is marketed_flights = count(*). No exclusions."),
    ("marketed_diversion_rate", "sum(diverted)::DOUBLE / nullif(count(*), 0)",
     "Share of scheduled marketed operations diverted. Denominator is marketed_flights = count(*). No exclusions."),
]

NOTE_TEXT = [
    ("arr_on_time",
     "1 when cancelled = 0 AND diverted = 0 AND coalesce(ArrDel15, 1) = 0, otherwise 0. Numerator of "
     "arr_on_time_flights and arr_on_time_rate. Cancelled and diverted operations are excluded from the "
     "numerator but remain in the scheduled_flights/marketed_flights denominator."),
    ("dep_on_time",
     "1 when cancelled = 0 AND coalesce(DepDel15, 0) = 0, otherwise 0. Operated departures include flights "
     "that later divert, matching the DOT departure convention; cancelled operations are never on time. "
     "Denominator is scheduled_flights/marketed_flights, every scheduled operation."),
    ("scheduled_arrival",
     "Local scheduled arrival clock time as TIME, converted from the BTS HHMM string. It is not a timestamp: "
     "combine it with flight_date for a date-time. Use arrival_block for the printed one-hour bucket."),
    ("scheduled_departure",
     "Local scheduled departure clock time as TIME, converted from the BTS HHMM string. It is not a timestamp: "
     "combine it with flight_date for a date-time. Use departure_block for the printed one-hour bucket."),
    ("arrival_block",
     "BTS ArrTimeBlk one-hour local scheduled arrival bucket as text 'HHMM-HHMM' (for example '0600-0659'). "
     "It is a label, not a TIME; compare it to literal block strings for hour-of-day filters."),
    ("departure_block",
     "BTS DepTimeBlk one-hour local scheduled departure bucket as text 'HHMM-HHMM'. It is a label, not a TIME; "
     "use it for scheduled-hour grouping and the DOT overnight bucket (23:00-23:59 plus 00:01-05:59)."),
    ("marketing_network_code",
     "Marketing (ticketing) network code: who sold the ticket, not who operated the flight. Use "
     "operating_carrier_code for the operating airline. A network can include branded partners whose "
     "operating_carrier_code differs."),
    ("operating_carrier_code",
     "Reporting operating carrier: on flights_wide the carrier that filed the operation; on "
     "marketing_flights_wide the carrier that actually operated the marketed flight. Distinct from "
     "marketing_network_code."),
]
NOTE_RELATIONS = {
    "a": ("analytics.fct_flights, analytics.flights_wide, "
          "analytics.fct_marketing_flights, analytics.marketing_flights_wide"),
    "b": "analytics.flights_wide, analytics.marketing_flights_wide",
}

JOINS_A = [
    ("fct_flights.carrier_id", "dim_carriers.carrier_id", "many-to-one operator"),
    ("fct_flights.origin_id", "dim_airports.airport_id", "many-to-one origin"),
    ("fct_flights.dest_id", "dim_airports.airport_id", "many-to-one destination"),
    ("fct_flights.flight_date", "dim_dates.date_day", "many-to-one source flight date"),
    ("fct_marketing_flights.network_id", "dim_marketing_networks.network_id", "many-to-one"),
    ("fct_marketing_flights.flight_date", "dim_dates.date_day", "many-to-one source flight date"),
]
JOINS_B = [
    ("flights_wide.operating_carrier_code", "dim_carriers.carrier_code", "many-to-one operator"),
    ("flights_wide.origin_code", "dim_airports.airport_code", "many-to-one origin"),
    ("flights_wide.destination_code", "dim_airports.airport_code", "many-to-one destination"),
    ("flights_wide.flight_date", "dim_dates.date_day", "many-to-one source flight date"),
    ("marketing_flights_wide.marketing_network_code", "dim_marketing_networks.network_code", "many-to-one"),
    ("marketing_flights_wide.operating_carrier_code", "dim_carriers.carrier_code", "many-to-one operator"),
    ("marketing_flights_wide.origin_code", "dim_airports.airport_code", "many-to-one origin"),
    ("marketing_flights_wide.destination_code", "dim_airports.airport_code", "many-to-one destination"),
    ("marketing_flights_wide.flight_date", "dim_dates.date_day", "many-to-one source flight date"),
]


def semantic_objects(db, variant):
    """Create metric formulas, notes, joins, monthly views and catalog."""
    db.execute("CREATE TABLE semantic.metric_formulas"
               "(metric VARCHAR, formula VARCHAR, description VARCHAR)")
    db.executemany("INSERT INTO semantic.metric_formulas VALUES (?, ?, ?)", METRICS)
    db.execute("CREATE TABLE semantic.column_notes"
               "(column_name VARCHAR, relation VARCHAR, note VARCHAR)")
    db.executemany("INSERT INTO semantic.column_notes VALUES (?, ?, ?)",
                   [(name, NOTE_RELATIONS[variant], note) for name, note in NOTE_TEXT])
    db.execute("CREATE TABLE semantic.validated_joins"
               "(fact_key VARCHAR, dimension_key VARCHAR, cardinality VARCHAR)")
    db.executemany("INSERT INTO semantic.validated_joins VALUES (?, ?, ?)",
                   JOINS_A if variant == "a" else JOINS_B)

    operating_measures = """
        count(*) AS scheduled_flights,
        sum(cancelled) AS cancelled_flights,
        sum(diverted) AS diverted_flights,
        sum(arr_on_time) AS arr_on_time_flights,
        sum(dep_on_time) AS dep_on_time_flights,
        sum(arr_delayed_15) AS delayed_arrivals_15,
        sum(carrier_delay_minutes) AS carrier_delay_minutes,
        sum(weather_delay_minutes) AS weather_delay_minutes,
        sum(nas_delay_minutes) AS nas_delay_minutes,
        sum(security_delay_minutes) AS security_delay_minutes,
        sum(late_aircraft_delay_minutes) AS late_aircraft_delay_minutes,
        sum(cancelled)::DOUBLE / nullif(count(*), 0) AS cancellation_rate,
        sum(diverted)::DOUBLE / nullif(count(*), 0) AS diversion_rate,
        sum(arr_on_time)::DOUBLE / nullif(count(*), 0) AS arr_on_time_rate,
        sum(dep_on_time)::DOUBLE / nullif(count(*), 0) AS dep_on_time_rate
    """
    db.execute(f"CREATE VIEW semantic.monthly AS SELECT date_trunc('month', flight_date) AS month, "
               f"{operating_measures} FROM analytics.flights_wide GROUP BY ALL")
    db.execute(f"CREATE VIEW semantic.daily_carrier AS SELECT flight_date, operating_carrier_code, "
               f"operating_carrier_name, {operating_measures} FROM analytics.flights_wide GROUP BY ALL")
    db.execute(f"CREATE VIEW semantic.monthly_carrier AS SELECT date_trunc('month', flight_date) AS month, "
               f"operating_carrier_code, operating_carrier_name, {operating_measures} "
               f"FROM analytics.flights_wide GROUP BY ALL")
    db.execute(f"CREATE VIEW semantic.monthly_destination AS SELECT date_trunc('month', flight_date) AS month, "
               f"destination_code, {operating_measures} FROM analytics.flights_wide GROUP BY ALL")
    db.execute("""CREATE VIEW semantic.monthly_network AS SELECT
        date_trunc('month', flight_date) AS month,
        marketing_network_code, marketing_network_name,
        count(*) AS marketed_flights,
        sum(arr_on_time) AS marketed_arr_on_time_flights,
        sum(dep_on_time) AS marketed_dep_on_time_flights,
        sum(cancelled) AS marketed_cancelled_flights,
        sum(diverted) AS marketed_diverted_flights,
        sum(cancelled)::DOUBLE / nullif(count(*), 0) AS marketed_cancellation_rate,
        sum(diverted)::DOUBLE / nullif(count(*), 0) AS marketed_diversion_rate,
        sum(arr_on_time)::DOUBLE / nullif(count(*), 0) AS marketed_arr_on_time_rate,
        sum(dep_on_time)::DOUBLE / nullif(count(*), 0) AS marketed_dep_on_time_rate
        FROM analytics.marketing_flights_wide GROUP BY ALL""")

    db.execute("CREATE TABLE semantic.catalog(kind VARCHAR, name VARCHAR, definition JSON)")
    catalog = []
    models = [("analytics.flights_wide", "one row per operating flight, joined to dimensions"),
              ("analytics.marketing_flights_wide", "one row per marketing record, joined to dimensions"),
              ("analytics.dim_airports", "one row per airport"),
              ("analytics.dim_carriers", "one row per reporting carrier"),
              ("analytics.dim_dates", "one row per calendar date"),
              ("analytics.dim_marketing_networks", "one row per marketing network")]
    if variant == "a":
        models = [("analytics.fct_flights", "one row per operating flight; carrier_id, origin_id, dest_id"),
                  ("analytics.fct_marketing_flights",
                   "one row per marketing record; network_id, with operating/origin/destination codes"),
                  *models]
    for table, grain in models:
        catalog.append(("model", table, {"type": "model", "table": table, "grain": grain}))
    columns = db.execute("""
        SELECT table_schema || '.' || table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema IN ('analytics', 'semantic') AND table_catalog = current_database()
        ORDER BY 1, ordinal_position
    """).fetchall()
    for table, column, dtype in columns:
        catalog.append(("column", f"{table}.{column}",
                        {"type": "column", "table": table, "column": column, "data_type": dtype}))
    for metric, formula, description in METRICS:
        catalog.append(("metric", metric,
                        {"type": "metric", "formula": formula, "description": description}))
    db.executemany("INSERT INTO semantic.catalog VALUES (?, ?, ?)",
                   [(kind, name, json.dumps(definition)) for kind, name, definition in catalog])


def build_a(output: Path):
    output.unlink(missing_ok=True)
    temporary = output.with_suffix(".building.duckdb")
    temporary.unlink(missing_ok=True)
    with duckdb.connect(str(temporary)) as db:
        db.execute(f"ATTACH '{FROZEN_STAR}' AS star (READ_ONLY)")
        db.execute(f"ATTACH '{FROZEN_FACTS}' AS facts (READ_ONLY)")
        db.execute("CREATE SCHEMA analytics")
        db.execute("CREATE SCHEMA semantic")
        for dimension in ("dim_airports", "dim_carriers", "dim_dates", "dim_marketing_networks"):
            db.execute(f"CREATE TABLE analytics.{dimension} AS "
                       f"SELECT * FROM star.analytics.{dimension}")

        db.execute(f"""CREATE TABLE analytics.fct_flights AS
            SELECT
                source_row, flight_date, carrier_id, origin_id, dest_id,
                cancelled, diverted,
                CAST(on_time AS UTINYINT) AS arr_on_time,
                CAST(delayed AS UTINYINT) AS arr_delayed_15,
                arrival_delay AS arr_delay_minutes,
                CAST(cancelled = 0 AND coalesce(dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
                dep_del15 AS dep_delayed_15,
                departure_delay AS dep_delay_minutes,
                distance_miles,
                carrier_delay AS carrier_delay_minutes,
                weather_delay AS weather_delay_minutes,
                nas_delay AS nas_delay_minutes,
                security_delay AS security_delay_minutes,
                late_aircraft_delay AS late_aircraft_delay_minutes,
                {clock('scheduled_departure')} AS scheduled_departure,
                {clock('scheduled_arrival')} AS scheduled_arrival,
                departure_block, arrival_block, flight_number, cancellation_code
            FROM star.analytics.fct_flights""")

        db.execute(f"""CREATE TABLE analytics.fct_marketing_flights AS
            SELECT
                source_row, flight_date, network_id, operator_id, origin_id, dest_id,
                operator_code AS operating_carrier_code,
                origin AS origin_code, destination AS destination_code,
                origin_city, destination_city, origin_state, destination_state,
                branded_partner, cancelled, diverted,
                CAST(on_time AS UTINYINT) AS arr_on_time,
                CAST(delayed AS UTINYINT) AS arr_delayed_15,
                arrival_delay AS arr_delay_minutes,
                CAST(cancelled = 0 AND coalesce(dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
                dep_del15 AS dep_delayed_15,
                departure_delay AS dep_delay_minutes,
                distance_miles,
                carrier_delay AS carrier_delay_minutes,
                weather_delay AS weather_delay_minutes,
                nas_delay AS nas_delay_minutes,
                security_delay AS security_delay_minutes,
                late_aircraft_delay AS late_aircraft_delay_minutes,
                {clock('scheduled_departure')} AS scheduled_departure,
                {clock('scheduled_arrival')} AS scheduled_arrival,
                departure_block, arrival_block,
                marketing_flight_number, cancellation_code,
                operating_flight_number, network_operator_pair, scheduled_operator,
                duplicate_flag,
                taxi_in, taxi_out, longest_origin_return,
                div1_airport, div1_longest,
                div2_airport, div2_longest,
                div3_airport, div3_longest,
                div4_airport, div4_longest,
                div5_airport, div5_longest
            FROM star.analytics.fct_marketing_flights""")

        db.execute("""CREATE VIEW analytics.flights_wide AS
            SELECT f.source_row, f.flight_date,
                   f.carrier_id, c.carrier_code AS operating_carrier_code,
                   c.carrier_name AS operating_carrier_name,
                   f.origin_id, f.dest_id,
                   o.airport_code AS origin_code, d.airport_code AS destination_code,
                   o.state AS origin_state, d.state AS destination_state,
                   f.cancelled, f.diverted, f.arr_on_time, f.arr_delayed_15,
                   f.arr_delay_minutes, f.dep_on_time, f.dep_delayed_15,
                   f.dep_delay_minutes, f.distance_miles,
                   f.carrier_delay_minutes, f.weather_delay_minutes,
                   f.nas_delay_minutes, f.security_delay_minutes,
                   f.late_aircraft_delay_minutes,
                   f.scheduled_departure, f.scheduled_arrival,
                   f.departure_block, f.arrival_block,
                   f.flight_number, f.cancellation_code
            FROM analytics.fct_flights f
            JOIN analytics.dim_carriers c ON f.carrier_id = c.carrier_id
            JOIN analytics.dim_airports o ON f.origin_id = o.airport_id
            JOIN analytics.dim_airports d ON f.dest_id = d.airport_id""")

        db.execute("""CREATE VIEW analytics.marketing_flights_wide AS
            SELECT f.source_row, f.flight_date,
                   f.network_id, n.network_code AS marketing_network_code,
                   n.network_name AS marketing_network_name,
                   f.operator_id, f.operating_carrier_code,
                   f.origin_id, f.dest_id,
                   f.origin_code, f.destination_code,
                   f.origin_city, f.destination_city,
                   f.origin_state, f.destination_state,
                   f.cancelled, f.diverted, f.branded_partner,
                   f.arr_on_time, f.arr_delayed_15, f.arr_delay_minutes,
                   f.dep_on_time, f.dep_delayed_15, f.dep_delay_minutes,
                   f.distance_miles,
                   f.carrier_delay_minutes, f.weather_delay_minutes,
                   f.nas_delay_minutes, f.security_delay_minutes,
                   f.late_aircraft_delay_minutes,
                   f.scheduled_departure, f.scheduled_arrival,
                   f.departure_block, f.arrival_block,
                   f.marketing_flight_number,
                   f.marketing_flight_number AS flight_number,
                   f.cancellation_code,
                   f.operating_flight_number, f.network_operator_pair,
                   f.scheduled_operator, f.duplicate_flag,
                   f.taxi_in, f.taxi_out, f.longest_origin_return,
                   f.div1_airport, f.div1_longest,
                   f.div2_airport, f.div2_longest,
                   f.div3_airport, f.div3_longest,
                   f.div4_airport, f.div4_longest,
                   f.div5_airport, f.div5_longest
            FROM analytics.fct_marketing_flights f
            JOIN analytics.dim_marketing_networks n ON f.network_id = n.network_id""")

        semantic_objects(db, "a")
        db.execute("""CREATE TABLE semantic.snapshot AS SELECT current_timestamp AS built_at,
            ?::JSON AS provenance""", [json.dumps({
                "variant": "a",
                "inputs": {"star": str(FROZEN_STAR.relative_to(PRODUCT_ROOT)),
                           "facts": str(FROZEN_FACTS.relative_to(PRODUCT_ROOT))},
                "output": str(output.relative_to(PRODUCT_ROOT)),
                "rows": {"fct_flights": db.execute(
                             "SELECT count(*) FROM analytics.fct_flights").fetchone()[0],
                         "fct_marketing_flights": db.execute(
                             "SELECT count(*) FROM analytics.fct_marketing_flights").fetchone()[0]},
            })])
        db.execute("CHECKPOINT")
    temporary.replace(output)
    return output


def build_b(output: Path):
    output.unlink(missing_ok=True)
    temporary = output.with_suffix(".building.duckdb")
    temporary.unlink(missing_ok=True)
    with duckdb.connect(str(temporary)) as db:
        db.execute(f"ATTACH '{FROZEN_STAR}' AS star (READ_ONLY)")
        db.execute(f"ATTACH '{FROZEN_FACTS}' AS facts (READ_ONLY)")
        db.execute("CREATE SCHEMA analytics")
        db.execute("CREATE SCHEMA semantic")

        db.execute(f"""CREATE TABLE analytics.flights_wide AS
            SELECT
                source_row, flight_date,
                carrier_code AS operating_carrier_code,
                carrier_name AS operating_carrier_name,
                origin AS origin_code, destination AS destination_code,
                origin_state, destination_state, cancelled, diverted,
                CAST(cancelled = 0 AND diverted = 0
                     AND coalesce(CASE WHEN delayed = 1 THEN 1 WHEN on_time = 1 THEN 0 END, 1) = 0
                     AS UTINYINT) AS arr_on_time,
                CAST(delayed AS UTINYINT) AS arr_delayed_15,
                arrival_delay AS arr_delay_minutes,
                CAST(cancelled = 0 AND coalesce(dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
                dep_del15 AS dep_delayed_15,
                departure_delay AS dep_delay_minutes,
                distance_miles,
                carrier_delay AS carrier_delay_minutes,
                weather_delay AS weather_delay_minutes,
                nas_delay AS nas_delay_minutes,
                security_delay AS security_delay_minutes,
                late_aircraft_delay AS late_aircraft_delay_minutes,
                {clock('scheduled_departure')} AS scheduled_departure,
                {clock('scheduled_arrival')} AS scheduled_arrival,
                departure_block, arrival_block, flight_number, cancellation_code
            FROM star.analytics.flights_wide""")

        db.execute(f"""CREATE TABLE analytics.marketing_flights_wide AS
            SELECT
                source_row, flight_date,
                network_code AS marketing_network_code,
                network_name AS marketing_network_name,
                operator_code AS operating_carrier_code,
                branded_partner,
                origin AS origin_code, destination AS destination_code,
                origin_state, destination_state, cancelled, diverted,
                CAST(cancelled = 0 AND diverted = 0
                     AND coalesce(CASE WHEN delayed = 1 THEN 1 WHEN on_time = 1 THEN 0 END, 1) = 0
                     AS UTINYINT) AS arr_on_time,
                CAST(delayed AS UTINYINT) AS arr_delayed_15,
                arrival_delay AS arr_delay_minutes,
                CAST(cancelled = 0 AND coalesce(dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
                dep_del15 AS dep_delayed_15,
                departure_delay AS dep_delay_minutes,
                distance_miles,
                carrier_delay AS carrier_delay_minutes,
                weather_delay AS weather_delay_minutes,
                nas_delay AS nas_delay_minutes,
                security_delay AS security_delay_minutes,
                late_aircraft_delay AS late_aircraft_delay_minutes,
                {clock('scheduled_departure')} AS scheduled_departure,
                {clock('scheduled_arrival')} AS scheduled_arrival,
                departure_block, arrival_block,
                marketing_flight_number AS flight_number, cancellation_code,
                operating_flight_number, network_operator_pair, scheduled_operator,
                duplicate_flag,
                taxi_in AS taxi_in_minutes, taxi_out AS taxi_out_minutes,
                longest_origin_return AS longest_origin_return_minutes,
                div1_airport, div1_longest AS div1_longest_minutes,
                div2_airport, div2_longest AS div2_longest_minutes,
                div3_airport, div3_longest AS div3_longest_minutes,
                div4_airport, div4_longest AS div4_longest_minutes,
                div5_airport, div5_longest AS div5_longest_minutes
            FROM star.analytics.marketing_flights_wide""")

        for dimension in ("dim_airports", "dim_carriers", "dim_dates", "dim_marketing_networks"):
            db.execute(f"CREATE TABLE analytics.{dimension} AS "
                       f"SELECT * FROM star.analytics.{dimension}")

        semantic_objects(db, "b")
        db.execute("""CREATE TABLE semantic.snapshot AS SELECT current_timestamp AS built_at,
            ?::JSON AS provenance""", [json.dumps({
                "variant": "b",
                "inputs": {"star": str(FROZEN_STAR.relative_to(PRODUCT_ROOT)),
                           "facts": str(FROZEN_FACTS.relative_to(PRODUCT_ROOT))},
                "output": str(output.relative_to(PRODUCT_ROOT)),
                "rows": {"flights_wide": db.execute(
                             "SELECT count(*) FROM analytics.flights_wide").fetchone()[0],
                         "marketing_flights_wide": db.execute(
                             "SELECT count(*) FROM analytics.marketing_flights_wide").fetchone()[0]},
            })])
        db.execute("CHECKPOINT")
    temporary.replace(output)
    return output


OPERATING_V2 = {
    "arr_on_time_flights": "sum(arr_on_time)",
    "dep_on_time_flights": "sum(dep_on_time)",
    "scheduled_flights": "count(*)",
    "arr_on_time_rate": "sum(arr_on_time)::DOUBLE / nullif(count(*), 0)",
    "dep_on_time_rate": "sum(dep_on_time)::DOUBLE / nullif(count(*), 0)",
    "cancellation_rate": "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
    "diversion_rate": "sum(diverted)::DOUBLE / nullif(count(*), 0)",
    "delayed_arrivals_15": "sum(arr_delayed_15)",
    "carrier_delay_minutes": "sum(carrier_delay_minutes)",
    "weather_delay_minutes": "sum(weather_delay_minutes)",
    "nas_delay_minutes": "sum(nas_delay_minutes)",
    "security_delay_minutes": "sum(security_delay_minutes)",
    "late_aircraft_delay_minutes": "sum(late_aircraft_delay_minutes)",
}
OPERATING_FROZEN = {
    "arr_on_time_flights": "sum(on_time)",
    "dep_on_time_flights": "sum(CASE WHEN cancelled = 0 AND coalesce(dep_del15, 0) = 0 THEN 1 ELSE 0 END)",
    "scheduled_flights": "count(*)",
    "arr_on_time_rate": "sum(on_time)::DOUBLE / nullif(count(*), 0)",
    "dep_on_time_rate": ("sum(CASE WHEN cancelled = 0 AND coalesce(dep_del15, 0) = 0 THEN 1 ELSE 0 END)"
                         "::DOUBLE / nullif(count(*), 0)"),
    "cancellation_rate": "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
    "diversion_rate": "sum(diverted)::DOUBLE / nullif(count(*), 0)",
    "delayed_arrivals_15": "sum(delayed)",
    "carrier_delay_minutes": "sum(carrier_delay)",
    "weather_delay_minutes": "sum(weather_delay)",
    "nas_delay_minutes": "sum(nas_delay)",
    "security_delay_minutes": "sum(security_delay)",
    "late_aircraft_delay_minutes": "sum(late_aircraft_delay)",
}
MARKETING_V2 = {
    "marketed_flights": "count(*)",
    "marketed_arr_on_time_flights": "sum(arr_on_time)",
    "marketed_arr_on_time_rate": "sum(arr_on_time)::DOUBLE / nullif(count(*), 0)",
    "marketed_dep_on_time_flights": "sum(dep_on_time)",
    "marketed_dep_on_time_rate": "sum(dep_on_time)::DOUBLE / nullif(count(*), 0)",
    "marketed_cancelled_flights": "sum(cancelled)",
    "marketed_cancellation_rate": "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
    "marketed_diversion_rate": "sum(diverted)::DOUBLE / nullif(count(*), 0)",
}
MARKETING_FROZEN = {
    "marketed_flights": "count(*)",
    "marketed_arr_on_time_flights": "sum(on_time)",
    "marketed_arr_on_time_rate": "sum(on_time)::DOUBLE / nullif(count(*), 0)",
    "marketed_dep_on_time_flights": ("sum(CASE WHEN cancelled = 0 AND coalesce(dep_del15, 0) = 0 "
                                    "THEN 1 ELSE 0 END)"),
    "marketed_dep_on_time_rate": ("sum(CASE WHEN cancelled = 0 AND coalesce(dep_del15, 0) = 0 THEN 1 "
                                  "ELSE 0 END)::DOUBLE / nullif(count(*), 0)"),
    "marketed_cancelled_flights": "sum(cancelled)",
    "marketed_cancellation_rate": "sum(cancelled)::DOUBLE / nullif(count(*), 0)",
    "marketed_diversion_rate": "sum(diverted)::DOUBLE / nullif(count(*), 0)",
}


def metric_snapshot(db, table, expressions, scope):
    projection = ", ".join(f"{expression} AS {name}" for name, expression in expressions.items())
    where = f" WHERE {scope}" if scope else ""
    row = db.execute(f"SELECT {projection} FROM {table}{where}").fetchone()
    return dict(zip(expressions, row))


def close(observed, expected):
    if isinstance(expected, bool):
        return observed == expected
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return observed is not None and abs(float(observed) - float(expected)) <= 1e-9
    return observed == expected


def frac(column):
    return (f"sum({column}::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)")


def official_control_queries(variant: str = "b"):
    if variant == "a":
        div, tin, tout, lor = ("div1_longest", "taxi_in", "taxi_out",
                               "longest_origin_return")
    else:
        div, tin, tout, lor = ("div1_longest_minutes", "taxi_in_minutes",
                               "taxi_out_minutes", "longest_origin_return_minutes")

    def incident(network, number, flight_date, origin, destination):
        return (f"(marketing_network_code = '{network}' AND flight_number = '{number}' "
                f"AND flight_date = DATE '{flight_date}' AND origin_code = '{origin}' "
                f"AND destination_code = '{destination}')")

    hours = f"""
        WITH v AS (
            SELECT 'ARR' AS event, destination_code AS airport, arrival_block AS block,
                   arr_on_time AS good
            FROM analytics.flights_wide
            WHERE {JULY} AND destination_code IN ('ATL','DEN','EWR')
            UNION ALL
            SELECT 'DEP', origin_code, departure_block, dep_on_time
            FROM analytics.flights_wide
            WHERE {JULY} AND origin_code IN ('ATL','DEN','EWR')
        ), stats AS (
            SELECT event, airport, block, count(*) AS scheduled, sum(good) AS on_time
            FROM v WHERE block IN ('0600-0659','0900-0959') GROUP BY ALL
        )
    """
    overnight = f"""
        WITH v AS (
            SELECT 'ARR' AS event, destination_code AS airport, arrival_block AS block,
                   arr_on_time AS good
            FROM analytics.flights_wide
            WHERE {JULY} AND destination_code IN ('ATL','DEN')
            UNION ALL
            SELECT 'DEP', origin_code, departure_block, dep_on_time
            FROM analytics.flights_wide
            WHERE {JULY} AND origin_code IN ('ATL','DEN')
        ), stats AS (
            SELECT event, airport, block, count(*) AS scheduled, sum(good) AS on_time
            FROM v WHERE block IN ('2300-2359','0001-0559') GROUP BY ALL
        )
    """
    return [
        ("marketing-monthly",
         """SELECT month(flight_date), count(*), sum(cancelled)
             FROM analytics.marketing_flights_wide
             WHERE flight_date BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
             GROUP BY 1 ORDER BY 1"""),
        ("marketing-monthly",
         """SELECT month(flight_date), count(*), sum(arr_on_time), sum(cancelled), sum(diverted)
             FROM analytics.marketing_flights_wide
             WHERE flight_date BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
             GROUP BY 1 ORDER BY 1"""),
        ("delta-components",
         """SELECT month(flight_date), branded_partner::INTEGER, count(*), sum(cancelled)
             FROM analytics.marketing_flights_wide
             WHERE marketing_network_code = 'DL'
               AND flight_date BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
             GROUP BY 1, 2 ORDER BY 1, 2"""),
        ("1B-monthly",
         """SELECT marketing_network_code, coalesce(month(flight_date), 8),
                    round(100.0 * sum(arr_on_time) / count(*), 1)
             FROM analytics.marketing_flights_wide
             WHERE flight_date BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
               AND marketing_network_code IN ('AA','AS','DL')
             GROUP BY GROUPING SETS ((marketing_network_code, month(flight_date)),
                                     (marketing_network_code))
             ORDER BY 1, 2"""),
        ("1B-monthly",
         """SELECT branded_partner::INTEGER, coalesce(month(flight_date), 8),
                    round(100.0 * sum(arr_on_time) / count(*), 1)
             FROM analytics.marketing_flights_wide
             WHERE marketing_network_code = 'AS'
               AND flight_date BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
             GROUP BY GROUPING SETS ((branded_partner, month(flight_date)), (branded_partner))
             ORDER BY 1, 2"""),
        ("3-4-hours",
         hours + """SELECT event, airport, block, round(100.0 * on_time / scheduled, 1)
                    FROM stats ORDER BY 1, 2, 3"""),
        ("3-4-overnight",
         overnight + """SELECT event, airport, round(100.0 * sum(on_time) / sum(scheduled), 1)
                        FROM stats GROUP BY 1, 2 ORDER BY 1, 2"""),
        ("7-AS",
         f"""SELECT branded_partner::INTEGER, count(*), sum(arr_on_time), sum(cancelled), sum(diverted),
                    round({frac('nas_delay_minutes')}), round({frac('late_aircraft_delay_minutes')})
             FROM analytics.marketing_flights_wide
             WHERE {JULY} AND marketing_network_code = 'AS' GROUP BY 1 ORDER BY 1"""),
        ("7A-causes",
         f"""SELECT count(*), sum(arr_on_time), sum(cancelled), sum(diverted),
                    round({frac('carrier_delay_minutes')}), round({frac('weather_delay_minutes')}),
                    round({frac('nas_delay_minutes')}), round({frac('security_delay_minutes')}),
                    round({frac('late_aircraft_delay_minutes')})
             FROM analytics.flights_wide WHERE {JULY}"""),
        ("8-records",
         f"""SELECT marketing_network_code, operating_carrier_code, flight_number,
                    CASE WHEN {div} IS NOT NULL THEN div1_airport
                         WHEN {tin} = greatest({tin}, {tout}, {lor})
                         THEN destination_code ELSE origin_code END,
                    greatest({div}, {tin}, {tout}, {lor})
             FROM analytics.marketing_flights_wide
             WHERE {incident('DL', '3703', '2024-07-16', 'SLC', 'OKC')}
                OR {incident('UA', '747', '2024-07-13', 'SEA', 'ORD')}
                OR {incident('AS', '397', '2024-07-08', 'MCO', 'SAN')}
                OR {incident('UA', '6162', '2024-07-13', 'RIC', 'IAH')}
             ORDER BY 1, 3"""),
        ("operating-july",
         f"""SELECT operating_carrier_code, count(DISTINCT origin_code), count(*), sum(cancelled),
                    sum(diverted), sum(arr_on_time),
                    round(100.0 * sum(arr_on_time) / count(*), 1)
             FROM analytics.flights_wide WHERE {JULY} GROUP BY 1 ORDER BY 1"""),
    ]


def parity(output: Path, variant: str):
    reconciliation = json.loads(RECONCILIATION.read_text())
    report = json.loads(REPORT_CONTROLS.read_text())
    receipt = {
        "variant": variant,
        "built_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "inputs": {
            "star": {"path": str(FROZEN_STAR.relative_to(PRODUCT_ROOT)), "sha256": sha256(FROZEN_STAR)},
            "facts": {"path": str(FROZEN_FACTS.relative_to(PRODUCT_ROOT)), "sha256": sha256(FROZEN_FACTS)},
        },
        "output": {"path": str(output.relative_to(PRODUCT_ROOT)), "sha256": sha256(output)},
    }
    failures = []
    with duckdb.connect(str(output), read_only=True) as v2, \
            duckdb.connect(str(FROZEN_STAR), read_only=True) as frozen:
        v2.execute(f"ATTACH '{FROZEN_FACTS}' AS facts (READ_ONLY)")

        counts = {}
        if variant == "a":
            counts["fct_flights"] = v2.execute(
                "SELECT count(*) FROM analytics.fct_flights").fetchone()[0]
            counts["fct_marketing_flights"] = v2.execute(
                "SELECT count(*) FROM analytics.fct_marketing_flights").fetchone()[0]
        counts["flights_wide"] = v2.execute("SELECT count(*) FROM analytics.flights_wide").fetchone()[0]
        counts["marketing_flights_wide"] = v2.execute(
            "SELECT count(*) FROM analytics.marketing_flights_wide").fetchone()[0]
        expected_counts = {"fct_flights": 13_926_960, "fct_marketing_flights": 14_825_707,
                           "flights_wide": 13_926_960, "marketing_flights_wide": 14_825_707}
        expected_counts = {key: value for key, value in expected_counts.items() if key in counts}
        receipt["row_counts"] = {"observed": counts, "expected": expected_counts,
                                 "passed": counts == expected_counts}
        if not receipt["row_counts"]["passed"]:
            failures.append("row counts")

        facts_counts = {
            "flights_wide": v2.execute("SELECT count(*) FROM facts.bts.flights").fetchone()[0],
            "marketing_flights_wide": v2.execute(
                "SELECT count(*) FROM facts.bts.marketing_flights").fetchone()[0],
        }
        receipt["facts_cross_check"] = {"observed": facts_counts,
                                        "passed": all(counts[key] == value
                                                      for key, value in facts_counts.items())}
        if not receipt["facts_cross_check"]["passed"]:
            failures.append("facts cross-check")

        july = {}
        for table in ("flights_wide", "marketing_flights_wide"):
            frozen_table = ("analytics.flights_wide" if table == "flights_wide"
                            else "analytics.marketing_flights_wide")
            observed = v2.execute(f"""SELECT sum(arr_on_time), sum(cancelled), sum(diverted)
                                      FROM analytics.{table} WHERE {JULY}""").fetchone()
            reference = frozen.execute(f"""SELECT sum(on_time), sum(cancelled), sum(diverted)
                                           FROM {frozen_table} WHERE {JULY}""").fetchone()
            july[table] = {
                "observed": {"arr_on_time": observed[0], "cancelled": observed[1], "diverted": observed[2]},
                "frozen": {"arr_on_time": reference[0], "cancelled": reference[1], "diverted": reference[2]},
            }
            july[table]["passed"] = july[table]["observed"] == july[table]["frozen"]
            if not july[table]["passed"]:
                failures.append(f"July sums {table}")
        receipt["july_controls"] = july

        time_tables = ["flights_wide", "marketing_flights_wide"]
        if variant == "a":
            time_tables = ["fct_flights", "fct_marketing_flights", *time_tables]
        time_check = {}
        for table in time_tables:
            row = v2.execute(f"""SELECT
                    count(*) FILTER (WHERE cancelled = 0 AND (scheduled_departure IS NULL
                                                             OR scheduled_arrival IS NULL)),
                    count(*) FILTER (WHERE departure_block IS NULL OR departure_block = ''
                                        OR arrival_block IS NULL OR arrival_block = '')
                FROM analytics.{table}""").fetchone()
            time_check[table] = {"operated_null_time": row[0], "blank_blocks": row[1]}
            time_check[table]["passed"] = row[0] == 0 and row[1] == 0
            if not time_check[table]["passed"]:
                failures.append(f"TIME/block check {table}")
        receipt["time_and_block_columns"] = time_check

        formula_parity = {}
        for scope_name, scope in (("all", None), ("july_2024", JULY)):
            v2_operating = metric_snapshot(v2, "analytics.flights_wide", OPERATING_V2, scope)
            frozen_operating = metric_snapshot(frozen, "analytics.flights_wide", OPERATING_FROZEN, scope)
            v2_marketing = metric_snapshot(v2, "analytics.marketing_flights_wide", MARKETING_V2, scope)
            frozen_marketing = metric_snapshot(frozen, "analytics.marketing_flights_wide",
                                               MARKETING_FROZEN, scope)
            for name in OPERATING_V2:
                entry = {"scope": scope_name, "v2": v2_operating[name], "frozen": frozen_operating[name],
                         "passed": close(v2_operating[name], frozen_operating[name])}
                formula_parity[f"{name}@{scope_name}"] = entry
                if not entry["passed"]:
                    failures.append(f"metric {name} {scope_name}")
            for name in MARKETING_V2:
                entry = {"scope": scope_name, "v2": v2_marketing[name], "frozen": frozen_marketing[name],
                         "passed": close(v2_marketing[name], frozen_marketing[name])}
                formula_parity[f"{name}@{scope_name}"] = entry
                if not entry["passed"]:
                    failures.append(f"metric {name} {scope_name}")
        receipt["metric_formula_parity"] = formula_parity

        controls = official_control_queries(variant)
        control_results = []
        for index, (name, sql) in enumerate(controls):
            observed = jsonable(v2.execute(sql).fetchall())
            expected = reconciliation[index]["expected"]
            if reconciliation[index]["control"] != name:
                raise ValueError(f"Control order changed at {index}: "
                                 f"{reconciliation[index]['control']} != {name}")
            passed = len(observed) == len(expected) and all(
                len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
                for a, b in zip(observed, expected)
            )
            control_results.append({"control": name, "observed": observed, "expected": expected,
                                    "passed": passed})
            if not passed:
                failures.append(f"official control {name} #{index}")
        receipt["official_controls"] = control_results
        receipt["official_controls_passed"] = len(control_results) == 11 and all(
            item["passed"] for item in control_results)
        if not receipt["official_controls_passed"]:
            failures.append("official controls count")

        op = report["carrier_rows"]
        observed = jsonable(v2.execute(f"""SELECT operating_carrier_code, count(DISTINCT origin_code),
                count(*), sum(cancelled), sum(diverted), sum(arr_on_time),
                round(100.0 * sum(arr_on_time) / count(*), 1)
                FROM analytics.flights_wide WHERE {JULY} GROUP BY 1 ORDER BY 1""").fetchall())
        pinned = [[code, *values] for code, values in sorted(op.items())]
        receipt["operating_carrier_controls"] = {
            "observed": observed, "expected": pinned,
            "passed": len(observed) == len(pinned) and all(
                a[0] == b[0] and all(close(x, y) for x, y in zip(a[1:], b[1:]))
                for a, b in zip(observed, pinned)),
        }
        if not receipt["operating_carrier_controls"]["passed"]:
            failures.append("operating carrier controls")

    receipt["failures"] = failures
    receipt["passed"] = not failures
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("a", "b"), required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--parity", type=Path)
    parser.add_argument("--parity-only", action="store_true")
    args = parser.parse_args()
    output = args.output or OUTPUTS[args.variant]
    parity_path = args.parity or PARITIES[args.variant]
    if not args.parity_only:
        (build_a if args.variant == "a" else build_b)(output)
        print(f"built {output}")
    receipt = parity(output, args.variant)
    parity_path.parent.mkdir(parents=True, exist_ok=True)
    parity_path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"variant": args.variant, "passed": receipt["passed"],
                      "failures": receipt["failures"], "rows": receipt["row_counts"],
                      "parity": str(parity_path)}, indent=2))
    if not receipt["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
