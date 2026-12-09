"""Phase 1 profiler: build the airport/station mapping artefact and a profile record.

Reads only files already downloaded under data/ plus the frozen BTS source
(dot/round2/source/facts.duckdb, read-only).  Writes artefacts/airports.json and
artefacts/profile.json.  No source file is modified.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "data"
ART = HERE / "artifacts"
ROOT = HERE.parents[1]                      # dot/round2
FACTS = ROOT / "source/facts.duckdb"

# July 2024 civil time offsets (hours from UTC).  Arizona does not observe DST.
OFFSETS = {
    "ATL": -4, "BOS": -4, "CLT": -4, "DCA": -4, "LGA": -4, "MCO": -4,
    "DEN": -5, "DFW": -5, "MSP": -5, "ORD": -5,
    "LAS": -7, "LAX": -7, "PHX": -7, "SEA": -7, "SFO": -7,
}
AIRPORTS = list(OFFSETS)
THUNDER = {"17", "29", "95", "96", "97"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def station_rows() -> dict:
    history = list(csv.DictReader((DATA / "isd-history.csv").open()))
    wanted = {}
    for row in history:
        if row["ICAO"] in {f"K{c}" for c in AIRPORTS} and row["END"] >= "20240701":
            wanted[row["ICAO"]] = row
    return wanted


def packed_temperature(value: str):
    if not value:
        return None
    head = value.split(",")[0]
    try:
        tenths = int(head)
    except ValueError:
        return None
    return None if tenths in (9999, -9999) else tenths / 10.0


def main() -> None:
    ART.mkdir(parents=True, exist_ok=True)
    stations = station_rows()
    facts = duckdb.connect(str(FACTS), read_only=True)

    flights = dict(facts.execute("""
        SELECT Origin, count(*) FROM bts.flights
        WHERE Year = 2024 AND Month = 7 GROUP BY 1""").fetchall())
    flights_all = dict(facts.execute("""
        SELECT Origin, count(*) FROM bts.flights GROUP BY 1""").fetchall())
    airport_dim = {code: (key, aid, city, state) for key, aid, code, city, state in facts.execute(
        "SELECT airport_key, airport_id, airport_code, city, state FROM analytics.dim_airport"
    ).fetchall()} if False else {}
    facts.close()

    t100 = duckdb.connect()
    t100.execute(f"CREATE VIEW t AS SELECT * FROM read_csv_auto('{DATA}/t100/T_T100D_SEGMENT_US_CARRIER_ONLY.csv', "
                 "header=true, all_varchar=true)")
    t100_deps = dict(t100.execute("""
        SELECT origin, sum(departures_performed::DOUBLE) FROM t GROUP BY 1""").fetchall())
    t100_ids = {code: str(aid) for code, aid in t100.execute(
        "SELECT origin, any_value(origin_airport_id) FROM t GROUP BY 1").fetchall()}
    t100_rows = t100.execute("SELECT count(*), count(DISTINCT unique_carrier) FROM t").fetchone()
    t100_totals = t100.execute("""SELECT sum(departures_performed::DOUBLE),
        sum(seats::DOUBLE), sum(passengers::DOUBLE) FROM t""").fetchone()

    weather = duckdb.connect()
    weather.execute(f"CREATE VIEW w AS SELECT * FROM read_csv_auto('{DATA}/noaa-july/*.csv', "
                    "header=true, all_varchar=true, union_by_name=true)")
    obs = {sid: (rows, hours, thunder) for sid, rows, hours, thunder in weather.execute("""
        SELECT station, count(*), count(DISTINCT date_trunc('hour', date::TIMESTAMP)),
               count(DISTINCT CASE WHEN split_part(mw1, ',', 1) IN ('17','29','95','96','97')
                     OR split_part(aw1, ',', 1) IN ('17','29','95','96','97') THEN date_trunc('hour', date::TIMESTAMP) END)
        FROM w GROUP BY 1""").fetchall()}
    weather_rows = weather.execute("SELECT count(*), count(DISTINCT station) FROM w").fetchone()
    weather.close()
    t100.close()

    out = {}
    for code in AIRPORTS:
        meta = json.loads((DATA / "noaa-meta.json").read_text())[f"K{code}"]
        s = stations[f"K{code}"]
        sid = meta["station_id"]
        rows, hours, thunder = obs[sid]
        out[code] = {
            "iata": code,
            "icao": f"K{code}",
            "usaf": s["USAF"],
            "wban": s["WBAN"],
            "station_id": sid,
            "station_name": s["STATION NAME"],
            "city": None,
            "state": s["STATE"],
            "lat": float(s["LAT"]),
            "lon": float(s["LON"]),
            "elevation_m": float(s["ELEV(M)"]),
            "utc_offset_hours_july": OFFSETS[code],
            "t100_airport_id": t100_ids.get(code),
            "july_flights": flights.get(code),
            "all_flights": flights_all.get(code),
            "july_t100_departures_performed": round(t100_deps.get(code, 0.0), 2),
            "weather_observations_july": rows,
            "weather_hours_covered_july": hours,
            "weather_thunderstorm_hours_july": thunder,
            "weather_coverage_pct": round(100.0 * hours / 744.0, 2),
        }
    out = dict(sorted(out.items(), key=lambda kv: -kv[1]["july_flights"]))

    manifest = json.loads((DATA / "noaa-meta.json").read_text())
    record = {
        "period": "2024-07",
        "airports": out,
        "totals": {
            "july_flights_rows_all_airports": sum(flights.values()),
            "t100_rows": t100_rows[0],
            "t100_carriers": t100_rows[1],
            "t100_departures_performed": round(t100_totals[0], 2),
            "t100_seats": round(t100_totals[1], 2),
            "t100_passengers": round(t100_totals[2], 2),
            "weather_rows_15_stations": weather_rows[0],
        },
        "station_metadata": manifest,
    }
    (ART / "airports.json").write_text(json.dumps(out, indent=2) + "\n")
    (ART / "profile.json").write_text(json.dumps(record, indent=2) + "\n")

    rows = []
    for path in sorted(DATA.rglob("*")):
        if path.is_file() and path.name != "isd-history.csv":
            rows.append({"file": str(path.relative_to(HERE)), "bytes": path.stat().st_size,
                         "sha256": sha256(path)})
    (ART / "data-files.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(json.dumps(record["totals"], indent=1))
    print(json.dumps({k: (v["weather_hours_covered_july"], v["weather_thunderstorm_hours_july"])
                      for k, v in out.items()}, indent=1))


if __name__ == "__main__":
    main()
