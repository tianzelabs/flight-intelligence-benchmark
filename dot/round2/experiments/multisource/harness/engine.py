"""Product setup for the multi-source experiment.

Two products:
    raw_multi  the three sources kept separate, schema only (no dictionary)
    star_v5    star v5 with the bounded analyst dictionary

The read-only guard (statement kinds, function allowlist, TEMP scratch rules) is
the frozen v3.2 guard from experiments/workspace/workspace_engine.py, reused
unchanged; only the product catalogue and the context differ.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]                       # dot/round2
EXPERIMENT = HERE
sys.path.append(str(EXPERIMENT.parent / "workspace"))
import workspace_engine as base              # noqa: E402

EXT = ROOT.parent.parent / "data/extensions"

PRODUCTS = {
    "raw_multi": ("products/raw-multi-product", "raw-multi.duckdb", 4451, "BTS + NOAA + T-100 Raw"),
    "star_v5": ("products/star-v5-product", "star-v5.duckdb", 4452, "BTS + NOAA + T-100 Star v5"),
    "raw_semantic_v5": ("products/raw-semantic-v5-product", "raw-semantic-v5.duckdb", 4453,
                         "BTS + NOAA + T-100 Raw Metrics v5"),
}
RAW_TABLES = ("bts.flights", "bts.marketing_flights", "noaa.observations", "noaa.stations",
              "t100.segments")
STAR_TABLES = (
    "analytics.fct_flight_operations", "analytics.fct_marketing_operations",
    "analytics.fct_delay_equivalents", "analytics.fct_marketing_delay_equivalents",
    "analytics.fct_tarmac_incident",
    "analytics.fct_hourly_weather", "analytics.fct_segment_traffic",
    "analytics.dim_date", "analytics.dim_carrier", "analytics.dim_airport",
    "analytics.dim_weather_station", "analytics.bridge_airport_weather",
    "analytics.dim_marketing_network", "analytics.dim_marketing_component",
    "analytics.dim_time_block", "analytics.dim_disruption", "analytics.dim_delay_cause",
    "analytics.dim_tarmac_type", "analytics.dim_scheduled_departure_block",
    "analytics.dim_scheduled_arrival_block",
    "analytics.dim_origin_airport", "analytics.dim_destination_airport",
    "analytics.dim_diversion_airport", "analytics.dim_tarmac_airport",
    "analytics.dim_operating_carrier", "analytics.dim_marketing_carrier",
    "semantic.metric_formulas", "semantic.validated_joins", "semantic.column_notes",
    "semantic.model_grain", "semantic.table_descriptions",
)
RAW_SEMANTIC_TABLES = (*RAW_TABLES,
                       "semantic.metric_formulas", "semantic.validated_joins", "semantic.model_grain",
                       "semantic.column_notes", "semantic.table_descriptions",
                       "semantic.station_bridge", "semantic.carrier_bridge")
TABLES = {"raw_multi": RAW_TABLES, "star_v5": STAR_TABLES,
          "raw_semantic_v5": RAW_SEMANTIC_TABLES}
base.TABLES = TABLES
# The v3.2 allowlist predates hourly analysis; sqlglot reports date_trunc as
# TIMESTAMP_TRUNC, so admit the alias rather than force a slower equivalent.
base.FUNCTIONS.update({"TIMESTAMP_TRUNC", "LOGICAL_OR", "BOOL_OR", "REGEXP_LIKE", "TO_HOURS", "TO_DAYS"})
guard = base.guard
created_temp_name = base.created_temp_name

CONTEXT_BUDGET = 12_000
CONTEXT_FLOOR = 8_000

GRAIN = """Grain:
  fct_flight_operations: 1 row per scheduled reporting flight (cancelled/diverted included).
  fct_marketing_operations: 1 row per scheduled marketed flight.
  fct_delay_equivalents: delayed reporting flight x attributed cause.
  fct_marketing_delay_equivalents: delayed marketed flight x cause.
  fct_tarmac_incident: marketed operation with over 180 minutes tarmac.
  fct_hourly_weather: station x clock hour (local date/hour plus UTC timestamp).
  fct_segment_traffic: carrier x origin x destination x aircraft x class, month (date_key = month start)."""

TABLES_TEXT = """Tables:
  dim_date: calendar day; date_key YYYYMMDD; year/quarter/month/month_key/week attributes.
  dim_airport: airport; airport_key, DOT airport_id, IATA airport_code, icao_code, city, state, coordinates.
  dim_carrier: operating carrier; carrier_key, DOT dot_id, IATA code, legal and short name.
  dim_weather_station: NOAA station; station_key, USAF+WBAN station_id, icao_code, iata_code, state, utc_offset_hours.
  bridge_airport_weather: airport_key -> station_key bridge.
  dim_marketing_network, dim_marketing_component, dim_time_block, dim_disruption,
  dim_delay_cause, dim_tarmac_type: v4.1 dimensions for the flight facts.
  role views (same columns, role-prefixed): dim_origin/destination/diversion/tarmac_airport,
  dim_scheduled_departure/arrival_block. Join a fact through the role key on its view."""

RATIOS = """Ratios (aggregate at the fact grain before dividing; values are fractions 0-1):
  arr_on_time_rate = sum(arr_on_time) / sum(scheduled_flights); numerator excludes cancelled/diverted.
  dep_on_time_rate = sum(dep_on_time) / sum(scheduled_flights).
  cancellation_rate = sum(cancelled) / sum(scheduled_flights).
  thunderstorm_share = sum(thunderstorm_hours) / sum(weather_hours).
  segment_load_factor = sum(passengers) / sum(seats).
  seats_per_departure = sum(seats) / sum(departures_performed).
  A metric summed on two facts at once is joined only on the shared dimension values, so
  rates must be computed from the two matching sums, never by averaging ratios."""

KEYS = """Key columns:
  local_date_key/local_hour: station-local date (YYYYMMDD) and hour; join flights on
    local_date_key = date_key AND local_hour = departure_block_hour (or arrival_block_hour).
  hour_utc: UTC hour of the observation; not the flight key.
  is_thunderstorm/is_precipitation: hour flags, NULL when the hour has no report.
  departure_block_hour: 0 for the 0001-0559 bucket, else the hour; departure_is_overnight is
    true for 0001-0559 and 2300-2359.
  origin_airport_key/destination_airport_key: role foreign keys on the facts.
  station_id: USAF+WBAN, for example 72219013874 for ATL.
  month_key: YYYYMM on the monthly segment fact.
  arr_delay_minutes/dep_delay_minutes: signed minutes, early is negative.
  equivalent_flights: Table 7/7A allocation, sums to 1 per attributed delayed flight."""




def raw_semantic_context(connection):
    """Schema plus the v5 dictionary mapped to the raw columns and keys."""
    schema = _schema(connection, RAW_TABLES)
    lines = [schema, RAW_GRAIN, RAW_TABLES_TEXT]
    lines.append("Metrics (raw formula; aggregate at the raw grain):")
    for metric, formula, description in connection.execute(
            "SELECT metric, formula, description FROM semantic.metric_formulas ORDER BY metric"
    ).fetchall():
        note = (description or "").split(". ")[0]
        lines.append(f"  {metric} = {formula} — {note}".rstrip(" —"))
    lines.append(RAW_RATIOS)
    lines.append("Joins (documented paths; nothing is pre-joined):")
    for fact, dimension, cardinality in connection.execute(
            "SELECT fact_key, dimension_key, cardinality FROM semantic.validated_joins "
            "ORDER BY fact_key").fetchall():
        lines.append(f"  {fact} -> {dimension} ({cardinality})")
    lines.append("Values:")
    stations = connection.execute(
        "SELECT station_id, iata, icao, utc_offset_hours FROM semantic.station_bridge "
        "ORDER BY iata").fetchall()
    lines.append("  station bridge (station_id -> IATA/ICAO/UTC offset): " +
                 "; ".join(f"{sid}->{iata}/{icao}/{offset}" for sid, iata, icao, offset in stations))
    carriers = connection.execute(
        "SELECT carrier_code, dot_id, legal_name FROM semantic.carrier_bridge "
        "ORDER BY carrier_code").fetchall()
    lines.append("  carrier bridge (code -> DOT id -> legal name): " +
                 "; ".join(f"{code}->{dot}/{name}" for code, dot, name in carriers))
    lines.append("Key columns:")
    for relation, column, note in connection.execute(
            "SELECT relation, column_name, note FROM semantic.column_notes "
            "ORDER BY relation, column_name").fetchall():
        lines.append(f"  {column} ({relation}): {note}")
    context = "\n".join(lines)
    if not CONTEXT_FLOOR <= len(context) <= CONTEXT_BUDGET:
        raise RuntimeError(f"raw_semantic_v5 model context is {len(context)} chars, budget "
                           f"{CONTEXT_FLOOR}-{CONTEXT_BUDGET}")
    return context


RAW_GRAIN = """Grain:
  bts.flights and bts.marketing_flights: one row per scheduled flight.
  noaa.observations: one row per report, several reports per clock hour; aggregate first.
  t100.segments: one row per carrier x origin x destination x aircraft x service class x month."""

RAW_TABLES_TEXT = """Tables:
  bts.flights, bts.marketing_flights: BTS On-Time, July 2024 rows are Year=2024 AND Month=7.
  noaa.observations: ISD/ASOS packed strings, UTC timestamps, station id in STATION.
  noaa.stations: ISD catalogue (USAF, WBAN, ICAO, name, coordinates).
  t100.segments: BTS T-100 domestic segment, one month, monthly grain."""

RAW_RATIOS = """Ratios (aggregate first, then divide; values are fractions 0-1):
  arr_on_time_rate = arr_on_time_flights / scheduled_flights.
  thunderstorm_share = thunderstorm_hours / weather_hours.
  seats_per_departure = segment_seats / segment_departures.
  per-1,000 expressions divide the numerator by the denominator / 1000."""


ROLE_VIEWS = {"semantic.metric_formulas", "semantic.validated_joins", "semantic.column_notes",
              "semantic.model_grain", "semantic.table_descriptions",
              "analytics.dim_origin_airport", "analytics.dim_destination_airport",
              "analytics.dim_diversion_airport", "analytics.dim_tarmac_airport",
              "analytics.dim_operating_carrier", "analytics.dim_marketing_carrier"}


def _schema(connection, names):
    allowed = set(names) - ROLE_VIEWS
    rows = connection.execute("""
        SELECT schema_name || '.' || table_name AS relation,
               string_agg(column_name || ' ' || data_type, ', ' ORDER BY column_index) AS columns
        FROM duckdb_columns()
        WHERE database_name = current_database()
        GROUP BY relation ORDER BY relation""").fetchall()
    short = {"VARCHAR": "str", "INTEGER": "int", "BIGINT": "bigint", "DOUBLE": "dbl",
             "BOOLEAN": "bool", "DATE": "date", "TIMESTAMP": "ts", "SMALLINT": "smallint",
             "UTINYINT": "utinyint", "UBIGINT": "ubigint"}
    def compress(columns):
        for word, replacement in short.items():
            columns = columns.replace(f" {word}", f" {replacement}")
        return columns
    return "\n".join(f"{relation}({compress(columns)})" for relation, columns in rows
                     if relation in allowed)


def v5_context(connection):
    schema = _schema(connection, TABLES["star_v5"])
    lines = [schema, GRAIN, TABLES_TEXT]
    lines.append("Metrics (sum at the fact grain; formula shows numerator/denominator):")
    notes = {
        "arr_on_time_flights": "operated non-diverted arrivals under 15 min late",
        "dep_on_time_flights": "non-cancelled departures with DepDel15=0",
        "delayed_arrivals_15": "operated non-diverted arrivals at least 15 min late",
        "equivalent_flights": "Table 7/7A allocation, sums to 1 per attributed flight",
        "attributed_delay_minutes": "attributed minutes on the flight x cause fact",
        "weather_hours": "observed station-hours at the airport",
        "thunderstorm_hours": "station-hours reporting a thunderstorm",
        "precipitation_hours": "station-hours with measurable precipitation",
        "segment_departures": "T-100 departures performed",
        "segment_seats": "T-100 seats offered",
        "segment_passengers": "T-100 passengers carried",
        "segment_distance_miles": "T-100 aircraft-miles",
        "segment_load_factor": "passengers / seats",
        "seats_per_departure": "average aircraft gauge",
    }
    for metric, formula, _ in connection.execute(
            "SELECT metric, formula, description FROM semantic.metric_formulas ORDER BY metric"
    ).fetchall():
        note = notes.get(metric, "")
        lines.append(f"  {metric} = {formula} — {note}".rstrip(" —"))
    lines.append(RATIOS)
    lines.append("Joins (fact -> dimension.key):")
    grouped = {}
    for fact, dimension, cardinality in connection.execute(
            "SELECT fact_key, dimension_key, cardinality FROM semantic.validated_joins "
            "ORDER BY fact_key, dimension_key").fetchall():
        table, key = dimension.rsplit(".", 1)
        grouped.setdefault(fact.split(".")[0], [])
        entry = f"{table}.{key}"
        if "role" in (cardinality or ""):
            entry += f" ({cardinality.split()[-1]} role)"
        if entry not in grouped[fact.split(".")[0]]:
            grouped[fact.split(".")[0]].append(entry)
    for fact, dimensions in grouped.items():
        lines.append(f"  {fact} -> {', '.join(dimensions)}")
    lines.append("Values:")
    airports = connection.execute("""
        SELECT a.airport_code, a.icao_code, s.station_id, s.utc_offset_hours
        FROM analytics.dim_airport a
        JOIN analytics.bridge_airport_weather b ON b.airport_key = a.airport_key
        JOIN analytics.dim_weather_station s ON s.station_key = b.station_key
        ORDER BY a.airport_code""").fetchall()
    lines.append("  weather panel IATA:station: " +
                 ", ".join(f"{code}:{sid}" for code, icao, sid, offset in airports))
    networks = [row[0] for row in connection.execute(
        "SELECT network_code FROM analytics.dim_marketing_network ORDER BY 1").fetchall()]
    lines.append(f"  marketing network codes: {', '.join(networks)}")
    causes = [f"{key}={code}" for key, code in connection.execute(
        "SELECT cause_key, cause_code FROM analytics.dim_delay_cause ORDER BY 1").fetchall()]
    lines.append(f"  cause_key/code: {', '.join(causes)}")
    carriers = [f"{code}:{dot}" for code, dot in connection.execute(
        "SELECT carrier_code, dot_id FROM analytics.dim_carrier c "
        "ORDER BY (SELECT coalesce(sum(seats), 0) FROM analytics.fct_segment_traffic t "
        "WHERE t.carrier_key = c.carrier_key) DESC LIMIT 12").fetchall()]
    total = connection.execute("SELECT count(*) FROM analytics.dim_carrier").fetchone()[0]
    lines.append(f"  carrier code:DOT id (12 largest by T-100 seats, {total} total): " + ", ".join(carriers))
    lines.append(KEYS)
    context = "\n".join(lines)
    if not CONTEXT_FLOOR <= len(context) <= CONTEXT_BUDGET:
        raise RuntimeError(f"star_v5 model context is {len(context)} chars, budget "
                           f"{CONTEXT_FLOOR}-{CONTEXT_BUDGET}")
    return context


def profiles(connection, config):
    hosts = set()
    for profile, spec in config.items():
        if not re.fullmatch(r"[a-z0-9_]+", profile):
            raise ValueError("Invalid model profile identifier")
        url, model, parameters = (spec.get(key) for key in ("base_url", "model", "parameters"))
        if url is None and model is None and parameters is None:
            continue
        if not isinstance(parameters, dict) or not url or not model:
            raise ValueError("Profile must set endpoint, model and explicit parameters.")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Invalid model endpoint")
        if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Plain HTTP endpoints must be loopback tunnels.")
        hosts.add(parsed.hostname)
        token = os.environ.get(spec.get("api_key_env", ""), "")
        if not token:
            raise ValueError(f"Missing environment credential for {profile}.")
        secret = "dot_" + profile
        connection.execute(f"CREATE OR REPLACE TEMP SECRET {secret} (TYPE duckdb_ai, "
                           f"AI_PROVIDER 'openai', API_KEY '{token}', BASE_URL '{url}')")
        connection.execute("INSERT INTO dot_profiles VALUES (?,?,?,?,?)",
                           [profile, model, url.rstrip("/"), json.dumps(parameters), secret])
    if hosts:
        connection.execute(f"SET duckdb_ai_allowed_hosts = '{','.join(sorted(hosts))}'")


def setup(product, config=None):
    folder, filename, _, _ = PRODUCTS[product]
    home = EXPERIMENT / folder / "ui-state"
    home.mkdir(parents=True, exist_ok=True)
    file = EXPERIMENT / folder / filename
    connection = duckdb.connect(str(file), config={
        "extension_directory": str(EXT), "home_directory": str(home),
        "autoload_known_extensions": "false", "autoinstall_known_extensions": "false"})
    connection.execute("LOAD httpfs; LOAD ai")
    if product == "star_v5":
        connection.execute("ATTACH ? AS source_data (READ_ONLY)", [str(ROOT / "source/star-v5.duckdb")])
    else:
        connection.execute("ATTACH ? AS source_data (READ_ONLY)", [str(ROOT / "source/facts.duckdb")])
        connection.execute("ATTACH ? AS multisource (READ_ONLY)",
                           [str(ROOT / "source/raw-multisource.duckdb")])
        if product == "raw_semantic_v5":
            connection.execute("ATTACH ? AS compiled_metrics (READ_ONLY)",
                               [str(ROOT / "source/raw-semantic-v5.duckdb")])
    catalog = "source_data"
    for relation in TABLES[product]:
        schema, _ = relation.split(".")
        connection.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        source = catalog
        if product in ("raw_multi", "raw_semantic_v5") and schema in ("noaa", "t100"):
            source = "multisource"
        if product == "raw_semantic_v5" and schema == "semantic":
            source = "compiled_metrics"
        connection.execute(f"CREATE OR REPLACE VIEW {relation} AS SELECT * FROM {source}.{relation}")
    connection.create_function("dot_validate_sql", lambda sql: guard(sql, product),
                               ["VARCHAR"], "VARCHAR", null_handling="special")
    connection.execute("""
         SET duckdb_ai_cache=false;
         SET duckdb_ai_retry_count=0;
         SET duckdb_ai_max_concurrent_requests=1;
         SET duckdb_ai_timeout_seconds=300;
         CREATE TABLE IF NOT EXISTS dot_profiles(profile VARCHAR, model VARCHAR, base_url VARCHAR,
                                                 parameters JSON, secret_name VARCHAR);
         DELETE FROM dot_profiles;
         CREATE TABLE IF NOT EXISTS dot_runs(
           trace_id UUID PRIMARY KEY, batch_id VARCHAR, session_id VARCHAR, question_id VARCHAR,
           question VARCHAR, profile VARCHAR, model VARCHAR, parameters JSON, status VARCHAR,
           started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, candidate_sql VARCHAR,
           model_response JSON, results JSON, result_count BIGINT, error VARCHAR);
    """)
    if connection.execute("SELECT count(*) FROM duckdb_views() WHERE view_name='dot_model_context'").fetchone()[0]:
        connection.execute("DROP VIEW dot_model_context")
    if connection.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name='dot_model_context'").fetchone()[0]:
        connection.execute("DROP TABLE dot_model_context")
    if product == "star_v5":
        context = v5_context(connection)
    elif product == "raw_semantic_v5":
        context = raw_semantic_context(connection)
    else:
        names = "[" + ",".join(f"'{t}'" for t in TABLES[product]) + "]"
        context = connection.execute(f"""
            WITH schema_columns AS (
                SELECT schema_name || '.' || table_name AS relation,
                       string_agg(column_name || ' ' || data_type, ', ' ORDER BY column_index) AS columns
                FROM duckdb_columns()
                WHERE database_name = current_database()
                  AND list_contains({names}, schema_name || '.' || table_name)
                GROUP BY relation)
            SELECT string_agg(relation || '(' || columns || ')', chr(10) ORDER BY relation)
            FROM schema_columns""").fetchone()[0]
    connection.execute("CREATE TABLE dot_model_context AS SELECT ?::VARCHAR AS context", [context])
    profiles(connection, config or {})
    return connection
