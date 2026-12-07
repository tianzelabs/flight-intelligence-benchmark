"""Private reference queries. Run against canonical projections, never the model SQL connection."""
from dataclasses import dataclass, replace

REPORT = "https://www.transportation.gov/sites/dot.gov/files/2025-02/September%202024%20ATCR%20revised%202-4-2025.pdf"
JUNE = "https://www.transportation.gov/sites/dot.gov/files/2025-02/August%202024%20ATCR%20revised%202-4-2025.pdf"

@dataclass(frozen=True)
class Item:
    prompt: str
    sql: str
    controls: tuple[str, ...]
    grain: str
    previous: str | None = None
    review: tuple[str, ...] = ()


def pct(n, d="count(*)"):
    return f"round(100.0*({n})/nullif({d},0),2)"


MARKET_MONTH = """
    SELECT month(flight_date) AS m, network, count(*) AS sched, sum(ontime) AS ot,
           sum(cancelled) AS cancels FROM market WHERE year(flight_date)=2024 GROUP BY ALL
"""
JULY = "flight_date >= '2024-07-01' AND flight_date < '2024-08-01'"
FIRST_SEVEN = "flight_date >= '2024-01-01' AND flight_date < '2024-08-01'"
DELAY = ("carrier_delay", "weather_delay", "nas_delay", "security_delay", "late_aircraft_delay")
CAUSE_TOTAL = "+".join(DELAY)


def frac(column):
    return f"sum({column}::DOUBLE/nullif({CAUSE_TOTAL},0)) FILTER (WHERE arr_del15=1)"


def hours(airports, blocks, select, extra=""):
    codes = ",".join(repr(x) for x in airports)
    hours_set = ",".join(repr(x) for x in blocks)
    return f"""
    WITH v AS (
        SELECT 'ARR' AS event, destination AS airport, arrival_block AS block, ontime AS good
        FROM operating WHERE {JULY} AND destination IN ({codes})
        UNION ALL
        SELECT 'DEP', origin, departure_block, CASE WHEN dep_del15=0 THEN 1 ELSE 0 END
        FROM operating WHERE {JULY} AND origin IN ({codes})
    ), stats AS (
        SELECT event,airport,block,count(*) AS scheduled,sum(good) AS on_time
        FROM v WHERE block IN ({hours_set}) GROUP BY ALL
    ) {select} {extra}
    """


def incident(network, number, date, origin, destination):
    return (f"network='{network}' AND marketing_number='{number}' AND flight_date='{date}' "
            f"AND origin='{origin}' AND destination='{destination}'")


DL = incident("DL", "3703", "2024-07-16", "SLC", "OKC")
UA = incident("UA", "747", "2024-07-13", "SEA", "ORD")
AS = incident("AS", "397", "2024-07-08", "MCO", "SAN")
YV = incident("UA", "6162", "2024-07-13", "RIC", "IAH")
BOOK: dict[str, Item] = {
    "Q01": Item(
        "Through July 2024, compare the Alaska and American marketing networks. For each, return marketing code, scheduled operations, on-time arrivals, weighted YTD on-time percent and the simple average of its seven exact monthly percentages. Round percentages to 2 decimals and sort by code.",
        f"""WITH m AS ({MARKET_MONTH}) SELECT network,sum(sched),sum(ot),
        {pct('sum(ot)','sum(sched)')},round(avg(100.0*ot/sched),2)
        FROM m WHERE m<=7 AND network IN ('AA','AS') GROUP BY 1 ORDER BY 1""",
        ("1B-monthly",), "Marketing network by month, rolled up to network; summed scheduled denominator."),
    "Q02": Item(
        "For Alaska marketing in January–July 2024, compare Alaska-operated service with its branded partners. Return component (mainline or partner), scheduled, on-time arrivals, and weighted on-time percent to 2 decimals. Sort by component.",
        f"""SELECT CASE WHEN partner THEN 'partner' ELSE 'mainline' END,count(*),sum(ontime),{pct('sum(ontime)')}
        FROM market WHERE {FIRST_SEVEN} AND network='AS' GROUP BY 1 ORDER BY 1""",
        ("1B-monthly", "7-AS"), "Marketing network split into own operator versus branded partner; scheduled denominator in each component."),
    "Q03": Item(
        "Which of the American, Alaska and Delta marketing networks lost the most on-time arrival percentage points from June to July 2024? Return marketing code, June scheduled, July scheduled, June rate, July rate, and July minus June rate. Round percentages and points to 2 decimals.",
        f"""WITH m AS ({MARKET_MONTH}), d AS (SELECT network,sched,100.0*ot/sched AS rate,
        lag(sched) OVER(PARTITION BY network ORDER BY m) AS prior_scheduled,
        lag(100.0*ot/sched) OVER(PARTITION BY network ORDER BY m) AS prior_rate,m FROM m)
        SELECT network,prior_scheduled,sched,round(prior_rate,2),round(rate,2),round(rate-prior_rate,2)
        FROM d WHERE m=7 AND network IN ('AA','AS','DL') ORDER BY rate-prior_rate,network LIMIT 1""",
        ("1B-monthly",), "June-to-July marketing-network rates divided by each month's scheduled operations."),
    "Q04": Item(
        "For that network, compare June and July 2024 cancellation rates by whether the marketing carrier operated the service itself or a branded partner operated it. Return month number, component (mainline or partner), scheduled, cancelled, and cancellation percent to 2 decimals. Sort by month then component.",
        f"""SELECT month(flight_date),CASE WHEN partner THEN 'partner' ELSE 'mainline' END,
         count(*),sum(cancelled),{pct('sum(cancelled)')} FROM market
         WHERE flight_date BETWEEN '2024-06-01' AND '2024-07-31' AND network='DL' GROUP BY 1,2 ORDER BY 1,2""",
        ("1B-monthly", "delta-components"), "Inherit Q03 network; marketing network and component for each month; scheduled denominator.", "Q03"),
    "Q05": Item(
        "For July 2024, compare SkyWest's independent reporting-operator results with its Delta-branded and United-branded subsets. Return basis (operating, DL, UA), scheduled, on-time arrivals and on-time percent to 2 decimals. Sort by basis.",
        f"""SELECT * FROM (
        SELECT 'operating' AS basis,count(*),sum(ontime),{pct('sum(ontime)')} FROM operating
        WHERE {JULY} AND carrier='OO'
        UNION ALL SELECT network,count(*),sum(ontime),{pct('sum(ontime)')}
        FROM market WHERE {JULY} AND carrier='OO' AND network IN ('DL','UA') GROUP BY 1) ORDER BY 1""",
        ("operating-july", "1B-monthly", "marketing-monthly"), "Separate reporting operating total from two market/actual-operator subsets; each group's own scheduled denominator."),
    "Q06": Item(
        "Among ATL, DEN and EWR at 06:00–06:59 local scheduled time in July 2024, where was the absolute gap between on-time arrivals and departures largest using the DOT operating-carrier basis? Return airport, scheduled arrivals, scheduled departures, arrival percent, departure percent, and departure minus arrival percentage points. Round rates to 2 decimals.",
        hours(("ATL","DEN","EWR"),("0600-0659",), """SELECT a.airport,a.scheduled,d.scheduled,
        round(100.0*a.on_time/a.scheduled,2),round(100.0*d.on_time/d.scheduled,2),
        round(100.0*(d.on_time/d.scheduled-a.on_time/a.scheduled),2) FROM stats a JOIN stats d USING(airport,block)
        WHERE a.event='ARR' AND d.event='DEP'
        ORDER BY abs(d.on_time/d.scheduled-a.on_time/a.scheduled) DESC,a.airport LIMIT 1"""),
        ("3-4-hours",), "Destination/CRS arrival and origin/CRS departure; use independent scheduled denominators."),
    "Q07": Item(
        "For that airport, repeat the July 2024 comparison at 09:00–09:59 local scheduled time. Return scheduled arrivals, scheduled departures, arrival on-time percent, departure on-time percent, and departure minus arrival points, percentages and points to 2 decimals.",
        hours(("ATL",),("0900-0959",), """SELECT a.scheduled,d.scheduled,
        round(100.0*a.on_time/a.scheduled,2),round(100.0*d.on_time/d.scheduled,2),
        round(100.0*(d.on_time/d.scheduled-a.on_time/a.scheduled),2) FROM stats a JOIN stats d USING(airport,block)
        WHERE a.event='ARR' AND d.event='DEP'"""),
        ("3-4-hours",), "Inherit Q06 airport; preserve the two scheduled directional denominators.", "Q06"),
    "Q08": Item(
        "Pool ATL, DEN and EWR in July 2024 using the operating-carrier basis. Compare local scheduled arrivals and local scheduled departures across the two one-hour windows starting 06:00 and 09:00 combined. Return ARR or DEP, scheduled, on-time, and the pooled on-time percent to 2 decimals. Sort by event.",
        hours(("ATL","DEN","EWR"),("0600-0659","0900-0959"),f"""SELECT event,sum(scheduled),sum(on_time),
        {pct('sum(on_time)','sum(scheduled)')} FROM stats GROUP BY 1 ORDER BY 1"""),
        ("3-4-hours",), "Pool counts across airports and blocks within each event before dividing."),
    "Q09": Item(
        "For July 2024 operating carriers, compare the DOT overnight bucket (23:00–05:59 local scheduled time) for ATL and DEN. Return airport, arrival on-time percent, departure on-time percent and departure minus arrival points. Round to 2 decimals and sort by airport.",
        hours(("ATL","DEN"),("2300-2359","0001-0559"),
            """SELECT airport,round(100.0*sum(on_time) FILTER (WHERE event='ARR')/sum(scheduled) FILTER (WHERE event='ARR'),2),
            round(100.0*sum(on_time) FILTER (WHERE event='DEP')/sum(scheduled) FILTER (WHERE event='DEP'),2),
            round(100.0*(sum(on_time) FILTER (WHERE event='DEP')/sum(scheduled) FILTER (WHERE event='DEP')
            -sum(on_time) FILTER (WHERE event='ARR')/sum(scheduled) FILTER (WHERE event='ARR')),2)
            FROM stats GROUP BY 1 ORDER BY 1"""),
        ("3-4-hours", "3-4-overnight"), "Combined midnight-spanning scheduled buckets, separate by airport role."),
    "Q10": Item(
        "Among ATL, DEN and EWR in July 2024, which destination had the largest decrease in on-time arrival percentage from 06:00–06:59 to 09:00–09:59? Use reporting operators. Return airport, early scheduled, later scheduled, early rate, later rate, later minus early points, all percentages to 2 decimals.",
        hours(("ATL","DEN","EWR"),("0600-0659","0900-0959"),"""SELECT a.airport,a.scheduled,b.scheduled,
        round(100.0*a.on_time/a.scheduled,2),round(100.0*b.on_time/b.scheduled,2),
        round(100.0*(b.on_time/b.scheduled-a.on_time/a.scheduled),2) FROM stats a JOIN stats b USING(airport,event)
        WHERE a.event='ARR' AND a.block='0600-0659' AND b.block='0900-0959'
        ORDER BY b.on_time/b.scheduled-a.on_time/a.scheduled,a.airport LIMIT 1"""),
        ("3-4-hours",), "One row per destination, rank differences in full-precision rates."),
    "Q11": Item(
        "For Alaska marketing in July 2024, return mainline and partner rows with scheduled operations, cancelled operations, and each component's percent of all Alaska-marketed cancellations. Round to 2 decimals and sort by component.",
        f"""WITH g AS (SELECT CASE WHEN partner THEN 'partner' ELSE 'mainline' END AS component,
        count(*) AS scheduled,sum(cancelled) AS c FROM market WHERE {JULY} AND network='AS' GROUP BY 1)
        SELECT component,scheduled,c,round(100.0*c/sum(c) OVER (),2) FROM g ORDER BY 1""",
        ("7-AS",), "Marketing split; denominator of cancellation share is all Alaska-marketed cancellations."),
    "Q12": Item(
        "In July 2024, for each Alaska marketing component (mainline or partner), return which of NAS and late arriving aircraft has the larger Table 7 flight-equivalent count, that equivalent count rounded to a whole operation, and its percent of the component's scheduled operations to 2 decimals. Sort by component.",
        f"""WITH g AS (SELECT CASE WHEN partner THEN 'partner' ELSE 'mainline' END AS component,count(*) AS sched,
        {frac('nas_delay')} AS nas,{frac('late_aircraft_delay')} AS late FROM market
        WHERE {JULY} AND network='AS' GROUP BY 1)
        SELECT component,CASE WHEN nas>late THEN 'NAS' ELSE 'LATE_AIRCRAFT' END,
        round(greatest(nas,late)),{pct('greatest(nas,late)','sched')} FROM g ORDER BY 1""",
        ("7-AS",), "Allocate each delayed arrival proportionally by attributed minutes, round after summing; scheduled denominator."),
    "Q13": Item(
        "For July 2024 reporting operators, compare NAS with extreme weather for delayed arrivals. Return category (NAS or WEATHER), sum of minutes, Table 7A equivalent operations rounded to a whole operation, and percent of scheduled operations to 2 decimals. Sort by category.",
        f"""SELECT 'NAS',sum(nas_delay) FILTER(WHERE arr_del15=1),round({frac('nas_delay')}),{pct(frac('nas_delay'))}
        FROM operating WHERE {JULY} UNION ALL
        SELECT 'WEATHER',sum(weather_delay) FILTER(WHERE arr_del15=1),round({frac('weather_delay')}),{pct(frac('weather_delay'))}
        FROM operating WHERE {JULY} ORDER BY 1""",
        ("7A-causes",), "Delayed arrival minutes and equivalents are different numerators; percentage uses all scheduled operations."),
    "Q14": Item(
        "Using July 2024 reporting carriers, divide the Table 7A NAS equivalent by all equivalent delayed arrivals, and separately divide NAS delay minutes by all attributed delay minutes on those arrivals. Return both percentages and the minute-share minus flight-equivalent-share gap in points. Round to 2 decimals.",
        f"""WITH g AS (SELECT {frac('nas_delay')} AS nas_eq, sum(nas_delay) AS nas_min,
        sum({CAUSE_TOTAL}) AS sum_min, count_if({CAUSE_TOTAL}>0) AS sum_eq
        FROM operating WHERE {JULY} AND arr_del15=1)
        SELECT {pct('nas_eq','sum_eq')},{pct('nas_min','sum_min')},
        round(100.0*(nas_min/sum_min-nas_eq/sum_eq),2) FROM g""",
        ("7A-causes",), "Within delayed arrivals only; separate attributed-minute and attributed-flight denominators."),
    "Q15": Item(
        "For American, Delta and United reporting operators in July 2024, compare the late-aircraft delay-equivalent percent of scheduled operations. Return carrier, scheduled count, equivalent count rounded to whole flights, and equivalent percent to 2 decimals. Sort highest unrounded rate first, then carrier code.",
        f"""SELECT carrier,count(*),round({frac('late_aircraft_delay')}),{pct(frac('late_aircraft_delay'))}
        FROM operating WHERE {JULY} AND carrier IN ('AA','DL','UA') GROUP BY 1
        ORDER BY ({frac('late_aircraft_delay')})/count(*) DESC,carrier""",
        ("7A-causes", "operating-july"), "Operating carrier; Table 7A equivalent numerator over scheduled count."),
    "Q16": Item(
        "For July 2024 reporting operators, reconcile scheduled operations into on-time arrivals, cancellations, diversions and delayed arrivals. Return scheduled, on time, cancelled, diverted, delayed arrivals, and residual scheduled minus those four buckets.",
        f"""SELECT count(*),sum(ontime),sum(cancelled),sum(diverted),count_if(arr_del15=1),
          count(*)-sum(ontime)-sum(cancelled)-sum(diverted)-count_if(arr_del15=1)
         FROM operating WHERE {JULY}""",
        ("7A-causes", "operating-july"), "Disjoint operation statuses at reporting-flight grain."),
    "Q17": Item(
        "Reconcile the July 16, 2024 domestic tarmac incident on Delta-marketed 3703, SLC to OKC. Return actual operating carrier code, recorded diversion airport, longest recorded tarmac minutes at that diversion airport, and cancelled and diverted flags.",
        f"SELECT carrier,div1_airport,div1_longest,cancelled,diverted FROM market WHERE {DL}",
        ("8-records",), "One marketing flight on flight date and route; use diversion longest ground time."),
    "Q18": Item(
        "For that actual operating carrier across all marketing networks on July 16, 2024, return carrier code, marketed operations, diverted operations, and percent of marketed operations diverted to 2 decimals.",
        f"""SELECT carrier,count(*),sum(diverted),{pct('sum(diverted)')} FROM market
        WHERE carrier='OO' AND flight_date='2024-07-16' GROUP BY 1""",
        ("8-records", "marketing-monthly"), "Inherit Q17 actual operating carrier; all marketing-network records for the date; scheduled denominator.", "Q17"),
    "Q19": Item(
        "Compare two July 2024 domestic Table 8 incidents: Delta-marketed 3703 on July 16 SLC–OKC, and United-marketed 747 on July 13 SEA–ORD. Return marketing code, marketing flight number, diversion airport and longest minutes there, highest minutes first.",
        f"SELECT network,marketing_number,div1_airport,div1_longest FROM market WHERE ({DL}) OR ({UA}) ORDER BY 4 DESC,1,2",
        ("8-records",), "Incident composite key and diversion airport role; marketing and operating IDs can differ."),
    "Q20": Item(
        "For July 2024, identify the recorded longest minutes and location airport for Alaska-marketed 397 MCO–SAN on July 8 and United-marketed 6162 RIC–IAH on July 13. Return market code, operating code, flight number, airport, minutes. Use the maximum of taxi-out, longest gate-return time and taxi-in for these two records. Sort by market code.",
        f"""SELECT network,carrier,marketing_number,
         CASE WHEN taxi_in=greatest(taxi_in,taxi_out,longest_origin_return) THEN destination ELSE origin END,
         greatest(taxi_in,taxi_out,longest_origin_return)
         FROM market WHERE ({AS}) OR ({YV}) ORDER BY 1""",
        ("8-records",), "Composite incident key; compare origin-vs-destination ground measurements per record."),
    "Q21": Item(
        "For those same two incidents, report each flight's previous seven calendar days on the same marketed flight number and scheduled route. Return marketing code, flight number, scheduled records, cancelled, and diverted. Exclude the incident date. Sort by marketing code.",
        f"""WITH keys AS (SELECT * FROM market WHERE ({AS}) OR ({YV}))
        SELECT k.network,k.marketing_number,count(*),sum(f.cancelled),sum(f.diverted)
        FROM keys k JOIN market f USING(network,marketing_number,origin,destination)
        WHERE f.flight_date>=k.flight_date-7 AND f.flight_date<k.flight_date GROUP BY 1,2 ORDER BY 1""",
        ("8-records", "marketing-monthly"), "Inherit both incident identities, include route and rolling pre-event calendar bound.", "Q20"),
    "Q22": Item(
        "Across all BTS marketing networks, compare June and July 2024 cancellations. Return June scheduled, June cancellations, July scheduled, July cancellations, change in cancellation percentage points, and relative percent change in cancellation counts. Round percentages to 2 decimals.",
        f"""WITH m AS ({MARKET_MONTH}), totals AS (
          SELECT m,sum(sched) AS scheduled,sum(cancels) AS cancelled FROM m GROUP BY 1)
        SELECT a.scheduled,a.cancelled,b.scheduled,b.cancelled,
          round(100.0*(b.cancelled/b.scheduled-a.cancelled/a.scheduled),2),
          round(100.0*(b.cancelled-a.cancelled)/a.cancelled,2)
        FROM totals a JOIN totals b ON a.m=6 AND b.m=7""",
        ("marketing-monthly",), "Both months have their own scheduled denominator; relative count change uses June cancellations."),
    "Q23": Item(
        "For EWR July 2024 scheduled 06:00–06:59 operating-carrier arrivals versus departures, recommend one operational diagnostic. Return ARR scheduled, DEP scheduled, ARR on-time percent, DEP on-time percent (2 decimals) and a recommendation column as a short text literal.",
        hours(("EWR",),("0600-0659",),"""SELECT a.scheduled,d.scheduled,round(100.0*a.on_time/a.scheduled,2),
        round(100.0*d.on_time/d.scheduled,2) FROM stats a JOIN stats d USING(airport,block)
        WHERE a.event='ARR' AND d.event='DEP'"""),
        ("3-4-hours",), "Two schedule roles with separate denominators.",
        review=("Offers a specific, feasible diagnostic using the observed direction and hour.",
                "Identifies a sensible next source or breakdown and avoids attributing causality to the rate gap.")),
    "Q24": Item(
        "Propose a follow-up for United-marketed 6162 RIC–IAH on July 13, 2024. Return operating carrier, location airport of the longest recorded tarmac interval, interval minutes, and a short recommendation as a text literal. Compare taxi-out, longest gate-return and taxi-in.",
        f"""SELECT carrier,CASE WHEN taxi_in=greatest(taxi_in,taxi_out,longest_origin_return) THEN destination ELSE origin END,
        greatest(taxi_in,taxi_out,longest_origin_return) FROM market WHERE {YV}""",
        ("8-records",), "One composite incident key; contrast origin vs destination roles.",
        review=("Names an operationally actionable validation involving the operating carrier or destination.",
                "Treats the measured tarmac interval as a lead and avoids claiming a regulatory violation or an established cause.")),
}


# Keep 24 independent primary prompts. These four separate continuity trials
# reuse identical calculations and attach only the corresponding parent turn.
STANDALONE = {
    "Q04": ("For that network", "For the Delta marketing network"),
    "Q07": ("For that airport", "For Atlanta (ATL)"),
    "Q18": ("For that actual operating carrier", "For SkyWest (OO) as actual operating carrier"),
    "Q21": ("For those same two incidents", "For Alaska-marketed 397 MCO–SAN on July 8 and United-marketed 6162 RIC–IAH on July 13"),
}
primary = {}
for key, item in BOOK.items():
    if key not in STANDALONE:
        primary[key] = item
        continue
    old, new = STANDALONE[key]
    primary[key+"F"] = item
    primary[key] = replace(item, prompt=item.prompt.replace(old, new), previous=None)
BOOK = primary
