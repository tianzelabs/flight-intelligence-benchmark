"""Interactive workspace run over the multi-source questions.

One product at a time, one question per fresh connection and temp schema, up to
8 SQL executions, then one FINAL SELECT graded by harness/grade.py.

    set -a; . ./.round2-credentials.env; set +a
    .venv/bin/python dot/round2/experiments/multisource/harness/run.py \
        --profile poly_iq4xs --product raw_multi \
        --destination dot/round2/runs/ms_poly_iq4xs__raw_only
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from engine import EXPERIMENT, PRODUCTS, ROOT, setup  # noqa: E402
from grade import grade  # noqa: E402
from session import Endpoint, LIMITS, Session, line  # noqa: E402

import os

SET = os.environ.get("MS_SET", "nine")
FOLDER = EXPERIMENT / "poc" if SET == "poc" else EXPERIMENT
QUESTIONS = FOLDER / "questions.json"
GOLD = FOLDER / "gold.json"
FROZEN = FOLDER / "FROZEN.sha256"


def one_product(product, spec, questions, gold, destination, batch):
    results_file = destination / f"{product}-results.jsonl"
    requests_file = destination / f"{product}-requests.jsonl"
    turns_file = destination / f"{product}-turns.jsonl"
    with results_file.open("x") as results, requests_file.open("x") as requests, turns_file.open("x") as turns:
        for question in questions:
            qid = question["id"]
            target = gold["answers"][qid]
            trace_id = str(uuid.uuid4())
            db = setup(product, {spec["profile"]: spec})
            try:
                endpoint = Endpoint(spec)
                session = Session(db=db, endpoint=endpoint, product=product,
                                  question=question["question"], previous_text="",
                                  question_id=qid, trace_id=trace_id, parent_trace=None,
                                  target=target, limits=LIMITS, requests_file=requests,
                                  turns_file=turns)
                outcome = session.run()
            finally:
                db.close()
            outcome.update({"trace_id": trace_id, "question": qid,
                            "question_text": question["question"], "product": product,
                            "profile": spec["profile"],
                            "elapsed_seconds": round(outcome["elapsed_seconds"], 3)})
            graded = grade(qid, outcome.get("columns"), outcome["rows"], target)
            outcome.update(graded)
            outcome["passed"] = bool(graded["result_pass"])
            line(results, outcome)
            print(f"{product} {qid} {outcome['status']} pass={outcome['passed']} "
                  f"steps={outcome['executions']} sec={outcome['elapsed_seconds']}", flush=True)
    return results_file


def summarize(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    passes = sum(1 for row in rows if row["passed"])
    tokens = sum((row.get("usage") or {}).get("total_tokens", 0) for row in rows)
    latencies = sorted(row["elapsed_seconds"] for row in rows)

    def pct(values, q):
        return values[min(len(values) - 1, int(round(q * (len(values) - 1))))] if values else None

    return {
        "items": len(rows),
        "passes": passes,
        "accuracy": round(passes / len(rows), 4) if rows else None,
        "total_tokens": tokens,
        "tokens_per_correct": round(tokens / passes, 1) if passes else None,
        "mean_steps": round(sum(row["executions"] for row in rows) / len(rows), 2) if rows else None,
        "median_seconds": pct(latencies, 0.5),
        "p95_seconds": pct(latencies, 0.95),
        "seconds_per_correct": round(sum(latencies) / passes, 1) if passes else None,
        "per_item": [{"question": row["question"], "pass": row["passed"],
                      "status": row["status"], "steps": row["executions"],
                      "tokens": (row.get("usage") or {}).get("total_tokens", 0),
                      "seconds": row["elapsed_seconds"],
                      "failures": row.get("failures", [])} for row in rows],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "model-config.json")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--product", required=True, choices=sorted(PRODUCTS))
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--questions", nargs="+")
    parser.add_argument("--skip-freeze", action="store_true")
    args = parser.parse_args()

    if not args.skip_freeze:
        subprocess.run(["shasum", "-a", "256", "-c", str(FROZEN)],
                       cwd=FOLDER, check=True)

    questions = json.loads(QUESTIONS.read_text())
    if args.questions:
        include = set(args.questions)
        questions = [q for q in questions if q["id"] in include]
        if len(questions) != len(include):
            raise ValueError("Unknown question id.")
    config = json.loads(args.config.read_text())
    spec = dict(config[args.profile])
    spec["profile"] = args.profile
    if spec["parameters"] != {"temperature": 0.0, "top_p": 1.0, "max_tokens": 16384,
                              "reasoning_effort": "high"}:
        raise ValueError("Formal runs require the frozen shared request parameters.")
    Endpoint(spec).verify()

    args.destination.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(args.config, args.destination / "config.json")
    summary = {"batch": args.destination.name, "profile": args.profile, "product": args.product}
    path = one_product(args.product, spec, questions, json.loads(GOLD.read_text()),
                       args.destination, args.destination.name)
    summary["summary"] = summarize(path)
    (args.destination / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["summary"], indent=1))


if __name__ == "__main__":
    main()
