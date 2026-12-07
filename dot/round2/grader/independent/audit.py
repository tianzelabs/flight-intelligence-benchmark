"""Audit of the Round 2 grading mechanics in shared/run.py.

Produces concrete, reproducible evidence for each risk area:
tolerance boundaries, int/float and string comparison, row order and sort-key
ties, NULL/empty/truncation/interrupt paths, grain & denominator witnesses,
follow-up continuity, expert items, and prompt-context integrity.

Read-only: it never writes to a frozen input and never opens a product run.
run:  .venv/bin/python dot/round2/grader/independent/audit.py
out:  dot/round2/grader/independent/checks.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
ROUND2 = HERE.parents[1]
GOLD = ROUND2 / "grader" / "gold.json"
OUT = HERE / "checks.json"

# Copied verbatim from shared/run.py:47-54 so the audit exercises the real rule.
def grader_compare(observed, expected):
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(observed, (int, float)) or not math.isfinite(observed):
            return False
        return abs(observed - expected) < 0.005001 if expected % 1 else expected == observed
    if isinstance(expected, str) and expected.isdecimal():
        return str(observed) == expected
    return observed == expected


# Copied from shared/run.py:28-35 (grain, denominator) in output-column positions.
WITNESSES = {
    "Q01": ((0,), (1,)), "Q02": ((0,), (1,)), "Q03": ((0,), (1, 2)), "Q04": ((0, 1), (2,)),
    "Q05": ((0,), (1,)), "Q06": ((0,), (1, 2)), "Q07": ((), (0, 1)), "Q08": ((0,), (1,)),
    "Q09": ((0,), ()), "Q10": ((0,), (1, 2)), "Q11": ((0,), (2,)), "Q12": ((0, 1), ()),
    "Q13": ((0,), ()), "Q14": ((), ()), "Q15": ((0,), (1,)), "Q16": ((), (0,)),
    "Q17": ((0, 1), ()), "Q18": ((0,), (1,)), "Q19": ((0, 1, 2), ()), "Q20": ((0, 1, 2, 3), ()),
    "Q21": ((0, 1), (2,)), "Q22": ((), (0, 1, 2)), "Q23": ((), (0, 1)), "Q24": ((0, 1), ()),
}

# Sort keys stated by each question, as output-column positions.
SORT_KEYS = {
    "Q01": [0], "Q02": [0], "Q03": [], "Q04": [0, 1], "Q05": [0], "Q06": [],
    "Q07": [], "Q08": [0], "Q09": [0], "Q10": [], "Q11": [0], "Q12": [0],
    "Q13": [0], "Q14": [], "Q15": [3, 0], "Q16": [], "Q17": [], "Q18": [],
    "Q19": [3], "Q20": [0], "Q21": [0], "Q22": [], "Q23": [], "Q24": [],
}


def columns_for(db, relations):
    con = duckdb.connect(str(db), read_only=True)
    try:
        out = []
        for rel in relations:
            schema, name = rel.split(".")
            cols = con.execute(
                "select column_name || ' ' || data_type from duckdb_columns() "
                "where schema_name=? and table_name=? order by column_index", [schema, name]
            ).fetchall()
            out.append(f"{rel}(" + ", ".join(c[0] for c in cols) + ")")
        return "\n".join(sorted(out))
    finally:
        con.close()


def semantic_text(db):
    con = duckdb.connect(str(db), read_only=True)
    try:
        formulas = con.execute(
            "select string_agg(metric || ': ' || formula || ' — ' || description, chr(10) order by metric) "
            "from semantic.metric_formulas"
        ).fetchone()[0] or ""
        joins = con.execute(
            "select coalesce(string_agg(fact_key || ' -> ' || dimension_key || ' ' || cardinality, "
            "chr(10) order by fact_key), '') from semantic.validated_joins"
        ).fetchone()[0] or ""
        return formulas + ("\n" + joins if joins else "")
    finally:
        con.close()


def build_contexts():
    facts = ROUND2 / "source" / "facts.duckdb"
    star = ROUND2 / "source" / "star.duckdb"
    catalog = ROUND2 / "source" / "catalog.duckdb"
    raw_tables = ["bts.flights", "bts.marketing_flights"]
    sem_tables = ["semantic.monthly", "semantic.daily_carrier", "semantic.monthly_carrier",
                  "semantic.monthly_destination", "semantic.monthly_network",
                  "semantic.metric_formulas", "semantic.catalog", "semantic.validated_joins"]
    ctx = {}
    ctx["raw_only"] = columns_for(facts, raw_tables)
    meta = columns_for(catalog, ["metadata.dictionary", "metadata.carriers"])
    con = duckdb.connect(str(catalog), read_only=True)
    definitions = con.execute(
        "select string_agg(relation || '.' || field || ': ' || description, chr(10) "
        "order by relation, field) from metadata.dictionary"
    ).fetchone()[0]
    con.close()
    ctx["raw_metadata"] = columns_for(facts, raw_tables) + "\n" + meta + "\n" + definitions
    ctx["raw_semantic"] = columns_for(facts, raw_tables) + "\n" + columns_for(
        ROUND2 / "source" / "raw-semantic.duckdb", sem_tables) + "\n" + semantic_text(
        ROUND2 / "source" / "raw-semantic.duckdb")
    star_tables = ["analytics.flights_wide", "analytics.fct_flights", "analytics.dim_carriers",
                   "analytics.dim_airports", "analytics.dim_dates", "analytics.marketing_flights_wide",
                   "analytics.fct_marketing_flights", "analytics.dim_marketing_networks"]
    ctx["star_semantic"] = columns_for(star, star_tables) + "\n" + columns_for(star, sem_tables) + "\n" + semantic_text(star)
    return ctx


def actual_contexts():
    """Read each product's real dot_model_context read-only, attaching sources."""
    specs = {
        "raw_only": (ROUND2 / "raw-only" / "raw-only.duckdb", {}),
        "raw_metadata": (ROUND2 / "raw-metadata" / "raw-metadata.duckdb",
                         {"source_data": ROUND2 / "source" / "facts.duckdb",
                          "column_catalog": ROUND2 / "source" / "catalog.duckdb"}),
        "raw_semantic": (ROUND2 / "raw-semantic" / "raw-semantic.duckdb",
                         {"source_data": ROUND2 / "source" / "facts.duckdb",
                          "compiled_metrics": ROUND2 / "source" / "raw-semantic.duckdb"}),
        "star_semantic": (ROUND2 / "star-product" / "star-semantic.duckdb",
                          {"source_data": ROUND2 / "source" / "star.duckdb"}),
    }
    out = {}
    for name, (file, attaches) in specs.items():
        con = duckdb.connect(str(file), read_only=True)
        try:
            for alias, snap in attaches.items():
                con.execute(f"ATTACH '{snap}' AS {alias} (READ_ONLY)")
            out[name] = con.execute("select context from dot_model_context").fetchone()[0]
        finally:
            con.close()
    return out


def gold_scalars(gold):
    values = []
    for qid, target in gold.items():
        for row in target["rows"]:
            for cell in row:
                if isinstance(cell, (int, float)) and not isinstance(cell, bool):
                    values.append((qid, cell))
    return values


def main():
    gold = json.loads(GOLD.read_text())
    out = {}

    # ---- 1. float tolerance vs ROUND / two-decimal requests -----------------
    tol = []
    for expected, probes in [
        (73.11, [73.1049, 73.105, 73.1099, 73.11, 73.115, 73.1151]),
        (76.3, [76.2949, 76.295, 76.3049, 76.305]),
        (-10.98, [-10.9851, -10.985, -10.98, -10.975, -10.9749]),
        (2462.0, [2461.999, 2462, 2462.0, 2462.0001, 2462.2]),
        (634613, [634613, 634613.0, 634612.9999, 634613.4]),
        (0, [0, 0.0, -0.0, 0.004, 0.0049]),
    ]:
        tol.append({
            "expected": expected,
            "integer_valued": bool(expected % 1 == 0),
            "rule": "exact equality" if expected % 1 == 0 else "abs(diff) < 0.005001",
            "probes": [{"observed": o, "passes": grader_compare(o, expected)} for o in probes],
        })
    # Show the exact half-cent width for every fractional gold value.
    halves = []
    for qid, v in gold_scalars(gold):
        if isinstance(v, float) and v % 1:
            halves.append({"qid": qid, "gold": v,
                           "pass_lo": v - 0.005001, "pass_hi": v + 0.005001,
                           "note": "a value +0.005 away (the adjacent 2-dp cell at a tie) passes"})
    out["tolerance"] = {
        "rule": "abs(observed-expected) < 0.005001 for non-integer expected; exact equality otherwise",
        "half_cent_is_inclusive": grader_compare(73.115, 73.11) and grader_compare(73.105, 73.11),
        "boundary_cases": tol,
        "fractional_gold_values": len(halves),
        "example_windows": [h for h in halves if h["qid"] in ("Q01", "Q03", "Q22", "Q05")],
    }

    # ---- 2. integer vs float, strings, case, whitespace, leading zeros ------
    out["comparison_types"] = {
        "int_vs_float": [
            {"gold": 634613, "observed": 634613.0, "passes": grader_compare(634613.0, 634613)},
            {"gold": 2462.0, "observed": 2462, "passes": grader_compare(2462, 2462.0)},
            {"gold": 2462.0, "observed": 2462.2, "passes": grader_compare(2462.2, 2462.0)},
            {"gold": 0, "observed": 0.0, "passes": grader_compare(0.0, 0)},
        ],
        "strings": [
            {"gold": "mainline", "observed": "mainline", "passes": grader_compare("mainline", "mainline")},
            {"gold": "mainline", "observed": "Mainline", "passes": grader_compare("Mainline", "mainline")},
            {"gold": "mainline", "observed": " mainline", "passes": grader_compare(" mainline", "mainline")},
            {"gold": "DL", "observed": "dl", "passes": grader_compare("dl", "DL")},
            {"gold": "3703", "observed": 3703, "passes": grader_compare(3703, "3703")},
            {"gold": "3703", "observed": 3703.0, "passes": grader_compare(3703.0, "3703")},
            {"gold": "0747", "observed": 747, "passes": grader_compare(747, "0747")},
        ],
        "notes": ["string comparison is case- and whitespace-sensitive",
                  "numeric strings compare via str(observed) so 3703.0 fails but 3703 passes",
                  "no gold string has a leading zero, so the leading-zero path is currently untested"],
    }

    # ---- 3. row order strictness and sort-key ties --------------------------
    ties = {}
    for qid, target in gold.items():
        rows = target["rows"]
        key = SORT_KEYS[qid.removesuffix("F")]
        if not key:
            ties[qid] = {"sort_key": [], "duplicate_sort_values": False, "note": "single expected row"}
            continue
        seen, dup = set(), False
        for row in rows:
            t = tuple(row[i] for i in key)
            if t in seen:
                dup = True
            seen.add(t)
        ties[qid] = {"sort_key": key, "duplicate_sort_values": dup,
                     "sort_values": [tuple(row[i] for i in key) for row in rows]}
    out["row_order"] = {
        "strict": "positions_match zips rows in expected order; any permutation fails",
        "tie_found": any(v["duplicate_sort_values"] for v in ties.values()),
        "per_question": ties,
        "mixed_case_sort_risk": "Q05 sorts on basis with values DL, UA, operating; binary ASC puts "
                                "uppercase before lowercase, a lower()/case-insensitive sort reverses the last two.",
    }

    # ---- 4. NULL / empty / truncation / interrupt ---------------------------
    out["result_paths"] = {
        "null": "compare() returns False for observed None; shape also fails if a row is short",
        "empty": "len(result)==len(expected) is False for [] so category=result_shape",
        "truncation": {
            "mechanism": "query.sql reads LIMIT 1001, stores 1000, status='truncated' when >1000 (query.sql:76,81)",
            "grading": "grade() requires status=='ok'; 'truncated' is mis-labelled "
                       "'request_or_sql_rejection' by the status branch in run.py:78-81",
            "largest_expected_rows": max(len(t["rows"]) for t in gold.values()),
        },
        "interrupt": {
            "mechanisms": "Timer(330) calls db.interrupt (run.py:217); engine sets duckdb_ai_timeout_seconds=300 "
                          "(engine.py:153); HTTP timeout is 295 s (run.py:161)",
            "risk": "a query that finishes between 295 s and 330 s is exposed to the interrupt; and a SELECT "
                    "interrupted after the run row is 'validated' is not updated to 'failed', so it would be "
                    "category=request_or_sql_rejection rather than query_execution",
        },
        "status_categories": {"truncated": "request_or_sql_rejection", "validated_no_result": "request_or_sql_rejection",
                              "failed": "query_execution", "rejected+transport": "transport"},
    }

    # ---- 5. grain & denominator witnesses ----------------------------------
    witness = {}
    for qid, target in gold.items():
        base = qid.removesuffix("F")
        g, d = WITNESSES[base]
        e = target["rows"][0]
        wide = len(e) + (1 if target["expert_rubric"] else 0)
        witness[qid] = {
            "grain_columns": [{"position": i, "gold_value": e[i]} for i in g if i < len(e)],
            "denominator_columns": [{"position": i, "gold_value": e[i]} for i in d if i < len(e)],
            "empty_grain": len(g) == 0,
            "empty_denominator": len(d) == 0,
            "rows": len(target["rows"]),
            "numeric_width": len(e),
        }
    out["witnesses"] = {
        "mechanism": "grain/denominator are diagnostic booleans; result_pass separately requires every "
                     "expected column to match, so the witness columns are already part of the pass test.",
        "empty_denominator_questions": [q for q, v in witness.items() if v["empty_denominator"]],
        "empty_grain_questions": [q for q, v in witness.items() if v["empty_grain"]],
        "fully_unwitnessed": [q for q, v in witness.items() if v["empty_grain"] and v["empty_denominator"]],
        "per_question": witness,
    }

    # ---- 6. continuity ------------------------------------------------------
    out["continuity"] = {
        "rule": "follow-up requires previous_trace_id == parent trace_id; primaries require previous_trace_id IS NULL",
        "ids": {q: t.get("previous") for q, t in gold.items() if t.get("previous")},
        "identical_twins": {
            "pairs": [["Q04F", "Q04"], ["Q07F", "Q07"], ["Q18F", "Q18"], ["Q21F", "Q21"]],
            "note": "each follow-up has the same frozen answer as its standalone twin; continuity therefore "
                    "tests trace linkage only, and a value-level isolation break cannot be seen if the twin "
                    "answers are structurally identical",
        },
        "parent_failure": "query.sql only links status='ok' runs, so a failed parent leaves the child with "
                          "no previous trace and continuity automatically fails",
    }

    # ---- 7. expert Q23 / Q24 -----------------------------------------------
    out["expert"] = {
        "Q23": {"gold_numeric": gold["Q23"]["rows"], "runner_width": 5,
                "numeric_exact": True, "recommendation": "row[-1] captured, state pending, rubric listed"},
        "Q24": {"gold_numeric": gold["Q24"]["rows"], "runner_width": 4,
                "numeric_exact": True, "recommendation": "row[-1] captured, state pending, rubric listed"},
        "risk": "omitting the recommendation makes shape fail and loses the whole item even when the "
                "numeric cells are right; the recommendation text itself is never scored automatically",
    }

    # ---- 8. prompt / audit integrity ---------------------------------------
    reconstructed = build_contexts()
    try:
        contexts = actual_contexts()
        context_source = "actual product dot_model_context, read read-only with source snapshots attached"
    except Exception as error:  # pragma: no cover
        contexts = reconstructed
        context_source = f"reconstructed from schema+metric text (actual read failed: {error})"
    flat = gold_scalars(gold)
    hits = []
    for product, ctx in contexts.items():
        for qid, v in flat:
            for token in {str(v), f"{v:.2f}" if isinstance(v, float) else str(v)}:
                if len(token) >= 3 and token in ctx:
                    at = ctx.find(token)
                    snippet = ctx[max(0, at - 55):at + 45].replace("\n", " ")
                    benign = "Miles" in snippet and token == "250"
                    hits.append({"product": product, "qid": qid, "value": v, "token": token,
                                 "snippet": snippet,
                                 "benign": benign,
                                 "note": "dictionary prose 'every 250 Miles'; not an answer cell" if benign else None})
    leaks = [h for h in hits if not h["benign"]]
    out["prompt_integrity"] = {
        "context_sources": "system content = instruction string + dot_model_context (schema columns + "
                           "metric formulas + validated joins); user content = previous run text + question",
        "context_source_checked": context_source,
        "context_lengths": {k: len(v) for k, v in contexts.items()},
        "gold_value_hits": leaks,
        "benign_coincidences": [h for h in hits if h["benign"]],
        "clean": not leaks,
        "audit_forwarder_checks": ["exact question text", "single system+user message",
                                   "model id", "frozen parameters", "stream=false",
                                   "previous-context text equals the runner's planned trace text"],
        "gap": "the forwarder records system_sha256 but does not compare it with a frozen expected hash; "
               "context integrity rests on frozen-input hashes, not on an audit assertion",
    }

    # ---- 9. answer leakage through the semantic product (not the prompt) ----
    con = duckdb.connect(str(ROUND2 / "source" / "star.duckdb"), read_only=True)
    july = con.execute("select scheduled_flights, cancelled_flights, diverted_flights, on_time_flights, "
                       "delayed_flights from semantic.monthly where month between '2024-07-01' and '2024-07-31'"
                       ).fetchone()
    con.close()
    q16 = gold["Q16"]["rows"][0][:5]
    out["product_leakage"] = {
        "semantic_monthly_july_order": ["scheduled", "cancelled", "diverted", "on_time", "delayed"],
        "semantic_monthly_july": list(july),
        "q16_expected_order": ["scheduled", "on_time", "cancelled", "diverted", "delayed"],
        "q16_expected": q16,
        "direct_select_possible": sorted(july) == sorted(q16),
        "note": "the semantic products expose monthly aggregates; Q16's five counts are one row of "
                "semantic.monthly (columns differ only in order), so semantic products can answer Q16 by "
                "lookup. This is product design, not a gold error, but it weakens Q16 as a capability "
                "signal for those products.",
    }

    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")
    print("tolerance half-cent inclusive:", out["tolerance"]["half_cent_is_inclusive"])
    print("tie found:", out["row_order"]["tie_found"])
    print("fully unwitnessed:", out["witnesses"]["fully_unwitnessed"])
    print("gold leaks in context:", leaks)
    print("Q16 direct select:", out["product_leakage"]["direct_select_possible"])


if __name__ == "__main__":
    main()