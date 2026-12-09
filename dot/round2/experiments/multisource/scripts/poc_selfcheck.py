"""POC self-check: six gold answers recomputed from star v5."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
POC = HERE / "poc"
STAR = ROOT / "source/star-v5.duckdb"
MAP = {"P01": "Q04", "P02": "Q01", "P03": "Q03", "P05": "Q05", "P06": "Q06"}
TOL = 0.0051


def compare(rows, expected):
    if len(rows) != len(expected) or any(len(r) != len(expected[0]) for r in rows):
        return False, [f"shape {len(rows)}"]
    failures = []
    for index, (got, want) in enumerate(zip(rows, expected)):
        for position, (value, target) in enumerate(zip(got, want.values())):
            if isinstance(target, (int, float)) and not isinstance(target, bool):
                same = value is not None and isinstance(value, (int, float)) and \
                    abs(float(value) - float(target)) <= TOL
            else:
                same = str(value).strip().lower() == str(target).strip().lower()
            if not same:
                failures.append(f"row {index} col {position}: {value!r} != {target!r}")
    return not failures, failures


def main():
    gold = json.loads((POC / "gold.json").read_text())["answers"]
    parent = json.loads((HERE / "SELFCHECK.json").read_text())["star_results"]
    star = duckdb.connect(str(STAR), read_only=True)

    p04_sql = """
    WITH f AS (SELECT c.carrier_code AS code, sum(fo.scheduled_flights) AS scheduled,
                      sum(fo.arr_on_time) AS on_time
               FROM analytics.fct_flight_operations fo
               JOIN analytics.dim_carrier c ON c.carrier_key = fo.carrier_key
               WHERE fo.date_key BETWEEN 20240701 AND 20240731 GROUP BY 1),
    t AS (SELECT c.carrier_code AS code, sum(s.seats) AS seats,
                 sum(s.departures_performed) AS departures
          FROM analytics.fct_segment_traffic s
          JOIN analytics.dim_carrier c ON c.carrier_key = s.carrier_key GROUP BY 1)
    SELECT f.code AS carrier_code, f.scheduled AS scheduled_flights,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(t.seats / t.departures, 2) AS seats_per_departure,
           round(100.0 * f.on_time / f.scheduled, 2) AS on_time_percent
    FROM f JOIN t USING (code) WHERE f.code IN ('AA','DL','UA','WN') ORDER BY f.code"""
    cursor = star.execute(p04_sql)
    columns = [item[0] for item in cursor.description]
    p04 = [dict(zip(columns, row)) for row in cursor.fetchall()]
    star.close()

    rows_by_id = {poc: [list(row.values()) for row in parent[old]]
                  for poc, old in MAP.items()}
    rows_by_id["P04"] = [[row[key] for key in gold["P04"][0].keys()] for row in p04]

    comparison, all_match = {}, True
    for qid in sorted(gold):
        ok, failures = compare(rows_by_id[qid], gold[qid])
        comparison[qid] = {"rows": len(rows_by_id[qid]), "matches_gold": ok,
                           "differences": failures}
        all_match = all_match and ok
    record = {"star_results": {qid: rows for qid, rows in rows_by_id.items()},
              "comparison": comparison, "all_match": all_match,
              "p04_sql": p04_sql}
    (POC / "SELFCHECK.json").write_text(json.dumps(record, indent=2) + "\n")

    lines = ["# POC self-check: gold vs star", "",
             f"Result: **{'PASS' if all_match else 'FAIL'}** - "
             f"{sum(1 for c in comparison.values() if c['matches_gold'])}/6 agree.", "",
             "| question | rows | reference = star |", "|---|---:|:---:|"]
    for qid in sorted(comparison):
        lines.append(f"| {qid} | {comparison[qid]['rows']} | "
                     f"{'yes' if comparison[qid]['matches_gold'] else 'NO'} |")
    lines += ["", "Reference SQL: `scripts/poc_build.py` plus the gold module it imports.",
              "Star SQL: `SELFCHECK.json` (P04 inline, the others mapped from the",
              "nine-question star check in the parent `SELFCHECK.json`)."]
    (POC / "SELFCHECK.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({qid: c["matches_gold"] for qid, c in comparison.items()}, indent=1))
    print("all_match", all_match)


if __name__ == "__main__":
    main()
