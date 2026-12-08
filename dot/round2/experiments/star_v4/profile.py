"""Documented data profile for star v4 design decisions.

Reads the frozen snapshots READ_ONLY and writes `PROFILE.json`.  The design
citations `(c)` in DESIGN-V4.md point at entries in this file; the profile is
the evidence for cardinality, key uniqueness, null rates and the tarmac
threshold population.

Usage:
    .venv/bin/python dot/round2/experiments/star_v4/profile.py
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "source"
STAR = SOURCE / "star.duckdb"
FACTS = SOURCE / "facts.duckdb"
OUT = Path(__file__).resolve().parent / "PROFILE.json"

JULY = "FlightDate >= DATE '2024-07-01' AND FlightDate < DATE '2024-08-01'"


def one(connection, sql):
    return connection.execute(sql).fetchone()[0]


def profile() -> dict:
    with duckdb.connect(str(FACTS), read_only=True) as db:
        db.execute(f"ATTACH '{STAR}' AS star (READ_ONLY)")
        result = {
            "inputs": {"facts": str(FACTS), "star": str(STAR)},
            "coverage": {
                "reporting_rows": one(db, "SELECT count(*) FROM bts.flights"),
                "marketing_rows": one(db, "SELECT count(*) FROM bts.marketing_flights"),
                "first_date": str(one(db, "SELECT min(FlightDate) FROM bts.flights")),
                "last_date": str(one(db, "SELECT max(FlightDate) FROM bts.flights")),
                "reporting_carriers": one(db, "SELECT count(DISTINCT Reporting_Airline) FROM bts.flights"),
                "marketing_networks": one(db, "SELECT count(DISTINCT Marketing_Airline_Network) FROM bts.marketing_flights"),
                "operating_carriers_in_marketing": one(db, "SELECT count(DISTINCT Operating_Airline) FROM bts.marketing_flights"),
                "airports": one(db, "SELECT count(DISTINCT Origin) FROM bts.flights"),
            },
            "keys": {
                "reporting_duplicate_scheduled_keys": one(db, """SELECT count(*) FROM (
                    SELECT FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest,
                           CRSDepTime, count(*) AS n FROM bts.flights
                    GROUP BY ALL HAVING count(*) > 1)"""),
                "marketing_duplicate_scheduled_keys": one(db, """SELECT count(*) FROM (
                    SELECT FlightDate, Marketing_Airline_Network, Operating_Airline,
                           Flight_Number_Marketing_Airline, Origin, Dest, CRSDepTime, count(*) AS n
                    FROM bts.marketing_flights GROUP BY ALL HAVING count(*) > 1)"""),
                "marketing_flight_number_nulls": one(db, """
                    SELECT count(*) FROM bts.marketing_flights
                    WHERE Flight_Number_Marketing_Airline IS NULL
                       OR trim(Flight_Number_Marketing_Airline) = '' """),
                "cancelled_without_reason": one(db, """
                    SELECT count(*) FROM bts.flights WHERE Cancelled = 1 AND CancellationCode IS NULL"""),
            },
            "blocks": {
                "reporting_departure_labels": [row[0] for row in db.execute(
                    "SELECT DISTINCT DepTimeBlk FROM bts.flights ORDER BY 1").fetchall()],
                "reporting_arrival_labels": [row[0] for row in db.execute(
                    "SELECT DISTINCT ArrTimeBlk FROM bts.flights ORDER BY 1").fetchall()],
                "hour_2400_present": one(db, """
                    SELECT count(*) FROM bts.flights WHERE ArrTimeBlk LIKE '24%' OR DepTimeBlk LIKE '24%'"""),
            },
            "cancellation_codes": {row[0] or "(null)": row[1] for row in db.execute("""
                SELECT CancellationCode, count(*) FROM bts.flights
                WHERE Cancelled = 1 GROUP BY 1 ORDER BY 1""").fetchall()},
            "marketing_components": {row[0]: row[1] for row in db.execute("""
                SELECT Operated_or_Branded_Code_Share_Partners, count(*)
                FROM bts.marketing_flights GROUP BY 1 ORDER BY 1""").fetchall()},
            "duplicate_flag": {row[0]: row[1] for row in db.execute("""
                SELECT Duplicate, count(*) FROM bts.marketing_flights GROUP BY 1 ORDER BY 1""").fetchall()},
            "tarmac": {
                "july_records_longest_over_180": one(db, f"""
                    SELECT count(*) FROM bts.marketing_flights WHERE {JULY} AND greatest(
                        coalesce(LongestAddGTime, 0), coalesce(TaxiIn, 0),
                        coalesce(Div1LongestGTime, 0), coalesce(Div2LongestGTime, 0),
                        coalesce(Div3LongestGTime, 0), coalesce(Div4LongestGTime, 0),
                        coalesce(Div5LongestGTime, 0)) > 180"""),
                "july_origin_over_180": one(db, f"""
                    SELECT count(*) FROM bts.marketing_flights WHERE {JULY} AND LongestAddGTime > 180"""),
                "july_destination_over_180": one(db, f"""
                    SELECT count(*) FROM bts.marketing_flights WHERE {JULY} AND TaxiIn > 180"""),
                "july_diversion_over_180": one(db, f"""
                    SELECT count(*) FROM bts.marketing_flights WHERE {JULY} AND greatest(
                        coalesce(Div1LongestGTime, 0), coalesce(Div2LongestGTime, 0),
                        coalesce(Div3LongestGTime, 0), coalesce(Div4LongestGTime, 0),
                        coalesce(Div5LongestGTime, 0)) > 180"""),
                "official_table8_july_records": 75,
                "note": ("Table 8 is built from carrier submissions; nine July records have no "
                         "LongestAddGTime/TaxiIn/Div*LongestGTime value in the public ASQP extract, "
                         "so the derivable population is smaller than the printed table."),
            },
            "delay_cause_population": {
                "july_delayed_arrivals": one(db, f"""
                    SELECT count(*) FROM bts.flights WHERE {JULY} AND ArrDel15 = 1"""),
                "july_cause_minutes_nonzero_rows": one(db, f"""
                    SELECT count(*) FROM bts.flights WHERE {JULY}
                    AND coalesce(CarrierDelay, 0) + coalesce(WeatherDelay, 0) + coalesce(NASDelay, 0)
                      + coalesce(SecurityDelay, 0) + coalesce(LateAircraftDelay, 0) > 0"""),
            },
            "sources": {
                "atcr_september_2024": "official/atcr-2024-09.pdf (July 2024 data)",
                "atcr_august_2024": "official/atcr-2024-08.pdf (June 2024 data)",
                "field_dictionary": "source/catalog.duckdb metadata.dictionary (BTS On-Time fields)",
            },
        }
    return result


def main() -> None:
    result = profile()
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
