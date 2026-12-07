"""Measure physical data and retain month-level counts, quality checks and overlap."""
import csv
import json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence"


def main():
    manifest = json.loads((OUT/"source.json").read_text())
    months = {}
    for entry in manifest:
        months.setdefault(entry["first_date"][:7], {})[entry["basis"]] = entry
    controls = []
    with duckdb.connect(str(ROOT/"source/facts.duckdb"),read_only=True) as db:
        for period, group in sorted(months.items()):
            o,m = group["reporting"],group["marketing"]
            overlap = db.execute(f"""
                SELECT count(*) FROM {o['partition']} o SEMI JOIN {m['partition']} m ON
                o.FlightDate=m.FlightDate AND o.Reporting_Airline=m.Operating_Airline
                AND o.Flight_Number_Reporting_Airline=m.Flight_Number_Operating_Airline
                AND o.Origin=m.Origin AND o.Dest=m.Dest AND o.CRSDepTime=m.CRSDepTime
            """).fetchone()[0]
            controls.append({"month":period,"reporting_rows":o["count"],"marketing_rows":m["count"],
                             "reporting_key_collisions":o["scheduled_key_collisions"],
                             "marketing_key_collisions":m["scheduled_key_collisions"],
                             "marketing_substitution_flags":m["flagged_source_substitutions"],
                             "shared_keys_on_reporting_side":overlap})
        columns = db.execute("""
            SELECT table_name,count(*) FROM duckdb_columns() WHERE schema_name='bts'
            GROUP BY 1 ORDER BY 1
        """).fetchall()
    with (OUT/"monthly-facts.csv").open("w") as file:
        csv_file = csv.DictWriter(file,fieldnames=controls[0])
        csv_file.writeheader()
        csv_file.writerows(controls)
    sizes = {str(p.relative_to(ROOT)):p.stat().st_size for p in ROOT.rglob("*.duckdb")
             if "evidence" not in p.parts}
    summary = {"months_per_basis":len(controls), "first_month":controls[0]["month"],
               "last_month":controls[-1]["month"], "columns":dict(columns),
               "totals": {field:sum(row[field] for row in controls) for field in controls[0] if field!="month"},
               "duckdb_bytes":sizes}
    (OUT/"storage.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    main()
