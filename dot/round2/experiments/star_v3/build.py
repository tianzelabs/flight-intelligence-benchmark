"""Build star v3: a Kimball dimensional warehouse over the frozen BTS snapshots.

Kimball's four-step process is applied explicitly and recorded in DESIGN.md:

  1. Business process   flight operation, in two universes: the reporting
                        (operating-carrier) universe and the marketing
                        (ticketing-network) universe.
  2. Grain              one row per scheduled flight operation. It is declared
                        on both fact tables and in the MetricFlow models.
  3. Dimensions         conformed where the concept is shared: dim_date,
                        dim_carrier (operating), dim_marketing_network,
                        dim_airport with role-playing views, dim_time_block
                        (DOT local scheduled block, role-playing twice), a junk
                        dimension for cancellation/disruption, a small marketing
                        component dimension, and a delay-cause dimension.
  4. Facts              fct_flight_operations, fct_marketing_operations and the
                        derived fct_delay_equivalents (plus its marketing
                        sibling). Foreign keys, degenerate keys and additive
                        measures only; no descriptive text.

Inputs are the frozen DuckDB snapshots, opened READ_ONLY:

  dot/round2/source/star.duckdb
  dot/round2/source/facts.duckdb

Outputs are new files only:

  dot/round2/source/star-v3.duckdb
  dot/round2/experiments/star_v3/parity.json

Usage:
    .venv/bin/python dot/round2/experiments/star_v3/build.py
    .venv/bin/python dot/round2/experiments/star_v3/build.py --parity-only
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
EXPERIMENT = ROOT / "experiments/star_v3"
FROZEN_STAR = SOURCE / "star.duckdb"
FROZEN_FACTS = SOURCE / "facts.duckdb"
RECONCILIATION = ROOT / "evidence/report-reconciliation.json"
OUTPUT = SOURCE / "star-v3.duckdb"
PARITY = EXPERIMENT / "parity.json"

JULY = "flight_date >= DATE '2024-07-01' AND flight_date < DATE '2024-08-01'"
JULY_KEY = "date_key BETWEEN 20240701 AND 20240731"
JULY_DAY = "date_day >= DATE '2024-07-01' AND date_day < DATE '2024-08-01'"
CAUSE = ("carrier_delay_minutes + weather_delay_minutes + nas_delay_minutes"
         " + security_delay_minutes + late_aircraft_delay_minutes")

# DOT ArrTimeBlk / DepTimeBlk local scheduled buckets. 0001-0559 is the single
# six-hour overnight bucket; the other 18 are one-hour buckets. 2400 never
# appears in the frozen data (checked in build); 0001-0559 already spans
# midnight so no extra row is needed.
BLOCKS = [
    ("0001-0559", 1, 359, 0),
    ("0600-0659", 360, 419, 6),
    ("0700-0759", 420, 479, 7),
    ("0800-0859", 480, 539, 8),
    ("0900-0959", 540, 599, 9),
    ("1000-1059", 600, 659, 10),
    ("1100-1159", 660, 719, 11),
    ("1200-1259", 720, 779, 12),
    ("1300-1359", 780, 839, 13),
    ("1400-1459", 840, 899, 14),
    ("1500-1559", 900, 959, 15),
    ("1600-1659", 960, 1019, 16),
    ("1700-1759", 1020, 1079, 17),
    ("1800-1859", 1080, 1139, 18),
    ("1900-1959", 1140, 1199, 19),
    ("2000-2059", 1200, 1259, 20),
    ("2100-2159", 1260, 1319, 21),
    ("2200-2259", 1320, 1379, 22),
    ("2300-2359", 1380, 1439, 23),
]
BLOCK_KEY = {label: index + 1 for index, (label, *_rest) in enumerate(BLOCKS)}

CANCELLATION_REASON = {
    "A": "Carrier",
    "B": "Weather",
    "C": "National Air System",
    "D": "Security",
}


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


def minutes_to_time(minute: int) -> time:
    minute = minute % (24 * 60)
    return time(minute // 60, minute % 60)


# --------------------------------------------------------------------------
# Step 3: conformed dimensions
# --------------------------------------------------------------------------
def build_dimensions(db) -> None:
    db.execute("""
        CREATE TABLE analytics.dim_date AS
        SELECT
            CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key,
            CAST(d AS DATE)                         AS date_day,
            CAST(year(d) AS SMALLINT)               AS year,
            CAST(quarter(d) AS UTINYINT)            AS quarter,
            CAST(month(d) AS UTINYINT)              AS month,
            strftime(d, '%B')                       AS month_name,
            CAST(date_trunc('month', d) AS DATE)    AS month_start,
            CAST(day(d) AS UTINYINT)                AS day_of_month,
            CAST(isodow(d) AS UTINYINT)             AS day_of_week,
            strftime(d, '%A')                       AS day_name,
            CAST(week(d) AS UTINYINT)               AS iso_week,
            CAST(isoyear(d) AS SMALLINT)            AS iso_year,
            CAST(isodow(d) >= 6 AS BOOLEAN)         AS is_weekend
        FROM (
            SELECT unnest(generate_series(
                (SELECT min(flight_date) FROM star.analytics.fct_flights),
                (SELECT max(flight_date) FROM star.analytics.fct_flights),
                INTERVAL 1 DAY)) AS d
        )
        ORDER BY date_key
    """)

    db.execute("""
        CREATE TABLE analytics.dim_carrier AS
        WITH extra AS (
            SELECT CAST(DOT_ID_Operating_Airline AS INTEGER) AS carrier_id,
                   IATA_Code_Operating_Airline AS carrier_code,
                   Operating_Airline AS carrier_name
            FROM facts.bts.marketing_flights
            WHERE CAST(DOT_ID_Operating_Airline AS INTEGER)
                  NOT IN (SELECT carrier_id FROM star.analytics.dim_carriers)
            GROUP BY 1, 2, 3
        ), combined AS (
            SELECT CAST(carrier_id AS INTEGER) AS carrier_key, carrier_code, carrier_name
            FROM star.analytics.dim_carriers
            UNION ALL
            SELECT carrier_id, carrier_code, carrier_name FROM extra
        )
        SELECT carrier_key, carrier_code,
               CASE carrier_code
                   WHEN 'QX' THEN 'Horizon Air'
                   WHEN 'ZW' THEN 'Air Wisconsin'
                   WHEN 'YV' THEN 'Mesa Airlines'
                   WHEN 'PT' THEN 'Piedmont Airlines'
                   WHEN 'C5' THEN 'CommutAir'
                   WHEN 'G7' THEN 'GoJet Airlines'
                   ELSE carrier_name
               END AS carrier_name
        FROM combined
        ORDER BY carrier_key
    """)

    db.execute("""
        CREATE TABLE analytics.dim_marketing_network AS
        SELECT CAST(network_id AS INTEGER) AS network_key,
               network_code,
               CASE network_code
                   WHEN 'WN' THEN 'Southwest' WHEN 'HA' THEN 'Hawaiian'
                   WHEN 'DL' THEN 'Delta' WHEN 'AA' THEN 'American'
                   WHEN 'AS' THEN 'Alaska' WHEN 'UA' THEN 'United'
                   WHEN 'G4' THEN 'Allegiant' WHEN 'B6' THEN 'JetBlue'
                   WHEN 'NK' THEN 'Spirit' WHEN 'F9' THEN 'Frontier'
                   ELSE network_name END AS network_name,
               network_name AS network_legal_name
        FROM star.analytics.dim_marketing_networks
        ORDER BY network_key
    """)

    db.execute("""
        CREATE TABLE analytics.dim_airport AS
        WITH extra AS (
            SELECT DISTINCT OriginAirportID AS airport_id, Origin AS airport_code,
                            OriginCityName AS city, OriginState AS state
            FROM facts.bts.marketing_flights
            WHERE OriginAirportID NOT IN (SELECT airport_id FROM star.analytics.dim_airports)
            UNION
            SELECT DISTINCT DestAirportID, Dest, DestCityName, DestState
            FROM facts.bts.marketing_flights
            WHERE DestAirportID NOT IN (SELECT airport_id FROM star.analytics.dim_airports)
        )
        SELECT CAST(airport_id AS INTEGER) AS airport_key, airport_code, city, state
        FROM (
            SELECT airport_id, airport_code, city, state FROM star.analytics.dim_airports
            UNION ALL
            SELECT airport_id, airport_code, city, state FROM extra
        )
        ORDER BY airport_key
    """)

    rows = [(index + 1, label, start, end, minutes_to_time(start), minutes_to_time(end),
             hour, start >= 1380 or end <= 359)
            for index, (label, start, end, hour) in enumerate(BLOCKS)]
    db.execute("""CREATE TABLE analytics.dim_time_block (
        block_key      UTINYINT PRIMARY KEY,
        block_label    VARCHAR NOT NULL,
        start_minute   SMALLINT NOT NULL,
        end_minute     SMALLINT NOT NULL,
        start_time     TIME NOT NULL,
        end_time       TIME NOT NULL,
        block_hour     UTINYINT NOT NULL,
        is_overnight   BOOLEAN NOT NULL
    )""")
    db.executemany("INSERT INTO analytics.dim_time_block VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)

    db.execute("""
        CREATE TABLE analytics.dim_disruption AS
        WITH combinations AS (
            SELECT DISTINCT cancellation_code, cancelled, diverted
            FROM star.analytics.fct_flights
            UNION
            SELECT DISTINCT cancellation_code, cancelled, diverted
            FROM star.analytics.fct_marketing_flights
        )
        SELECT
            CAST(row_number() OVER (ORDER BY coalesce(cancellation_code, ''), cancelled, diverted)
                 AS UTINYINT) AS disruption_key,
            cancellation_code,
            coalesce(CASE cancellation_code
                        WHEN 'A' THEN 'Carrier'
                        WHEN 'B' THEN 'Weather'
                        WHEN 'C' THEN 'National Air System'
                        WHEN 'D' THEN 'Security'
                     END, 'Not cancelled') AS cancellation_reason,
            CAST(cancelled AS UTINYINT) AS cancelled_flag,
            CAST(diverted AS UTINYINT)  AS diverted_flag,
            CASE WHEN cancelled = 1 THEN 'cancelled'
                 WHEN diverted = 1 THEN 'diverted'
                 ELSE 'completed' END AS disruption_type
        FROM combinations
        ORDER BY disruption_key
    """)

    db.execute("""
        CREATE TABLE analytics.dim_marketing_component AS
        SELECT * FROM (VALUES
            (CAST(0 AS UTINYINT), 'mainline', 'mainline',
             'Marketing carrier operated the service itself'),
            (CAST(1 AS UTINYINT), 'partner', 'partner',
             'A branded partner operated the marketed service')
        ) AS t(component_key, component_code, component_name, component_description)
        ORDER BY component_key
    """)

    db.execute("""
        CREATE TABLE analytics.dim_delay_cause AS
        SELECT * FROM (VALUES
            (CAST(1 AS UTINYINT), 'CARRIER',       'Carrier',              '7A', 1),
            (CAST(2 AS UTINYINT), 'WEATHER',       'Extreme weather',      '7A', 2),
            (CAST(3 AS UTINYINT), 'NAS',           'National Air System',  '7A', 3),
            (CAST(4 AS UTINYINT), 'SECURITY',      'Security',             '7A', 4),
            (CAST(5 AS UTINYINT), 'LATE_AIRCRAFT', 'Late arriving aircraft', '7A', 5)
        ) AS t(cause_key, cause_code, cause_name, report_table, sort_order)
        ORDER BY cause_key
    """)

    # Role-playing dimension views. Columns are renamed to the role so an origin
    # attribute can never be selected from the destination role, and vice versa.
    db.execute("""CREATE VIEW analytics.dim_origin_airport AS
        SELECT airport_key AS origin_airport_key,
               airport_code AS origin_code,
               city AS origin_city,
               state AS origin_state
        FROM analytics.dim_airport""")
    db.execute("""CREATE VIEW analytics.dim_destination_airport AS
        SELECT airport_key AS destination_airport_key,
               airport_code AS destination_code,
               city AS destination_city,
               state AS destination_state
        FROM analytics.dim_airport""")
    db.execute("""CREATE VIEW analytics.dim_diversion_airport AS
        SELECT airport_key AS diversion_airport_key,
               airport_code AS diversion_code,
               city AS diversion_city,
               state AS diversion_state
        FROM analytics.dim_airport""")
    db.execute("""CREATE VIEW analytics.dim_scheduled_departure_block AS
        SELECT block_key AS scheduled_departure_block_key,
               block_label AS departure_block,
               start_minute AS departure_start_minute,
               end_minute AS departure_end_minute,
               start_time AS departure_start_time,
               end_time AS departure_end_time,
               block_hour AS departure_block_hour,
               is_overnight AS departure_is_overnight
        FROM analytics.dim_time_block""")
    db.execute("""CREATE VIEW analytics.dim_scheduled_arrival_block AS
        SELECT block_key AS scheduled_arrival_block_key,
               block_label AS arrival_block,
               start_minute AS arrival_start_minute,
               end_minute AS arrival_end_minute,
               start_time AS arrival_start_time,
               end_time AS arrival_end_time,
               block_hour AS arrival_block_hour,
               is_overnight AS arrival_is_overnight
        FROM analytics.dim_time_block""")


# --------------------------------------------------------------------------
# Step 4: facts
# --------------------------------------------------------------------------
def build_facts(db) -> None:
    db.execute(f"""
        CREATE TABLE analytics.fct_flight_operations AS
        WITH base AS (
            SELECT f.*,
                   CAST(strftime(f.flight_date, '%Y%m%d') AS INTEGER) AS date_key,
                   coalesce(f.cancelled, 0) AS cancelled_n,
                   coalesce(f.diverted, 0) AS diverted_n
            FROM star.analytics.fct_flights f
        )
        SELECT
            b.source_row                     AS operation_key,
            b.date_key,
            CAST(b.carrier_id AS INTEGER)    AS carrier_key,
            CAST(b.origin_id AS INTEGER)     AS origin_airport_key,
            CAST(b.dest_id AS INTEGER)       AS destination_airport_key,
            dep.block_key                    AS scheduled_departure_block_key,
            arr.block_key                    AS scheduled_arrival_block_key,
            dis.disruption_key,
            b.flight_number                  AS flight_number,
            CAST(1 AS UTINYINT)              AS scheduled_flights,
            CAST(b.on_time AS UTINYINT)      AS arr_on_time,
            CAST(b.cancelled_n = 0 AND coalesce(b.dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
            CAST(b.delayed AS UTINYINT)      AS arr_delayed_15,
            CAST(b.cancelled_n AS UTINYINT)  AS cancelled,
            CAST(b.diverted_n AS UTINYINT)   AS diverted,
            b.arrival_delay                  AS arr_delay_minutes,
            b.departure_delay                AS dep_delay_minutes,
            coalesce(b.carrier_delay, 0)        AS carrier_delay_minutes,
            coalesce(b.weather_delay, 0)        AS weather_delay_minutes,
            coalesce(b.nas_delay, 0)            AS nas_delay_minutes,
            coalesce(b.security_delay, 0)       AS security_delay_minutes,
            coalesce(b.late_aircraft_delay, 0)  AS late_aircraft_delay_minutes,
            b.distance_miles                 AS distance_miles
        FROM base b
        LEFT JOIN analytics.dim_time_block dep ON dep.block_label = b.departure_block
        LEFT JOIN analytics.dim_time_block arr ON arr.block_label = b.arrival_block
        LEFT JOIN analytics.dim_disruption dis
               ON coalesce(dis.cancellation_code, '') = coalesce(b.cancellation_code, '')
              AND dis.cancelled_flag = b.cancelled_n
              AND dis.diverted_flag = b.diverted_n
    """)

    db.execute("""
        CREATE TABLE analytics.fct_marketing_operations AS
        WITH base AS (
            SELECT f.*,
                   CAST(strftime(f.flight_date, '%Y%m%d') AS INTEGER) AS date_key,
                   coalesce(f.cancelled, 0) AS cancelled_n,
                   coalesce(f.diverted, 0) AS diverted_n
            FROM star.analytics.fct_marketing_flights f
        )
        SELECT
            b.source_row                     AS marketing_operation_key,
            b.date_key,
            CAST(b.network_id AS INTEGER)    AS network_key,
            CAST(b.operator_id AS INTEGER)   AS operating_carrier_key,
            CAST(b.origin_id AS INTEGER)     AS origin_airport_key,
            CAST(b.dest_id AS INTEGER)       AS destination_airport_key,
            dep.block_key                    AS scheduled_departure_block_key,
            arr.block_key                    AS scheduled_arrival_block_key,
            dis.disruption_key,
            CAST(b.branded_partner AS UTINYINT) AS component_key,
            div.airport_key                  AS diversion_airport_key,
            b.marketing_flight_number        AS marketing_flight_number,
            b.operating_flight_number        AS operating_flight_number,
            CAST(1 AS UTINYINT)              AS scheduled_flights,
            CAST(b.on_time AS UTINYINT)      AS arr_on_time,
            CAST(b.cancelled_n = 0 AND coalesce(b.dep_del15, 0) = 0 AS UTINYINT) AS dep_on_time,
            CAST(b.delayed AS UTINYINT)      AS arr_delayed_15,
            CAST(b.cancelled_n AS UTINYINT)  AS cancelled,
            CAST(b.diverted_n AS UTINYINT)   AS diverted,
            b.arrival_delay                  AS arr_delay_minutes,
            b.departure_delay                AS dep_delay_minutes,
            coalesce(b.carrier_delay, 0)        AS carrier_delay_minutes,
            coalesce(b.weather_delay, 0)        AS weather_delay_minutes,
            coalesce(b.nas_delay, 0)            AS nas_delay_minutes,
            coalesce(b.security_delay, 0)       AS security_delay_minutes,
            coalesce(b.late_aircraft_delay, 0)  AS late_aircraft_delay_minutes,
            b.distance_miles                 AS distance_miles,
            b.taxi_out                       AS taxi_out_minutes,
            b.taxi_in                        AS taxi_in_minutes,
            b.longest_origin_return          AS longest_origin_return_minutes,
            b.div1_longest                   AS diversion_longest_minutes
        FROM base b
        LEFT JOIN analytics.dim_time_block dep ON dep.block_label = b.departure_block
        LEFT JOIN analytics.dim_time_block arr ON arr.block_label = b.arrival_block
        LEFT JOIN analytics.dim_disruption dis
               ON coalesce(dis.cancellation_code, '') = coalesce(b.cancellation_code, '')
              AND dis.cancelled_flag = b.cancelled_n
              AND dis.diverted_flag = b.diverted_n
        LEFT JOIN analytics.dim_airport div ON div.airport_code = b.div1_airport
    """)

    # Derived fact: flight x cause, allocated equivalent flights.
    # The report's rule: every delayed arrival contributes exactly one
    # flight-equivalent, split across the five attributed causes in proportion
    # to that flight's attributed minutes. A cause with zero minutes is not
    # materialised; the rows that remain sum to 1 per attributed delayed
    # arrival, which is exactly the reference Table 7/7A numerator.
    db.execute(f"""
        CREATE TABLE analytics.fct_delay_equivalents AS
        WITH delayed AS (
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number,
                   carrier_delay_minutes AS carrier,
                   weather_delay_minutes AS weather,
                   nas_delay_minutes AS nas,
                   security_delay_minutes AS security,
                   late_aircraft_delay_minutes AS late_aircraft,
                   carrier_delay_minutes + weather_delay_minutes + nas_delay_minutes
                     + security_delay_minutes + late_aircraft_delay_minutes AS cause_total
            FROM analytics.fct_flight_operations
            WHERE arr_delayed_15 = 1
        ), unpivoted AS (
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number, cause_total,
                   CAST(1 AS UTINYINT) AS cause_key, carrier AS delay_minutes FROM delayed
            UNION ALL
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number, cause_total,
                   CAST(2 AS UTINYINT), weather FROM delayed
            UNION ALL
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number, cause_total,
                   CAST(3 AS UTINYINT), nas FROM delayed
            UNION ALL
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number, cause_total,
                   CAST(4 AS UTINYINT), security FROM delayed
            UNION ALL
            SELECT operation_key, date_key, carrier_key, origin_airport_key,
                   destination_airport_key, flight_number, cause_total,
                   CAST(5 AS UTINYINT), late_aircraft FROM delayed
        )
        SELECT
            operation_key,
            date_key,
            carrier_key,
            origin_airport_key,
            destination_airport_key,
            cause_key,
            flight_number,
            delay_minutes,
            CAST(delay_minutes::DOUBLE / nullif(cause_total, 0) AS DOUBLE) AS equivalent_flights
        FROM unpivoted
        WHERE delay_minutes > 0 AND cause_total > 0
    """)

    db.execute(f"""
        CREATE TABLE analytics.fct_marketing_delay_equivalents AS
        WITH delayed AS (
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number,
                   carrier_delay_minutes AS carrier,
                   weather_delay_minutes AS weather,
                   nas_delay_minutes AS nas,
                   security_delay_minutes AS security,
                   late_aircraft_delay_minutes AS late_aircraft,
                   carrier_delay_minutes + weather_delay_minutes + nas_delay_minutes
                     + security_delay_minutes + late_aircraft_delay_minutes AS cause_total
            FROM analytics.fct_marketing_operations
            WHERE arr_delayed_15 = 1
        ), unpivoted AS (
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number, cause_total,
                   CAST(1 AS UTINYINT) AS cause_key, carrier AS delay_minutes FROM delayed
            UNION ALL
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number, cause_total, CAST(2 AS UTINYINT), weather FROM delayed
            UNION ALL
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number, cause_total, CAST(3 AS UTINYINT), nas FROM delayed
            UNION ALL
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number, cause_total, CAST(4 AS UTINYINT), security FROM delayed
            UNION ALL
            SELECT marketing_operation_key, date_key, network_key, operating_carrier_key,
                   origin_airport_key, destination_airport_key, component_key,
                   marketing_flight_number, cause_total, CAST(5 AS UTINYINT), late_aircraft FROM delayed
        )
        SELECT
            marketing_operation_key,
            date_key,
            network_key,
            operating_carrier_key,
            origin_airport_key,
            destination_airport_key,
            component_key,
            cause_key,
            marketing_flight_number,
            delay_minutes,
            CAST(delay_minutes::DOUBLE / nullif(cause_total, 0) AS DOUBLE) AS equivalent_flights
        FROM unpivoted
        WHERE delay_minutes > 0 AND cause_total > 0
    """)


# --------------------------------------------------------------------------
# semantic catalogue: formulas, notes, validated joins, grain statements
# --------------------------------------------------------------------------
METRICS = [
    ("scheduled_flights", "sum(scheduled_flights)",
     "Every scheduled flight operation at the declared grain, one row per operation. "
     "Denominator for arrival rate, departure rate, cancellation rate and diversion rate. No exclusions."),
    ("arr_on_time_flights", "sum(arr_on_time)",
     "Operated, non-diverted arrivals less than 15 minutes late. Numerator of arrival rate; the "
     "denominator is scheduled_flights, so cancelled and diverted operations stay in the denominator."),
    ("dep_on_time_flights", "sum(dep_on_time)",
     "Operated departures with DepDel15 = 0, including departures that later divert. Cancelled operations "
     "are never on time. Denominator is scheduled_flights."),
    ("cancelled_flights", "sum(cancelled)",
     "Scheduled operations cancelled. Numerator of cancellation rate over scheduled_flights."),
    ("diverted_flights", "sum(diverted)",
     "Scheduled operations diverted. Numerator of diversion rate over scheduled_flights."),
    ("delayed_arrivals_15", "sum(arr_delayed_15)",
     "Operated, non-diverted arrivals recorded at least 15 minutes late. The delayed-arrival population "
     "for Table 7/7A equivalents."),
    ("carrier_delay_minutes", "sum(carrier_delay_minutes)",
     "Carrier-attributed delay minutes. Share-of-minutes denominator is the sum of the five cause metrics."),
    ("weather_delay_minutes", "sum(weather_delay_minutes)",
     "Extreme-weather-attributed delay minutes over the same delayed-arrival population."),
    ("nas_delay_minutes", "sum(nas_delay_minutes)",
     "National Air System-attributed delay minutes over the same delayed-arrival population."),
    ("security_delay_minutes", "sum(security_delay_minutes)",
     "Security-attributed delay minutes over the same delayed-arrival population."),
    ("late_aircraft_delay_minutes", "sum(late_aircraft_delay_minutes)",
     "Late-aircraft-attributed delay minutes over the same delayed-arrival population."),
    ("equivalent_flights", "sum(equivalent_flights)",
     "Table 7/7A flight-equivalents: one delayed arrival allocated across its attributed causes in "
     "proportion to attributed minutes, so a flight's five equivalents sum to 1. Grain is flight x cause."),
    ("attributed_delay_minutes", "sum(delay_minutes)",
     "Attributed minutes carried on the flight x cause equivalents fact. Sum over causes is the flight's "
     "total attributed delay minutes."),
    ("distance_miles", "sum(distance_miles)",
     "Scheduled great-circle distance in miles, additive across operations."),
]

NOTE_TEXT = [
    ("scheduled_flights", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Constant 1 at the declared grain. scheduled_flights = sum(scheduled_flights) = count(*)."),
    ("arr_on_time", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "1 when cancelled = 0 AND diverted = 0 AND coalesce(ArrDel15, 1) = 0. Excluded from the numerator "
     "when cancelled or diverted; never removed from the scheduled denominator."),
    ("dep_on_time", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "1 when cancelled = 0 AND coalesce(DepDel15, 0) = 0. A departure that later diverts still counts, "
     "matching the DOT departure convention."),
    ("origin_airport_key", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Foreign key to the origin role. Join analytics.dim_origin_airport on origin_airport_key; never "
     "join destination attributes here."),
    ("destination_airport_key", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Foreign key to the destination role. Join analytics.dim_destination_airport on "
     "destination_airport_key."),
    ("scheduled_departure_block_key", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Foreign key to analytics.dim_scheduled_departure_block. Removes all HHMM string parsing: the DOT "
     "one-hour local scheduled departure bucket, including the 0001-0559 overnight bucket."),
    ("scheduled_arrival_block_key", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Foreign key to analytics.dim_scheduled_arrival_block. Removes all HHMM string parsing for the "
     "scheduled arrival hour."),
    ("block_label", "analytics.dim_time_block",
     "DOT local scheduled block label 'HHMM-HHMM' (for example '0600-0659'). The overnight bucket is "
     "'0001-0559'; '2300-2359' is the late-evening hour. Use start_minute/end_minute for arithmetic."),
    ("cause_key", "analytics.fct_delay_equivalents, analytics.fct_marketing_delay_equivalents",
     "Foreign key to analytics.dim_delay_cause (CARRIER, WEATHER, NAS, SECURITY, LATE_AIRCRAFT)."),
    ("equivalent_flights", "analytics.fct_delay_equivalents, analytics.fct_marketing_delay_equivalents",
     "delay_minutes / attributed minutes of the same flight. Sums to 1 per attributed delayed arrival "
     "across the five causes; the Table 7/7A numerator."),
    ("carrier_key", "analytics.fct_flight_operations",
     "Operating (reporting) carrier role. The marketing fact conforms to the same dim_carrier through "
     "operating_carrier_key."),
    ("operating_carrier_key", "analytics.fct_marketing_operations",
     "Actual operating carrier on the marketed flight; conformed to dim_carrier, distinct from network_key."),
    ("network_key", "analytics.fct_marketing_operations",
     "Marketing (ticketing) network: who sold the ticket, not who operated the flight."),
    ("component_key", "analytics.fct_marketing_operations",
     "mainline vs branded partner for the marketing network; dimension analytics.dim_marketing_component."),
    ("disruption_key", "analytics.fct_flight_operations, analytics.fct_marketing_operations",
     "Junk dimension analytics.dim_disruption holding cancellation code, cancellation reason, and the "
     "cancelled/diverted flags together."),
]

JOINS = [
    ("fct_flight_operations.date_key", "dim_date.date_key", "many-to-one"),
    ("fct_flight_operations.carrier_key", "dim_carrier.carrier_key", "many-to-one operating carrier"),
    ("fct_flight_operations.origin_airport_key", "dim_airport.airport_key", "many-to-one origin role"),
    ("fct_flight_operations.destination_airport_key", "dim_airport.airport_key", "many-to-one destination role"),
    ("fct_flight_operations.scheduled_departure_block_key", "dim_time_block.block_key", "many-to-one departure block"),
    ("fct_flight_operations.scheduled_arrival_block_key", "dim_time_block.block_key", "many-to-one arrival block"),
    ("fct_flight_operations.disruption_key", "dim_disruption.disruption_key", "many-to-one junk"),
    ("fct_marketing_operations.date_key", "dim_date.date_key", "many-to-one"),
    ("fct_marketing_operations.network_key", "dim_marketing_network.network_key", "many-to-one"),
    ("fct_marketing_operations.operating_carrier_key", "dim_carrier.carrier_key", "many-to-one operating carrier"),
    ("fct_marketing_operations.origin_airport_key", "dim_airport.airport_key", "many-to-one origin role"),
    ("fct_marketing_operations.destination_airport_key", "dim_airport.airport_key", "many-to-one destination role"),
    ("fct_marketing_operations.scheduled_departure_block_key", "dim_time_block.block_key", "many-to-one departure block"),
    ("fct_marketing_operations.scheduled_arrival_block_key", "dim_time_block.block_key", "many-to-one arrival block"),
    ("fct_marketing_operations.disruption_key", "dim_disruption.disruption_key", "many-to-one junk"),
    ("fct_marketing_operations.component_key", "dim_marketing_component.component_key", "many-to-one"),
    ("fct_marketing_operations.diversion_airport_key", "dim_airport.airport_key", "many-to-one diversion role"),
    ("fct_delay_equivalents.date_key", "dim_date.date_key", "many-to-one"),
    ("fct_delay_equivalents.carrier_key", "dim_carrier.carrier_key", "many-to-one operating carrier"),
    ("fct_delay_equivalents.origin_airport_key", "dim_airport.airport_key", "many-to-one origin role"),
    ("fct_delay_equivalents.destination_airport_key", "dim_airport.airport_key", "many-to-one destination role"),
    ("fct_delay_equivalents.cause_key", "dim_delay_cause.cause_key", "many-to-one"),
]

GRAIN = [
    ("analytics.fct_flight_operations",
     "One row per scheduled flight operation in the reporting (operating-carrier) universe."),
    ("analytics.fct_marketing_operations",
     "One row per scheduled flight operation in the marketing (ticketing-network) universe."),
    ("analytics.fct_delay_equivalents",
     "One row per delayed flight operation x attributed cause (five causes; zero-minute causes absent). "
     "Sums to one equivalent per attributed delayed arrival."),
    ("analytics.fct_marketing_delay_equivalents",
     "One row per delayed marketing operation x attributed cause; the marketing counterpart of "
     "fct_delay_equivalents, needed because one operating flight can be marketed under several networks."),
]


def semantic_objects(db) -> None:
    db.execute("CREATE TABLE semantic.metric_formulas(metric VARCHAR, formula VARCHAR, description VARCHAR)")
    db.executemany("INSERT INTO semantic.metric_formulas VALUES (?, ?, ?)", METRICS)

    db.execute("CREATE TABLE semantic.column_notes(column_name VARCHAR, relation VARCHAR, note VARCHAR)")
    db.executemany("INSERT INTO semantic.column_notes VALUES (?, ?, ?)", NOTE_TEXT)

    db.execute("CREATE TABLE semantic.validated_joins(fact_key VARCHAR, dimension_key VARCHAR, cardinality VARCHAR)")
    db.executemany("INSERT INTO semantic.validated_joins VALUES (?, ?, ?)", JOINS)

    db.execute("CREATE TABLE semantic.model_grain(model VARCHAR, grain VARCHAR)")
    db.executemany("INSERT INTO semantic.model_grain VALUES (?, ?)", GRAIN)

    db.execute("CREATE TABLE semantic.catalog(kind VARCHAR, name VARCHAR, definition JSON)")
    catalog = []
    for table, grain in GRAIN:
        catalog.append(("model", table, {"type": "model", "table": table, "grain": grain}))
    for view, description in (
        ("analytics.dim_origin_airport", "role-playing origin airport view of dim_airport"),
        ("analytics.dim_destination_airport", "role-playing destination airport view of dim_airport"),
        ("analytics.dim_diversion_airport", "role-playing diversion airport view of dim_airport"),
        ("analytics.dim_scheduled_departure_block", "role-playing departure time-block view of dim_time_block"),
        ("analytics.dim_scheduled_arrival_block", "role-playing arrival time-block view of dim_time_block"),
    ):
        catalog.append(("view", view, {"type": "view", "view": view, "description": description}))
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
        catalog.append(("metric", metric, {"type": "metric", "formula": formula, "description": description}))
    db.executemany("INSERT INTO semantic.catalog VALUES (?, ?, ?)",
                   [(kind, name, json.dumps(definition)) for kind, name, definition in catalog])


def build(output: Path = OUTPUT) -> Path:
    output.unlink(missing_ok=True)
    temporary = output.with_suffix(".building.duckdb")
    temporary.unlink(missing_ok=True)
    with duckdb.connect(str(temporary)) as db:
        db.execute(f"ATTACH '{FROZEN_STAR}' AS star (READ_ONLY)")
        db.execute(f"ATTACH '{FROZEN_FACTS}' AS facts (READ_ONLY)")
        db.execute("CREATE SCHEMA analytics")
        db.execute("CREATE SCHEMA semantic")

        build_dimensions(db)
        build_facts(db)
        semantic_objects(db)

        # Validate the DOT block set covers every observed label and that 2400
        # never appears (it would need its own row).
        observed = db.execute("""
            SELECT DISTINCT block FROM (
                SELECT departure_block AS block FROM star.analytics.fct_flights
                UNION SELECT arrival_block FROM star.analytics.fct_flights
                UNION SELECT departure_block FROM star.analytics.fct_marketing_flights
                UNION SELECT arrival_block FROM star.analytics.fct_marketing_flights)
        """).fetchall()
        observed = {row[0] for row in observed if row[0]}
        missing = observed - set(BLOCK_KEY)
        if missing:
            raise RuntimeError(f"dim_time_block missing observed DOT blocks: {sorted(missing)}")

        db.execute("""CREATE TABLE semantic.snapshot AS SELECT current_timestamp AS built_at,
            ?::JSON AS provenance""", [json.dumps({
                "design": "Kimball four-step; see DESIGN.md",
                "inputs": {"star": str(FROZEN_STAR.relative_to(PRODUCT_ROOT)),
                           "facts": str(FROZEN_FACTS.relative_to(PRODUCT_ROOT))},
                "output": str(output.relative_to(PRODUCT_ROOT)),
                "rows": {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                         for table in ("analytics.fct_flight_operations",
                                       "analytics.fct_marketing_operations",
                                       "analytics.fct_delay_equivalents",
                                       "analytics.fct_marketing_delay_equivalents")},
            })])
        db.execute("CHECKPOINT")
    temporary.replace(output)
    return output


# --------------------------------------------------------------------------
# parity gate
# --------------------------------------------------------------------------
OPERATING_V3 = {
    "arr_on_time_flights": "sum(arr_on_time)",
    "dep_on_time_flights": "sum(dep_on_time)",
    "scheduled_flights": "sum(scheduled_flights)",
    "arr_on_time_rate": "sum(arr_on_time)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "dep_on_time_rate": "sum(dep_on_time)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "cancellation_rate": "sum(cancelled)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "diversion_rate": "sum(diverted)::DOUBLE / nullif(sum(scheduled_flights), 0)",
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
MARKETING_V3 = {
    "marketed_flights": "sum(scheduled_flights)",
    "marketed_arr_on_time_flights": "sum(arr_on_time)",
    "marketed_arr_on_time_rate": "sum(arr_on_time)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "marketed_dep_on_time_flights": "sum(dep_on_time)",
    "marketed_dep_on_time_rate": "sum(dep_on_time)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "marketed_cancelled_flights": "sum(cancelled)",
    "marketed_cancellation_rate": "sum(cancelled)::DOUBLE / nullif(sum(scheduled_flights), 0)",
    "marketed_diversion_rate": "sum(diverted)::DOUBLE / nullif(sum(scheduled_flights), 0)",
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


CAUSE_FROZEN = ("carrier_delay + weather_delay + nas_delay + security_delay"
                " + late_aircraft_delay")


def frac_frozen(column):
    return (f"sum({column}::DOUBLE / nullif({CAUSE_FROZEN}, 0)) FILTER (WHERE delayed = 1)")


def official_control_queries():
    def incident(network, number, flight_date, origin, destination):
        return (f"(network_code = '{network}' AND marketing_flight_number = '{number}' "
                f"AND date_day = DATE '{flight_date}' AND origin_code = '{origin}' "
                f"AND destination_code = '{destination}')")

    wide = """
        SELECT f.*, d.date_day, n.network_code, o.origin_code,
               dst.destination_code, c.carrier_code AS operating_carrier_code,
               b.departure_block, ab.arrival_block
        FROM analytics.fct_marketing_operations f
        JOIN analytics.dim_date d ON f.date_key = d.date_key
        JOIN analytics.dim_marketing_network n ON f.network_key = n.network_key
        JOIN analytics.dim_origin_airport o ON f.origin_airport_key = o.origin_airport_key
        JOIN analytics.dim_destination_airport dst ON f.destination_airport_key = dst.destination_airport_key
        JOIN analytics.dim_carrier c ON f.operating_carrier_key = c.carrier_key
        JOIN analytics.dim_scheduled_departure_block b ON f.scheduled_departure_block_key = b.scheduled_departure_block_key
        JOIN analytics.dim_scheduled_arrival_block ab ON f.scheduled_arrival_block_key = ab.scheduled_arrival_block_key
    """
    operating = """
        SELECT f.*, d.date_day, o.origin_code, dst.destination_code,
               c.carrier_code AS operating_carrier_code,
               b.departure_block, ab.arrival_block
        FROM analytics.fct_flight_operations f
        JOIN analytics.dim_date d ON f.date_key = d.date_key
        JOIN analytics.dim_origin_airport o ON f.origin_airport_key = o.origin_airport_key
        JOIN analytics.dim_destination_airport dst ON f.destination_airport_key = dst.destination_airport_key
        JOIN analytics.dim_carrier c ON f.carrier_key = c.carrier_key
        JOIN analytics.dim_scheduled_departure_block b ON f.scheduled_departure_block_key = b.scheduled_departure_block_key
        JOIN analytics.dim_scheduled_arrival_block ab ON f.scheduled_arrival_block_key = ab.scheduled_arrival_block_key
    """
    hours = f"""
        WITH operating AS ({operating}),
        v AS (
            SELECT 'ARR' AS event, destination_code AS airport, arrival_block AS block, arr_on_time AS good
            FROM operating WHERE {JULY_DAY} AND destination_code IN ('ATL','DEN','EWR')
            UNION ALL
            SELECT 'DEP', origin_code, departure_block, dep_on_time
            FROM operating WHERE {JULY_DAY} AND origin_code IN ('ATL','DEN','EWR')
        ), stats AS (
            SELECT event, airport, block, count(*) AS scheduled, sum(good) AS on_time
            FROM v WHERE block IN ('0600-0659','0900-0959') GROUP BY ALL
        )
    """
    overnight = f"""
        WITH operating AS ({operating}),
        v AS (
            SELECT 'ARR' AS event, destination_code AS airport, arrival_block AS block, arr_on_time AS good
            FROM operating WHERE {JULY_DAY} AND destination_code IN ('ATL','DEN')
            UNION ALL
            SELECT 'DEP', origin_code, departure_block, dep_on_time
            FROM operating WHERE {JULY_DAY} AND origin_code IN ('ATL','DEN')
        ), stats AS (
            SELECT event, airport, block, count(*) AS scheduled, sum(good) AS on_time
            FROM v WHERE block IN ('2300-2359','0001-0559') GROUP BY ALL
        )
    """
    return [
        ("marketing-monthly",
         f"""WITH market AS ({wide})
             SELECT month(date_day), count(*), sum(cancelled)
             FROM market WHERE date_day BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
             GROUP BY 1 ORDER BY 1"""),
        ("marketing-monthly",
         f"""WITH market AS ({wide})
             SELECT month(date_day), count(*), sum(arr_on_time), sum(cancelled), sum(diverted)
             FROM market WHERE date_day BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
             GROUP BY 1 ORDER BY 1"""),
        ("delta-components",
         f"""WITH market AS ({wide})
             SELECT month(date_day), component_key::INTEGER, count(*), sum(cancelled)
             FROM market WHERE network_code = 'DL'
               AND date_day BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
             GROUP BY 1, 2 ORDER BY 1, 2"""),
        ("1B-monthly",
         f"""WITH market AS ({wide})
             SELECT network_code, coalesce(month(date_day), 8),
                    round(100.0 * sum(arr_on_time) / count(*), 1)
             FROM market WHERE date_day BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
               AND network_code IN ('AA','AS','DL')
             GROUP BY GROUPING SETS ((network_code, month(date_day)), (network_code))
             ORDER BY 1, 2"""),
        ("1B-monthly",
         f"""WITH market AS ({wide})
             SELECT component_key::INTEGER, coalesce(month(date_day), 8),
                    round(100.0 * sum(arr_on_time) / count(*), 1)
             FROM market WHERE network_code = 'AS'
               AND date_day BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
             GROUP BY GROUPING SETS ((component_key, month(date_day)), (component_key))
             ORDER BY 1, 2"""),
        ("3-4-hours",
         hours + """SELECT event, airport, block, round(100.0 * on_time / scheduled, 1)
                    FROM stats ORDER BY 1, 2, 3"""),
        ("3-4-overnight",
         overnight + """SELECT event, airport, round(100.0 * sum(on_time) / sum(scheduled), 1)
                        FROM stats GROUP BY 1, 2 ORDER BY 1, 2"""),
        ("7-AS",
         f"""WITH market AS ({wide})
             SELECT component_key::INTEGER, count(*), sum(arr_on_time), sum(cancelled), sum(diverted),
                    round(sum(nas_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)),
                    round(sum(late_aircraft_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1))
             FROM market WHERE {JULY_DAY} AND network_code = 'AS' GROUP BY 1 ORDER BY 1"""),
        ("7A-causes",
         f"""SELECT count(*), sum(arr_on_time), sum(cancelled), sum(diverted),
                    round(sum(carrier_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)),
                    round(sum(weather_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)),
                    round(sum(nas_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)),
                    round(sum(security_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1)),
                    round(sum(late_aircraft_delay_minutes::DOUBLE / nullif({CAUSE}, 0)) FILTER (WHERE arr_delayed_15 = 1))
             FROM analytics.fct_flight_operations WHERE {JULY_KEY}"""),
        ("8-records",
         f"""WITH market AS ({wide})
             SELECT network_code, operating_carrier_code, marketing_flight_number,
                    CASE WHEN diversion_airport_key IS NOT NULL THEN (SELECT airport_code FROM analytics.dim_airport
                         WHERE airport_key = market.diversion_airport_key)
                         WHEN taxi_in_minutes = greatest(taxi_in_minutes, taxi_out_minutes, longest_origin_return_minutes)
                         THEN destination_code ELSE origin_code END,
                    greatest(diversion_longest_minutes, taxi_in_minutes, taxi_out_minutes, longest_origin_return_minutes)
             FROM market
             WHERE {incident('DL', '3703', '2024-07-16', 'SLC', 'OKC')}
                OR {incident('UA', '747', '2024-07-13', 'SEA', 'ORD')}
                OR {incident('AS', '397', '2024-07-08', 'MCO', 'SAN')}
                OR {incident('UA', '6162', '2024-07-13', 'RIC', 'IAH')}
             ORDER BY 1, 3"""),
        ("operating-july",
         """SELECT c.carrier_code, count(DISTINCT f.origin_airport_key), count(*), sum(f.cancelled),
                   sum(f.diverted), sum(f.arr_on_time),
                   round(100.0 * sum(f.arr_on_time) / count(*), 1)
            FROM analytics.fct_flight_operations f
            JOIN analytics.dim_carrier c ON f.carrier_key = c.carrier_key
            JOIN analytics.dim_date d ON f.date_key = d.date_key
            WHERE d.date_day >= DATE '2024-07-01' AND d.date_day < DATE '2024-08-01'
            GROUP BY 1 ORDER BY 1"""),
    ]


def parity(output: Path = OUTPUT) -> dict:
    reconciliation = json.loads(RECONCILIATION.read_text())
    receipt = {
        "variant": "star_v3_kimball",
        "built_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "inputs": {
            "star": {"path": str(FROZEN_STAR.relative_to(PRODUCT_ROOT)), "sha256": sha256(FROZEN_STAR)},
            "facts": {"path": str(FROZEN_FACTS.relative_to(PRODUCT_ROOT)), "sha256": sha256(FROZEN_FACTS)},
        },
        "output": {"path": str(output.relative_to(PRODUCT_ROOT)), "sha256": sha256(output)},
    }
    failures = []
    with duckdb.connect(str(output), read_only=True) as v3, \
            duckdb.connect(str(FROZEN_STAR), read_only=True) as frozen:
        v3.execute(f"ATTACH '{FROZEN_FACTS}' AS facts (READ_ONLY)")

        counts = {
            "fct_flight_operations": v3.execute("SELECT count(*) FROM analytics.fct_flight_operations").fetchone()[0],
            "fct_marketing_operations": v3.execute("SELECT count(*) FROM analytics.fct_marketing_operations").fetchone()[0],
            "fct_delay_equivalents": v3.execute("SELECT count(*) FROM analytics.fct_delay_equivalents").fetchone()[0],
            "fct_marketing_delay_equivalents": v3.execute(
                "SELECT count(*) FROM analytics.fct_marketing_delay_equivalents").fetchone()[0],
        }
        expected_counts = {"fct_flight_operations": 13_926_960, "fct_marketing_operations": 14_825_707}
        receipt["row_counts"] = {"observed": counts, "expected": expected_counts,
                                 "passed": all(counts[key] == value for key, value in expected_counts.items())}
        if not receipt["row_counts"]["passed"]:
            failures.append("row counts")

        facts_counts = {
            "fct_flight_operations": v3.execute("SELECT count(*) FROM facts.bts.flights").fetchone()[0],
            "fct_marketing_operations": v3.execute(
                "SELECT count(*) FROM facts.bts.marketing_flights").fetchone()[0],
        }
        receipt["facts_cross_check"] = {
            "observed": facts_counts,
            "passed": all(counts[key] == value for key, value in facts_counts.items()),
        }
        if not receipt["facts_cross_check"]["passed"]:
            failures.append("facts cross-check")

        # July control sums against the frozen wide projections.
        july = {}
        for fact, wide in (("fct_flight_operations", "analytics.flights_wide"),
                           ("fct_marketing_operations", "analytics.marketing_flights_wide")):
            observed = v3.execute(f"""SELECT sum(arr_on_time), sum(cancelled), sum(diverted)
                                      FROM analytics.{fact}
                                      WHERE date_key BETWEEN 20240701 AND 20240731"""
                                  ).fetchone()
            reference = frozen.execute(f"""SELECT sum(on_time), sum(cancelled), sum(diverted)
                                           FROM {wide}
                                           WHERE flight_date >= DATE '2024-07-01' AND flight_date < DATE '2024-08-01'"""
                                       ).fetchone()
            july[fact] = {
                "observed": {"arr_on_time": observed[0], "cancelled": observed[1], "diverted": observed[2]},
                "frozen": {"arr_on_time": reference[0], "cancelled": reference[1], "diverted": reference[2]},
            }
            july[fact]["passed"] = july[fact]["observed"] == july[fact]["frozen"]
            if not july[fact]["passed"]:
                failures.append(f"July sums {fact}")
        receipt["july_controls"] = july

        # Foreign keys and role-playing block references must be complete.
        key_checks = {}
        for fact in ("fct_flight_operations", "fct_marketing_operations"):
            row = v3.execute(f"""
                SELECT count(*) FILTER (WHERE scheduled_departure_block_key IS NULL
                                          OR scheduled_arrival_block_key IS NULL),
                       count(*) FILTER (WHERE disruption_key IS NULL)
                FROM analytics.{fact}""").fetchone()
            key_checks[fact] = {"null_block_key": row[0], "null_disruption_key": row[1],
                                "passed": row[0] == 0 and row[1] == 0}
            if not key_checks[fact]["passed"]:
                failures.append(f"key completeness {fact}")
        receipt["key_completeness"] = key_checks

        # Metric-formula parity against the frozen projections.
        formula_parity = {}
        for scope_name, scope_v3, scope_frozen in (
                ("all", None, None),
                ("july_2024", JULY_KEY, JULY)):
            v3_operating = metric_snapshot(v3, "analytics.fct_flight_operations", OPERATING_V3, scope_v3)
            frozen_operating = metric_snapshot(frozen, "analytics.flights_wide", OPERATING_FROZEN, scope_frozen)
            v3_marketing = metric_snapshot(v3, "analytics.fct_marketing_operations", MARKETING_V3, scope_v3)
            frozen_marketing = metric_snapshot(frozen, "analytics.marketing_flights_wide", MARKETING_FROZEN, scope_frozen)
            for name in OPERATING_V3:
                entry = {"scope": scope_name, "v3": v3_operating[name], "frozen": frozen_operating[name],
                         "passed": close(v3_operating[name], frozen_operating[name])}
                formula_parity[f"{name}@{scope_name}"] = entry
                if not entry["passed"]:
                    failures.append(f"metric {name} {scope_name}")
            for name in MARKETING_V3:
                entry = {"scope": scope_name, "v3": v3_marketing[name], "frozen": frozen_marketing[name],
                         "passed": close(v3_marketing[name], frozen_marketing[name])}
                formula_parity[f"{name}@{scope_name}"] = entry
                if not entry["passed"]:
                    failures.append(f"metric {name} {scope_name}")
        receipt["metric_formula_parity"] = formula_parity

        # Equivalents parity: the allocated fact must reproduce the reference
        # Table 7/7A numerators exactly (to floating tolerance).
        equivalents = {}
        checks = [
            ("operating_nas_july", "analytics.fct_delay_equivalents", "NAS", JULY_KEY,
             frozen.execute(f"SELECT {frac_frozen('nas_delay')} FROM analytics.flights_wide WHERE {JULY}").fetchone()[0]),
            ("operating_late_july", "analytics.fct_delay_equivalents", "LATE_AIRCRAFT", JULY_KEY,
             frozen.execute(f"SELECT {frac_frozen('late_aircraft_delay')} FROM analytics.flights_wide WHERE {JULY}").fetchone()[0]),
            ("marketing_as_nas_july", "analytics.fct_marketing_delay_equivalents", "NAS",
             f"{JULY_KEY} AND network_key = 19930",
             frozen.execute(f"SELECT {frac_frozen('nas_delay')} FROM analytics.marketing_flights_wide "
                            f"WHERE {JULY} AND network_code = 'AS'").fetchone()[0]),
        ]
        for name, table, cause, scope, expected in checks:
            observed = v3.execute(f"""
                SELECT sum(e.equivalent_flights) FROM {table} e
                JOIN analytics.dim_delay_cause c ON e.cause_key = c.cause_key
                WHERE c.cause_code = '{cause}' AND {scope}""").fetchone()[0]
            entry = {"scope": scope, "cause": cause, "v3": observed, "frozen": expected,
                     "passed": observed is not None and abs(observed - expected) <= 1e-6}
            equivalents[name] = entry
            if not entry["passed"]:
                failures.append(f"equivalents {name}")
        receipt["equivalents_parity"] = equivalents

        # Official controls (11) from the frozen reconciliation file.
        controls = official_control_queries()
        control_results = []
        for index, (name, sql) in enumerate(controls):
            observed = jsonable(v3.execute(sql).fetchall())
            expected = reconciliation[index]["expected"]
            if reconciliation[index]["control"] != name:
                raise ValueError(f"Control order changed at {index}: "
                                 f"{reconciliation[index]['control']} != {name}")
            passed = len(observed) == len(expected) and all(
                len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
                for a, b in zip(observed, expected))
            control_results.append({"control": name, "observed": observed, "expected": expected, "passed": passed})
            if not passed:
                failures.append(f"official control {name} #{index}")
        receipt["official_controls"] = control_results

        # Warehouse object inventory.
        receipt["objects"] = {
            "tables": [r[0] for r in v3.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'analytics' "
                "AND table_type = 'BASE TABLE' ORDER BY 1").fetchall()],
            "views": [r[0] for r in v3.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'analytics' "
                "AND table_type = 'VIEW' ORDER BY 1").fetchall()],
            "semantic": [r[0] for r in v3.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'semantic' "
                "ORDER BY 1").fetchall()],
        }

    receipt["passed"] = not failures
    receipt["failures"] = failures
    PARITY.parent.mkdir(parents=True, exist_ok=True)
    PARITY.write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--parity-only", action="store_true")
    args = parser.parse_args()
    if not args.parity_only:
        build()
    receipt = parity()
    print(json.dumps({"passed": receipt["passed"], "failures": receipt["failures"],
                      "output": receipt["output"]}, indent=2))
    if not receipt["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
