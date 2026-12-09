"""Build the raw multi-source product: three separate, native-grained sources.

    source/raw-multisource.duckdb
        noaa.observations  ISD hourly rows exactly as published (packed strings,
                           UTC timestamps, station id key, US units in the packed
                           ISD encodings).  July 2024, 15 airport ASOS stations.
        noaa.stations      the isd-history.csv rows for those stations.
        t100.segments      BTS T-100 Domestic Segment rows exactly as published,
                           monthly grain, carrier name/entity + airport codes.

Nothing is parsed, joined or renamed: the raw product keeps the three code
systems apart, as an analyst receives them.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "data"
ROOT = HERE.parents[1]
TARGET = ROOT / "source/raw-multisource.duckdb"


def main() -> None:
    TARGET.unlink(missing_ok=True)
    connection = duckdb.connect(str(TARGET))
    connection.execute("CREATE SCHEMA noaa")
    connection.execute("CREATE SCHEMA t100")

    connection.execute(f"""
        CREATE TABLE noaa.observations AS
        SELECT * FROM read_csv('{DATA}/noaa-july/*.csv', header=true, all_varchar=true,
                               union_by_name=true)""")
    connection.execute(f"""
        CREATE TABLE noaa.stations AS
        SELECT * FROM read_csv('{DATA}/isd-history.csv', header=true, all_varchar=true)
        WHERE ICAO IN (SELECT DISTINCT icao FROM (SELECT 'K' || airport AS icao FROM
              (VALUES ('ATL'),('DFW'),('DEN'),('ORD'),('CLT'),('LAX'),('LAS'),('SEA'),
                      ('PHX'),('LGA'),('MCO'),('BOS'),('DCA'),('SFO'),('MSP')) t(airport)))
          AND "END" >= '20240701'""")
    connection.execute(f"""
        CREATE TABLE t100.segments AS
        SELECT * FROM read_csv('{DATA}/t100/T_T100D_SEGMENT_US_CARRIER_ONLY.csv',
                               header=true, all_varchar=true)""")

    observations = connection.execute("SELECT count(*) FROM noaa.observations").fetchone()[0]
    stations = connection.execute("SELECT count(*) FROM noaa.stations").fetchone()[0]
    segments = connection.execute("SELECT count(*) FROM t100.segments").fetchone()[0]
    print({"noaa.observations": observations, "noaa.stations": stations,
           "t100.segments": segments})
    connection.close()


if __name__ == "__main__":
    main()
