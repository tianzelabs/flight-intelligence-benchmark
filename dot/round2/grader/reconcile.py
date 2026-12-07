"""Reproduce the 24 anchored answers and independently compare official report cells."""
import argparse
import json
from pathlib import Path

import duckdb

from reference import AS, BOOK, DL, JUNE, REPORT, UA, YV, JULY, frac, hours

ROOT = Path(__file__).resolve().parents[1]
MARKETING_PAGE = ("https://www.transtats.bts.gov/Marketing_Monthly.aspx?"
                  "5ry_Nv42146=DDD&5ry_Pn44vr4=DDD&5ry_lrn4=FDFH&N44_Qry=E"
                  "&heY_fryrp6Z106u=EF&heY_fryrp6lrn4=FDFH")

SOURCES = {
    "1B-monthly": (REPORT + "#page=8", "Table 1B month and YTD, AA/AS/DL networks and AS components"),
    "3-4-hours": (REPORT + "#page=17", "Tables 3 and 4, ATL/DEN/EWR, local scheduled 0600 and 0900 cells"),
    "3-4-overnight": (REPORT + "#page=17", "Tables 3 and 4, ATL/DEN, local scheduled 2300–0559 cells"),
    "7-AS": (REPORT + "#page=28", "Table 7 Alaska codeshare components and parent"),
    "7A-causes": (REPORT + "#page=29", "Table 7A operating total and selected carrier cause cell checks"),
    "operating-july": (REPORT + "#page=29", "Tables 1A, 6A, 7A all 15 carrier controls pinned in Round 1"),
    "marketing-monthly": (MARKETING_PAGE, "January–July marketing monthly scheduled and cancelled controls, "
                          f"June Table 7 ({JUNE}#page=29), July Table 7 ({REPORT}#page=28)"),
    "8-records": (REPORT + "#page=31", "Table 8 domestic records matching four date/market/number/route keys"),
    "delta-components": (JUNE + "#page=29", "June Table 7 and July Table 6, Delta own / branded partner counts"),
}

# A reference decomposition shared only by the two private comparison connections.
RAW_PROJECTION = """
    SELECT FlightDate AS flight_date,{carrier} AS carrier, Origin AS origin, Dest AS destination,
           coalesce((ArrDel15=0 AND Cancelled=0 AND Diverted=0)::INTEGER,0) AS ontime,
           Cancelled AS cancelled,Diverted AS diverted, ArrDel15 AS arr_del15,DepDel15 AS dep_del15,
           CarrierDelay AS carrier_delay,WeatherDelay AS weather_delay,NASDelay AS nas_delay,
           SecurityDelay AS security_delay,LateAircraftDelay AS late_aircraft_delay,
           ArrTimeBlk AS arrival_block,DepTimeBlk AS departure_block {extra}
    FROM {table}
"""


def projection(db, product):
    if product == "raw":
        db.execute("CREATE TEMP VIEW operating AS " + RAW_PROJECTION.format(
            carrier="Reporting_Airline", table="bts.flights", extra=""))
        db.execute("CREATE TEMP VIEW market AS " + RAW_PROJECTION.format(
            carrier="Operating_Airline", table="bts.marketing_flights", extra=""",
            Marketing_Airline_Network AS network, Flight_Number_Marketing_Airline AS marketing_number,
            Operating_Airline != Marketing_Airline_Network AS partner, Div1Airport AS div1_airport,
            Div1LongestGTime AS div1_longest, TaxiIn AS taxi_in, TaxiOut AS taxi_out,
            LongestAddGTime AS longest_origin_return"""))
    else:
        db.execute("""CREATE TEMP VIEW operating AS SELECT *, carrier_code AS carrier, on_time AS ontime,
                   CASE WHEN delayed=1 THEN 1 WHEN on_time=1 THEN 0 END AS arr_del15 FROM analytics.flights_wide""")
        db.execute("""CREATE TEMP VIEW market AS SELECT *, network_code AS network, operator_code AS carrier,
                   on_time AS ontime, branded_partner AS partner, marketing_flight_number AS marketing_number
                   FROM analytics.marketing_flights_wide""")


def values(db, sql):
    return json.loads(json.dumps(db.execute(sql).fetchall(), default=str))


def validate_report(db):
    checks = []

    def check(control, sql, expected):
        observed = values(db, sql)
        result = dict(control=control, source=SOURCES[control], expected=expected, observed=observed,
                      passed=observed == expected)
        checks.append(result)

    checks_monthly = [
        [1, 582425, 22073], [2, 552691, 3252], [3, 628786, 5377], [4, 619920, 4225],
        [5, 649428, 9291], [6, 651799, 8315], [7, 676807, 19574],
    ]
    check("marketing-monthly", """SELECT month(flight_date),count(*),sum(cancelled) FROM market
            WHERE flight_date BETWEEN '2024-01-01' AND '2024-07-31' GROUP BY 1 ORDER BY 1""", checks_monthly)
    check("marketing-monthly", """SELECT month(flight_date),count(*),sum(ontime),sum(cancelled),sum(diverted)
            FROM market WHERE flight_date BETWEEN '2024-06-01' AND '2024-07-31' GROUP BY 1 ORDER BY 1""",
          [[6, 651799, 483975, 8315, 2105], [7, 676807, 463055, 19574, 2432]])
    check("delta-components", """SELECT month(flight_date),partner::INTEGER,count(*),sum(cancelled)
          FROM market WHERE network='DL' AND flight_date BETWEEN '2024-06-01' AND '2024-07-31'
          GROUP BY 1,2 ORDER BY 1,2""",
          [[6,0,89065,191],[6,1,44628,874],[7,0,92296,6053],[7,1,46130,1682]])
    rates = {"AA": [70.5,84.1,77.5,78.1,66.3,71.6,65.7,73.1],
             "AS": [64.7,80.6,77.6,79.2,78.0,76.8,76.4,76.3],
             "DL": [77.8,88.4,84.8,84.8,79.8,78.6,67.6,79.9]}
    check("1B-monthly", """SELECT network, coalesce(month(flight_date),8),round(100.0*sum(ontime)/count(*),1)
            FROM market WHERE flight_date BETWEEN '2024-01-01' AND '2024-07-31' AND network IN ('AA','AS','DL')
            GROUP BY GROUPING SETS ((network,month(flight_date)),(network)) ORDER BY 1,2""",
          [[code, m, value] for code, seq in rates.items() for m, value in enumerate(seq, 1)])
    component = {0: [59.1,81.8,77.4,78.7,75.3,73.9,73.3,74.2],
                 1: [73.6,78.7,77.9,80.0,82.1,81.4,81.4,79.5]}
    check("1B-monthly", """SELECT partner::INTEGER,coalesce(month(flight_date),8),
            round(100.0*sum(ontime)/count(*),1) FROM market WHERE network='AS'
            AND flight_date BETWEEN '2024-01-01' AND '2024-07-31'
            GROUP BY GROUPING SETS ((partner,month(flight_date)),(partner)) ORDER BY 1,2""",
          [[p, m, value] for p, seq in component.items() for m, value in enumerate(seq, 1)])
    check("3-4-hours", hours(("ATL","DEN","EWR"),("0600-0659","0900-0959"),
            "SELECT event,airport,block,round(100.0*on_time/scheduled,1) FROM stats ORDER BY 1,2,3"),
          [[event, airport, block, v] for (event, airport), pair in {
              ("ARR","ATL"):(66.7,77.8), ("ARR","DEN"):(90.8,85.3), ("ARR","EWR"):(67.8,86.5),
              ("DEP","ATL"):(84.2,73.9), ("DEP","DEN"):(87.0,82.7), ("DEP","EWR"):(80.8,77.4)}.items()
            for block,v in zip(("0600-0659","0900-0959"),pair)])
    check("3-4-overnight", hours(("ATL","DEN"),("2300-2359","0001-0559"),
            "SELECT event,airport,round(100.0*sum(on_time)/sum(scheduled),1) FROM stats GROUP BY 1,2 ORDER BY 1,2"),
          [["ARR","ATL",49.8],["ARR","DEN",52.9],["DEP","ATL",47.2],["DEP","DEN",73.4]])
    check("7-AS", f"""SELECT partner::INTEGER,count(*),sum(ontime),sum(cancelled),sum(diverted),
              round({frac('nas_delay')}),round({frac('late_aircraft_delay')}) FROM market
              WHERE {JULY} AND network='AS' GROUP BY 1 ORDER BY 1""",
          [[0,23884,17497,220,39,2084,2462],[1,14578,11870,59,7,720,1029]])
    check("7A-causes", f"""SELECT count(*),sum(ontime),sum(cancelled),sum(diverted),
             round({frac('carrier_delay')}),round({frac('weather_delay')}),round({frac('nas_delay')}),
             round({frac('security_delay')}),round({frac('late_aircraft_delay')})
             FROM operating WHERE {JULY}""",
          [[634613,432073,18372,2303,59376,6869,42025,445,73147]])
    check("8-records", f"""SELECT network,carrier,marketing_number,
            CASE WHEN div1_longest IS NOT NULL THEN div1_airport WHEN taxi_in=greatest(taxi_in,taxi_out,longest_origin_return)
                 THEN destination ELSE origin END,
            greatest(div1_longest,taxi_in,taxi_out,longest_origin_return) FROM market
            WHERE ({DL}) OR ({UA}) OR ({AS}) OR ({YV}) ORDER BY 1,3""",
          [["AS","AS","397","MCO",250],["DL","OO","3703","TUL",298],
           ["UA","YV","6162","IAH",202],["UA","UA","747","SBN",262]])
    op = json.loads((ROOT.parent / "evidence/report-controls.json").read_text())["carrier_rows"]
    check("operating-july", f"""SELECT carrier,count(DISTINCT origin),count(*),sum(cancelled),sum(diverted),
           sum(ontime),round(100.0*sum(ontime)/count(*),1) FROM operating WHERE {JULY} GROUP BY 1 ORDER BY 1""",
          [[code, *counts] for code, counts in sorted(op.items())])
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--star", action="store_true", help="Also test every private reference query against the test host-built star.")
    args = parser.parse_args()
    with duckdb.connect(str(ROOT / "source/facts.duckdb"), read_only=True) as db:
        projection(db, "raw")
        checks = validate_report(db)
        (ROOT / "evidence/report-reconciliation.json").write_text(json.dumps(checks, indent=2) + "\n")
        for check in checks:
            print(check["control"], check["passed"])
        if not all(check["passed"] for check in checks):
            raise ValueError("A published control failed reconciliation; inspect evidence/report-reconciliation.json")
        gold = {key: {"rows": values(db, item.sql), "grain": item.grain, "previous": item.previous,
                      "anchors": [SOURCES[c] for c in item.controls], "expert_rubric": item.review}
                for key, item in BOOK.items()}
    if args.star:
        with duckdb.connect(str(ROOT / "source/star.duckdb"), read_only=True) as db:
            projection(db, "star")
            for key, item in BOOK.items():
                actual = values(db, item.sql)
                if actual != gold[key]["rows"]:
                    raise ValueError(f"{key} star results {actual} differ from raw reference {gold[key]['rows']}")
            (ROOT / "evidence/star-question-parity.json").write_text(json.dumps(list(BOOK), indent=2) + "\n")
    gold_file = ROOT / "grader/gold.json"
    question_file = ROOT / "shared/questions.json"
    questions = [{"id": key, "question": item.prompt, "previous": item.previous,
                  "question_type": "continuity" if item.previous else "primary"} for key, item in BOOK.items()]
    if args.freeze:
        for path, obj in ((gold_file, gold), (question_file, questions)):
            expected = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
            if path.exists() and path.read_text() != expected:
                raise ValueError(f"Frozen file differs: {path}")
            path.write_text(expected)
    elif gold_file.exists() and json.loads(gold_file.read_text()) != json.loads(json.dumps(gold)):
        raise ValueError("Reconciled results differ from frozen gold.")


if __name__ == "__main__":
    main()
