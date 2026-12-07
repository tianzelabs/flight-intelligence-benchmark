"""Import the two official BTS universes into separate raw relations."""
import csv
import json
from pathlib import Path
import shutil
import tempfile
from importlib.util import module_from_spec, spec_from_file_location
import zipfile

import duckdb

ROOT = Path(__file__).resolve().parents[1]
PHASE1 = ROOT.parent

spec = spec_from_file_location("phase1_dot_source", PHASE1 / "shared/source.py")
original = module_from_spec(spec)
spec.loader.exec_module(original)
ANALYSIS, sha, sql_name = original.ANALYSIS.copy(), original.sha, original.sql_name
SOURCE = ROOT / "source"
MARKETING_STEM = "On_Time_Marketing_Carrier_On_Time_Performance_Beginning_January_2018"
REPORTING_STEM = "On_Time_Reporting_Carrier_On_Time_Performance_1987_present"
MARKETING_FIELDS = original.FIELDS_URL.replace("FGJ", "FGK")


def archives(expanded=False):
    for kind, stem in (("reporting", REPORTING_STEM), ("marketing", MARKETING_STEM)):
        coverage = ((year, month) for year in (2023, 2024) for month in range(1, 13)) if expanded else (
            (2024, month) for month in range(1, 8)
        )
        for year, month in coverage:
            if (kind, year, month) == ("reporting", 2024, 7):
                path = PHASE1 / "source/reporting.zip"
            elif year == 2024 and month <= 7:
                path = SOURCE / f"{kind}-{month:02}.zip"
            else:
                path = SOURCE / f"{kind}-{year}-{month:02}.zip"
            yield kind, month, path, f"https://www.transtats.bts.gov/PREZIP/{stem}_{year}_{month}.zip"


def load_month(db, kind, month, path, url, directory):
    with zipfile.ZipFile(path) as archive:
        member, = [name for name in archive.namelist() if name.endswith(".csv")]
        local = directory / "operations.csv"
        with archive.open(member) as data, local.open("wb") as target:
            shutil.copyfileobj(data, target)
    with local.open(newline="") as stream:
        source_fields = next(csv.reader(stream))
    if source_fields.pop() != "":
        raise ValueError(f"{path}: unexpected CSV header")
    cast = ", ".join(
        f"cast({sql_name(name.strip())} as {original.field_type(name.strip())}) as {sql_name(name.strip())}"
        for name in source_fields
    )
    select = f"SELECT {cast} FROM read_csv(?, header=true, all_varchar=true, normalize_names=false)"
    year = int(url.rsplit("_", 2)[-2])
    partition = f"monthly.{kind}_{year}_{month:02}"
    db.execute(f"CREATE TABLE {partition} AS {select}", [str(local)])
    carrier = "Reporting_Airline" if kind == "reporting" else "Marketing_Airline_Network"
    flight = "Flight_Number_Reporting_Airline" if kind == "reporting" else "Flight_Number_Marketing_Airline"
    key = f"FlightDate,{carrier},{flight},Origin,Dest,CRSDepTime"
    flagged = "count_if(Duplicate='Y')" if kind == "marketing" else "0"
    count, start, end, unique, duplicate_flagged = db.execute(
        f"SELECT count(*), min(FlightDate), max(FlightDate), count(DISTINCT ({key})), "
        f"{flagged} FROM {partition}"
    ).fetchone()
    if unique != count:
        distinct_rows = db.execute(f"SELECT count(*) FROM (SELECT DISTINCT * FROM {partition})").fetchone()[0]
        if distinct_rows != count:
            raise ValueError(f"{path}: {count-distinct_rows:,} identical archive rows require reconciliation")
    if not count or (start.year, start.month) != (year, month) or (end.year, end.month) != (year, month):
        raise ValueError(f"{path}: unexpected coverage")
    print(f"{kind} {start:%Y-%m}: {count:,} rows, {count-unique} scheduled-key collisions", flush=True)
    local.unlink()
    return {"basis": kind, "month": month, "path": str(path.relative_to(PHASE1)),
            "url": url, "zip_sha256": sha(path), "member": member, "count": count,
            "first_date": str(start), "last_date": str(end), "scheduled_key_collisions": count-unique,
            "flagged_source_substitutions": duplicate_flagged or 0, "fields": len(source_fields), "partition": partition}


def main():
    import argparse
    import html
    import re

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expanded", action="store_true", help="Load all 24 months in 2023–2024.")
    args = parser.parse_args()

    original_notes = original.fields()
    page = (SOURCE / "marketing-fields.html").read_text()
    pairs = re.findall(r'<label for="[^"]+">([^<]+)</label></span></td><td>(.*?)</td>', page, re.S)
    marketing_notes = {html.unescape(label).strip(): html.unescape(re.sub(r"<[^>]*>", "", note)).strip()
                       for label, note in pairs}
    with tempfile.TemporaryDirectory(dir=SOURCE) as working:
        directory = Path(working)
        temp = directory / "direct.duckdb"
        with duckdb.connect(str(temp)) as db:
            db.execute("CREATE SCHEMA bts; CREATE SCHEMA monthly")
            sources = [load_month(db, *entry, directory) for entry in archives(args.expanded)]
            for basis, name in (("reporting", "flights"), ("marketing", "marketing_flights")):
                union = " UNION ALL BY NAME ".join(
                    "SELECT * FROM " + row["partition"] for row in sources if row["basis"] == basis
                )
                db.execute(f"CREATE VIEW bts.{name} AS {union}")
            db.execute("CHECKPOINT")
        catalog_path = directory / "catalog.duckdb"
        with duckdb.connect(str(catalog_path)) as db:
            db.execute("ATTACH '" + str(temp).replace("'", "''") + "' AS inputs (READ_ONLY)")
            db.execute("CREATE SCHEMA metadata")
            db.execute("""CREATE TABLE metadata.dictionary(
                relation VARCHAR, field VARCHAR, type VARCHAR, description VARCHAR
            )""")
            for table, notes in (("flights", original_notes), ("marketing_flights", marketing_notes)):
                fields = db.execute("SELECT column_name,data_type FROM duckdb_columns() WHERE "
                                    "database_name='inputs' AND schema_name='bts' AND table_name=? ORDER BY column_index", [table]).fetchall()
                missing = set(name for name, _ in fields) - notes.keys()
                if missing:
                    raise ValueError(f"{table} columns missing from official dictionary: {missing}")
                db.executemany("INSERT INTO metadata.dictionary VALUES (?, ?, ?, ?)",
                               [(f"bts.{table}", name, dtype, notes[name]) for name, dtype in fields])
            db.execute("CREATE TABLE metadata.carriers(carrier_code VARCHAR, carrier_name VARCHAR)")
            db.executemany("INSERT INTO metadata.carriers VALUES (?, ?)", list(original.CARRIERS.items()))
            db.execute("CREATE TABLE metadata.source AS SELECT ?::JSON AS provenance", [json.dumps(sources)])
            db.execute("CHECKPOINT")
        temp.replace(SOURCE / "facts.duckdb")
        catalog_path.replace(SOURCE / "catalog.duckdb")
    (ROOT / "evidence/source.json").write_text(json.dumps(sources, indent=2) + "\n")


if __name__ == "__main__":
    main()
