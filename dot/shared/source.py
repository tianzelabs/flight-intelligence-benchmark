"""Freeze the official BTS archive and construct the original-detail DuckDB product."""
import csv
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import zipfile

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source"
RAW = ROOT / "raw-product"
SOURCE_URL = "https://www.transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2024_7.zip"
FIELDS_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx?QO_fu146_anzr=b0-gvzr&gnoyr_VQ=FGJ"
REPORT_URL = "https://www.transportation.gov/sites/dot.gov/files/2025-02/September%202024%20ATCR%20revised%202-4-2025.pdf"
EXPECTED_SOURCE_SHA256 = "4d992fee134137b3fa43094d7e8cf4a8e6feaa6a422cffb4063f1ed6c7f3f731"
CARRIERS = {
    "9E": "Endeavor Air", "AA": "American Airlines", "AS": "Alaska Airlines", "B6": "JetBlue Airways",
    "DL": "Delta Air Lines", "F9": "Frontier Airlines", "G4": "Allegiant Air", "HA": "Hawaiian Airlines",
    "MQ": "Envoy Air", "NK": "Spirit Airlines", "OH": "PSA Airlines", "OO": "SkyWest Airlines",
    "UA": "United Airlines", "WN": "Southwest Airlines", "YX": "Republic Airways",
}
CLOCKS = {"CRSDepTime", "DepTime", "WheelsOff", "WheelsOn", "CRSArrTime", "ArrTime", "FirstDepTime"}
NUMERIC = {"Year", "Quarter", "Month", "DayofMonth", "DayOfWeek", "DOT_ID_Reporting_Airline",
           "Cancelled", "Diverted", "ArrDel15", "DepDel15", "Flights", "TaxiIn", "TaxiOut", "AirTime",
           "Distance", "FirstDepTime", "TotalAddGTime", "LongestAddGTime", "DivAirportLandings",
           "DivReachedDest", "DivDistance", "OriginWac", "DestWac"}
ANALYSIS = {
    "FlightDate": "flight_date", "Reporting_Airline": "carrier_code",
    "DOT_ID_Reporting_Airline": "carrier_id", "OriginAirportID": "origin_id", "Origin": "origin",
    "OriginCityName": "origin_city", "OriginState": "origin_state", "DestAirportID": "dest_id",
    "Dest": "destination", "DestCityName": "destination_city", "DestState": "destination_state",
    "Cancelled": "cancelled", "Diverted": "diverted", "ArrDel15": "arr_del15", "DepDel15": "dep_del15",
    "ArrDelay": "arrival_delay", "DepDelay": "departure_delay", "Distance": "distance_miles",
    "CarrierDelay": "carrier_delay", "WeatherDelay": "weather_delay", "NASDelay": "nas_delay",
    "SecurityDelay": "security_delay", "LateAircraftDelay": "late_aircraft_delay",
    "CRSDepTime": "scheduled_departure", "Flight_Number_Reporting_Airline": "flight_number",
    "CancellationCode": "cancellation_code",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sql_name(value):
    return '"' + value.replace('"', '""') + '"'


def fields():
    page = (SOURCE / "fields.html").read_text()
    pairs = re.findall(r'<label for="[^"]+">([^<]+)</label></span></td><td>(.*?)</td>', page, re.S)
    return {html.unescape(label).strip(): html.unescape(re.sub(r"<[^>]*>", "", note)).strip()
            for label, note in pairs}


def preserve_traces(connection, live):
    """Keep immutable run evidence when rebuilding a data snapshot."""
    if not live.is_file():
        return
    with duckdb.connect(str(live)) as previous:
        previous.execute("CHECKPOINT")
    connection.execute(f"ATTACH '{str(live).replace(chr(39), chr(39)*2)}' AS prior_snapshot (READ_ONLY)")
    table = connection.execute("""
        SELECT sql FROM duckdb_tables()
        WHERE database_name='prior_snapshot' AND schema_name='main' AND table_name='dot_runs'
    """).fetchone()
    if table:
        connection.execute(table[0])
        connection.execute("INSERT INTO main.dot_runs SELECT * FROM prior_snapshot.main.dot_runs")
    connection.execute("DETACH prior_snapshot")


def field_type(name):
    if name == "FlightDate":
        return "DATE"
    if name in CLOCKS or re.match(r"Div\dWheels", name):
        return "VARCHAR"
    if name in NUMERIC or re.search(r"ID$|Delay(?:Minutes|Groups)?$|ElapsedTime$|DistanceGroup$|GTime$", name):
        return "INTEGER"
    return "VARCHAR"


def prepare():
    path = SOURCE / "reporting.zip"
    checksum = sha(path)
    if EXPECTED_SOURCE_SHA256 and checksum != EXPECTED_SOURCE_SHA256:
        raise ValueError(f"BTS source checksum mismatch: {checksum}")
    with zipfile.ZipFile(path) as archive:
        file = next(info for info in archive.infolist() if info.filename.endswith(".csv"))
        csv_path = SOURCE / "flights.csv"
        with archive.open(file) as stream, csv_path.open("wb") as target:
            shutil.copyfileobj(stream, target)
        source = {"url": SOURCE_URL, "archive_sha256": checksum, "csv_sha256": sha(csv_path),
                  "file": file.filename, "zip_timestamp_without_zone": list(file.date_time),
                  "dictionary": FIELDS_URL, "report": REPORT_URL, "coverage": "2024-07",
                  "basis": "BTS Reporting Carrier On-Time Performance, operating carriers"}
    with csv_path.open(newline="") as stream:
        columns = next(csv.reader(stream))
    if columns.pop() != "":
        raise ValueError("Expected one blank trailing BTS column name")
    descriptions = fields()
    tmp = RAW / "direct.build.duckdb"
    tmp.unlink(missing_ok=True)
    with duckdb.connect(str(tmp)) as db:
        db.execute("CREATE SCHEMA bts; CREATE SCHEMA metadata")
        cast = ", ".join(f"cast({sql_name(name)} as {field_type(name)}) as {sql_name(name)}" for name in columns)
        db.execute(f"CREATE TABLE bts.flights AS SELECT {cast} FROM read_csv(?, header=true, all_varchar=true)",
                   [str(csv_path)])
        db.execute("CREATE TABLE metadata.dictionary(field VARCHAR, type VARCHAR, description VARCHAR)")
        db.executemany("INSERT INTO metadata.dictionary VALUES (?, ?, ?)",
                       [(name, field_type(name), descriptions.get(name, "See BTS field source")) for name in columns])
        db.execute("CREATE TABLE metadata.carriers(carrier_code VARCHAR, carrier_name VARCHAR)")
        db.executemany("INSERT INTO metadata.carriers VALUES (?, ?)", list(CARRIERS.items()))
        count, start, end = db.execute("SELECT count(*), min(FlightDate), max(FlightDate) FROM bts.flights").fetchone()
        source.update({"rows": count, "min_date": str(start), "max_date": str(end),
                       "fields": len(columns), "official_field_matches": sum(a in descriptions for a in columns)})
        db.execute("CREATE TABLE metadata.source AS SELECT ?::JSON AS provenance", [json.dumps(source)])
        preserve_traces(db, RAW / "direct.duckdb")
        db.execute("CHECKPOINT")
    tmp.replace(RAW / "direct.duckdb")
    (ROOT / "evidence/source.json").write_text(json.dumps(source, indent=2) + "\n")
    print(json.dumps(source))


if __name__ == "__main__":
    prepare()
