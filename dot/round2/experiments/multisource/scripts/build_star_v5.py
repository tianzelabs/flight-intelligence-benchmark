"""Build star v5: the multi-source Kimball star.

Dimensions are conformed across the three sources:
    dim_date, dim_airport (IATA + ICAO + DOT id + station bridge), dim_carrier
    (DOT id + IATA + name), dim_weather_station, the v4.1 junk/role-playing
    dimensions.
Facts at native grains:
    fct_flight_operations, fct_marketing_operations, fct_delay_equivalents,
    fct_marketing_delay_equivalents, fct_tarmac_incident   (v4.1, unchanged)
    fct_hourly_weather        station x UTC hour, with local-date/hour derived
    fct_segment_traffic       carrier x origin x destination x aircraft, month
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
SOURCE = ROOT / "source"
TARGET = SOURCE / "star-v5.duckdb"
RAW = SOURCE / "raw-multisource.duckdb"
V41 = SOURCE / "star-v4.1.duckdb"

# July 2024 civil offset in hours, per station id.
OFFSETS = {
    "72219013874": -4, "72509014739": -4, "72314013881": -4, "72405013743": -4,
    "72503014732": -4, "72205012815": -4,
    "72565003017": -5, "72259003927": -5, "72658014922": -5, "72530094846": -5,
    "72386023169": -7, "72295023174": -7, "72278023183": -7, "72793024233": -7,
    "72494023234": -7,
}
AIRPORTS = {
    "72219013874": "ATL", "72509014739": "BOS", "72314013881": "CLT", "72405013743": "DCA",
    "72503014732": "LGA", "72205012815": "MCO", "72565003017": "DEN", "72259003927": "DFW",
    "72658014922": "MSP", "72530094846": "ORD", "72386023169": "LAS", "72295023174": "LAX",
    "72278023183": "PHX", "72793024233": "SEA", "72494023234": "SFO",
}
KEEP = ["fct_flight_operations", "fct_marketing_operations", "fct_delay_equivalents",
        "fct_marketing_delay_equivalents", "fct_tarmac_incident",
        "dim_date", "dim_carrier", "dim_airport", "dim_marketing_network",
        "dim_marketing_component", "dim_time_block", "dim_disruption", "dim_delay_cause",
        "dim_tarmac_type", "dim_scheduled_departure_block", "dim_scheduled_arrival_block"]


def main() -> None:
    TARGET.unlink(missing_ok=True)
    connection = duckdb.connect(str(TARGET))
    connection.execute("ATTACH ? AS raw (READ_ONLY)", [str(RAW)])
    connection.execute("ATTACH ? AS v41 (READ_ONLY)", [str(V41)])
    connection.execute("CREATE SCHEMA analytics")

    # ---------------------------------------------------------------- carry over
    for table in KEEP:
        connection.execute(
            f"CREATE TABLE analytics.{table} AS SELECT * FROM v41.analytics.{table}")
    connection.execute("ALTER TABLE analytics.dim_date ADD COLUMN month_key INTEGER")
    connection.execute("UPDATE analytics.dim_date SET month_key = year::INTEGER * 100 + month::INTEGER")

    # -------------------------------------------------------- conformed airport
    connection.execute("ALTER TABLE analytics.dim_airport ADD COLUMN icao_code VARCHAR")
    connection.execute("ALTER TABLE analytics.dim_airport ADD COLUMN latitude DOUBLE")
    connection.execute("ALTER TABLE analytics.dim_airport ADD COLUMN longitude DOUBLE")
    connection.execute("ALTER TABLE analytics.dim_airport ADD COLUMN elevation_m DOUBLE")

    # The 15 weather airports get ICAO + coordinates.
    connection.execute("""
        UPDATE analytics.dim_airport AS a SET
            icao_code = m.icao, latitude = m.lat, longitude = m.lon,
            elevation_m = m.elev
        FROM (SELECT * FROM (VALUES
            ('ATL','KATL',33.62972,-84.44224,308.2),('BOS','KBOS',42.36111,-71.01056,6.1),
            ('CLT','KCLT',35.22333,-80.95444,222.6),('DCA','KDCA',38.84694,-77.03500,4.1),
            ('LGA','KLGA',40.77944,-73.88000,3.0),('MCO','KMCO',28.41806,-81.32444,27.1),
            ('DEN','KDEN',39.84694,-104.65611,1647.2),('DFW','KDFW',32.89694,-97.02222,165.7),
            ('MSP','KMSP',44.88472,-93.23111,254.5),('ORD','KORD',41.96000,-87.93194,204.8),
            ('LAS','KLAS',36.07194,-115.16333,662.8),('LAX','KLAX',33.93806,-118.38694,29.7),
            ('PHX','KPHX',33.42778,-112.00389,339.2),('SEA','KSEA',47.44472,-122.31389,112.5),
            ('SFO','KSFO',37.61972,-122.36611,3.2)) t(code, icao, lat, lon, elev)) AS m
        WHERE a.airport_code = m.code
    """)
    # Airports that only T-100 carries get a conformed member (no weather).
    connection.execute("""
        WITH known AS (SELECT airport_id FROM analytics.dim_airport),
        extra AS (
            SELECT airport_id, any_value(code) AS code, any_value(city) AS city,
                   any_value(state) AS state
            FROM (
                SELECT origin_airport_id::INTEGER AS airport_id, origin AS code,
                       origin_city_name AS city, origin_state_abr AS state FROM raw.t100.segments
                UNION ALL
                SELECT dest_airport_id::INTEGER, dest, dest_city_name, dest_state_abr
                FROM raw.t100.segments)
            WHERE airport_id IS NOT NULL AND airport_id NOT IN (SELECT airport_id FROM known)
            GROUP BY airport_id),
        numbered AS (
            SELECT *, (SELECT max(airport_key) FROM analytics.dim_airport)
                       + row_number() OVER (ORDER BY airport_id) AS airport_key
            FROM extra)
        INSERT INTO analytics.dim_airport
            (airport_key, airport_id, airport_code, city, state, icao_code, latitude, longitude, elevation_m)
        SELECT airport_key, airport_id, code, city, state, NULL, NULL, NULL, NULL FROM numbered
    """)

    # --------------------------------------------------------- conformed carrier
    connection.execute("""
        WITH known AS (SELECT dot_id FROM analytics.dim_carrier),
        extra AS (
            SELECT airline_id::INTEGER AS dot_id, any_value(carrier) AS carrier_code,
                   any_value(unique_carrier_name) AS carrier_name
            FROM raw.t100.segments
            WHERE airline_id IS NOT NULL AND airline_id::INTEGER NOT IN (SELECT dot_id FROM known)
            GROUP BY airline_id),
        numbered AS (
            SELECT *, (SELECT max(carrier_key) FROM analytics.dim_carrier)
                       + row_number() OVER (ORDER BY dot_id) AS carrier_key FROM extra)
        INSERT INTO analytics.dim_carrier
            (carrier_key, carrier_code, dot_id, iata_code, carrier_name, carrier_short_name)
        SELECT carrier_key, carrier_code, dot_id, carrier_code, carrier_name, carrier_name FROM numbered
    """)

    # -------------------------------------------------- weather station dimension
    connection.execute("""
        CREATE TABLE analytics.dim_weather_station AS
        SELECT row_number() OVER (ORDER BY icao_code) AS station_key, * FROM (
            SELECT USAF || WBAN AS station_id, USAF AS usaf, WBAN AS wban, ICAO AS icao_code,
                   "STATION NAME" AS station_name, "STATE" AS state,
                   TRY_CAST("LAT" AS DOUBLE) AS latitude, TRY_CAST("LON" AS DOUBLE) AS longitude,
                   TRY_CAST("ELEV(M)" AS DOUBLE) AS elevation_m
            FROM raw.noaa.stations)
    """)
    connection.execute("ALTER TABLE analytics.dim_weather_station ADD COLUMN utc_offset_hours INTEGER")
    connection.execute("ALTER TABLE analytics.dim_weather_station ADD COLUMN iata_code VARCHAR")
    for station_id, offset in OFFSETS.items():
        connection.execute(
            "UPDATE analytics.dim_weather_station SET utc_offset_hours = ?, iata_code = ? "
            "WHERE station_id = ?", [offset, AIRPORTS[station_id], station_id])
    connection.execute("""
        CREATE TABLE analytics.bridge_airport_weather AS
        SELECT a.airport_key, s.station_key
        FROM analytics.dim_airport a
        JOIN analytics.dim_weather_station s ON a.airport_code = s.iata_code
    """)

    # ------------------------------------------------------- hourly weather fact
    connection.execute("""
        CREATE TABLE analytics.fct_hourly_weather AS
        WITH parsed AS (
            SELECT STATION AS station_id,
                   date_trunc('hour', "DATE"::TIMESTAMP) AS observation_hour,
                   TRY_CAST(split_part(TMP, ',', 1) AS INTEGER) AS temp_tenths,
                   TRY_CAST(split_part(DEW, ',', 1) AS INTEGER) AS dew_tenths,
                   TRY_CAST(split_part(WND, ',', 4) AS INTEGER) AS wind_tenths,
                   TRY_CAST(split_part(VIS, ',', 1) AS INTEGER) AS visibility_m,
                   TRY_CAST(split_part(CIG, ',', 1) AS INTEGER) AS ceiling_m,
                   TRY_CAST(split_part(AA1, ',', 1) AS INTEGER) AS precip_tenths_mm,
                   (regexp_matches(coalesce(REM, ''), '(^| )TS( |$)')
                    OR split_part(MW1, ',', 1) IN ('17','29','95','96','97')
                    OR split_part(AW1, ',', 1) IN ('17','29','95','96','97')) AS thunder
            FROM raw.noaa.observations),
        tidy AS (
            SELECT station_id, observation_hour,
                   CASE WHEN temp_tenths IN (9999, -9999) THEN NULL ELSE temp_tenths / 10.0 END AS temp_c,
                   CASE WHEN dew_tenths IN (9999, -9999) THEN NULL ELSE dew_tenths / 10.0 END AS dewpoint_c,
                   CASE WHEN wind_tenths IN (9999, -9999) THEN NULL ELSE wind_tenths / 10.0 END AS wind_speed_mps,
                   CASE WHEN visibility_m IN (999999, 99999) THEN NULL ELSE visibility_m END AS visibility_m,
                   CASE WHEN ceiling_m IN (99999, 999999) THEN NULL ELSE ceiling_m END AS ceiling_m,
                   CASE WHEN precip_tenths_mm IN (9999, -9999) THEN NULL
                        ELSE precip_tenths_mm / 10.0 END AS precip_mm,
                   thunder
            FROM parsed)
        SELECT s.station_key, w.station_id, w.observation_hour,
               CAST(strftime(w.observation_hour + to_hours(s.utc_offset_hours), '%Y%m%d') AS INTEGER)
                   AS local_date_key,
               CAST(extract(hour FROM w.observation_hour + to_hours(s.utc_offset_hours)) AS INTEGER)
                   AS local_hour,
               CAST(strftime(w.observation_hour, '%Y%m%d') AS INTEGER) AS date_key,
               CAST(extract(hour FROM w.observation_hour) AS INTEGER) AS hour_utc,
               count(*) AS observations,
               round(avg(w.temp_c), 1) AS temp_c,
               round(avg(w.dewpoint_c), 1) AS dewpoint_c,
               round(max(w.wind_speed_mps), 1) AS wind_speed_mps,
               min(w.visibility_m) AS visibility_m,
               min(w.ceiling_m) AS ceiling_m,
               round(max(w.precip_mm), 1) AS precip_mm,
               bool_or(w.thunder) AS is_thunderstorm,
               (max(w.precip_mm) >= 0.2) AS is_precipitation,
               (min(w.ceiling_m) < 300) AS is_low_ceiling,
               (min(w.visibility_m) < 4800) AS is_low_visibility
        FROM tidy w
        JOIN analytics.dim_weather_station s ON s.station_id = w.station_id
        GROUP BY 1, 2, 3, s.utc_offset_hours
    """)

    # ------------------------------------------------------ segment traffic fact
    connection.execute("""
        CREATE TABLE analytics.fct_segment_traffic AS
        SELECT
            row_number() OVER () AS segment_key,
            c.carrier_key,
            o.airport_key AS origin_airport_key,
            d.airport_key AS destination_airport_key,
            t.year::INTEGER * 100 + t.month::INTEGER AS month_key,
            (t.year::INTEGER * 10000 + t.month::INTEGER * 100 + 1) AS date_key,
            t.carrier AS carrier_code,
            t.origin,
            t.dest,
            t.aircraft_type AS aircraft_type_code,
            t.aircraft_group::INTEGER AS aircraft_group,
            t.aircraft_config::INTEGER AS aircraft_config,
            t.departures_scheduled::DOUBLE AS departures_scheduled,
            t.departures_performed::DOUBLE AS departures_performed,
            t.seats::DOUBLE AS seats,
            t.passengers::DOUBLE AS passengers,
            t.freight::DOUBLE AS freight_pounds,
            t.mail::DOUBLE AS mail_pounds,
            t.distance::DOUBLE AS distance_miles,
            t.air_time::DOUBLE AS air_time_minutes,
            t.payload::DOUBLE AS payload_pounds,
            t.class AS service_class
        FROM raw.t100.segments t
        JOIN analytics.dim_carrier c ON c.dot_id = t.airline_id::INTEGER
        JOIN analytics.dim_airport o ON o.airport_id = t.origin_airport_id::INTEGER
        JOIN analytics.dim_airport d ON d.airport_id = t.dest_airport_id::INTEGER
    """)

    # ------------------------------------------------------------------ role views
    connection.execute("""
        CREATE VIEW analytics.dim_origin_airport AS
        SELECT airport_key AS origin_airport_key, airport_code AS origin_code,
               city AS origin_city, state AS origin_state,
               icao_code AS origin_icao, latitude AS origin_latitude,
               longitude AS origin_longitude FROM analytics.dim_airport;
        CREATE VIEW analytics.dim_destination_airport AS
        SELECT airport_key AS destination_airport_key, airport_code AS destination_code,
               city AS destination_city, state AS destination_state,
               icao_code AS destination_icao, latitude AS destination_latitude,
               longitude AS destination_longitude FROM analytics.dim_airport;
        CREATE VIEW analytics.dim_diversion_airport AS
        SELECT airport_key AS diversion_airport_key, airport_code AS diversion_code,
               city AS diversion_city, state AS diversion_state FROM analytics.dim_airport;
        CREATE VIEW analytics.dim_tarmac_airport AS
        SELECT airport_key AS tarmac_airport_key, airport_code AS tarmac_code,
               city AS tarmac_city, state AS tarmac_state FROM analytics.dim_airport;
        CREATE VIEW analytics.dim_operating_carrier AS
        SELECT carrier_key AS operating_carrier_key, carrier_code AS operating_carrier_code,
               carrier_name AS operating_carrier_name,
               carrier_short_name AS operating_carrier_short_name FROM analytics.dim_carrier;
        CREATE VIEW analytics.dim_marketing_carrier AS
        SELECT network_key AS marketing_carrier_key, network_code AS marketing_carrier_code,
               network_name AS marketing_carrier_name,
               network_legal_name AS marketing_carrier_legal_name
        FROM analytics.dim_marketing_network
    """)

    report = {
        "dim_airport": connection.execute("SELECT count(*) FROM analytics.dim_airport").fetchone()[0],
        "dim_carrier": connection.execute("SELECT count(*) FROM analytics.dim_carrier").fetchone()[0],
        "dim_weather_station": connection.execute(
            "SELECT count(*) FROM analytics.dim_weather_station").fetchone()[0],
        "bridge_airport_weather": connection.execute(
            "SELECT count(*) FROM analytics.bridge_airport_weather").fetchone()[0],
        "fct_hourly_weather": connection.execute(
            "SELECT count(*) FROM analytics.fct_hourly_weather").fetchone()[0],
        "fct_segment_traffic": connection.execute(
            "SELECT count(*) FROM analytics.fct_segment_traffic").fetchone()[0],
        "fct_flight_operations": connection.execute(
            "SELECT count(*) FROM analytics.fct_flight_operations").fetchone()[0],
    }
    print(json.dumps(report, indent=1))
    connection.close()


if __name__ == "__main__":
    main()
