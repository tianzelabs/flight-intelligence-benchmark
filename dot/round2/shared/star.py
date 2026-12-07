"""Load the verified BTS rows, build dbt on test host, and publish its star snapshot."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import duckdb
import pyarrow.parquet as pq

from source import ANALYSIS, ROOT, SOURCE, original, sha, sql_name

CARRIERS = original.CARRIERS

sys.path.insert(0, str(ROOT.parent.parent))
from pipeline import HTTP_PORT, connect, password, tunnel

PROJECT = ROOT / "star-product"
WAREHOUSE = PROJECT / "warehouse"
RAW_WAREHOUSE = ROOT / "raw-semantic/warehouse"
MODELS = ("dim_airports", "dim_carriers", "dim_dates", "fct_flights", "dim_marketing_networks", "fct_marketing_flights", "flights_wide", "marketing_flights_wide")

SCHEMA = {
    "source_row": "UInt64", "flight_date": "Date", "carrier_code": "String", "carrier_id": "Int32",
    "origin_id": "Int32", "origin": "String", "origin_city": "String", "origin_state": "String",
    "dest_id": "Int32", "destination": "String", "destination_city": "String", "destination_state": "String",
    "cancelled": "UInt8", "diverted": "UInt8", "arr_del15": "Nullable(Int32)", "dep_del15": "Nullable(Int32)",
    "arrival_delay": "Nullable(Int32)", "departure_delay": "Nullable(Int32)", "distance_miles": "Int32",
    "carrier_delay": "Nullable(Int32)", "weather_delay": "Nullable(Int32)", "nas_delay": "Nullable(Int32)",
    "security_delay": "Nullable(Int32)", "late_aircraft_delay": "Nullable(Int32)",
    "scheduled_departure": "String", "flight_number": "String", "cancellation_code": "Nullable(String)",
}


OPERATING_EXTRA = {"CRSArrTime": "scheduled_arrival", "DepTimeBlk": "departure_block",
                   "ArrTimeBlk": "arrival_block"}
ANALYSIS.update(OPERATING_EXTRA)
SCHEMA.update({column: "String" for column in OPERATING_EXTRA.values()})
MARKETING = {
    key: alias for key, alias in ANALYSIS.items()
    if key not in {"Reporting_Airline", "DOT_ID_Reporting_Airline", "Flight_Number_Reporting_Airline"}
}
MARKETING.update({
    "Operating_Airline": "operator_code", "DOT_ID_Operating_Airline": "operator_id",
    "Flight_Number_Operating_Airline": "operating_flight_number",
    "Marketing_Airline_Network": "network_code", "DOT_ID_Marketing_Airline": "network_id",
    "Flight_Number_Marketing_Airline": "marketing_flight_number",
    "Operated_or_Branded_Code_Share_Partners": "network_operator_pair",
    "Originally_Scheduled_Code_Share_Airline": "scheduled_operator",
    "Duplicate": "duplicate_flag", "TaxiIn": "taxi_in", "TaxiOut": "taxi_out",
    "LongestAddGTime": "longest_origin_return",
})
for i in range(1, 6):
    MARKETING[f"Div{i}Airport"] = f"div{i}_airport"
    MARKETING[f"Div{i}LongestGTime"] = f"div{i}_longest"
MARKETING_SCHEMA = {
    dest: SCHEMA[dest] if dest in SCHEMA else
    ("Int32" if dest in {"operator_id", "network_id"} else "Nullable(Int32)"
     if dest in {"longest_origin_return", "taxi_in", "taxi_out"} or dest.endswith("_longest")
     else "Nullable(String)" if dest.endswith("_airport") else "String")
    for dest in MARKETING.values()
}


def command(client, sql):
    return client.command(sql)


def setup(admin):
    for name in ("dot_round2_raw", "dot_round2_star", "dot_round2_raw_semantic"):
        command(admin, f"CREATE DATABASE IF NOT EXISTS {name} ENGINE=Atomic")
    command(admin, "GRANT SELECT, INSERT, CREATE TABLE, DROP TABLE, ALTER TABLE, TRUNCATE ON dot_round2_raw.* TO ip_loader")
    command(admin, "GRANT ALL ON dot_round2_star.* TO ip_loader")
    command(admin, "GRANT SELECT ON dot_round2_star.* TO ip_reader")
    command(admin, "GRANT SELECT ON dot_round2_raw.* TO ip_reader")
    command(admin, "GRANT ALL ON dot_round2_raw_semantic.* TO ip_loader")
    command(admin, "GRANT SELECT ON dot_round2_raw_semantic.* TO ip_reader")


def parquet_load(loader, local, table, spec, select_queries, file, partitioned=False):
    fields = ", ".join(f"{key} {dtype}" for key, dtype in spec.items())
    live, temp = f"dot_round2_raw.{table}", f"dot_round2_raw.{table}__next"
    partition = "PARTITION BY toYYYYMM(flight_date) " if partitioned else ""
    for relation in (live, temp):
        command(loader, f"CREATE TABLE IF NOT EXISTS {relation} ({fields}) "
                        f"ENGINE=MergeTree {partition}ORDER BY tuple()")
    command(loader, f"TRUNCATE TABLE {temp}")
    expected = 0
    for select in select_queries:
        local.execute(f"COPY ({select}) TO '{file}' (FORMAT parquet, COMPRESSION zstd)")
        with file.open("rb") as stream:
            loader.raw_insert(temp, insert_block=stream, fmt="Parquet")
        expected += pq.ParquetFile(file).metadata.num_rows
        file.unlink()
        if partitioned:
            print(f"staged {table} ({expected:,} cumulative)", flush=True)
    actual = command(loader, f"SELECT count() FROM {temp}")
    if actual != expected:
        raise ValueError(f"{table} loader parity: {expected} != {actual}")
    command(loader, f"EXCHANGE TABLES {live} AND {temp}")
    command(loader, f"DROP TABLE {temp}")
    return expected


def dbt(secret, warehouse, label_prefix):
    env = dict(os.environ, DOT_LOADER_PASSWORD=secret, DBT_PROFILES_DIR=str(warehouse),
               DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    bindir = ROOT.parent.parent / ".venv/bin"
    def run(label, *args, required=False):
        result = subprocess.run([str(bindir / args[0]), *args[1:]], cwd=warehouse, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (ROOT / f"evidence/{label_prefix}{label}.log").write_text(result.stdout)
        print(f"{label}: exit {result.returncode}", flush=True)
        if required and result.returncode:
            raise RuntimeError(result.stdout)
        return result.returncode
    stages = {"dbt_build": run("dbt-build", "dbt", "build", "--no-use-colors", required=True)}
    stages["dbt_compile"] = run("dbt-compile", "dbt", "compile", "--no-use-colors", required=True)
    stages["mf_validate_syntax"] = run("mf-validate-syntax", "mf", "validate-configs", "--skip-dw", required=True)
    stages["mf_validate_warehouse"] = run("mf-validate-warehouse", "mf", "validate-configs")
    metrics_args = ("mf", "query", "--metrics", "scheduled_flights,cancelled_flights,on_time_rate,cancellation_rate",
                    "--group-by", "metric_time__month")
    stages["mf_query_sql"] = run("mf-clickhouse-sql", *metrics_args, "--explain")
    stages["mf_query"] = run("mf-clickhouse-query", *metrics_args)
    stages["mf_marketing_query"] = run("mf-marketing-query", "mf", "query", "--metrics",
                                         "marketed_flights,marketed_on_time_rate", "--group-by",
                                         "metric_time__month,marketed_operation__network_code")
    if any(stages.values()):
        raise RuntimeError(f"Required dbt or MetricFlow operation failed: {stages}")
    return stages


def publish_semantic(db, warehouse, on_raw=False):
    manifest = json.loads((warehouse / "target/manifest.json").read_text())
    definitions = manifest["semantic_models"].values()
    measures = {m["name"]: m for definition in definitions for m in definition["measures"]}
    db.execute("CREATE TABLE semantic.catalog(kind VARCHAR, name VARCHAR, definition JSON)")
    records = []
    for definition in definitions:
        records.append(("model", definition["name"], definition))
        for key in ("entities", "dimensions", "measures"):
            records.extend((key[:-1] if key != "entities" else "entity",
                            definition["name"] + "." + d["name"], d) for d in definition[key])
    records.extend(("metric", d["name"], d) for d in manifest["metrics"].values())
    db.executemany("INSERT INTO semantic.catalog VALUES (?, ?, ?)",
                   [(kind, name, json.dumps(doc)) for kind, name, doc in records])
    db.execute("CREATE TABLE semantic.metric_formulas(metric VARCHAR, formula VARCHAR, description VARCHAR)")
    formulas = {k: f"{v['agg']}({v.get('expr') or k})" for k, v in measures.items()}
    for metric in manifest["metrics"].values():
        key = metric["name"]
        if metric["type"] == "ratio":
            num = metric["type_params"]["numerator"]["name"]
            den = metric["type_params"]["denominator"]["name"]
            formulas[key] = f"({formulas[num]})::DOUBLE / nullif({formulas[den]}, 0)"
        db.execute("INSERT INTO semantic.metric_formulas VALUES (?, ?, ?)",
                   [key, formulas[key], metric["description"]])
    for name, grouping, relation in (
        ("monthly", "date_trunc('month', flight_date) as month", "flights_wide"),
        ("daily_carrier", "flight_date, carrier_code, carrier_name", "flights_wide"),
        ("monthly_carrier", "date_trunc('month', flight_date) as month, carrier_code, carrier_name", "flights_wide"),
        ("monthly_destination", "date_trunc('month', flight_date) as month, destination", "flights_wide"),
        ("monthly_network", "date_trunc('month', flight_date) as month, network_code, network_name", "marketing_flights_wide"),
    ):
        marketing = relation == "marketing_flights_wide"
        cols = ", ".join(f"{formula} AS {key}" for key, formula in formulas.items()
                         if key.startswith("marketed_") == marketing)
        basis = relation
        if on_raw:
            basis = "marketing_detail" if marketing else "operating_detail"
        db.execute(f"CREATE VIEW semantic.{name} AS SELECT {grouping}, {cols} FROM analytics.{basis} GROUP BY ALL")
    if on_raw:
        db.execute("CREATE TABLE semantic.validated_joins(fact_key VARCHAR, dimension_key VARCHAR, cardinality VARCHAR)")
        return sha(warehouse / "models/metrics.yml")
    db.execute("""CREATE VIEW semantic.validated_joins AS SELECT * FROM (VALUES
        ('fct_flights.carrier_id', 'dim_carriers.carrier_id', 'many-to-one'),
        ('fct_flights.origin_id', 'dim_airports.airport_id', 'many-to-one origin'),
        ('fct_flights.dest_id', 'dim_airports.airport_id', 'many-to-one destination'),
        ('fct_flights.flight_date', 'dim_dates.date_day', 'many-to-one source flight date'),
        ('fct_marketing_flights.network_id', 'dim_marketing_networks.network_id', 'many-to-one')
      ) AS j(fact_key, dimension_key, cardinality)""")
    return sha(warehouse / "models/metrics.yml")


def snapshot(reader, local, directory, source, runs):
    temp = directory / "star.duckdb"
    counts = {}
    with duckdb.connect(str(temp)) as target:
        target.execute("CREATE SCHEMA analytics; CREATE SCHEMA semantic")
        for model in MODELS:
            if model.endswith("_wide"):
                sql = (WAREHOUSE / "target/compiled/bts_flight_analytics/models" / f"{model}.sql").read_text()
                sql = sql.replace("`dot_round2_star`.`", 'analytics."').replace("`", '"')
                target.execute(f"CREATE VIEW analytics.{model} AS {sql}")
            else:
                file = directory / f"{model}.parquet"
                with reader.raw_stream(f"SELECT * FROM dot_round2_star.{model}", fmt="Parquet",
                                       settings={"max_threads": 1, "max_block_size": 16384}) as stream, file.open("wb") as out:
                    for chunk in stream:
                        out.write(chunk)
                target.execute(f"CREATE TABLE analytics.{model} AS SELECT * FROM read_parquet(?)", [str(file)])
                file.unlink()
            expected = command(reader, f"SELECT count() FROM dot_round2_star.{model}")
            actual = target.execute(f"SELECT count(*) FROM analytics.{model}").fetchone()[0]
            if expected != actual:
                raise ValueError(f"DuckDB parity mismatch for {model}")
            counts[model] = actual
        metadata_hash = publish_semantic(target, WAREHOUSE)
        source_marketing = local.execute("""
            SELECT date_trunc('month',FlightDate), Marketing_Airline_Network, count(*),sum(Cancelled),sum(Diverted),
                   count_if(ArrDel15=0),sum(CarrierDelay),sum(WeatherDelay),sum(NASDelay),
                   sum(SecurityDelay),sum(LateAircraftDelay)
            FROM bts.marketing_flights GROUP BY ALL ORDER BY 1,2
        """).fetchall()
        target_marketing = target.execute("""
            SELECT date_trunc('month',flight_date),network_code,count(*),sum(cancelled),sum(diverted),
                   sum(on_time),sum(carrier_delay),sum(weather_delay),sum(nas_delay),
                   sum(security_delay),sum(late_aircraft_delay)
            FROM analytics.marketing_flights_wide GROUP BY ALL ORDER BY 1,2
        """).fetchall()
        if source_marketing != target_marketing:
            raise ValueError("Marketing network-month controls differ from the raw archive.")
        source_control = local.execute("""
            SELECT count(*),sum(Cancelled),sum(Diverted),
              count_if(Cancelled=0 AND Diverted=0 AND ArrDel15=0),
              sum(CarrierDelay),sum(WeatherDelay),sum(NASDelay),sum(SecurityDelay),sum(LateAircraftDelay)
            FROM bts.flights
        """).fetchone()
        target_control = target.execute("""
            SELECT count(*),sum(cancelled),sum(diverted),sum(on_time),sum(carrier_delay),sum(weather_delay),
                 sum(nas_delay),sum(security_delay),sum(late_aircraft_delay) FROM analytics.flights_wide
        """).fetchone()
        source_operating_months = local.execute("""
            SELECT date_trunc('month',FlightDate)::DATE,Reporting_Airline,count(*),sum(Cancelled),
                   sum(Diverted),count_if(ArrDel15=0) FROM bts.flights GROUP BY ALL ORDER BY 1,2
        """).fetchall()
        target_operating_months = target.execute("""
            SELECT date_trunc('month',flight_date)::DATE,carrier_code,count(*),sum(cancelled),
                   sum(diverted),sum(on_time) FROM analytics.flights_wide GROUP BY ALL ORDER BY 1,2
        """).fetchall()
        if source_operating_months != target_operating_months:
            raise ValueError("Operating carrier-month controls differ from the raw archive.")
        if source_control != target_control:
            raise ValueError(f"Flight controls mismatch: {source_control} != {target_control}")
        evidence = {"source": source, "clickhouse_host": "qwen-host", "schema": "dot_round2_star",
                    "transfer": "ClickHouse Parquet streaming over SSH", "model_rows": counts,
                    "controls": source_control, "marketing_network_month_controls": len(source_marketing),
                    "operating_carrier_month_controls": len(source_operating_months), "metricflow_yaml_sha256": metadata_hash, "commands": runs}
        target.execute("CREATE TABLE semantic.snapshot AS SELECT current_timestamp AS refreshed_at, ?::JSON AS provenance",
                       [json.dumps(evidence)])
        target.execute("CHECKPOINT")
    temp.replace(SOURCE / "star.duckdb")
    (ROOT / "evidence/star-parity.json").write_text(json.dumps(evidence, indent=2) + "\n")


def publish_raw_runtime():
    temp = SOURCE / "raw-semantic.new.duckdb"
    temp.unlink(missing_ok=True)
    with duckdb.connect(str(temp)) as data:
        data.execute(f"ATTACH '{SOURCE / 'facts.duckdb'}' AS source_data (READ_ONLY)")
        data.execute("CREATE SCHEMA analytics; CREATE SCHEMA semantic")
        # These views rename detail columns and compute row-level indicators. Each preserves raw grain.
        for name, table, mapping in (
            ("operating_detail", "flights", ANALYSIS), ("marketing_detail", "marketing_flights", MARKETING),
        ):
            more = ", CASE WHEN Cancelled=0 AND Diverted=0 AND ArrDel15=0 THEN 1 ELSE 0 END AS on_time"
            more += ", CASE WHEN Cancelled=0 AND Diverted=0 AND ArrDel15=1 THEN 1 ELSE 0 END AS delayed"
            mapping = dict(mapping)
            if name == "operating_detail":
                more += ", CASE carrier_code " + " ".join(
                    f"WHEN '{code}' THEN '{label}'" for code, label in CARRIERS.items()
                ) + " ELSE carrier_code END AS carrier_name"
            else:
                more += ", CASE network_code " + " ".join(
                    f"WHEN '{code}' THEN '{label}'" for code, label in CARRIERS.items()
                ) + " ELSE network_code END AS network_name"
            projection = ", ".join(f"{sql_name(origin)} AS {dest}" for origin, dest in mapping.items())
            data.execute(f"CREATE VIEW analytics.{name} AS SELECT {projection} {more} FROM source_data.bts.{table}")
        publish_semantic(data, RAW_WAREHOUSE, on_raw=True)
        data.execute("CHECKPOINT")
    temp.replace(SOURCE / "raw-semantic.duckdb")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dbt-only", action="store_true", help="Reuse a previously loaded Round 2 staging snapshot.")
    args = parser.parse_args()
    source = json.loads((ROOT / "evidence/source.json").read_text())
    with tunnel(HTTP_PORT), tempfile.TemporaryDirectory(dir=SOURCE) as working:
        admin = connect("admin", password("admin"))
        setup(admin)
        secret = password("loader")
        loader = connect("loader", secret)
        reader = connect("reader", password("reader"))
        directory = Path(working)
        with duckdb.connect(str(SOURCE / "facts.duckdb"), read_only=True) as local:
            local.execute(f"ATTACH '{SOURCE / 'catalog.duckdb'}' AS columns_doc (READ_ONLY)")
            if not args.dbt_only:
                for kind, table, raw_table, schema, mapping in (
                    ("reporting", "flights", "flights", SCHEMA, ANALYSIS),
                    ("marketing", "marketing_flights", "marketing_flights",
                     {"source_row": "UInt64", **MARKETING_SCHEMA}, MARKETING),
                ):
                    projection = ", ".join(f"{sql_name(origin)} AS {dest}" for origin, dest in mapping.items())
                    queries = []
                    for row in source:
                        if row["basis"] != kind:
                            continue
                        label = row["first_date"][:7].replace("-", "")
                        if "partition" in row:
                            statement = (f"SELECT {label}000000::UBIGINT + rowid::UBIGINT AS source_row, "
                                         f"{projection} FROM {row['partition']}")
                        else:
                            statement = (f"SELECT rowid::UBIGINT AS source_row, {projection} FROM bts.{raw_table} "
                                         f"WHERE FlightDate BETWEEN DATE '{row['first_date']}' AND DATE '{row['last_date']}'")
                        if row["count"] >= 1000000:
                            raise ValueError("Monthly export exceeds the source key range")
                        queries.append(statement)
                    count = parquet_load(loader, local, table, schema, queries,
                                         directory / "month.parquet", partitioned=True)
                    if count != sum(row["count"] for row in source if row["basis"] == kind):
                        raise ValueError(f"{kind}: source manifest count disagrees with warehouse upload")
                parquet_load(loader, local, "carriers", {"carrier_code": "String", "carrier_name": "String"},
                             ["SELECT * FROM columns_doc.metadata.carriers"], directory / "carriers.parquet")
            raw_stages = dbt(secret, RAW_WAREHOUSE, "raw-")
            publish_raw_runtime()
            stages = dbt(secret, WAREHOUSE, "star-")
            snapshot(reader, local, directory, source, {"raw": raw_stages, "star": stages})
        # These are disposable dbt swaps from failed builds in this Round 2 schema only.
        for table in ("fct_flights__dbt_backup", "fct_marketing_flights__dbt_backup"):
            command(loader, f"DROP TABLE IF EXISTS dot_round2_star.{table}")
        relations = admin.query("""
            SELECT database,name,engine,total_rows,total_bytes FROM system.tables
            WHERE database IN ('dot_round2_raw','dot_round2_raw_semantic','dot_round2_star')
            ORDER BY database,name
        """).result_rows
        (ROOT / "evidence/clickhouse-relations.json").write_text(json.dumps(relations,indent=2)+"\n")
        sizes = admin.query("""
            SELECT database,table,sum(rows),sum(bytes_on_disk),sum(data_compressed_bytes)
            FROM system.parts WHERE active AND database IN ('dot_round2_raw','dot_round2_raw_semantic','dot_round2_star')
            GROUP BY database,table ORDER BY database,table
        """).result_rows
        (ROOT / "evidence/clickhouse-sizes.json").write_text(json.dumps(sizes, indent=2) + "\n")


if __name__ == "__main__":
    main()
