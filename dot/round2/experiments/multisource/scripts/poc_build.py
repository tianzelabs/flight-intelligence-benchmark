"""Build the six-question POC set and its gold.

The POC keeps five questions from the nine-question set (renumbered) and adds a
carrier name-vs-code question.  Questions are chosen for skill coverage:
    P01 station -> airport key resolution (+ traffic normalisation)
    P02 hourly -> flight time alignment (origin, departures)
    P03 monthly traffic normalisation (delay minutes per 1,000 seats)
    P04 carrier name -> code join
    P05 hourly -> flight time alignment (destination, arrivals)
    P06 monthly traffic normalisation / reconciliation
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
POC = HERE / "poc"
POC.mkdir(exist_ok=True)

spec = importlib.util.spec_from_file_location("gold9", HERE / "scripts/gold.py")
gold9 = importlib.util.module_from_spec(spec)
sys.modules["gold9"] = gold9
spec.loader.exec_module(gold9)

SOURCE_QUESTION = {"P01": "Q04", "P02": "Q01", "P03": "Q03", "P05": "Q05", "P06": "Q06"}

P04 = ("The July 2024 T-100 domestic segment file identifies carriers by legal name "
       "(American Airlines Inc., Delta Air Lines Inc., United Air Lines Inc., Southwest "
       "Airlines Co.), while BTS On-Time identifies them by a two-letter reporting code. "
       "For those four carriers in July 2024, return the reporting code, scheduled flights, "
       "T-100 seats, T-100 seats per departure rounded to 2 decimals, and the on-time arrival "
       "percent on the reporting-carrier basis rounded to 2 decimals, sorted by reporting code.")


def p04(c, with_clause):
    sql = with_clause + """
    , f AS (
        SELECT carrier AS code, count(*) AS scheduled,
               sum(CASE WHEN Cancelled = 0 AND Diverted = 0
                             AND coalesce(ArrDel15, 0) = 0 THEN 1 ELSE 0 END) AS on_time
        FROM flights GROUP BY 1),
    t AS (
        SELECT carrier AS code, sum(seats::DOUBLE) AS seats,
               sum(departures_performed::DOUBLE) AS departures
        FROM t100.segments GROUP BY 1)
    SELECT f.code AS carrier_code, f.scheduled AS scheduled_flights,
           CAST(round(t.seats, 0) AS BIGINT) AS t100_seats,
           round(t.seats / t.departures, 2) AS seats_per_departure,
           round(100.0 * f.on_time / f.scheduled, 2) AS on_time_percent
    FROM f JOIN t USING (code)
    WHERE f.code IN ('AA','DL','UA','WN')
    ORDER BY f.code"""
    return gold9.air(c, "P04", sql)


def main():
    # Reference answers for the nine-question set.
    _, gold = gold9.compute()
    c = gold9.db()
    with_clause = gold9.WX.format(offsets=gold9.offsets()) + ",\n" + gold9.FLIGHTS + ",\n" + gold9.T100
    gold["P04"] = p04(c, with_clause)
    totals = gold9.reconcile(c, gold)
    c.close()

    questions = []
    answers = {}
    text = {row["id"]: row["question"] for row in json.loads((HERE / "questions.json").read_text())}
    sources = {row["id"]: row["source"] for row in json.loads((HERE / "questions.json").read_text())}
    for poc_id in ["P01", "P02", "P03", "P04", "P05", "P06"]:
        if poc_id == "P04":
            questions.append({"id": poc_id, "source": ["flights", "traffic"], "question": P04})
            answers[poc_id] = gold["P04"]
        else:
            old = SOURCE_QUESTION[poc_id]
            questions.append({"id": poc_id, "source": sources[old], "question": text[old]})
            answers[poc_id] = gold[old]

    (POC / "questions.json").write_text(json.dumps(questions, indent=2) + "\n")
    (POC / "gold.json").write_text(json.dumps(
        {"period": "2024-07", "answers": answers, "reconciliation": totals}, indent=2) + "\n")
    print(json.dumps({qid: answers[qid] for qid in answers}, indent=1))


if __name__ == "__main__":
    main()
