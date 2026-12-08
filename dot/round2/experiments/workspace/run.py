"""Interactive 28-item matrix over the private DuckDB workspace.

Each question gets a fresh connection to the product database and a fresh temp
schema.  The model may run up to 8 SQL executions (SELECT or session-local TEMP
DDL), receives column names plus at most 50 rows (or the exact error text) per
inspection, and finishes with one FINAL SELECT that the frozen grader scores.

Continuity items receive the parent question and its result as previous context,
exactly as a human would see it in the same notebook.

Usage:
    set -a; . ./.round2-credentials.env; set +a
    .venv/bin/python dot/round2/experiments/workspace/run.py \
        --config dot/round2/experiments/star_v4/model-config.json \
        --profile strata_balanced_v4 \
        --products star_v4 raw_semantic \
        --destination dot/round2/runs/strata_balanced_v4
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from session import GOLD, PROFILES, QUESTIONS, Endpoint, LIMITS, Session, digest, grade, line
from workspace_engine import PRODUCTS, ROOT, setup

WITNESSES = {}


def previous_context(parent_question, parent_result):
    """The previous question and its visible result, as a notebook cell would show."""
    if not parent_question:
        return ""
    rows = json.dumps(parent_result.get("rows", [])[:100], default=str)
    sql = parent_result.get("sql") or ""
    return (f"Previous question: {parent_question}\n"
            f"Previous SQL: {sql}\n"
            f"Previous result: {rows[:3000]}")


def one_product(product, spec, questions, gold, destination, batch):
    results_file = destination / f"{product}-results.jsonl"
    requests_file = destination / f"{product}-requests.jsonl"
    turns_file = destination / f"{product}-turns.jsonl"
    sessions = {}
    by_id = {}
    with results_file.open("x") as results, requests_file.open("x") as requests, turns_file.open("x") as turns:
        for question in questions:
            qid = question["id"]
            parent_id = question["previous"]
            parent = by_id.get(parent_id) if parent_id else None
            trace_id = str(uuid.uuid4())
            previous_text = previous_context(parent["question"] if parent else None, parent or {})
            target = gold[qid]
            # Fresh connection = fresh temp schema; the product views persist in
            # the product database and source_data is re-attached read-only.
            db = setup(product, {spec["profile"]: spec})
            try:
                endpoint = Endpoint(spec)
                session = Session(
                    db=db, endpoint=endpoint, product=product, question=question["question"],
                    previous_text=previous_text, question_id=qid, trace_id=trace_id,
                    parent_trace=parent["trace_id"] if parent else None, target=target,
                    limits=LIMITS, requests_file=requests, turns_file=turns)
                outcome = session.run()
            finally:
                db.close()
            outcome["trace_id"] = trace_id
            outcome["question"] = qid
            outcome["question_text"] = question["question"]
            outcome["product"] = product
            outcome["profile"] = spec["profile"]
            outcome["parent_trace"] = parent["trace_id"] if parent else None
            outcome["previous_question"] = parent_id
            outcome["question_type"] = question.get("question_type", "primary")
            outcome["elapsed_seconds"] = round(outcome["elapsed_seconds"], 3)
            graded = grade(qid, outcome["rows"], target, outcome["status"],
                           outcome["parent_trace"], parent["trace_id"] if parent else None,
                           outcome["error"])
            outcome.update(graded)
            outcome["passed"] = bool(graded["result_pass"])
            line(results, outcome)
            print(f"{product} {qid} {outcome['status']} pass={outcome['passed']} "
                  f"steps={outcome['executions']} sec={outcome['elapsed_seconds']}", flush=True)
            by_id[qid] = {**outcome, "question": question["question"]}
            sessions[qid] = trace_id
    return results_file


def summarize(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    passes = sum(1 for row in rows if row["passed"])
    tokens = sum((row.get("usage") or {}).get("total_tokens", 0) for row in rows)
    latencies = sorted(row["elapsed_seconds"] for row in rows)
    steps = sum(row["executions"] for row in rows)

    def pct(values, q):
        return values[min(len(values) - 1, int(round(q * (len(values) - 1))))] if values else None

    return {
        "items": len(rows),
        "passes": passes,
        "accuracy": round(passes / len(rows), 4) if rows else None,
        "total_tokens": tokens,
        "tokens_per_correct": round(tokens / passes, 1) if passes else None,
        "mean_steps": round(steps / len(rows), 2) if rows else None,
        "median_seconds": pct(latencies, 0.5),
        "p95_seconds": pct(latencies, 0.95),
        "gpu_seconds": round(sum(latencies), 1),
        "gpu_seconds_per_correct": round(sum(latencies) / passes, 1) if passes else None,
        "per_item": [
            {"question": row["question"], "pass": row["passed"], "status": row["status"],
             "steps": row["executions"], "tokens": (row.get("usage") or {}).get("total_tokens", 0),
             "seconds": row["elapsed_seconds"], "error_type": row.get("error_type")}
            for row in rows
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=PROFILES)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--products", nargs="+", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--questions", nargs="+")
    args = parser.parse_args()

    subprocess.run(["shasum", "-c", "dot/round2/evidence/frozen-inputs.sha256"],
                   cwd=ROOT.parent.parent, check=True)
    questions = json.loads(QUESTIONS.read_text())
    if args.questions:
        include = set(args.questions)
        questions = [q for q in questions if q["id"] in include]
        if len(questions) != len(include) or any(q["previous"] and q["previous"] not in include for q in questions):
            raise ValueError("Unknown question or omitted follow-up prerequisite.")
    config = json.loads(args.config.read_text())
    spec = dict(config[args.profile])
    spec["profile"] = args.profile
    if spec["parameters"] != {"temperature": 0.0, "top_p": 1.0, "max_tokens": 16384,
                              "reasoning_effort": "high"}:
        raise ValueError("The formal matrix requires the frozen shared request parameters.")
    Endpoint(spec).verify()

    args.destination.mkdir(parents=True, exist_ok=False)
    summary = {"batch": args.destination.name, "profile": args.profile, "products": {}}
    for product in args.products:
        if product not in PRODUCTS:
            raise ValueError(f"Unknown product {product}")
        path = one_product(product, spec, questions, json.loads(GOLD.read_text()), args.destination,
                           args.destination.name)
        summary["products"][product] = summarize(path)
    (args.destination / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
