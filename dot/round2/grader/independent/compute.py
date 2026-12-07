"""Second, independent implementation of the 28 Round 2 expected results.

This file deliberately does NOT import, copy, or call grader/reference.py.  It
was written from the question text alone, against the raw 24-month detail in
source/facts.duckdb, and every question is computed twice through different
formulations:

  * MAIN  -- raw BTS tables (bts.flights / bts.marketing_flights).  Rates are
             recomputed from row counts; time windows are derived from the
             CRS HHMM strings; the cause "flight-equivalent" is a per-flight
             proportional allocation computed with an explicit denominator CTE.
  * CROSS -- the star snapshot (source/star.duckdb).  This route leans on the
             star product's precomputed on_time / dep_del15 / block and
             diversion columns, so it is an independent cross-check of the raw
             arithmetic rather than a copy of it.
  * SEM   -- the raw-semantic dbt views (source/raw-semantic.duckdb with the
             facts snapshot attached as source_data), a third physical path.

run:  .venv/bin/python dot/round2/grader/independent/compute.py
out:  dot/round2/grader/independent/results.json
"""
from __future__ import annotations

import datetime as _dt
import json
from decimal import Decimal
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
ROUND2 = HERE.parents[1]
FACTS = ROUND2 / "source" / "facts.duckdb"
STAR = ROUND2 / "source" / "star.duckdb"
OUT = HERE / "results.json"

ARR_ON_TIME = "Cancelled = 0 AND Diverted = 0 AND ArrDel15 = 0"
DEP_ON_TIME = "Cancelled = 0 AND DepDel15 = 0"

# --------------------------------------------------------------------------
# MAIN route: raw BTS detail (facts.duckdb)
# --------------------------------------------------------------------------
MAIN: dict[str, str] = {}

# Q01 -- compare AA/AS marketing networks YTD Jul-2024.  YTD rate and the
# simple mean of the seven monthly rates are produced by two independent
# aggregates (network total vs. per-month subquery) joined on the code.
MAIN["Q01"] = f"""
WITH ytd AS (
    SELECT Marketing_Airline_Network AS code,
           count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month BETWEEN 1 AND 7
      AND Marketing_Airline_Network IN ('AA','AS')
    GROUP BY 1
),
monthly AS (
    SELECT Marketing_Airline_Network AS code,
           100.0 * sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) / count(*) AS rate
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month BETWEEN 1 AND 7
      AND Marketing_Airline_Network IN ('AA','AS')
    GROUP BY 1, Month
),
mean_rate AS (
    SELECT code, avg(rate) AS simple_avg FROM monthly GROUP BY 1
)
SELECT y.code, y.sched, y.ot,
       round(100.0 * y.ot / y.sched, 2) AS weighted,
       round(m.simple_avg, 2) AS simple_avg
FROM ytd y JOIN mean_rate m USING (code)
ORDER BY y.code
"""

# Q02 -- Alaska marketing Jan-Jul component split (own operator vs partner).
MAIN["Q02"] = f"""
SELECT CASE WHEN IATA_Code_Operating_Airline = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
       count(*) AS sched,
       sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot,
       round(100.0 * sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) / count(*), 2) AS pct
FROM bts.marketing_flights
WHERE Year = 2024 AND Month BETWEEN 1 AND 7
  AND Marketing_Airline_Network = 'AS'
GROUP BY 1
ORDER BY 1
"""

# Q03 -- biggest June->July on-time drop among AA/AS/DL marketing networks.
# Explicit self-join of the two monthly aggregates instead of a pivot.
MAIN["Q03"] = f"""
WITH jun AS (
    SELECT Marketing_Airline_Network AS code, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 6 AND Marketing_Airline_Network IN ('AA','AS','DL')
    GROUP BY 1
),
jul AS (
    SELECT Marketing_Airline_Network AS code, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network IN ('AA','AS','DL')
    GROUP BY 1
),
joined AS (
    SELECT jun.code, jun.sched AS js, jul.sched AS ls,
           100.0 * jun.ot / jun.sched AS jr,
           100.0 * jul.ot / jul.sched AS lr
    FROM jun JOIN jul USING (code)
)
SELECT code, js, ls, round(jr, 2), round(lr, 2), round(lr - jr, 2) AS delta
FROM joined
ORDER BY lr - jr ASC
LIMIT 1
"""

# Q04 / Q04F -- Delta marketing cancellation rate by month and component.
MAIN["Q04"] = f"""
SELECT Month,
       CASE WHEN IATA_Code_Operating_Airline = 'DL' THEN 'mainline' ELSE 'partner' END AS component,
       count(*) AS sched,
       sum(Cancelled) AS cancelled,
       round(100.0 * sum(Cancelled) / count(*), 2) AS pct
FROM bts.marketing_flights
WHERE Year = 2024 AND Month IN (6,7) AND Marketing_Airline_Network = 'DL'
GROUP BY 1, 2
ORDER BY 1, 2
"""

# Q05 -- SkyWest independent reporting operator vs its DL/UA branded subsets.
MAIN["Q05"] = f"""
WITH op AS (
    SELECT count(*) AS sched, sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights WHERE Year = 2024 AND Month = 7 AND Reporting_Airline = 'OO'
),
dl AS (
    SELECT count(*) AS sched, sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network = 'DL'
      AND IATA_Code_Operating_Airline = 'OO'
),
ua AS (
    SELECT count(*) AS sched, sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network = 'UA'
      AND IATA_Code_Operating_Airline = 'OO'
)
SELECT basis, sched, ot, round(100.0 * ot / sched, 2) AS pct
FROM (
    SELECT 'operating' AS basis, sched, ot FROM op
    UNION ALL SELECT 'DL', sched, ot FROM dl
    UNION ALL SELECT 'UA', sched, ot FROM ua
) u
ORDER BY basis
"""

# Q06 -- ATL/DEN/EWR 06:00-06:59, largest |dep% - arr%| on operating basis.
MAIN["Q06"] = f"""
WITH arr AS (
    SELECT Dest AS ap, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest IN ('ATL','DEN','EWR')
      AND substr(CRSArrTime,1,2) = '06'
    GROUP BY 1
),
dep AS (
    SELECT Origin AS ap, count(*) AS sched,
           sum(CASE WHEN {DEP_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Origin IN ('ATL','DEN','EWR')
      AND substr(CRSDepTime,1,2) = '06'
    GROUP BY 1
)
SELECT a.ap, a.sched, d.sched,
       round(100.0 * a.ot / a.sched, 2) AS arr_pct,
       round(100.0 * d.ot / d.sched, 2) AS dep_pct,
       round(100.0 * d.ot / d.sched - 100.0 * a.ot / a.sched, 2) AS gap
FROM arr a JOIN dep d USING (ap)
ORDER BY abs(100.0 * d.ot / d.sched - 100.0 * a.ot / a.sched) DESC
LIMIT 1
"""

# Q07 -- same comparison for ATL at 09:00-09:59.
MAIN["Q07"] = f"""
WITH arr AS (
    SELECT count(*) AS sched, sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest = 'ATL' AND substr(CRSArrTime,1,2) = '09'
),
dep AS (
    SELECT count(*) AS sched, sum(CASE WHEN {DEP_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Origin = 'ATL' AND substr(CRSDepTime,1,2) = '09'
)
SELECT arr.sched, dep.sched,
       round(100.0 * arr.ot / arr.sched, 2),
       round(100.0 * dep.ot / dep.sched, 2),
       round(100.0 * dep.ot / dep.sched - 100.0 * arr.ot / arr.sched, 2)
FROM arr CROSS JOIN dep
"""

# Q08 -- pool ATL/DEN/EWR over both one-hour windows, by event.
MAIN["Q08"] = f"""
WITH events AS (
    SELECT 'ARR' AS event, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest IN ('ATL','DEN','EWR')
      AND substr(CRSArrTime,1,2) IN ('06','09')
    UNION ALL
    SELECT 'DEP', count(*),
           sum(CASE WHEN {DEP_ON_TIME} THEN 1 ELSE 0 END)
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Origin IN ('ATL','DEN','EWR')
      AND substr(CRSDepTime,1,2) IN ('06','09')
)
SELECT event, sched, ot, round(100.0 * ot / sched, 2) AS pct
FROM events
ORDER BY event
"""

# Q09 -- overnight 23:00-05:59 bucket for ATL and DEN.
MAIN["Q09"] = f"""
WITH arr AS (
    SELECT Dest AS ap, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest IN ('ATL','DEN')
      AND substr(CRSArrTime,1,2) IN ('23','00','01','02','03','04','05')
    GROUP BY 1
),
dep AS (
    SELECT Origin AS ap, count(*) AS sched,
           sum(CASE WHEN {DEP_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Origin IN ('ATL','DEN')
      AND substr(CRSDepTime,1,2) IN ('23','00','01','02','03','04','05')
    GROUP BY 1
)
SELECT a.ap, round(100.0 * a.ot / a.sched, 2) AS arr_pct,
       round(100.0 * d.ot / d.sched, 2) AS dep_pct,
       round(100.0 * d.ot / d.sched - 100.0 * a.ot / a.sched, 2) AS gap
FROM arr a JOIN dep d USING (ap)
ORDER BY a.ap
"""

# Q10 -- largest 06->09 arrival-rate decrease among ATL/DEN/EWR (reporting ops).
MAIN["Q10"] = f"""
WITH early AS (
    SELECT Dest AS ap, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest IN ('ATL','DEN','EWR')
      AND substr(CRSArrTime,1,2) = '06'
    GROUP BY 1
),
later AS (
    SELECT Dest AS ap, count(*) AS sched,
           sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest IN ('ATL','DEN','EWR')
      AND substr(CRSArrTime,1,2) = '09'
    GROUP BY 1
)
SELECT e.ap, e.sched, l.sched,
       round(100.0 * e.ot / e.sched, 2),
       round(100.0 * l.ot / l.sched, 2),
       round(100.0 * l.ot / l.sched - 100.0 * e.ot / e.sched, 2) AS delta
FROM early e JOIN later l USING (ap)
ORDER BY (100.0 * l.ot / l.sched - 100.0 * e.ot / e.sched) ASC
LIMIT 1
"""

# Q11 -- Alaska marketing July: each component's share of all cancels.
MAIN["Q11"] = f"""
SELECT component, sched, cancelled,
       round(100.0 * cancelled / sum(cancelled) OVER (), 2) AS pct
FROM (
    SELECT CASE WHEN IATA_Code_Operating_Airline = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           count(*) AS sched, sum(Cancelled) AS cancelled
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network = 'AS'
    GROUP BY 1
) c
ORDER BY component
"""

# Q12 -- Alaska marketing July: larger of NAS / late-aircraft flight-equivalent.
# Each delayed arrival contributes one flight split across causes in proportion
# to its attributed minutes; the total denominator is an explicit CTE.
MAIN["Q12"] = f"""
WITH delayed AS (
    SELECT CASE WHEN IATA_Code_Operating_Airline = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           CarrierDelay AS cd, WeatherDelay AS wd, NASDelay AS nd,
           SecurityDelay AS sd, LateAircraftDelay AS ld
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network = 'AS'
      AND {ARR_ON_TIME.replace('ArrDel15 = 0', 'ArrDel15 = 1')}
),
alloc AS (
    SELECT component,
           nd::DOUBLE / nullif(cd + wd + nd + sd + ld, 0) AS nas_flight,
           ld::DOUBLE / nullif(cd + wd + nd + sd + ld, 0) AS late_flight
    FROM delayed
),
eq AS (
    SELECT component, sum(nas_flight) AS nas_eq, sum(late_flight) AS late_eq
    FROM alloc GROUP BY 1
),
sched AS (
    SELECT CASE WHEN IATA_Code_Operating_Airline = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           count(*) AS scheduled
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND Marketing_Airline_Network = 'AS'
    GROUP BY 1
)
SELECT e.component,
       CASE WHEN e.late_eq >= e.nas_eq THEN 'LATE_AIRCRAFT' ELSE 'NAS' END AS category,
       round(greatest(e.late_eq, e.nas_eq)) AS equivalent,
       round(100.0 * round(greatest(e.late_eq, e.nas_eq)) / s.scheduled, 2) AS pct
FROM eq e JOIN sched s USING (component)
ORDER BY e.component
"""

# Q13 -- July reporting operators: NAS vs extreme weather delayed arrivals.
MAIN["Q13"] = f"""
WITH delayed AS (
    SELECT CarrierDelay AS cd, WeatherDelay AS wd, NASDelay AS nd,
           SecurityDelay AS sd, LateAircraftDelay AS ld
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND {ARR_ON_TIME.replace('ArrDel15 = 0', 'ArrDel15 = 1')}
),
tot AS (SELECT count(*) AS scheduled FROM bts.flights WHERE Year = 2024 AND Month = 7),
cause AS (
    SELECT 'NAS' AS category, sum(nd) AS minutes,
           sum(nd::DOUBLE / nullif(cd + wd + nd + sd + ld, 0)) AS equivalent
    FROM delayed
    UNION ALL
    SELECT 'WEATHER', sum(wd),
           sum(wd::DOUBLE / nullif(cd + wd + nd + sd + ld, 0))
    FROM delayed
)
SELECT category, minutes, round(equivalent) AS equivalent,
       round(100.0 * round(equivalent) / tot.scheduled, 2) AS pct
FROM cause CROSS JOIN tot
ORDER BY category
"""

# Q14 -- NAS flight-equivalent share vs NAS minute share inside delayed arrivals.
MAIN["Q14"] = f"""
WITH delayed AS (
    SELECT CarrierDelay AS cd, WeatherDelay AS wd, NASDelay AS nd,
           SecurityDelay AS sd, LateAircraftDelay AS ld
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND {ARR_ON_TIME.replace('ArrDel15 = 0', 'ArrDel15 = 1')}
),
totals AS (
    SELECT count(*) AS n_flights,
           sum(cd + wd + nd + sd + ld) AS n_minutes,
           sum(nd::DOUBLE / nullif(cd + wd + nd + sd + ld, 0)) AS nas_flight,
           sum(nd) AS nas_minutes
    FROM delayed
)
SELECT round(100.0 * nas_flight / n_flights, 2) AS flight_share,
       round(100.0 * nas_minutes / n_minutes, 2) AS minute_share,
       round(100.0 * nas_minutes / n_minutes - 100.0 * nas_flight / n_flights, 2) AS gap
FROM totals
"""

# Q15 -- AA/DL/UA late-aircraft flight-equivalent percent, July reporting ops.
MAIN["Q15"] = f"""
WITH delayed AS (
    SELECT Reporting_Airline AS carrier, CarrierDelay AS cd, WeatherDelay AS wd,
           NASDelay AS nd, SecurityDelay AS sd, LateAircraftDelay AS ld
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Reporting_Airline IN ('AA','DL','UA')
      AND {ARR_ON_TIME.replace('ArrDel15 = 0', 'ArrDel15 = 1')}
),
eq AS (
    SELECT carrier, sum(ld::DOUBLE / nullif(cd + wd + nd + sd + ld, 0)) AS late_eq
    FROM delayed GROUP BY 1
),
sched AS (
    SELECT Reporting_Airline AS carrier, count(*) AS scheduled
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Reporting_Airline IN ('AA','DL','UA')
    GROUP BY 1
)
SELECT s.carrier, s.scheduled, round(e.late_eq) AS equivalent,
       round(100.0 * round(e.late_eq) / s.scheduled, 2) AS pct
FROM sched s JOIN eq e USING (carrier)
ORDER BY 100.0 * e.late_eq / s.scheduled DESC, s.carrier
"""

# Q16 -- July reporting-operator status reconciliation.
MAIN["Q16"] = f"""
SELECT count(*) AS scheduled,
       count(*) FILTER (WHERE Cancelled = 0 AND Diverted = 0 AND ArrDel15 = 0) AS on_time,
       count(*) FILTER (WHERE Cancelled = 1) AS cancelled,
       count(*) FILTER (WHERE Diverted = 1) AS diverted,
       count(*) FILTER (WHERE Cancelled = 0 AND Diverted = 0 AND ArrDel15 = 1) AS delayed,
       count(*) - count(*) FILTER (WHERE Cancelled = 0 AND Diverted = 0 AND ArrDel15 = 0)
               - count(*) FILTER (WHERE Cancelled = 1)
               - count(*) FILTER (WHERE Diverted = 1)
               - count(*) FILTER (WHERE Cancelled = 0 AND Diverted = 0 AND ArrDel15 = 1) AS residual
FROM bts.flights
WHERE Year = 2024 AND Month = 7
"""

# Q17 -- Delta-marketed 3703 SLC->OKC, 2024-07-16 tarmac incident.
MAIN["Q17"] = """
SELECT IATA_Code_Operating_Airline, Div1Airport, Div1LongestGTime, Cancelled, Diverted
FROM bts.marketing_flights
WHERE Year = 2024 AND Month = 7 AND FlightDate = DATE '2024-07-16'
  AND IATA_Code_Marketing_Airline = 'DL'
  AND Flight_Number_Marketing_Airline = '3703'
  AND Origin = 'SLC' AND Dest = 'OKC'
"""

# Q18 / Q18F -- SkyWest (OO) actual operating carrier across all networks, 7/16.
MAIN["Q18"] = """
SELECT IATA_Code_Operating_Airline AS carrier,
       count(*) AS marketed,
       sum(Diverted) AS diverted,
       round(100.0 * sum(Diverted) / count(*), 2) AS pct
FROM bts.marketing_flights
WHERE FlightDate = DATE '2024-07-16' AND IATA_Code_Operating_Airline = 'OO'
GROUP BY 1
"""

# Q19 -- two July domestic Table 8 incidents, highest diversion minutes first.
MAIN["Q19"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('DL','3703', DATE '2024-07-16','SLC','OKC'),
           ('UA','747',  DATE '2024-07-13','SEA','ORD')
)
SELECT k.market, k.flight_no, m.Div1Airport, m.Div1LongestGTime
FROM keys k
JOIN bts.marketing_flights m
  ON m.IATA_Code_Marketing_Airline = k.market
 AND m.Flight_Number_Marketing_Airline = k.flight_no
 AND m.FlightDate = k.dt AND m.Origin = k.orig AND m.Dest = k.dest
ORDER BY m.Div1LongestGTime DESC
"""

# Q20 -- max of taxi-out / longest gate return / taxi-in for the two incidents.
MAIN["Q20"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('AS','397', DATE '2024-07-08','MCO','SAN'),
           ('UA','6162',DATE '2024-07-13','RIC','IAH')
),
picked AS (
    SELECT k.market, m.IATA_Code_Operating_Airline AS op, k.flight_no,
           m.Origin, m.Dest, m.TaxiOut, m.LongestAddGTime, m.TaxiIn
    FROM keys k
    JOIN bts.marketing_flights m
      ON m.IATA_Code_Marketing_Airline = k.market
     AND m.Flight_Number_Marketing_Airline = k.flight_no
     AND m.FlightDate = k.dt AND m.Origin = k.orig AND m.Dest = k.dest
)
SELECT market, op, flight_no,
       CASE WHEN greatest(coalesce(TaxiOut,0), coalesce(LongestAddGTime,0), coalesce(TaxiIn,0)) = coalesce(TaxiIn,0)
             AND coalesce(TaxiIn,0) > coalesce(TaxiOut,0) AND coalesce(TaxiIn,0) > coalesce(LongestAddGTime,0)
            THEN Dest ELSE Origin END AS airport,
       greatest(coalesce(TaxiOut,0), coalesce(LongestAddGTime,0), coalesce(TaxiIn,0)) AS minutes
FROM picked
ORDER BY market
"""

# Q21 / Q21F -- preceding seven calendar days on the same marketing flight/route.
MAIN["Q21"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('AS','397', DATE '2024-07-08','MCO','SAN'),
           ('UA','6162',DATE '2024-07-13','RIC','IAH')
)
SELECT k.market, k.flight_no, count(*) AS scheduled,
       sum(m.Cancelled) AS cancelled, sum(m.Diverted) AS diverted
FROM keys k
JOIN bts.marketing_flights m
  ON m.IATA_Code_Marketing_Airline = k.market
 AND m.Flight_Number_Marketing_Airline = k.flight_no
 AND m.Origin = k.orig AND m.Dest = k.dest
 AND m.FlightDate BETWEEN k.dt - INTERVAL 7 DAY AND k.dt - INTERVAL 1 DAY
GROUP BY 1, 2
ORDER BY 1
"""

# Q22 -- all marketing networks, June vs July cancellation counts/rates.
MAIN["Q22"] = """
WITH monthly AS (
    SELECT Month, count(*) AS sched, sum(Cancelled) AS cancelled
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month IN (6,7)
    GROUP BY 1
),
p AS (
    SELECT max(CASE WHEN Month = 6 THEN sched END) AS june_sched,
           max(CASE WHEN Month = 6 THEN cancelled END) AS june_cancelled,
           max(CASE WHEN Month = 7 THEN sched END) AS july_sched,
           max(CASE WHEN Month = 7 THEN cancelled END) AS july_cancelled
    FROM monthly
)
SELECT june_sched, june_cancelled, july_sched, july_cancelled,
       round(100.0 * july_cancelled / july_sched - 100.0 * june_cancelled / june_sched, 2) AS pp_change,
       round(100.0 * (july_cancelled - june_cancelled) / june_cancelled, 2) AS rel_change
FROM p
"""

# Q23 -- EWR 06:00-06:59 arr/dep scheduled and on-time percent.
MAIN["Q23"] = f"""
WITH arr AS (
    SELECT count(*) AS sched, sum(CASE WHEN {ARR_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Dest = 'EWR' AND substr(CRSArrTime,1,2) = '06'
),
dep AS (
    SELECT count(*) AS sched, sum(CASE WHEN {DEP_ON_TIME} THEN 1 ELSE 0 END) AS ot
    FROM bts.flights
    WHERE Year = 2024 AND Month = 7 AND Origin = 'EWR' AND substr(CRSDepTime,1,2) = '06'
)
SELECT arr.sched, dep.sched,
       round(100.0 * arr.ot / arr.sched, 2),
       round(100.0 * dep.ot / dep.sched, 2)
FROM arr CROSS JOIN dep
"""

# Q24 -- UA-marketed 6162 RIC->IAH, 2024-07-13: operating carrier, airport, minutes.
MAIN["Q24"] = """
WITH r AS (
    SELECT IATA_Code_Operating_Airline AS op, Origin, Dest,
           TaxiOut, LongestAddGTime, TaxiIn
    FROM bts.marketing_flights
    WHERE Year = 2024 AND Month = 7 AND FlightDate = DATE '2024-07-13'
      AND IATA_Code_Marketing_Airline = 'UA'
      AND Flight_Number_Marketing_Airline = '6162'
      AND Origin = 'RIC' AND Dest = 'IAH'
)
SELECT op,
       CASE WHEN coalesce(TaxiIn,0) = greatest(coalesce(TaxiOut,0), coalesce(LongestAddGTime,0), coalesce(TaxiIn,0))
             AND coalesce(TaxiIn,0) > coalesce(TaxiOut,0) AND coalesce(TaxiIn,0) > coalesce(LongestAddGTime,0)
            THEN Dest ELSE Origin END AS airport,
       greatest(coalesce(TaxiOut,0), coalesce(LongestAddGTime,0), coalesce(TaxiIn,0)) AS minutes
FROM r
"""


# --------------------------------------------------------------------------
# CROSS route: star snapshot (star.duckdb), precomputed star columns
# --------------------------------------------------------------------------
CROSS: dict[str, str] = {}

CROSS["Q01"] = """
WITH m AS (
    SELECT network_code AS code, date_trunc('month', flight_date) AS mon,
           100.0 * sum(on_time) / count(*) AS rate, count(*) AS sched, sum(on_time) AS ot
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
      AND network_code IN ('AA','AS')
    GROUP BY 1, 2
)
SELECT code, sum(sched), sum(ot),
       round(100.0 * sum(ot) / sum(sched), 2),
       round(avg(rate), 2)
FROM m GROUP BY code ORDER BY code
"""

CROSS["Q02"] = """
SELECT CASE WHEN operator_code = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
       count(*) AS sched, sum(on_time) AS ot,
       round(100.0 * sum(on_time) / count(*), 2) AS pct
FROM analytics.fct_marketing_flights
WHERE flight_date BETWEEN DATE '2024-01-01' AND DATE '2024-07-31'
  AND network_code = 'AS'
GROUP BY 1 ORDER BY 1
"""

CROSS["Q03"] = """
WITH j AS (
    SELECT network_code AS code, count(*) sched, sum(on_time) ot,
           100.0 * sum(on_time) / count(*) rate
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-06-01' AND DATE '2024-06-30'
      AND network_code IN ('AA','AS','DL') GROUP BY 1
),
l AS (
    SELECT network_code AS code, count(*) sched, sum(on_time) ot,
           100.0 * sum(on_time) / count(*) rate
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND network_code IN ('AA','AS','DL') GROUP BY 1
)
SELECT j.code, j.sched, l.sched, round(j.rate,2), round(l.rate,2), round(l.rate - j.rate,2)
FROM j JOIN l USING (code) ORDER BY l.rate - j.rate ASC LIMIT 1
"""

CROSS["Q04"] = """
SELECT month(flight_date) AS mon,
       CASE WHEN operator_code = 'DL' THEN 'mainline' ELSE 'partner' END AS component,
       count(*) AS sched, sum(cancelled) AS cancelled,
       round(100.0 * sum(cancelled) / count(*), 2) AS pct
FROM analytics.fct_marketing_flights
WHERE flight_date BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
  AND network_code = 'DL'
GROUP BY 1,2 ORDER BY 1,2
"""

CROSS["Q05"] = """
SELECT basis, sched, ot, round(100.0 * ot / sched, 2) FROM (
    SELECT 'operating' basis, count(*) sched, sum(on_time) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31' AND carrier_code = 'OO'
    UNION ALL
    SELECT 'DL', count(*), sum(on_time)
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND network_code = 'DL' AND operator_code = 'OO'
    UNION ALL
    SELECT 'UA', count(*), sum(on_time)
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND network_code = 'UA' AND operator_code = 'OO'
) u ORDER BY basis
"""

CROSS["Q06"] = """
WITH arr AS (
    SELECT destination AS ap, count(*) sched, sum(on_time) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination IN ('ATL','DEN','EWR') AND arrival_block = '0600-0659'
    GROUP BY 1
),
dep AS (
    SELECT origin AS ap, count(*) sched,
           sum(CASE WHEN cancelled = 0 AND dep_del15 = 0 THEN 1 ELSE 0 END) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND origin IN ('ATL','DEN','EWR') AND departure_block = '0600-0659'
    GROUP BY 1
)
SELECT a.ap, a.sched, d.sched, round(100.0*a.ot/a.sched,2), round(100.0*d.ot/d.sched,2),
       round(100.0*d.ot/d.sched - 100.0*a.ot/a.sched,2)
FROM arr a JOIN dep d USING (ap)
ORDER BY abs(100.0*d.ot/d.sched - 100.0*a.ot/a.sched) DESC LIMIT 1
"""

CROSS["Q07"] = """
WITH arr AS (
    SELECT count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination = 'ATL' AND arrival_block = '0900-0959'
),
dep AS (
    SELECT count(*) sched, sum(CASE WHEN cancelled = 0 AND dep_del15 = 0 THEN 1 ELSE 0 END) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND origin = 'ATL' AND departure_block = '0900-0959'
)
SELECT arr.sched, dep.sched, round(100.0*arr.ot/arr.sched,2), round(100.0*dep.ot/dep.sched,2),
       round(100.0*dep.ot/dep.sched - 100.0*arr.ot/arr.sched,2)
FROM arr CROSS JOIN dep
"""

CROSS["Q08"] = """
SELECT event, sched, ot, round(100.0*ot/sched,2) FROM (
    SELECT 'ARR' event, count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination IN ('ATL','DEN','EWR') AND arrival_block IN ('0600-0659','0900-0959')
    UNION ALL
    SELECT 'DEP', count(*), sum(CASE WHEN cancelled = 0 AND dep_del15 = 0 THEN 1 ELSE 0 END)
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND origin IN ('ATL','DEN','EWR') AND departure_block IN ('0600-0659','0900-0959')
) u ORDER BY event
"""

CROSS["Q09"] = """
WITH arr AS (
    SELECT destination ap, count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination IN ('ATL','DEN')
      AND substr(arrival_block,1,2) IN ('23','00','01','02','03','04','05')
    GROUP BY 1
),
dep AS (
    SELECT origin ap, count(*) sched,
           sum(CASE WHEN cancelled = 0 AND dep_del15 = 0 THEN 1 ELSE 0 END) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND origin IN ('ATL','DEN')
      AND substr(departure_block,1,2) IN ('23','00','01','02','03','04','05')
    GROUP BY 1
)
SELECT a.ap, round(100.0*a.ot/a.sched,2), round(100.0*d.ot/d.sched,2),
       round(100.0*d.ot/d.sched - 100.0*a.ot/a.sched,2)
FROM arr a JOIN dep d USING (ap) ORDER BY a.ap
"""

CROSS["Q10"] = """
WITH e AS (
    SELECT destination ap, count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination IN ('ATL','DEN','EWR') AND arrival_block = '0600-0659' GROUP BY 1
),
l AS (
    SELECT destination ap, count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination IN ('ATL','DEN','EWR') AND arrival_block = '0900-0959' GROUP BY 1
)
SELECT e.ap, e.sched, l.sched, round(100.0*e.ot/e.sched,2), round(100.0*l.ot/l.sched,2),
       round(100.0*l.ot/l.sched - 100.0*e.ot/e.sched,2)
FROM e JOIN l USING (ap)
ORDER BY (100.0*l.ot/l.sched - 100.0*e.ot/e.sched) ASC LIMIT 1
"""

CROSS["Q11"] = """
SELECT component, sched, cancelled, round(100.0*cancelled/sum(cancelled) OVER (),2)
FROM (
    SELECT CASE WHEN operator_code = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           count(*) sched, sum(cancelled) cancelled
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31' AND network_code = 'AS'
    GROUP BY 1
) c ORDER BY component
"""

CROSS["Q12"] = """
WITH delayed AS (
    SELECT CASE WHEN operator_code = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           carrier_delay cd, weather_delay wd, nas_delay nd, security_delay sd, late_aircraft_delay ld
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31' AND network_code = 'AS'
      AND cancelled = 0 AND diverted = 0 AND delayed = 1
),
eq AS (
    SELECT component, sum(nd::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) nas_eq,
           sum(ld::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) late_eq
    FROM delayed GROUP BY 1
),
sched AS (
    SELECT CASE WHEN operator_code = 'AS' THEN 'mainline' ELSE 'partner' END AS component,
           count(*) scheduled
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31' AND network_code = 'AS'
    GROUP BY 1
)
SELECT e.component, CASE WHEN e.late_eq >= e.nas_eq THEN 'LATE_AIRCRAFT' ELSE 'NAS' END,
       round(greatest(e.late_eq,e.nas_eq)),
       round(100.0*round(greatest(e.late_eq,e.nas_eq))/s.scheduled,2)
FROM eq e JOIN sched s USING (component) ORDER BY e.component
"""

CROSS["Q13"] = """
WITH d AS (
    SELECT carrier_delay cd, weather_delay wd, nas_delay nd, security_delay sd, late_aircraft_delay ld
    FROM analytics.fct_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND cancelled = 0 AND diverted = 0 AND delayed = 1
),
tot AS (SELECT count(*) scheduled FROM analytics.fct_flights
        WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31')
SELECT category, minutes, round(eq) AS equivalent, round(100.0*round(eq)/tot.scheduled,2) FROM (
    SELECT 'NAS' AS category, sum(nd) AS minutes, sum(nd::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) AS eq FROM d
    UNION ALL
    SELECT 'WEATHER', sum(wd), sum(wd::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) FROM d
) c CROSS JOIN tot ORDER BY category
"""

CROSS["Q14"] = """
WITH d AS (
    SELECT carrier_delay cd, weather_delay wd, nas_delay nd, security_delay sd, late_aircraft_delay ld
    FROM analytics.fct_flights
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND cancelled = 0 AND diverted = 0 AND delayed = 1
),
t AS (
    SELECT count(*) n, sum(cd+wd+nd+sd+ld) mins,
           sum(nd::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) nas_f, sum(nd) nas_m FROM d
)
SELECT round(100.0*nas_f/n,2), round(100.0*nas_m/mins,2),
       round(100.0*nas_m/mins - 100.0*nas_f/n,2) FROM t
"""

CROSS["Q15"] = """
WITH d AS (
    SELECT carrier_code carrier, carrier_delay cd, weather_delay wd, nas_delay nd,
           security_delay sd, late_aircraft_delay ld
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND carrier_code IN ('AA','DL','UA') AND cancelled = 0 AND diverted = 0 AND delayed = 1
),
eq AS (SELECT carrier, sum(ld::DOUBLE/nullif(cd+wd+nd+sd+ld,0)) late_eq FROM d GROUP BY 1),
s AS (SELECT carrier_code carrier, count(*) scheduled FROM analytics.flights_wide
      WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
        AND carrier_code IN ('AA','DL','UA') GROUP BY 1)
SELECT s.carrier, s.scheduled, round(e.late_eq), round(100.0*round(e.late_eq)/s.scheduled,2)
FROM s JOIN eq e USING (carrier) ORDER BY 100.0*e.late_eq/s.scheduled DESC, s.carrier
"""

CROSS["Q16"] = """
SELECT count(*) scheduled, sum(on_time) on_time, sum(cancelled) cancelled,
       sum(diverted) diverted, sum(delayed) delayed,
       count(*) - sum(on_time) - sum(cancelled) - sum(diverted) - sum(delayed) residual
FROM analytics.fct_flights
WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
"""

CROSS["Q17"] = """
SELECT operator_code, div1_airport, div1_longest, cancelled, diverted
FROM analytics.fct_marketing_flights
WHERE flight_date = DATE '2024-07-16' AND network_code = 'DL'
  AND marketing_flight_number = '3703' AND origin = 'SLC' AND destination = 'OKC'
"""

CROSS["Q18"] = """
SELECT operator_code, count(*), sum(diverted), round(100.0*sum(diverted)/count(*),2)
FROM analytics.fct_marketing_flights
WHERE flight_date = DATE '2024-07-16' AND operator_code = 'OO'
GROUP BY 1
"""

CROSS["Q19"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('DL','3703', DATE '2024-07-16','SLC','OKC'),
           ('UA','747',  DATE '2024-07-13','SEA','ORD')
)
SELECT k.market, k.flight_no, m.div1_airport, m.div1_longest
FROM keys k JOIN analytics.fct_marketing_flights m
 ON m.network_code = k.market AND m.marketing_flight_number = k.flight_no
 AND m.flight_date = k.dt AND m.origin = k.orig AND m.destination = k.dest
ORDER BY m.div1_longest DESC
"""

CROSS["Q20"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('AS','397', DATE '2024-07-08','MCO','SAN'),
           ('UA','6162',DATE '2024-07-13','RIC','IAH')
),
p AS (
    SELECT k.market, m.operator_code op, k.flight_no, m.origin, m.destination,
           m.taxi_out, m.longest_origin_return, m.taxi_in
    FROM keys k JOIN analytics.fct_marketing_flights m
     ON m.network_code = k.market AND m.marketing_flight_number = k.flight_no
     AND m.flight_date = k.dt AND m.origin = k.orig AND m.destination = k.dest
)
SELECT market, op, flight_no,
       CASE WHEN coalesce(taxi_in,0) = greatest(coalesce(taxi_out,0),coalesce(longest_origin_return,0),coalesce(taxi_in,0))
             AND coalesce(taxi_in,0) > coalesce(taxi_out,0) AND coalesce(taxi_in,0) > coalesce(longest_origin_return,0)
            THEN destination ELSE origin END,
       greatest(coalesce(taxi_out,0),coalesce(longest_origin_return,0),coalesce(taxi_in,0))
FROM p ORDER BY market
"""

CROSS["Q21"] = """
WITH keys(market, flight_no, dt, orig, dest) AS (
    VALUES ('AS','397', DATE '2024-07-08','MCO','SAN'),
           ('UA','6162',DATE '2024-07-13','RIC','IAH')
)
SELECT k.market, k.flight_no, count(*), sum(m.cancelled), sum(m.diverted)
FROM keys k JOIN analytics.fct_marketing_flights m
 ON m.network_code = k.market AND m.marketing_flight_number = k.flight_no
 AND m.origin = k.orig AND m.destination = k.dest
 AND m.flight_date BETWEEN k.dt - INTERVAL 7 DAY AND k.dt - INTERVAL 1 DAY
GROUP BY 1,2 ORDER BY 1
"""

CROSS["Q22"] = """
WITH m AS (
    SELECT month(flight_date) mon, count(*) sched, sum(cancelled) cancelled
    FROM analytics.fct_marketing_flights
    WHERE flight_date BETWEEN DATE '2024-06-01' AND DATE '2024-07-31'
    GROUP BY 1
)
SELECT max(CASE WHEN mon=6 THEN sched END), max(CASE WHEN mon=6 THEN cancelled END),
       max(CASE WHEN mon=7 THEN sched END), max(CASE WHEN mon=7 THEN cancelled END),
       round(100.0*max(CASE WHEN mon=7 THEN cancelled END)/max(CASE WHEN mon=7 THEN sched END)
           -100.0*max(CASE WHEN mon=6 THEN cancelled END)/max(CASE WHEN mon=6 THEN sched END),2),
       round(100.0*(max(CASE WHEN mon=7 THEN cancelled END)-max(CASE WHEN mon=6 THEN cancelled END))
           /max(CASE WHEN mon=6 THEN cancelled END),2)
FROM m
"""

CROSS["Q23"] = """
WITH a AS (
    SELECT count(*) sched, sum(on_time) ot FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND destination = 'EWR' AND arrival_block = '0600-0659'
),
d AS (
    SELECT count(*) sched, sum(CASE WHEN cancelled=0 AND dep_del15=0 THEN 1 ELSE 0 END) ot
    FROM analytics.flights_wide
    WHERE flight_date BETWEEN DATE '2024-07-01' AND DATE '2024-07-31'
      AND origin = 'EWR' AND departure_block = '0600-0659'
)
SELECT a.sched, d.sched, round(100.0*a.ot/a.sched,2), round(100.0*d.ot/d.sched,2)
FROM a CROSS JOIN d
"""

CROSS["Q24"] = """
WITH r AS (
    SELECT operator_code op, origin, destination, taxi_out, longest_origin_return, taxi_in
    FROM analytics.fct_marketing_flights
    WHERE flight_date = DATE '2024-07-13' AND network_code = 'UA'
      AND marketing_flight_number = '6162' AND origin = 'RIC' AND destination = 'IAH'
)
SELECT op,
       CASE WHEN coalesce(taxi_in,0) = greatest(coalesce(taxi_out,0),coalesce(longest_origin_return,0),coalesce(taxi_in,0))
             AND coalesce(taxi_in,0) > coalesce(taxi_out,0) AND coalesce(taxi_in,0) > coalesce(longest_origin_return,0)
            THEN destination ELSE origin END,
       greatest(coalesce(taxi_out,0),coalesce(longest_origin_return,0),coalesce(taxi_in,0))
FROM r
"""


# --------------------------------------------------------------------------
# SEM route: raw-semantic dbt views (raw-semantic.duckdb + facts attached as
# source_data).  The same star-shaped SQL is re-pointed at the dbt view names,
# giving a third, independent physical path over the official detail.
# --------------------------------------------------------------------------
SEM: dict[str, str] = {}
for _qid, _sql in CROSS.items():
    _v = _sql.replace("analytics.fct_marketing_flights", "analytics.marketing_detail")
    _v = _v.replace("analytics.fct_flights", "analytics.operating_detail")
    _v = _v.replace("analytics.flights_wide", "analytics.operating_detail")
    SEM[_qid] = _v

RAW_SEMANTIC = ROUND2 / "source" / "raw-semantic.duckdb"


def _plain(value):
    if isinstance(value, (Decimal,)):
        return float(value)
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    return value


def _rows(con, sql):
    return [[_plain(v) for v in row] for row in con.execute(sql).fetchall()]


def run(route: dict[str, str], database: Path, attach: dict[str, Path] | None = None):
    con = duckdb.connect(str(database), read_only=True)
    try:
        for alias, snap in (attach or {}).items():
            con.execute(f"ATTACH '{snap}' AS {alias} (READ_ONLY)")
        return {qid: _rows(con, sql) for qid, sql in route.items()}
    finally:
        con.close()


def main():
    out = {"route": {"main": "facts.duckdb raw",
                     "cross": "star.duckdb star",
                     "sem": "raw-semantic.duckdb dbt views over facts"},
           "main": run(MAIN, FACTS),
           "cross": run(CROSS, STAR),
           "sem": run(SEM, RAW_SEMANTIC, {"source_data": FACTS})}
    mismatches = [q for q in MAIN if out["main"][q] != out["cross"][q]]
    sem_mismatches = [q for q in MAIN if out["main"][q] != out["sem"][q]]
    out["routes_agree"] = not mismatches and not sem_mismatches
    out["route_mismatches"] = mismatches
    out["sem_mismatches"] = sem_mismatches
    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")
    print("main rows:", sum(len(v) for v in out["main"].values()))
    print("star agree:", not mismatches, mismatches)
    print("raw-semantic agree:", not sem_mismatches, sem_mismatches)
    for q in mismatches:
        print("  MAIN ", q, out["main"][q])
        print("  CROSS", q, out["cross"][q])
    for q in sem_mismatches:
        print("  MAIN", q, out["main"][q])
        print("  SEM ", q, out["sem"][q])


if __name__ == "__main__":
    main()