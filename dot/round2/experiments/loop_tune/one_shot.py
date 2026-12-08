"""One-shot star v4 arm: exactly one model request per question, one SQL execution.

Same product, same frozen items, same grader and the same frozen request
parameters as the interactive workspace run; the only difference is the protocol:
there are no INSPECT turns and no TEMP state, so the model must answer with one
read-only SELECT in its single reply.  Follow-up items still receive the parent
question and its visible result, exactly as the interactive run does.

Usage:
    set -a; . ./.round2-credentials.env; set +a
    .venv/bin/python dot/round2/experiments/loop_tune/one_shot.py \
        --config dot/round2/experiments/loop_tune/model-config.json \
        --profile noloop_mtp --destination dot/round2/runs/loop_tune_one_shot/star_v4
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

WORKSPACE = Path(__file__).resolve().parent.parent / "workspace"
sys.path.insert(0, str(WORKSPACE))

from session import (EXECUTION_TIMEOUT_SECONDS, FINAL_ROW_LIMIT, GOLD, QUESTIONS,  # noqa: E402
                     Endpoint, Session, digest, grade, line, unfence)
from session import _execute  # noqa: E402
from workspace_engine import PRODUCTS, ROOT, guard, setup  # noqa: E402

BASE_PROMPT = (
    "You are answering one business question in a private, read-only DuckDB workspace. "
    "Reply exactly as the protocol below requires: one read-only SQL statement, nothing else. "
    "Output no prose outside the SQL. "
    "Use the supplied logical schema and fully qualified table names. "
    "Provide the requested columns in the requested order. "
    "Use clear, unique aliases. Do not query system catalogs or outside files. "
    "A reference such as that carrier or its flights needs a named carrier in the question "
    "or the provided previous context. Do not broaden an unresolved reference to all carriers. "
    "If an essential reference is unresolved, reply with a single string literal SELECT "
    "with alias clarification and no FROM clause. "
)
PROTOCOL = (
    "ONE-SHOT PROTOCOL\n"
    "You have exactly one reply and one SQL execution. There is no inspection turn: you cannot "
    "look at the data before answering, and you cannot create TEMP relations. "
    "Reply with exactly one read-only SELECT statement whose result answers the question. "
    "The result is graded exactly as the question requests: columns, order, rounding, sorting. "
    "No prose, no INSPECT or FINAL marker, no semicolon-separated second statement."
)


def system_prompt(context):
    return BASE_PROMPT + "\n" + PROTOCOL + "\n" + context


def first_statement(text):
    """The first SQL statement in a reply: fences removed, a leading marker dropped, up to ';'."""
    body = unfence(text.strip()) if text else ""
    if body[:1] == "`":
        body = unfence(body)
    body = body.strip()
    for marker in ("FINAL", "INSPECT"):
        if body.upper().startswith(marker):
            body = body[len(marker):].lstrip(" :\r\n\t")
            break
    in_quote = False
    for index, char in enumerate(body):
        if char == "'":
            in_quote = not in_quote
        elif char == ";" and not in_quote:
            return body[:index].strip()
    return body.strip()


def previous_context(parent_question, parent_result):
    if not parent_question:
        return ""
    rows = json.dumps(parent_result.get("rows", [])[:100], default=str)
    sql = parent_result.get("sql") or ""
    return (f"Previous question: {parent_question}\n"
            f"Previous SQL: {sql}\n"
            f"Previous result: {rows[:3000]}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parent / "model-config.json")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()

    subprocess.run(["shasum", "-c", "dot/round2/evidence/frozen-inputs.sha256"],
                   cwd=ROOT.parent.parent, check=True)
    questions = json.loads(QUESTIONS.read_text())
    gold = json.loads(GOLD.read_text())
    spec = dict(json.loads(args.config.read_text())[args.profile])
    spec["profile"] = args.profile
    if spec["parameters"] != {"temperature": 0.0, "top_p": 1.0, "max_tokens": 16384,
                              "reasoning_effort": "high"}:
        raise ValueError("The formal matrix requires the frozen shared request parameters.")
    Endpoint(spec).verify()
    args.destination.mkdir(parents=True, exist_ok=False)
    results_file = args.destination / "star_v4-results.jsonl"
    requests_file = args.destination / "star_v4-requests.jsonl"
    by_id = {}
    with results_file.open("x") as results, requests_file.open("x") as requests:
        for question in questions:
            qid = question["id"]
            parent = by_id.get(question["previous"]) if question["previous"] else None
            trace_id = str(uuid.uuid4())
            db = setup("star_v4", {spec["profile"]: spec})
            started = time.monotonic()
            try:
                endpoint = Endpoint(spec)
                context = db.execute("SELECT context FROM dot_model_context").fetchone()[0]
                messages = [
                    {"role": "system", "content": system_prompt(context)},
                    {"role": "user", "content":
                     previous_context(parent["question"] if parent else None, parent or {}) +
                     "\nCURRENT QUESTION\n" + question["question"]},
                ]
                reply = endpoint.chat(messages)
                line(requests, {"product": "star_v4", "question": qid, "turn": 1,
                                "request_sha256": reply["request_sha256"],
                                "parameters": reply["parameters"], "model": spec["model"],
                                "http_status": reply["status"], "elapsed_seconds": reply["elapsed_seconds"],
                                "messages": len(messages)})
                payload = reply["body"] or {}
                usage = payload.get("usage") or {}
                message = ((payload.get("choices") or [{}])[0] or {}).get("message") or {}
                content = message.get("content") or ""
                sql = first_statement(content)
                error = guard(sql, "star_v4", set(), final=True) if sql else "The reply was empty."
                if error:
                    status, rows, db_error = "rejected", [], error
                else:
                    try:
                        columns, rows, more, _ = _execute(db, sql, FINAL_ROW_LIMIT + 1)
                        rows = rows[:FINAL_ROW_LIMIT]
                        status, db_error = "ok", None
                    except Exception as exc:                      # duckdb.Error and anything it raises
                        status, rows, db_error = "failed", [], str(exc)
            finally:
                db.close()
            elapsed = round(time.monotonic() - started, 3)
            outcome = {"trace_id": trace_id, "question": qid, "question_text": question["question"],
                       "product": "star_v4", "profile": args.profile, "status": status,
                       "sql": sql, "rows": rows, "error": db_error, "error_type": None,
                       "executions": 1 if not error else 0, "elapsed_seconds": elapsed,
                       "usage": {"prompt_tokens": usage.get("prompt_tokens", 0),
                                 "completion_tokens": usage.get("completion_tokens", 0),
                                 "total_tokens": usage.get("total_tokens", 0),
                                 "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)},
                       "parent_trace": parent["trace_id"] if parent else None,
                       "previous_question": question["previous"],
                       "question_type": question.get("question_type", "primary"),
                       "reply_sha256": digest(content.encode())}
            graded = grade(qid, rows, gold[qid], status, trace_id,
                           parent["trace_id"] if parent else None, db_error)
            outcome.update(graded)
            outcome["passed"] = bool(graded["result_pass"])
            line(results, outcome)
            print(f"star_v4 {qid} {status} pass={outcome['passed']} sec={elapsed}", flush=True)
            by_id[qid] = {**outcome, "question": question["question"]}

    rows = [json.loads(l) for l in results_file.read_text().splitlines() if l.strip()]
    latencies = sorted(row["elapsed_seconds"] for row in rows)
    passes = sum(1 for row in rows if row["passed"])
    completion = sum(row["usage"]["completion_tokens"] for row in rows)
    prompt = sum(row["usage"]["prompt_tokens"] for row in rows)
    total = sum(row["usage"]["total_tokens"] for row in rows)
    wall = sum(latencies)

    def pct(values, q):
        return values[min(len(values) - 1, int(round(q * (len(values) - 1))))] if values else None

    summary = {
        "items": len(rows), "passes": passes, "accuracy": round(passes / len(rows), 4),
        "prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total,
        "tokens_per_correct": round(completion / passes, 1) if passes else None,
        "median_seconds": pct(latencies, 0.5), "p95_seconds": pct(latencies, 0.95),
        "gpu_seconds": round(wall, 1),
        "gpu_seconds_per_correct": round(wall / passes, 1) if passes else None,
        "output_tokens_per_second": round(completion / wall, 2) if wall else None,
        "per_item": [{"question": row["question"], "pass": row["passed"], "status": row["status"],
                      "prompt_tokens": row["usage"]["prompt_tokens"],
                      "completion_tokens": row["usage"]["completion_tokens"],
                      "seconds": row["elapsed_seconds"], "error_type": row.get("error_type")}
                     for row in rows],
    }
    (args.destination / "summary.json").write_text(json.dumps({"batch": "one_shot", "profile": args.profile,
                                                               "products": {"star_v4": summary}}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
