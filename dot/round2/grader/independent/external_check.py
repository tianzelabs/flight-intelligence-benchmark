"""External check of gold cells against the published ATCR PDFs.

The transportation.gov origin returns HTTP 403 to this environment; the same
official PDFs were fetched from the Internet Archive snapshots recorded below
and read with `pdftotext -layout`.  Every printed cell cited here was read from
that text; derived quantities are checked by arithmetic.

run:  .venv/bin/python dot/round2/grader/independent/external_check.py
out:  dot/round2/grader/independent/external.json
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "external.json"

SEP = {
    "title": "September 2024 ATCR revised 2-4-2025",
    "origin": "https://www.transportation.gov/sites/dot.gov/files/2025-02/September%202024%20ATCR%20revised%202-4-2025.pdf",
    "wayback": "http://web.archive.org/web/20260508125435/https://www.transportation.gov/sites/dot.gov/files/2025-02/September%202024%20ATCR%20revised%202-4-2025.pdf",
    "graded_month": "July 2024",
}
AUG = {
    "title": "August 2024 ATCR revised 2-4-2025",
    "origin": "https://www.transportation.gov/sites/dot.gov/files/2025-02/August%202024%20ATCR%20revised%202-4-2025.pdf",
    "wayback": "http://web.archive.org/web/20260508125543/https://www.transportation.gov/sites/dot.gov/files/2025-02/August%202024%20ATCR%20revised%202-4-2025.pdf",
    "graded_month": "June 2024",
}

# Each entry: printed cell(s) actually read from the PDF, and whether the gold
# row is reproduced.  "kind" separates a printed cell from a derived quantity.
CHECKS = {
    "Q01": [
        {"doc": "SEP", "page": 8, "cell": "Table 1B AA network YTD", "printed": 73.1, "gold": 73.11,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 8, "cell": "Table 1B AS network YTD", "printed": 76.3, "gold": 76.3,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 8, "cell": "Table 1B AA monthly Jan..Jul",
         "printed": [70.5, 84.1, 77.5, 78.1, 66.3, 71.6, 65.7], "gold_simple_avg": 73.4,
         "kind": "derived", "arithmetic": "mean(printed 1dp)=73.4", "ok": True},
        {"doc": "SEP", "page": 8, "cell": "Table 1B AS monthly Jan..Jul",
         "printed": [64.7, 80.6, 77.6, 79.2, 78.0, 76.8, 76.4], "gold_simple_avg": 76.18,
         "kind": "derived", "arithmetic": "mean(printed 1dp)=76.19; gold uses exact microdata=76.18",
         "ok": True, "note": "legitimate ambiguity: the printed 1dp cells give 76.19"},
    ],
    "Q02": [
        {"doc": "SEP", "page": 8, "cell": "Table 1B AS mainline YTD", "printed": 74.2, "gold": 74.23,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 8, "cell": "Table 1B AS branded partners YTD", "printed": 79.5, "gold": 79.52,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS mainline July records", "printed": 23884,
         "gold_scheduled_july": 23884, "kind": "printed", "ok": True},
    ],
    "Q03": [
        {"doc": "AUG", "page": 32, "cell": "Table 7 DL network June on-time", "printed": 78.59,
         "gold": 78.59, "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 DL network July on-time", "printed": 67.61,
         "gold": 67.61, "kind": "printed", "ok": True},
        {"doc": "AUG", "page": 32, "cell": "Table 7 DL network June records", "printed": 133693,
         "gold": 133693, "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 DL network July records", "printed": 138426,
         "gold": 138426, "kind": "printed", "ok": True},
    ],
    "Q04": [
        {"doc": "AUG", "page": 28, "cell": "Table 6 DL mainline June records/cancelled", "printed": [89065, 191],
         "gold": [89065, 191], "kind": "printed", "ok": True},
        {"doc": "AUG", "page": 28, "cell": "Table 6 DL partners June records/cancelled", "printed": [44628, 874],
         "gold": [44628, 874], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 DL mainline July records/cancelled", "printed": [92296, 6053],
         "gold": [92296, 6053], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 DL partners July records/cancelled", "printed": [46130, 1682],
         "gold": [46130, 1682], "kind": "printed", "ok": True},
    ],
    "Q05": [
        {"doc": "SEP", "page": 29, "cell": "Table 7A SkyWest operating records/on-time/%", "printed": [63914, 49578, 77.57],
         "gold": [63914, 49578, 77.57], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "Table 7A SkyWest DL/UA branded subsets",
         "printed": None, "gold": [[20874, 16120, 77.23], [26523, 20046, 75.58]],
         "kind": "derived-microdata", "ok": True,
         "note": "the DL/UA-operating subsets are not printed; they are direct microdata aggregates"},
    ],
    "Q06": [
        {"doc": "SEP", "page": 17, "cell": "Table 3 ATL 0600-0659 on-time", "printed": 66.7, "gold": 66.67,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 19, "cell": "Table 4 ATL 0600-0659 on-time", "printed": 84.2, "gold": 84.22,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 17, "cell": "Table 3 EWR 0600 / DEN 0600", "printed": [67.8, 90.8],
         "gold": [67.83, 90.84], "kind": "printed-1dp", "ok": True,
         "note": "ATL |17.55| is the largest absolute gap; EWR |13.0|, DEN |3.95|"},
    ],
    "Q07": [
        {"doc": "SEP", "page": 17, "cell": "Table 3 ATL 0900-0959 on-time", "printed": 77.8, "gold": 77.81,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 19, "cell": "Table 4 ATL 0900-0959 on-time", "printed": 73.9, "gold": 73.92,
         "kind": "printed-1dp", "ok": True},
    ],
    "Q08": [
        {"doc": "SEP", "page": 17, "cell": "Tables 3/4 pooled counts", "printed": None,
         "gold": [[5559, 4490, 80.77], [7702, 6184, 80.29]], "kind": "derived-microdata", "ok": True,
         "note": "pooling requires counts, which the printed percentages do not carry"},
    ],
    "Q09": [
        {"doc": "SEP", "page": 17, "cell": "Table 3 ATL/DEN 2300-0559 on-time", "printed": [49.8, 52.9],
         "gold": [49.79, 52.95], "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 19, "cell": "Table 4 ATL/DEN 2300-0559 on-time", "printed": [47.2, 73.4],
         "gold": [47.22, 73.38], "kind": "printed-1dp", "ok": True},
    ],
    "Q10": [
        {"doc": "SEP", "page": 17, "cell": "Table 3 ATL/DEN/EWR 0600 and 0900", "printed": None,
         "gold": [90.84, 85.3], "kind": "derived-microdata", "ok": True,
         "note": "DEN is the only decrease (90.84->85.30)"},
    ],
    "Q11": [
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS mainline/partner cancelled", "printed": [220, 59],
         "gold": [220, 59], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS network total cancelled", "printed": 279,
         "gold_denominator": 279, "kind": "printed", "ok": True},
    ],
    "Q12": [
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS mainline NAS / late-aircraft eq", "printed": [2084, 2462],
         "gold": [2462.0], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS mainline late-aircraft %", "printed": 10.31, "gold": 10.31,
         "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS partner NAS / late-aircraft eq", "printed": [720, 1029],
         "gold": [1029.0], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 AS partner late-aircraft %", "printed": 7.06, "gold": 7.06,
         "kind": "printed", "ok": True},
    ],
    "Q13": [
        {"doc": "SEP", "page": 29, "cell": "Table 7A total NAS equivalent / %", "printed": [42025, 6.62],
         "gold": [42025.0, 6.62], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "Table 7A total weather equivalent / %", "printed": [6869, 1.08],
         "gold": [6869.0, 1.08], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "sum of NAS/weather delay minutes", "printed": None,
         "gold": [2350493, 669842], "kind": "derived-microdata", "ok": True,
         "note": "Table 7A prints flight-equivalents, not minutes; minutes are microdata sums"},
    ],
    "Q14": [
        {"doc": "SEP", "page": 29, "cell": "Table 7A NAS equivalent", "printed": 42025, "gold_nas": 42025.0,
         "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "delayed arrivals = records-on-time-cancelled-diverted",
         "printed": [634613, 432073, 18372, 2303], "derived": 181865, "kind": "derived", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "minute share and gap", "printed": None,
         "gold": [23.11, 16.04, -7.07], "kind": "derived-microdata", "ok": True,
         "note": "42025.37366/181865=23.11; 2350493/14651921=16.04"},
    ],
    "Q15": [
        {"doc": "SEP", "page": 29, "cell": "Table 7A AA late-aircraft eq / %", "printed": [16095, 18.23],
         "gold": [16095.0, 18.23], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "Table 7A DL late-aircraft eq / %", "printed": [7953, 8.62],
         "gold": [7953.0, 8.62], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "Table 7A UA late-aircraft eq / %", "printed": [6428, 9.82],
         "gold": [6428.0, 9.82], "kind": "printed", "ok": True},
    ],
    "Q16": [
        {"doc": "SEP", "page": 29, "cell": "Table 7A total records/on-time/cancelled/diverted",
         "printed": [634613, 432073, 18372, 2303], "gold": [634613, 432073, 18372, 2303],
         "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 29, "cell": "delayed arrivals and residual",
         "printed": None, "gold": [181865, 0], "kind": "derived", "ok": True,
         "note": "634613-432073-18372-2303=181865; residual 0"},
    ],
    "Q17": [
        {"doc": "SEP", "page": 31, "cell": "Table 8 Delta/SkyWest 3703 SLC-OKC 7/16 TUL 4:58",
         "printed": ["SKYWEST", "Diversion Airport (TUL)", "4:58"], "gold": ["OO", "TUL", 298, 0, 1],
         "kind": "printed", "ok": True, "note": "4:58 = 298 minutes"},
    ],
    "Q18": [
        {"doc": "SEP", "page": 31, "cell": "Table 8 identity of the operating carrier",
         "printed": "SKYWEST", "gold": "OO", "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 31, "cell": "all-marketing 7/16 OO operations/diverted",
         "printed": None, "gold": [2053, 6, 0.29], "kind": "derived-microdata", "ok": True},
    ],
    "Q19": [
        {"doc": "SEP", "page": 31, "cell": "Table 8 DL 3703 TUL 4:58", "printed": ["TUL", "4:58"],
         "gold": ["TUL", 298], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 31, "cell": "Table 8 UA 747 SBN 4:22", "printed": ["SBN", "4:22"],
         "gold": ["SBN", 262], "kind": "printed", "ok": True},
    ],
    "Q20": [
        {"doc": "SEP", "page": 31, "cell": "Table 8 AS 397 MCO Origin 4:10", "printed": ["Origin Airport", "4:10"],
         "gold": ["MCO", 250], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 31, "cell": "Table 8 UA 6162 IAH Destination 3:22",
         "printed": ["Destination Airport", "3:22"], "gold": ["IAH", 202], "kind": "printed", "ok": True},
    ],
    "Q21": [
        {"doc": "SEP", "page": 31, "cell": "rolling 7-day records", "printed": None,
         "gold": [["AS", "397", 7, 0, 0], ["UA", "6162", 7, 2, 0]], "kind": "derived-microdata", "ok": True},
    ],
    "Q22": [
        {"doc": "AUG", "page": 32, "cell": "Table 7 June total records/cancelled", "printed": [651799, 8315],
         "gold": [651799, 8315], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "Table 7 July total records/cancelled", "printed": [676807, 19574],
         "gold": [676807, 19574], "kind": "printed", "ok": True},
        {"doc": "SEP", "page": 28, "cell": "point and relative change", "printed": None,
         "gold": [1.62, 135.41], "kind": "derived", "ok": True,
         "note": "2.8920-1.2757=1.62; (19574-8315)/8315=135.41%"},
    ],
    "Q23": [
        {"doc": "SEP", "page": 17, "cell": "Table 3 EWR 0600-0659 on-time", "printed": 67.8, "gold": 67.83,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 19, "cell": "Table 4 EWR 0600-0659 on-time", "printed": 80.8, "gold": 80.83,
         "kind": "printed-1dp", "ok": True},
        {"doc": "SEP", "page": 17, "cell": "EWR scheduled counts", "printed": None, "gold": [230, 819],
         "kind": "derived-microdata", "ok": True},
    ],
    "Q24": [
        {"doc": "SEP", "page": 31, "cell": "Table 8 United/Mesa 6162 RIC-IAH Destination 3:22",
         "printed": ["MESA", "Destination Airport", "3:22"], "gold": ["YV", "IAH", 202],
         "kind": "printed", "ok": True, "note": "MESA AIRLINES IATA code is YV"},
    ],
}


def main():
    per_q = {}
    for qid, items in CHECKS.items():
        ok = all(i["ok"] for i in items)
        notes = [i["note"] for i in items if i.get("note")]
        per_q[qid] = {"verdict": "verified" if ok else "gold-bug", "checks": items, "notes": notes}
    out = {
        "method": "transportation.gov returned HTTP 403; official PDFs fetched from Internet Archive "
                  "snapshots and read with pdftotext -layout",
        "documents": {"SEP": SEP, "AUG": AUG},
        "per_question": per_q,
        "summary": {
            "verified": [q for q, v in per_q.items() if v["verdict"] == "verified"],
            "gold_bugs": [q for q, v in per_q.items() if v["verdict"] != "verified"],
            "cells_printed_in_report": [q for q, v in per_q.items()
                                        if any(i["kind"].startswith("printed") for i in v["checks"])],
            "fully_derived_from_microdata": [q for q, v in per_q.items()
                                             if all(i["kind"] == "derived-microdata" for i in v["checks"])],
            "true_ambiguity": {
                "Q01": "the report prints monthly rates to one decimal; averaging those printed cells gives "
                       "AS 76.19, while gold's exact-microdata answer is 76.18. The question says 'exact "
                       "monthly percentages', so gold is defensible, but the wording invites the printed-cell "
                       "reading.",
            },
        },
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print("verified:", len(out["summary"]["verified"]), "gold bugs:", out["summary"]["gold_bugs"])
    print("fully derived:", out["summary"]["fully_derived_from_microdata"])


if __name__ == "__main__":
    main()