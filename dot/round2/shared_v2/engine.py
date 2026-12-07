"""Register DuckDB's SQL workflow and a pure, fail-closed statement guard."""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT.parent.parent / "data/extensions"
PRODUCTS = {
    "raw_only": ("raw-only", "raw-only.duckdb", 4432, "BTS Raw Schema"),
    "raw_metadata": ("raw-metadata", "raw-metadata.duckdb", 4433, "BTS Raw Dictionary"),
    "raw_semantic": ("raw-semantic", "raw-semantic.duckdb", 4434, "BTS Raw Metrics"),
    "star_semantic": ("star-product", "star-semantic.duckdb", 4435, "BTS Star Metrics"),
    "star_v2a": ("star-v2a-product", "star-v2a.duckdb", 4436, "BTS Star v2A Metrics"),
    "star_v2b": ("star-v2b-product", "star-v2b.duckdb", 4437, "BTS Star v2B Metrics"),
}
RAW_TABLES = ("bts.flights", "bts.marketing_flights")
SEMANTIC_TABLES = ("semantic.monthly", "semantic.daily_carrier", "semantic.monthly_carrier",
                   "semantic.monthly_destination", "semantic.monthly_network",
                   "semantic.metric_formulas", "semantic.catalog", "semantic.validated_joins")
TABLES = {
    "raw_only": RAW_TABLES,
    "raw_metadata": (*RAW_TABLES, "metadata.dictionary", "metadata.carriers"),
    "raw_semantic": (*RAW_TABLES, *SEMANTIC_TABLES),
    "star_semantic": (
        "analytics.flights_wide", "analytics.fct_flights", "analytics.dim_carriers", "analytics.dim_airports",
        "analytics.dim_dates", "analytics.marketing_flights_wide", "analytics.fct_marketing_flights",
        "analytics.dim_marketing_networks", *SEMANTIC_TABLES,
    ),
    "star_v2a": (
        "analytics.fct_flights", "analytics.fct_marketing_flights",
        "analytics.dim_airports", "analytics.dim_carriers", "analytics.dim_dates",
        "analytics.dim_marketing_networks", "analytics.flights_wide",
        "analytics.marketing_flights_wide", *SEMANTIC_TABLES, "semantic.column_notes",
    ),
    "star_v2b": (
        "analytics.flights_wide", "analytics.marketing_flights_wide",
        "analytics.dim_airports", "analytics.dim_carriers", "analytics.dim_dates",
        "analytics.dim_marketing_networks", *SEMANTIC_TABLES, "semantic.column_notes",
    ),
}
FUNCTIONS = set("""
ABS ADD_MONTHS AND APPROX_COUNT_DISTINCT ARG_MAX ARG_MIN AVG CASE CAST CEIL CEILING COALESCE COUNT
COUNT_IF DATE_ADD GREATEST LEAST LPAD RPAD CONCAT CONCAT_WS DATE_DIFF DATE_PART DATE_TRUNC DAY DENSE_RANK EXTRACT FIRST FIRST_VALUE FLOOR
IF ISNAN ISINF LAST LAST_VALUE LAG LEAD LEFT LENGTH LIST LOWER MAX MEDIAN MIN MONTH NOT NULLIF OR
PERCENT_RANK QUANTILE_CONT RANK REGEXP_FULL_MATCH REGEXP_MATCHES REGEXP_REPLACE REPLACE RIGHT
ROUND ROW_NUMBER SIGN SPLIT_PART STDDEV_POP STDDEV_SAMP STRFTIME STRING_AGG SUBSTRING SUM
TIME_BUCKET TRIM TRY_CAST TUPLE UPPER VAR_POP VAR_SAMP WEEK YEAR
""".split())


def guard(sql, product):
    if len(sql) > 16000:
        return "Generated SQL exceeds the statement length limit."
    try:
        expressions = sqlglot.parse(sql, read="duckdb", error_level=sqlglot.ErrorLevel.RAISE)
        if len(expressions) != 1 or not isinstance(expressions[0], (exp.Select, exp.SetOperation)):
            return "Expected one SELECT statement."
        statement = expressions[0]
        if any(statement.find(node) for node in (exp.Into, exp.Lock, exp.Command, exp.DML, exp.DDL)):
            return "Statement contains an operation outside the read-only boundary."
        sources = 0
        for scope in traverse_scope(statement):
            for _, (_, source) in scope.selected_sources.items():
                if isinstance(source, Scope):
                    continue
                if not isinstance(source, exp.Table) or not isinstance(source.this, exp.Identifier):
                    return "External sources and table functions are disabled."
                if source.catalog or f"{source.db}.{source.name}".lower() not in TABLES[product]:
                    return f"Relation is outside the product catalog: {source.db}.{source.name}"
                sources += 1
        if not sources and isinstance(statement, exp.Select) and len(statement.args) > 0:
            items = statement.expressions
            if (set(statement.args) <= {"expressions", "kind", "hint", "distinct", "limit", "exclude", "operation_modifiers"}
                    and len(items) == 1 and isinstance(items[0], exp.Alias)
                    and items[0].alias.lower() == "clarification"
                    and isinstance(items[0].this, exp.Literal) and items[0].this.is_string):
                return None
        if not sources:
            return "No product relation was referenced."
        for call in statement.find_all(exp.Func):
            name = call.name.upper() if isinstance(call, exp.Anonymous) else call.sql_name().upper()
            if isinstance(call.parent, exp.Dot) or name not in FUNCTIONS:
                return f"Function is outside the analytical allowlist: {name}"
    except (sqlglot.errors.SqlglotError, ValueError, RecursionError):
        return "SQL could not be parsed safely."
    return None


def quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def variables(connection, **values):
    for name, value in values.items():
        literal = "NULL" if value is None else quote(value)
        connection.execute(f"SET VARIABLE dot_{name} = {literal}")


def profiles(connection, config):
    hosts = set()
    for profile, spec in config.items():
        if not re.fullmatch(r"[a-z0-9_]+", profile):
            raise ValueError(f"Invalid model profile identifier: {profile}")
        url, model, parameters = (spec.get(key) for key in ("base_url", "model", "parameters"))
        if url is None and model is None and parameters is None:
            continue
        if not isinstance(parameters, dict) or not url or not model:
            raise ValueError(f"Profile {profile} must set endpoint, model, and explicit parameters.")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError(f"Invalid model endpoint for profile {profile}")
        if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Plain HTTP model endpoints must use an SSH tunnel or loopback.")
        hosts.add(parsed.hostname)
        token = os.environ.get(spec.get("api_key_env", ""), "")
        if not token:
            raise ValueError(f"Missing environment credential for model profile {profile}.")
        secret = "dot_" + profile
        connection.execute(f"CREATE OR REPLACE TEMP SECRET {secret} "
                           f"(TYPE duckdb_ai, AI_PROVIDER 'openai', API_KEY {quote(token)}, BASE_URL {quote(url)})")
        connection.execute("INSERT INTO dot_profiles VALUES (?,?,?,?,?)",
                           [profile, model, url.rstrip("/"), json.dumps(parameters), secret])
    if hosts:
        connection.execute(f"SET duckdb_ai_allowed_hosts = {quote(','.join(sorted(hosts)))}")


def setup(product, config=None, trace_database=None):
    folder, filename, _, _ = PRODUCTS[product]
    home = ROOT / folder / "ui-state"
    (home / ".duckdb").mkdir(parents=True, exist_ok=True)
    file = ROOT / folder / filename
    connection = duckdb.connect(str(trace_database or file),
                                config={"extension_directory": str(EXT), "home_directory": str(home),
                                        "autoload_known_extensions": "false", "autoinstall_known_extensions": "false"})
    connection.execute("LOAD httpfs; LOAD ai")
    if product == "star_semantic":
        attachments = {"source_data": ROOT / "source/star.duckdb"}
    elif product == "star_v2a":
        attachments = {"source_data": ROOT / "source/star-v2a.duckdb"}
    elif product == "star_v2b":
        attachments = {"source_data": ROOT / "source/star-v2.duckdb"}
    else:
        attachments = {"source_data": ROOT / "source/facts.duckdb"}
        if product == "raw_metadata":
            attachments["column_catalog"] = ROOT / "source/catalog.duckdb"
        if product == "raw_semantic":
            attachments["compiled_metrics"] = ROOT / "source/raw-semantic.duckdb"
    for alias, snapshot in attachments.items():
        connection.execute(f"ATTACH {quote(snapshot)} AS {alias} (READ_ONLY)")
    for relation in TABLES[product]:
        schema, _ = relation.split(".")
        catalog = {"metadata": "column_catalog", "semantic": "compiled_metrics"}.get(schema, "source_data")
        if product in ("star_semantic", "star_v2a", "star_v2b"):
            catalog = "source_data"
        connection.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        connection.execute(f"CREATE OR REPLACE VIEW {relation} AS SELECT * FROM {catalog}.{relation}")
    connection.create_function("dot_validate_sql", lambda sql: guard(sql, product), ["VARCHAR"], "VARCHAR",
                               null_handling="special")
    connection.execute("""
         SET duckdb_ai_cache=false;
         SET duckdb_ai_retry_count=0;
         SET duckdb_ai_max_concurrent_requests=1;
         SET duckdb_ai_timeout_seconds=300;
         CREATE TABLE IF NOT EXISTS dot_profiles(profile VARCHAR, model VARCHAR, base_url VARCHAR, parameters JSON,
                                                secret_name VARCHAR);
         DELETE FROM dot_profiles;
         CREATE TABLE IF NOT EXISTS dot_runs(
           trace_id UUID PRIMARY KEY, batch_id VARCHAR, session_id VARCHAR, question_id VARCHAR, question VARCHAR,
           profile VARCHAR, model VARCHAR, parameters JSON, status VARCHAR, started_at TIMESTAMPTZ,
           finished_at TIMESTAMPTZ, candidate_sql VARCHAR, model_response JSON, results JSON,
           result_count BIGINT, error VARCHAR
         );
         ALTER TABLE dot_runs ADD COLUMN IF NOT EXISTS previous_trace_id UUID;
    """)
    names = "[" + ",".join(quote(t) for t in TABLES[product]) + "]"
    definitions = "''"
    if product == "raw_metadata":
        definitions = """(SELECT string_agg(relation || '.' || field || ': ' || description,
                                          chr(10) ORDER BY relation,field) FROM metadata.dictionary)"""
    elif product in ("raw_semantic", "star_semantic"):
        definitions = """(SELECT string_agg(metric || ': ' || formula || ' — ' || description,
                                          chr(10) ORDER BY metric) FROM semantic.metric_formulas)
                         || chr(10) || coalesce((SELECT string_agg(fact_key || ' -> ' || dimension_key || ' ' || cardinality,
                                          chr(10) ORDER BY fact_key) FROM semantic.validated_joins), '')"""
    elif product in ("star_v2a", "star_v2b"):
        definitions = """(SELECT string_agg(metric || ': ' || formula || ' — ' || description,
                                          chr(10) ORDER BY metric) FROM semantic.metric_formulas)
                         || chr(10) || coalesce((SELECT string_agg(fact_key || ' -> ' || dimension_key || ' ' || cardinality,
                                          chr(10) ORDER BY fact_key) FROM semantic.validated_joins), '')
                         || chr(10) || coalesce((SELECT string_agg(column_name || ': ' || note,
                                          chr(10) ORDER BY column_name) FROM semantic.column_notes), '')"""
    connection.execute(f"""CREATE OR REPLACE VIEW dot_model_context AS
       WITH schema_columns AS (
           SELECT schema_name || '.' || table_name AS relation,
                  string_agg(column_name || ' ' || data_type, ', ' ORDER BY column_index) AS columns
           FROM duckdb_columns()
           WHERE database_name=current_database() AND list_contains({names}, schema_name || '.' || table_name)
           GROUP BY relation
       )
       SELECT string_agg(relation || '(' || columns || ')', chr(10) ORDER BY relation)
              || chr(10) || {definitions} AS context
       FROM schema_columns""")
    profiles(connection, config or {})
    return connection


def ask(connection, profile, question, question_id=None, session=None, batch=None):
    if not connection.execute("SELECT count(*) FROM dot_profiles WHERE profile=?", [profile]).fetchone()[0]:
        raise ValueError(f"Profile {profile} has not been configured.")
    variables(connection, profile=profile, question=question, question_id=question_id, session=session, batch=batch)
    try:
        return connection.execute((ROOT / "shared_v2/query.sql").read_text()).fetchall()
    except duckdb.Error as error:
        connection.execute("""UPDATE dot_runs SET status='failed',finished_at=current_timestamp,error=?
                              WHERE trace_id=getvariable('dot_trace') AND finished_at IS NULL""", [str(error)])
        raise
