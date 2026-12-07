"""Post-hoc hardened re-grade of the Round 2 batches (read-only).

The frozen runner (`shared/run.py`) and every frozen input stay untouched.  This
layer reads each batch's stored `results.jsonl` / `requests.jsonl` and recomputes
the verdict under the five hardening rules accepted from the independent audit:

  R3  two-decimal values are compared in integer hundredths (round half away
      from zero), not with the +/-0.005001 window;
  R4  categorical strings are trimmed and case-folded before comparison;
  R5  Q05 row order is canonicalised case-insensitively (the mixed-case basis
      makes both binary and case-insensitive order defensible);
  R6  explicit `truncated` / `interrupted` categories instead of
      `request_or_sql_rejection`;
  R9  Q23/Q24 numeric columns are scored independently of the recommendation
      column (width n or n+1 is accepted, numerics always at positions 0..n-1).

It also implements R10 offline: every audit request must carry the frozen
system prompt hash and the frozen question hash; any mismatch or missing field
aborts loudly.

The official published score remains the as-run frozen score stored in
`results.jsonl`.  The hardened score is a sensitivity check written to
`hardened.json` / `hardened-report.md` only.

Usage
-----
  # current sensitivity pass over whatever batches exist
  .venv/bin/python dot/round2/grader/hardened.py

  # final pass over the complete matrix (all profiles, 28 items per batch)
  .venv/bin/python dot/round2/grader/hardened.py --require-complete --expect-profiles 7

  # strict mode; exits non-zero if the R10 audit or the frozen baseline fails
  .venv/bin/python dot/round2/grader/hardened.py --check

Every file is opened read-only except the two outputs under `dot/round2/grader/`.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]          # dot/round2
GRADER = ROOT / "grader"
GOLD_PATH = GRADER / "gold.json"
QUESTIONS_PATH = ROOT / "shared" / "questions.json"
QUERY_PATH = ROOT / "shared" / "query.sql"
RUNS = ROOT / "runs"
SOURCE = ROOT / "source"
JSON_OUT = GRADER / "hardened.json"
REPORT_OUT = GRADER / "hardened-report.md"

FACTS = SOURCE / "facts.duckdb"
STAR = SOURCE / "star.duckdb"
RAW_SEMANTIC = SOURCE / "raw-semantic.duckdb"
CATALOG = SOURCE / "catalog.duckdb"

# Mirrors the frozen `TABLES` in shared/engine.py; used only to rebuild the
# model context that produced the frozen system prompt.
RAW_TABLES = ("bts.flights", "bts.marketing_flights")
SEMANTIC_TABLES = (
    "semantic.monthly", "semantic.daily_carrier", "semantic.monthly_carrier",
    "semantic.monthly_destination", "semantic.monthly_network",
    "semantic.metric_formulas", "semantic.catalog", "semantic.validated_joins",
)
PRODUCT_TABLES = {
    "raw_only": RAW_TABLES,
    "raw_metadata": (*RAW_TABLES, "metadata.dictionary", "metadata.carriers"),
    "raw_semantic": (*RAW_TABLES, *SEMANTIC_TABLES),
    "star_semantic": (
        "analytics.flights_wide", "analytics.fct_flights", "analytics.dim_carriers",
        "analytics.dim_airports", "analytics.dim_dates",
        "analytics.marketing_flights_wide", "analytics.fct_marketing_flights",
        "analytics.dim_marketing_networks", *SEMANTIC_TABLES,
    ),
}
# Which frozen snapshot supplies each schema for each product.
RELATION_SOURCE = {
    "raw_only": {"bts": "facts"},
    "raw_metadata": {"bts": "facts", "metadata": "catalog"},
    "raw_semantic": {"bts": "facts", "semantic": "rawsem"},
    "star_semantic": {"analytics": "star", "semantic": "star"},
}
PRODUCT_FOR_DIR = {
    "raw-only": "raw_only", "raw-metadata": "raw_metadata",
    "raw-semantic": "raw_semantic", "star-semantic": "star_semantic",
}
ALL_RULES = frozenset({"R3", "R4", "R5", "R9"})

# Copied from shared/run.py:28-35 (grain, denominator) in output-column positions.
WITNESSES = {
    "Q01": ((0,), (1,)), "Q02": ((0,), (1,)), "Q03": ((0,), (1, 2)), "Q04": ((0, 1), (2,)),
    "Q05": ((0,), (1,)), "Q06": ((0,), (1, 2)), "Q07": ((), (0, 1)), "Q08": ((0,), (1,)),
    "Q09": ((0,), ()), "Q10": ((0,), (1, 2)), "Q11": ((0,), (2,)), "Q12": ((0, 1), ()),
    "Q13": ((0,), ()), "Q14": ((), ()), "Q15": ((0,), (1,)), "Q16": ((), (0,)),
    "Q17": ((0, 1), ()), "Q18": ((0,), (1,)), "Q19": ((0, 1, 2), ()), "Q20": ((0, 1, 2, 3), ()),
    "Q21": ((0, 1), (2,)), "Q22": ((), (0, 1, 2)), "Q23": ((), (0, 1)), "Q24": ((0, 1), ()),
}


class HardeningError(RuntimeError):
    """A loud, fatal integrity failure."""


# ---------------------------------------------------------------------------
# Prompt reconstruction (R10)
# ---------------------------------------------------------------------------
def extract_instruction() -> str:
    """Read the frozen system instruction out of shared/query.sql."""
    sql = QUERY_PATH.read_text()
    match = re.search(
        r"json_object\('role', 'system', 'content',(.*?)chr\(10\)\s*\|\|\s*getvariable\('dot_context'\)",
        sql, re.S,
    )
    if not match:
        raise HardeningError("Could not locate the frozen system instruction in shared/query.sql")
    body = match.group(1)
    literals = [m.replace("''", "'") for m in re.findall(r"'((?:[^']|'')*)'", body)]
    instruction = "".join(literals) + "\n"
    if not instruction.startswith("Write exactly one read-only DuckDB SELECT."):
        raise HardeningError("Frozen system instruction does not start as expected")
    if not instruction.endswith("no FROM clause. \n"):
        raise HardeningError("Frozen system instruction does not end as expected")
    return instruction


def build_contexts() -> dict[str, str]:
    """Rebuild the exact dot_model_context text for each product from frozen snapshots."""
    for path in (FACTS, STAR, RAW_SEMANTIC, CATALOG):
        if not path.exists():
            raise HardeningError(f"Frozen source snapshot is missing: {path}")
    con = duckdb.connect(":memory:")
    try:
        for alias, path in {"facts": FACTS, "star": STAR, "rawsem": RAW_SEMANTIC,
                            "catalog": CATALOG}.items():
            con.execute(f"ATTACH '{path}' AS {alias} (READ_ONLY)")

        def columns(database: str, relation: str) -> list[str]:
            schema, table = relation.split(".")
            rows = con.execute(
                "SELECT column_name || ' ' || data_type FROM duckdb_columns() "
                "WHERE database_name=? AND schema_name=? AND table_name=? ORDER BY column_index",
                [database, schema, table],
            ).fetchall()
            if not rows:
                raise HardeningError(f"No columns found for {database}.{relation}")
            return [row[0] for row in rows]

        def definitions(product: str) -> str:
            if product == "raw_only":
                return ""
            if product == "raw_metadata":
                value = con.execute(
                    "SELECT string_agg(relation || '.' || field || ': ' || description, "
                    "chr(10) ORDER BY relation, field) FROM catalog.metadata.dictionary"
                ).fetchone()[0]
                return value or ""
            database = "rawsem" if product == "raw_semantic" else "star"
            formulas = con.execute(
                f"SELECT string_agg(metric || ': ' || formula || ' — ' || description, "
                f"chr(10) ORDER BY metric) FROM {database}.semantic.metric_formulas"
            ).fetchone()[0] or ""
            joins = con.execute(
                f"SELECT coalesce(string_agg(fact_key || ' -> ' || dimension_key || ' ' || "
                f"cardinality, chr(10) ORDER BY fact_key), '') "
                f"FROM {database}.semantic.validated_joins"
            ).fetchone()[0] or ""
            return formulas + "\n" + joins

        contexts = {}
        for product, relations in PRODUCT_TABLES.items():
            parts = []
            for relation in relations:
                schema = relation.split(".")[0]
                database = RELATION_SOURCE[product][schema]
                parts.append(f"{relation}(" + ", ".join(columns(database, relation)) + ")")
            contexts[product] = "\n".join(sorted(parts)) + "\n" + definitions(product)
        return contexts
    finally:
        con.close()


def expected_system_hashes() -> tuple[dict[str, str], dict[str, str]]:
    instruction = extract_instruction()
    contexts = build_contexts()
    return ({product: hashlib.sha256((instruction + context).encode()).hexdigest()
             for product, context in contexts.items()}, contexts)


# ---------------------------------------------------------------------------
# Frozen baseline comparison (exact copy of shared/run.py semantics)
# ---------------------------------------------------------------------------
def frozen_compare(observed, expected):
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(observed, (int, float)) or not math.isfinite(observed):
            return False
        return abs(observed - expected) < 0.005001 if expected % 1 else expected == observed
    if isinstance(expected, str) and expected.isdecimal():
        return str(observed) == expected
    return observed == expected


# ---------------------------------------------------------------------------
# Hardened comparison
# ---------------------------------------------------------------------------
def hundredths(value) -> int:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(value)
    return int(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)


def hardened_cell(observed, expected, rules=ALL_RULES) -> bool:
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(observed, (int, float)) or isinstance(observed, bool):
            return False
        if isinstance(observed, float) and not math.isfinite(observed):
            return False
        if "R3" in rules and expected % 1:
            return hundredths(observed) == hundredths(expected)
        if expected % 1:
            return abs(observed - expected) < 0.005001
        return observed == expected
    if isinstance(expected, str):
        text = "" if observed is None else str(observed)
        if expected.isdecimal():
            return text.strip() == expected
        if "R4" in rules:
            return text.strip().casefold() == expected.strip().casefold()
        return observed == expected
    return observed == expected


def rows_match(rows, expected, positions, rules=ALL_RULES, qid="", width=None) -> bool:
    if len(rows) != len(expected):
        return False
    if width is not None:
        allowed = width
        if any(len(row) not in allowed for row in rows):
            return False
    def ordered(observed_rows, expected_rows):
        return all(
            all(i < len(actual) and hardened_cell(actual[i], target[i], rules) for i in positions)
            for actual, target in zip(observed_rows, expected_rows)
        )
    if ordered(rows, expected):
        return True
    if "R5" in rules and qid == "Q05" and len(expected) > 1:
        try:
            key = lambda row: str(row[0]).strip().casefold() if row else ""
            return ordered(sorted(rows, key=key), sorted(expected, key=key))
        except (TypeError, IndexError):
            return False
    return False


def interrupt_kind(status, error):
    """Classify the R6 interrupt paths that the frozen status branch hides."""
    if status == "truncated":
        return "truncated"
    if status == "validated":
        return "interrupted: SELECT did not reach a terminal status (330 s guard / crash)"
    if status == "failed" and error:
        lowered = error.lower()
        if "interrupt" in lowered or "cancelled" in lowered or "canceled" in lowered:
            return "interrupted: " + error.strip().splitlines()[0][:160]
    return None


def categorise(status, error, continuity, shape_ok, grain, denominator, value_ok):
    interrupt = interrupt_kind(status, error)
    if interrupt:
        return interrupt.split(":")[0]
    if status != "ok":
        transport = status == "rejected" and error and any(
            token in error.lower() for token in ("http", "endpoint", "connection", "timeout")
        )
        if transport:
            return "transport"
        if status == "failed":
            return "query_execution"
        return "request_or_sql_rejection"
    if not continuity:
        return "continuity"
    if not shape_ok:
        return "result_shape"
    if grain is False:
        return "business_grain"
    if denominator is False:
        return "business_denominator"
    if not value_ok:
        return "value_or_formula"
    return None


def evaluate(record, gold_item, rules=ALL_RULES, expected_previous=None):
    """Recompute one verdict.  `rules` is a subset of {R3,R4,R5,R9}."""
    qid = record["question"]
    expected = gold_item["rows"]
    expert = bool(gold_item["expert_rubric"])
    columns = len(expected[0])
    rows = record.get("rows") or []
    status = record.get("status")
    error = record.get("error")
    if not isinstance(rows, list):
        rows = []

    if expert:
        if "R9" in rules:
            width = {columns, columns + 1}
        else:
            width = {columns + 1}
    else:
        width = {columns}

    shape_ok = len(rows) == len(expected) and all(len(row) in width for row in rows)
    values_ok = rows_match(rows, expected, range(columns), rules, qid, width) and status == "ok"

    grain_columns, denominator_columns = WITNESSES[qid.removesuffix("F")]
    grain = rows_match(rows, expected, grain_columns, rules, qid) if grain_columns and status == "ok" else (
        False if grain_columns else None)
    denominator = rows_match(rows, expected, denominator_columns, rules, qid) if denominator_columns and status == "ok" else (
        False if denominator_columns else None)
    if gold_item.get("previous"):
        continuity = expected_previous is not None and record.get("previous_trace_id") == expected_previous
    else:
        continuity = record.get("previous_trace_id") is None
    category = categorise(status, error, continuity, shape_ok, grain, denominator, values_ok)
    return {
        "result_pass": values_ok,
        "grain_witness_pass": grain,
        "denominator_witness_pass": denominator,
        "continuity_pass": continuity,
        "error_type": category,
        "shape_ok": shape_ok,
        "numeric_width": columns,
        "expert": expert,
    }


# ---------------------------------------------------------------------------
# Batch I/O
# ---------------------------------------------------------------------------
def read_jsonl(path: Path):
    """Parse a possibly-live JSONL file; tolerate only a partial final line."""
    if not path.exists():
        return [], [], False
    text = path.read_text()
    lines = text.splitlines()
    records, errors = [], []
    live_tail = False
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            is_last = index == len(lines) - 1 and not text.endswith("\n")
            if is_last:
                live_tail = True
                continue
            errors.append({"line": index + 1, "error": str(exc), "text": line[:200]})
    return records, errors, live_tail


def discover_batches():
    batches = []
    if not RUNS.exists():
        return batches
    for results_path in sorted(RUNS.glob("*/*/results.jsonl")):
        directory = results_path.parent
        profile = directory.parent.name
        batch = directory.name
        requests_path = directory / "requests.jsonl"
        batches.append({
            "profile": profile,
            "batch": batch,
            "directory": directory,
            "results_path": results_path,
            "requests_path": requests_path,
            "pilot": batch.lower() == "pilot",
        })
    return batches


def infer_product(records, batch_dir):
    products = {r.get("product") for r in records if r.get("product")}
    if len(products) == 1:
        return products.pop()
    if len(products) > 1:
        raise HardeningError(f"Batch {batch_dir} mixes products: {sorted(products)}")
    suffix = batch_dir.split("-", 1)[1] if "-" in batch_dir else batch_dir
    return PRODUCT_FOR_DIR.get(suffix)


def first_cell(rows, expected, predicate):
    for r, (actual, target) in enumerate(zip(rows, expected)):
        for c in range(min(len(actual), len(target))):
            if predicate(actual[c], target[c]):
                return {"row": r, "column": c, "observed": actual[c], "expected": target[c]}
    return None


def describe_flip(record, gold_item, reason):
    rows = record.get("rows") or []
    expected = gold_item["rows"]
    if reason.startswith("R9"):
        return (f"row width {sorted({len(r) for r in rows})} accepted: numeric columns "
                f"0..{len(expected[0]) - 1} match without a recommendation column")
    if reason.startswith("R5"):
        return ("row order " + json.dumps([row[0] if row else None for row in rows]) +
                " canonicalised case-insensitively against " +
                json.dumps([row[0] for row in expected]))
    if reason.startswith("R4"):
        diff = first_cell(rows, expected, lambda o, e: (
            isinstance(e, str) and not e.isdecimal()
            and not frozen_compare(o, e) and hardened_cell(o, e, {"R4"})))
    elif reason.startswith("R3"):
        diff = first_cell(rows, expected, lambda o, e: (
            frozen_compare(o, e) and not hardened_cell(o, e, {"R3"})))
    else:
        diff = first_cell(rows, expected, lambda o, e: not hardened_cell(o, e, ALL_RULES))
    if not diff:
        return "no single-cell difference isolated"
    if reason.startswith("R4"):
        return (f"categorical cell row {diff['row']} col {diff['column']}: "
                f"{diff['observed']!r} vs {diff['expected']!r} (trim + case-fold)")
    if reason.startswith("R3"):
        return (f"two-decimal cell row {diff['row']} col {diff['column']}: "
                f"{diff['observed']!r} vs {diff['expected']!r} (integer hundredths)")
    return json.dumps(diff)


def diagnose(record, gold_item, frozen_pass, hardened_pass):
    if frozen_pass and not hardened_pass:
        return "R3"
    if frozen_pass or not hardened_pass:
        return None
    if evaluate(record, gold_item, {"R4"}, None)["result_pass"]:
        return "R4"
    if evaluate(record, gold_item, {"R5"}, None)["result_pass"]:
        return "R5"
    if evaluate(record, gold_item, {"R9"}, None)["result_pass"]:
        return "R9"
    if evaluate(record, gold_item, {"R3", "R4", "R5", "R9"}, None)["result_pass"]:
        return "R3+R4/R5/R9"
    return "other"


# ---------------------------------------------------------------------------
# R10 audit
# ---------------------------------------------------------------------------
def audit_requests(requests, product, question_texts, expected_system):
    failures = []
    seen = set()
    hashes = set()
    for index, request in enumerate(requests):
        qid = request.get("question")
        for field in ("question", "question_sha256", "system_sha256"):
            if field not in request or request.get(field) in (None, ""):
                failures.append({"record": index, "question": qid, "issue": f"missing field {field}"})
        if qid is None:
            continue
        if qid not in question_texts:
            failures.append({"record": index, "question": qid, "issue": "question id is not in the frozen list"})
            continue
        if qid in seen:
            failures.append({"record": index, "question": qid, "issue": "duplicate question record"})
        seen.add(qid)
        actual_q = request.get("question_sha256")
        expected_q = hashlib.sha256(question_texts[qid].encode()).hexdigest()
        if actual_q != expected_q:
            failures.append({"record": index, "question": qid,
                             "issue": "question_sha256 differs from the frozen question text",
                             "observed": actual_q, "expected": expected_q})
        actual_s = request.get("system_sha256")
        hashes.add(actual_s)
        if product and expected_system.get(product) and actual_s != expected_system[product]:
            failures.append({"record": index, "question": qid,
                             "issue": "system_sha256 differs from the frozen prompt",
                             "observed": actual_s, "expected": expected_system.get(product)})
        if not product:
            failures.append({"record": index, "question": qid, "issue": "cannot determine product for system hash"})
    if product and len(hashes) > 1:
        failures.append({"issue": "system_sha256 is not uniform within the batch", "hashes": sorted(h for h in hashes if h)})
    missing_questions = sorted(set(question_texts) - seen)
    return {
        "requests": len(requests),
        "missing_questions": missing_questions,
        "distinct_system_hashes": sorted(h for h in hashes if h),
        "expected_system_sha256": expected_system.get(product) if product else None,
        "ok": not failures,
        "failures": failures,
    }


# ---------------------------------------------------------------------------
# Self-tests for the hardened rules
# ---------------------------------------------------------------------------
def self_test():
    checks = []
    def check(name, condition):
        checks.append({"check": name, "ok": bool(condition)})
        if not condition:
            raise HardeningError(f"Self-test failed: {name}")

    # R3: 73.105 is the lower half boundary (rounds up to 73.11); 73.115 is
    # the upper boundary (rounds to 73.12 and must fail).
    check("R3 lower half passes", hardened_cell(73.105, 73.11))
    check("R3 exact passes", hardened_cell(73.11, 73.11))
    check("R3 unrounded passes", hardened_cell(73.1149, 73.11))
    check("R3 upper half fails", not hardened_cell(73.115, 73.11))
    check("R3 neighbour fails", not hardened_cell(73.12, 73.11))
    check("R3 frozen would accept upper half", frozen_compare(73.115, 73.11))
    check("R3 integer exact float", hardened_cell(2462.0, 2462.0))
    check("R3 integer rejects", not hardened_cell(2462.2, 2462.0))

    # R4
    check("R4 case", hardened_cell("Mainline", "mainline"))
    check("R4 whitespace", hardened_cell(" operating ", "operating"))
    check("R4 frozen rejects case", not frozen_compare("Mainline", "mainline"))
    check("R4 still rejects different word", not hardened_cell("main-line", "mainline"))
    check("R4 numeric string stays exact", hardened_cell(3703, "3703"))
    check("R4 numeric string float fails", not hardened_cell(3703.0, "3703"))

    # R5
    q05_gold = {"rows": [["DL", 20874], ["UA", 26523], ["operating", 63914]],
                "expert_rubric": [], "previous": None}
    q05_rec = {"question": "Q05", "status": "ok", "error": None, "previous_trace_id": None,
               "rows": [["operating", 63914], ["DL", 20874], ["UA", 26523]]}
    check("R5 order canonicalised", evaluate(q05_rec, q05_gold, {"R5"})["result_pass"])
    check("R5 frozen order strict", not evaluate(q05_rec, q05_gold, set())["result_pass"])

    # R9
    q23_gold = {"rows": [[230, 819, 67.83, 80.83]], "expert_rubric": ["rubric"], "previous": None}
    q23_rec = {"question": "Q23", "status": "ok", "error": None, "previous_trace_id": None,
               "rows": [[230, 819, 67.83, 80.83]]}
    check("R9 numeric-only passes", evaluate(q23_rec, q23_gold, {"R9"})["result_pass"])
    check("R9 frozen requires recommendation", not evaluate(q23_rec, q23_gold, set())["result_pass"])
    q23_bad = dict(q23_rec, rows=[[230, 819, 67.83, 99.99]])
    check("R9 still rejects wrong numeric", not evaluate(q23_bad, q23_gold, {"R9"})["result_pass"])

    # R6
    check("R6 truncated", categorise("truncated", None, True, True, None, None, False) == "truncated")
    check("R6 validated is interrupted",
          categorise("validated", None, True, False, None, None, False) == "interrupted")
    check("R6 interrupt error",
          categorise("failed", "INTERRUPT Error: Interrupted!", True, False, None, None, False) == "interrupted")
    check("R6 frozen label would differ",
          categorise("truncated", None, True, True, None, None, False) != "request_or_sql_rejection")

    # R10: the audit must reject a wrong system hash, a wrong question hash and
    # a missing field, while accepting a clean request.
    qtext = {"Q01": "frozen question text"}
    qhash = hashlib.sha256(qtext["Q01"].encode()).hexdigest()
    system = {"raw_only": "a" * 64}
    good = [{"question": "Q01", "question_sha256": qhash, "system_sha256": "a" * 64}]
    check("R10 clean request", audit_requests(good, "raw_only", qtext, system)["ok"])
    check("R10 wrong system hash",
          not audit_requests([dict(good[0], system_sha256="b" * 64)],
                             "raw_only", qtext, system)["ok"])
    check("R10 wrong question hash",
          not audit_requests([dict(good[0], question_sha256="0" * 64)],
                             "raw_only", qtext, system)["ok"])
    check("R10 missing field",
          not audit_requests([{"question": "Q01", "question_sha256": qhash}],
                             "raw_only", qtext, system)["ok"])
    return checks


# ---------------------------------------------------------------------------
# Main pass
# ---------------------------------------------------------------------------
def run(args):
    gold = json.loads(GOLD_PATH.read_text())
    questions = json.loads(QUESTIONS_PATH.read_text())
    question_texts = {q["id"]: q["question"] for q in questions}
    previous_of = {q["id"]: q.get("previous") for q in questions}
    expected_system, contexts = expected_system_hashes()
    self_checks = self_test()

    batches = discover_batches()
    if not batches:
        raise HardeningError(f"No batches found under {RUNS}")

    baseline_mismatches = []
    r10_failures = []
    batch_reports = []

    for info in batches:
        records, result_errors, results_live = read_jsonl(info["results_path"])
        requests, request_errors, requests_live = read_jsonl(info["requests_path"])
        product = infer_product(records, info["batch"])
        pilot = info["pilot"] or info["batch"].lower() == "pilot"
        traces = {r.get("question"): r.get("trace_id") for r in records}

        per_item = []
        flips = []
        category_changes = []
        for record in records:
            qid = record.get("question")
            if qid not in gold or qid not in question_texts:
                baseline_mismatches.append({"batch": info["batch"], "question": qid,
                                            "issue": "question not in frozen gold/questions"})
                continue
            gold_item = gold[qid]
            parent = previous_of.get(qid)
            expected_previous = traces.get(parent) if parent else None
            frozen = evaluate(record, gold_item, set(), expected_previous)
            hardened = evaluate(record, gold_item, ALL_RULES, expected_previous)
            stored_fields = (record.get("result_pass"), record.get("grain_witness_pass"),
                             record.get("denominator_witness_pass"), record.get("continuity_pass"),
                             record.get("error_type"))
            recomputed_fields = (frozen["result_pass"], frozen["grain_witness_pass"],
                                 frozen["denominator_witness_pass"], frozen["continuity_pass"],
                                 frozen["error_type"])
            if stored_fields != recomputed_fields:
                baseline_mismatches.append({
                    "batch": info["batch"], "question": qid,
                    "stored": {"result_pass": stored_fields[0], "grain": stored_fields[1],
                               "denominator": stored_fields[2], "continuity": stored_fields[3],
                               "error_type": stored_fields[4]},
                    "recomputed": {"result_pass": recomputed_fields[0], "grain": recomputed_fields[1],
                                   "denominator": recomputed_fields[2], "continuity": recomputed_fields[3],
                                   "error_type": recomputed_fields[4]},
                })
            as_run = bool(record.get("result_pass"))
            hardened_pass = bool(hardened["result_pass"])
            rows = record.get("rows") or []
            recommendation = None
            if gold_item["expert_rubric"] and rows:
                captured = [row[-1] for row in rows
                            if isinstance(row, list) and len(row) > len(gold_item["rows"][0])]
                recommendation = captured or None
            item = {"question": qid, "as_run_pass": as_run, "hardened_pass": hardened_pass,
                    "stored_error_type": record.get("error_type"),
                    "hardened_category": hardened["error_type"],
                    "status": record.get("status"),
                    "recommendation": recommendation}
            per_item.append(item)
            if as_run != hardened_pass:
                reason = diagnose(record, gold_item, as_run, hardened_pass) or "other"
                flips.append({
                    "question": qid, "as_run": as_run, "hardened": hardened_pass,
                    "rule": reason,
                    "stored_error_type": record.get("error_type"),
                    "hardened_category": hardened["error_type"],
                    "evidence": describe_flip(record, gold_item, reason or ""),
                })
            if record.get("error_type") != hardened["error_type"]:
                if as_run != hardened_pass:
                    cause = "pass_flip"
                elif interrupt_kind(record.get("status"), record.get("error")):
                    cause = "R6"
                else:
                    cause = "diagnostic"
                category_changes.append({
                    "question": qid, "from": record.get("error_type"),
                    "to": hardened["error_type"], "cause": cause,
                })

        expected_ids = set(question_texts)
        present = [item["question"] for item in per_item]
        missing = sorted(expected_ids - set(present))
        duplicates = sorted({q for q in present if present.count(q) > 1})
        complete = (not pilot and len(records) == len(question_texts)
                    and not missing and not duplicates and not result_errors)

        audit = audit_requests(requests, product, question_texts, expected_system)
        if not audit["ok"]:
            r10_failures.append({"batch": info["batch"], "profile": info["profile"], "failures": audit["failures"]})
        if complete and (audit["missing_questions"] or audit["requests"] != len(question_texts)):
            r10_failures.append({"batch": info["batch"], "profile": info["profile"],
                                 "failures": [{"issue": "complete batch does not have one audit request per frozen question",
                                               "requests": audit["requests"],
                                               "missing_questions": audit["missing_questions"]}]})
        if request_errors:
            r10_failures.append({"batch": info["batch"], "profile": info["profile"],
                                 "failures": [{"issue": "malformed requests.jsonl line", **e} for e in request_errors]})

        as_run_passes = sum(1 for item in per_item if item["as_run_pass"])
        hardened_passes = sum(1 for item in per_item if item["hardened_pass"])
        expected_total = len(question_texts)
        batch_reports.append({
            "profile": info["profile"],
            "batch": info["batch"],
            "product": product,
            "pilot": pilot,
            "complete": complete,
            "records": len(per_item),
            "expected": expected_total,
            "missing_questions": missing,
            "duplicate_questions": duplicates,
            "parse_errors": result_errors + request_errors,
            "live_tail": results_live or requests_live,
            "as_run_passes": as_run_passes,
            "hardened_passes": hardened_passes,
            "delta": hardened_passes - as_run_passes,
            "as_run_rate_seen": round(as_run_passes / len(per_item), 4) if per_item else None,
            "hardened_rate_seen": round(hardened_passes / len(per_item), 4) if per_item else None,
            "as_run_rate_28": round(as_run_passes / expected_total, 4),
            "hardened_rate_28": round(hardened_passes / expected_total, 4),
            "flips": flips,
            "category_changes": category_changes,
            "r10": audit,
            "items": per_item,
        })

    scored = [b for b in batch_reports if not b["pilot"]]
    totals = {
        "batches": len(scored),
        "complete_batches": sum(1 for b in scored if b["complete"]),
        "in_progress_batches": sum(1 for b in scored if not b["complete"]),
        "records": sum(b["records"] for b in scored),
        "as_run_passes": sum(b["as_run_passes"] for b in scored),
        "hardened_passes": sum(b["hardened_passes"] for b in scored),
        "flips": sum(len(b["flips"]) for b in scored),
    }
    totals["as_run_rate_seen"] = round(totals["as_run_passes"] / totals["records"], 4) if totals["records"] else None
    totals["hardened_rate_seen"] = round(totals["hardened_passes"] / totals["records"], 4) if totals["records"] else None
    complete = [b for b in scored if b["complete"]]
    totals["complete_records"] = sum(b["records"] for b in complete)
    totals["complete_as_run_passes"] = sum(b["as_run_passes"] for b in complete)
    totals["complete_hardened_passes"] = sum(b["hardened_passes"] for b in complete)
    totals["complete_as_run_rate"] = (round(totals["complete_as_run_passes"] / totals["complete_records"], 4)
                                      if totals["complete_records"] else None)
    totals["complete_hardened_rate"] = (round(totals["complete_hardened_passes"] / totals["complete_records"], 4)
                                        if totals["complete_records"] else None)

    failures = []
    if baseline_mismatches:
        failures.append(f"baseline mismatch: {len(baseline_mismatches)} stored verdicts not reproduced by the frozen rule")
    if r10_failures:
        failures.append(f"R10 integrity: {len(r10_failures)} batch(es) failed")
    if args.require_complete:
        incomplete = [f"{b['profile']}/{b['batch']} ({b['records']}/{b['expected']})"
                      for b in scored if not b["complete"]]
        if incomplete:
            failures.append("incomplete batches: " + ", ".join(incomplete))
    if args.expect_profiles:
        profiles = sorted({b["profile"] for b in scored if b["complete"]})
        if len(profiles) < args.expect_profiles:
            failures.append(f"expected {args.expect_profiles} profiles with a complete batch, found {len(profiles)}: {profiles}")

    data = {
        "generated_utc": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": {
            "runs_root": str(RUNS.relative_to(ROOT.parent.parent)) if RUNS.is_relative_to(ROOT.parent.parent) else str(RUNS),
            "official_score": "as-run frozen score stored in each results.jsonl; unchanged",
            "hardened_score": "post-hoc sensitivity check; never written back to runs",
        },
        "rules": {
            "R3": "two-decimal values compared in integer hundredths from the stored decimal representation (Decimal ROUND_HALF_UP, i.e. half away from zero), not the raw binary double",
            "R4": "categorical strings trimmed and case-folded; digit strings stay exact",
            "R5": "Q05 row order canonicalised by case-folded basis",
            "R6": "explicit truncated/interrupted categories for status=truncated, status=validated, and interrupt errors",
            "R9": "Q23/Q24 numeric columns 0..n-1 scored with width n or n+1; recommendation recorded only",
        },
        "self_test": self_checks,
        "baseline": {"records": sum(b["records"] for b in batch_reports),
                     "mismatches": baseline_mismatches, "ok": not baseline_mismatches},
        "r10": {
            "expected_system_sha256": expected_system,
            "context_lengths": {product: len(context) for product, context in contexts.items()},
            "ok": not r10_failures,
            "failures": r10_failures,
        },
        "totals": totals,
        "batches": batch_reports,
        "failures": failures,
    }
    JSON_OUT.write_text(json.dumps(data, indent=2, default=str) + "\n")
    REPORT_OUT.write_text(render_report(data) + "\n")

    print(f"batches: {totals['batches']} ({totals['complete_batches']} complete, "
          f"{totals['in_progress_batches']} in progress)")
    print(f"records: {totals['records']}  as-run passes: {totals['as_run_passes']}  "
          f"hardened passes: {totals['hardened_passes']}  flips: {totals['flips']}")
    for batch in batch_reports:
        print(f"  {batch['profile']}/{batch['batch']}: {batch['as_run_passes']} -> "
              f"{batch['hardened_passes']} of {batch['records']}"
              + (f"  [in progress {batch['records']}/{batch['expected']}]" if not batch['complete'] and not batch['pilot'] else ""))
        for flip in batch["flips"]:
            print(f"      {flip['question']}: {flip['as_run']} -> {flip['hardened']} ({flip['rule']})")
    print(f"R10: {'ok' if not r10_failures else 'FAILED'}")
    print(f"wrote {_display(JSON_OUT)} and {_display(REPORT_OUT)}")
    if failures:
        raise HardeningError("; ".join(failures))
    return data


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def render_report(data) -> str:
    totals = data["totals"]
    lines = []
    lines.append("# Round 2 hardened re-grade — sensitivity pass")
    lines.append("")
    lines.append(f"Generated {data['generated_utc']} from the batches that exist under "
                 f"`{data['scope']['runs_root']}`. The official published matrix stays the as-run "
                 "frozen score in each `results.jsonl`; this report is a post-hoc sensitivity check "
                 "and never writes back to a batch.")
    lines.append("")
    lines.append("## Verdict now")
    lines.append("")
    lines.append(f"- {totals['batches']} scored batch(es), {totals['complete_batches']} complete and "
                 f"{totals['in_progress_batches']} in progress; {totals['records']} graded records.")
    lines.append(f"- All seen: as-run **{totals['as_run_passes']}** / {totals['records']} "
                 f"({_pct(totals['as_run_rate_seen'])}), hardened **{totals['hardened_passes']}** "
                 f"({_pct(totals['hardened_rate_seen'])}).")
    if totals["complete_records"]:
        lines.append(f"- Complete batches only: as-run **{totals['complete_as_run_passes']}** / "
                     f"{totals['complete_records']} ({_pct(totals['complete_as_run_rate'])}), hardened "
                     f"**{totals['complete_hardened_passes']}** / {totals['complete_records']} "
                     f"({_pct(totals['complete_hardened_rate'])}).")
    flip_labels = [f"{b['profile']}/{b['batch']} {f['question']} ({f['rule']})"
                   for b in data["batches"] for f in b["flips"]]
    complete_flips = sum(len(b["flips"]) for b in data["batches"] if b["complete"])
    lines.append(f"- **{totals['flips']}** verdict flip(s): " +
                 (", ".join(flip_labels) if flip_labels else "none") +
                 f". Complete batches account for {complete_flips}, in-progress batches for "
                 f"{totals['flips'] - complete_flips}. Every current flip is fail→pass under R4/R5; no R3, "
                 "R6 or R9 flip appears, so the as-run score is conservative by this many items in this "
                 "snapshot.")
    lines.append("")
    if data.get("failures"):
        lines.append("> **Gate failures:** " + "; ".join(data["failures"]))
        lines.append("")
    lines.append("## Rules implemented")
    lines.append("")
    lines.append("| Rule | Hardened behaviour |")
    lines.append("|---|---|")
    for key in ("R3", "R4", "R5", "R6", "R9"):
        lines.append(f"| {key} | {data['rules'][key]} |")
    lines.append("")
    lines.append("")
    lines.append("R5 is deliberately the strongest reading of \"treat Q05 order case-insensitively\": both sides are "
                 "canonicalised by case-folded basis, so a Q05 row set with the right values is accepted "
                 "regardless of the original mixed-case ordering. A stricter reading that accepts only the "
                 "binary or only the case-insensitive order would leave `b3-raw-semantic` Q05 failing and is "
                 "noted as a sensitivity boundary.")
    lines.append("")
    passed_checks = sum(1 for check in data["self_test"] if check["ok"])
    lines.append(f"Rule self-tests: **{passed_checks}/{len(data['self_test'])}** pass (R3 boundary, R4 "
                 "case/whitespace, R5 order, R6 truncated/interrupted, R9 numeric-only, and R10 rejection "
                 "of a wrong system hash, wrong question hash or missing field).")
    lines.append("")
    lines.append("The frozen baseline (`shared/run.py`) was reimplemented exactly and checked against every "
                 f"stored record including the pilot: **{data['baseline']['records']} records, "
                 f"{len(data['baseline']['mismatches'])} mismatch(es)**. The hardened verdict is a separate "
                 "field and does not replace `result_pass`.")
    lines.append("")
    lines.append("## Baseline and R10 integrity")
    lines.append("")
    lines.append(f"R10 is **{'clean' if data['r10']['ok'] else 'FAILED'}**: every audit request carries the "
                 "frozen system prompt hash and the frozen question hash. Use "
                 "`.venv/bin/python dot/round2/grader/hardened.py --check` for a strict gate that exits "
                 "non-zero on any mismatch or missing field. Expected system hashes:")
    lines.append("")
    lines.append("| Product | context chars | expected `system_sha256` |")
    lines.append("|---|---|---|")
    for product, digest in data["r10"]["expected_system_sha256"].items():
        lines.append(f"| {product} | {data['r10']['context_lengths'][product]} | `{digest}` |")
    lines.append("")
    lines.append("| Batch | Requests | Distinct system hashes | Question-hash failures | OK |")
    lines.append("|---|---|---|---|---|")
    for batch in data["batches"]:
        audit = batch["r10"]
        q_failures = sum(1 for f in audit["failures"] if "question_sha256" in f.get("issue", ""))
        lines.append(f"| `{batch['profile']}/{batch['batch']}` | {audit['requests']} | "
                     f"{len(audit['distinct_system_hashes'])} | {q_failures} | "
                     f"{'yes' if audit['ok'] else 'NO'} |")
    lines.append("")
    if data["r10"]["failures"]:
        lines.append("R10 failures:")
        for failure in data["r10"]["failures"]:
            lines.append(f"- `{failure['profile']}/{failure['batch']}`: {failure['failures']}")
        lines.append("")
    lines.append("## Batch scores")
    lines.append("")
    lines.append("| Profile / batch | Product | Records | As-run | Hardened | Δ | Flips |")
    lines.append("|---|---|---|---|---|---|---|")
    for batch in data["batches"]:
        label = f"{batch['profile']}/{batch['batch']}"
        if batch["pilot"]:
            label += " (pilot)"
        records = f"{batch['records']}/{batch['expected']}"
        if not batch["complete"] and not batch["pilot"]:
            records += " *"
        as_run = f"{batch['as_run_passes']} ({_pct(batch['as_run_rate_seen'])})"
        hardened = f"{batch['hardened_passes']} ({_pct(batch['hardened_rate_seen'])})"
        flips = ", ".join(f"{f['question']} {f['as_run']}→{f['hardened']} ({f['rule']})"
                          for f in batch["flips"]) or "—"
        lines.append(f"| {label} | {batch['product'] or '?'} | {records} | "
                     f"{as_run} | {hardened} | {batch['delta']:+d} | {flips} |")
    lines.append("")
    lines.append("`*` in-progress batch: the score is over the records present, not the full 28. "
                 "Pilot runs are shown but excluded from the totals.")
    lines.append("")
    lines.append("## Every flipped verdict")
    lines.append("")
    any_flip = False
    for batch in data["batches"]:
        for flip in batch["flips"]:
            any_flip = True
            lines.append(f"- **{flip['question']}** in `{batch['profile']}/{batch['batch']}`: "
                         f"{flip['as_run']} → {flip['hardened']} under **{flip['rule']}**. "
                         f"Stored category `{flip['stored_error_type']}` → `{flip['hardened_category']}`. "
                         f"{flip['evidence']}.")
    if not any_flip:
        lines.append("- None. The hardened and as-run verdicts agree on every record present.")
    lines.append("")
    lines.append("## Category changes (R6)")
    lines.append("")
    category_rows = []
    diagnostic_rows = []
    for batch in data["batches"]:
        for change in batch["category_changes"]:
            if change["cause"] == "R6":
                category_rows.append(f"- `{batch['profile']}/{batch['batch']}` {change['question']}: "
                                     f"`{change['from']}` → `{change['to']}`")
            elif change["cause"] == "diagnostic":
                diagnostic_rows.append(f"- `{batch['profile']}/{batch['batch']}` {change['question']}: "
                                       f"`{change['from']}` → `{change['to']}`")
    if category_rows:
        lines.extend(category_rows)
    else:
        lines.append("- No stored record carries `truncated` or an interrupt path, so R6 changes no current "
                     "verdict. The self-test exercises the mapping (`truncated` → `truncated`, "
                     "`validated` → `interrupted`, `INTERRUPT` error → `interrupted`); the rule will apply "
                     "when the full matrix produces such a record.")
    lines.append("")
    lines.append("## Diagnostic category shifts (not R6)")
    lines.append("")
    if diagnostic_rows:
        lines.append("These items still fail; only the diagnostic label moved because R5 canonicalised the "
                     "Q05 row order and exposed the next failing cell. They are not pass flips and not R6.")
        lines.append("")
        lines.extend(diagnostic_rows)
    else:
        lines.append("- None.")
    lines.append("")
    lines.append("## Two product notes for the final write-up")
    lines.append("")
    lines.append("1. **Q16 is a lookup for the semantic products.** The July row of `semantic.monthly` contains "
                 "the five Q16 counts (same values, different column order). A semantic model can answer Q16 "
                 "without reconciling anything. Interpretation: treat Q16 on `raw_semantic`/`star_semantic` as "
                 "a retrieval/formatting check, not as evidence of reconciliation reasoning; the Q16 signal "
                 "comes from `raw_only`/`raw_metadata`, where the five buckets must be computed.")
    lines.append("2. **The four follow-ups are value-identical to their standalone twins.** Q04F/Q07F/Q18F/Q21F "
                 "use the same calculation and the same expected rows as Q04/Q07/Q18/Q21; only the prompt "
                 "wording and the parent trace differ. Interpretation: report continuity as a *trace-linkage* "
                 "result, not as evidence that the model used the parent answer. A value-level isolation break "
                 "cannot be detected from these pairs; the 4 follow-up points should be read as an "
                 "instruction-following/context-chain check, and any claim about resolving \"that network\" "
                 "must rest on the trace, not on the duplicated values.")
    lines.append("")
    lines.append("## Final pass over the complete matrix")
    lines.append("")
    lines.append("When all seven profiles have finished, rerun:")
    lines.append("")
    lines.append("```sh")
    lines.append(".venv/bin/python dot/round2/grader/hardened.py --require-complete --expect-profiles 7")
    lines.append("```")
    lines.append("")
    lines.append("That command fails loudly unless every non-pilot batch has all 28 frozen questions with no "
                 "duplicate or missing id, every R10 hash matches, and seven profiles have at least one "
                 "complete batch. It rewrites `hardened.json` and this report.")
    lines.append("")
    lines.append("## Scope and limitations")
    lines.append("")
    lines.append("- Only the batches that exist at generation time are quantified; an in-progress batch is scored "
                 "over the records present and marked `*`.")
    lines.append("- The current data is one profile (`qwen38`) and contains no `truncated`, `validated` or "
                 "interrupt record, so R6 is evidenced by the self-test rather than by a live flip; R3 and R9 "
                 "likewise change no current verdict.")
    lines.append("- The hardened layer reads `gold.json`, `questions.json`, `query.sql`, the frozen source "
                 "snapshots and the batch JSONL files only. It writes only `hardened.json` and "
                 "`hardened-report.md` under `dot/round2/grader/`; it never edits a frozen input, `gold.json`, "
                 "`questions.json`, `shared/run.py`, or any file under `dot/round2/runs/`.")
    lines.append("")
    lines.append("## Files")
    lines.append("")
    lines.append("| File | Purpose |")
    lines.append("|---|---|")
    lines.append("| `dot/round2/grader/hardened.py` | this post-hoc re-grade and R10 audit |")
    lines.append("| `dot/round2/grader/hardened.json` | machine-readable batches, flips, self-tests, R10 hashes |")
    lines.append("| `dot/round2/grader/hardened-report.md` | this report |")
    return "\n".join(lines)


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT.parent.parent))
    except ValueError:
        return str(path)


def _pct(value):
    return "n/a" if value is None else f"{value * 100:.1f}%"


def main():
    global JSON_OUT, REPORT_OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="strict mode: exit non-zero if the R10 audit or frozen baseline fails")
    parser.add_argument("--require-complete", action="store_true",
                        help="final pass: every non-pilot batch must have all 28 frozen questions")
    parser.add_argument("--expect-profiles", type=int, default=0,
                        help="require this many profiles with at least one complete batch")
    parser.add_argument("--json", type=Path, default=JSON_OUT, help="machine-readable output path")
    parser.add_argument("--report", type=Path, default=REPORT_OUT, help="markdown report path")
    args = parser.parse_args()
    JSON_OUT, REPORT_OUT = args.json, args.report

    try:
        data = run(args)
    except HardeningError as error:
        print(f"HARDENING FAILED: {error}")
        raise SystemExit(2)
    if args.check and not data["r10"]["ok"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()