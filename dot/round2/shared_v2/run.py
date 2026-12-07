"""Run native DuckDB inference and emit independent grading and per-request audit records."""
import argparse
from contextlib import contextmanager
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import subprocess
from threading import Thread, Timer
import time
from urllib.parse import urlparse
import uuid

import duckdb

from engine import PRODUCTS, ROOT, ask, setup

MARKER = "\nCURRENT QUESTION\n"
GOLD = ROOT / "grader/gold.json"
QUESTIONS = ROOT / "shared/questions.json"
PROFILES = ROOT / "shared/model-config.json"

# Column positions that witness the requested grain and denominator. A separate
# business-review field retains the question-specific definition for SQL review.
WITNESSES = {
    "Q01": ((0,), (1,)), "Q02": ((0,), (1,)), "Q03": ((0,), (1,2)), "Q04": ((0,1), (2,)),
    "Q05": ((0,), (1,)), "Q06": ((0,), (1,2)), "Q07": ((), (0,1)), "Q08": ((0,), (1,)),
    "Q09": ((0,), ()), "Q10": ((0,), (1,2)), "Q11": ((0,), (2,)), "Q12": ((0,1), ()),
    "Q13": ((0,), ()), "Q14": ((), ()), "Q15": ((0,), (1,)), "Q16": ((), (0,)),
    "Q17": ((0,1), ()), "Q18": ((0,), (1,)), "Q19": ((0,1,2), ()), "Q20": ((0,1,2,3), ()),
    "Q21": ((0,1), (2,)), "Q22": ((), (0,1,2)), "Q23": ((), (0,1)), "Q24": ((0,1), ()),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def line(file, item):
    file.write(json.dumps(item, default=str) + "\n")
    file.flush()


def compare(observed, expected):
    if isinstance(expected, (int,float)) and not isinstance(expected,bool):
        if not isinstance(observed,(int,float)) or not math.isfinite(observed):
            return False
        return abs(observed-expected) < 0.005001 if expected % 1 else expected == observed
    if isinstance(expected, str) and expected.isdecimal():
        return str(observed) == expected
    return observed == expected


def positions_match(rows, expected, positions):
    return len(rows) == len(expected) and all(
        all(i < len(actual) and compare(actual[i], target[i]) for i in positions)
        for actual, target in zip(rows, expected)
    )


def grade(qid, result, target, status, previous_id, expected_previous, error):
    expected = target["rows"]
    is_expert = bool(target["expert_rubric"])
    width = len(expected[0]) + int(is_expert)
    shape = len(result) == len(expected) and all(len(row) == width for row in result)
    result_ok = shape and positions_match(result, expected, range(len(expected[0]))) and status == "ok"
    grain_columns, denominator_columns = WITNESSES[qid.removesuffix("F")]
    grain = positions_match(result, expected, grain_columns) if grain_columns and status == "ok" else (
        False if grain_columns else None
    )
    denominator = positions_match(result, expected, denominator_columns) if denominator_columns and status == "ok" else (
        False if denominator_columns else None
    )
    continuity = (previous_id is not None and previous_id == expected_previous) if target["previous"] else previous_id is None
    if status != "ok":
        category = "transport" if status == "rejected" and error and any(
            x in error.lower() for x in ("http", "endpoint", "connection", "timeout")
        ) else ("query_execution" if status == "failed" else "request_or_sql_rejection")
    elif not continuity:
        category = "continuity"
    elif not shape:
        category = "result_shape"
    elif grain is False:
        category = "business_grain"
    elif denominator is False:
        category = "business_denominator"
    elif not result_ok:
        category = "value_or_formula"
    else:
        category = None
    return {
        "result_pass": result_ok, "grain_witness_pass": grain, "denominator_witness_pass": denominator,
        "continuity_pass": continuity, "error_type": category,
        "business_review": {"state": "pending", "criterion": target["grain"]},
        "expert_review": ({"state": "pending" if result_ok else "needs_evidence",
                           "rubric": target["expert_rubric"], "recommendation": [
                               row[-1] for row in result if len(row) == width
                           ]} if is_expert else None),
    }


def endpoint(spec):
    url = urlparse(spec["base_url"])
    if url.scheme != "http" or url.hostname != "127.0.0.1" or url.path != "/v1":
        raise ValueError("A local loopback /v1 endpoint is required.")
    token = os.environ.get(spec["api_key_env"])
    if not token:
        raise ValueError(f"Missing environment credential {spec['api_key_env']}")
    return url, token


def verify_endpoint(spec):
    url, token = endpoint(spec)
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
    try:
        connection.request("GET", "/v1/models", headers={"Authorization": f"Bearer {token}"})
        result = connection.getresponse()
        data = json.loads(result.read())
        if result.status != 200 or spec["model"] not in {row["id"] for row in data["data"]}:
            raise ValueError("Live endpoint does not list the configured model ID.")
    finally:
        connection.close()


@contextmanager
def audit_forwarder(spec, questions, audit):
    url, _ = endpoint(spec)
    expected = {q["question"]: q for q in questions}
    current = {}

    class Forwarder(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/chat/completions" or not 0 < size < 262144:
                    self.send_error(400)
                    return
                body = self.rfile.read(size)
                obj = json.loads(body)
                messages = obj["messages"]
                previous, question = messages[-1]["content"].rsplit(MARKER,1)
                settings = {key: obj.get(key) for key in spec["parameters"]}
                case = expected.get(question)
                if (case is None or case["id"] != current.get("question_id") or obj["model"] != spec["model"]
                        or settings != spec["parameters"] or obj.get("stream") is not False
                        or [m["role"] for m in messages] != ["system","user"]
                        or previous != current.get("previous", "")):
                    self.send_error(422, "Request differs from the frozen prompt, settings, or trace state")
                    return
            except (TypeError, ValueError, KeyError, IndexError):
                self.send_error(422)
                return
            started = time.monotonic()
            record = {"question": case["id"], "product": current["product"], "profile": current["profile"],
                      "request_sha256": digest(body), "question_sha256": digest(question.encode()),
                      "system_sha256": digest(messages[0]["content"].encode()), "prior_context": bool(previous),
                      "parameters": settings, "model": spec["model"]}
            remote = http.client.HTTPConnection(url.hostname, url.port, timeout=295)
            try:
                remote.request("POST", self.path, body, {
                    "Content-Type": "application/json", "Authorization": self.headers["Authorization"],
                })
                response = remote.getresponse()
                content = response.read()
                record["http_status"] = response.status
                self.send_response(response.status)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except (OSError, http.client.HTTPException) as error:
                record["transport_error"] = type(error).__name__
                if "http_status" not in record:
                    self.send_error(504)
            finally:
                remote.close()
                record["seconds"] = round(time.monotonic()-started,3)
                line(audit, record)

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1",0),Forwarder) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            yield dict(spec,base_url=f"http://127.0.0.1:{server.server_port}/v1"), current
        finally:
            server.shutdown()


def matrix(spec, profile, products, questions, gold, destination):
    destination.mkdir(parents=True, exist_ok=False)
    batch = destination.name
    with ((destination/"requests.jsonl").open("x") as audit, (destination/"results.jsonl").open("x") as results,
          audit_forwarder(spec,questions,audit) as (audited, current)):
        for product in products:
            sessions = {}
            references = {}
            with setup(product,{profile: audited},destination/f"{product}.duckdb") as db:
                context = db.execute("SELECT context FROM dot_model_context").fetchone()[0]
                (destination/f"{product}-catalog.sha256").write_text(digest(context.encode())+"\n")
                for q in questions:
                    qid, parent = q["id"], q["previous"]
                    session = sessions[parent] if parent else str(uuid.uuid4())
                    sessions[qid] = session
                    expected_previous = references.get(parent)
                    previous = db.execute("""
                        SELECT coalesce((SELECT 'Previous question: '||question||chr(10)
                        ||'Previous result: '||left(results::VARCHAR,3000)
                        FROM dot_runs WHERE trace_id=? AND status='ok'),'')
                    """, [expected_previous]).fetchone()[0]
                    current.update(product=product, profile=profile, question_id=qid, previous=previous)
                    started = time.monotonic()
                    deadline = Timer(330,db.interrupt)
                    deadline.daemon = True
                    deadline.start()
                    try:
                        rows = ask(db,profile,q["question"],qid,session,batch)
                    except duckdb.Error:
                        rows = []
                    finally:
                        deadline.cancel()
                    trace = db.execute("""
                        SELECT trace_id::VARCHAR,status,candidate_sql,error,previous_trace_id::VARCHAR,
                               model_response->'usage',model_response->>'model',
                               model_response->>'$.choices[0].finish_reason',
                               length(coalesce(model_response->>'$.choices[0].message.reasoning_content',
                                               model_response->>'$.choices[0].message.reasoning'))
                        FROM dot_runs WHERE trace_id=getvariable('dot_trace')
                    """).fetchone()
                    if trace is None:
                        raise RuntimeError(f"No native trace for {product}/{qid}")
                    trace_id,status,sql,error,prev,usage,returned_model,finish_reason,reasoning_chars = trace
                    references[qid] = trace_id
                    entry = dict(profile=profile,product=product,question=qid,trace_id=trace_id,
                                 status=status,sql=sql,error=error,previous_trace_id=prev,rows=rows,
                                 question_type=q.get("question_type","fixture"),
                                 elapsed_seconds=round(time.monotonic()-started,3),returned_model=returned_model,
                                 finish_reason=finish_reason,reasoning_content_chars=reasoning_chars,
                                 usage=json.loads(usage) if usage else None)
                    if gold:
                        entry.update(grade(qid,rows,gold[qid],status,prev,expected_previous,error))
                    line(results,entry)
                    print(product,qid,status,entry.get("result_pass","fixture"),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=PROFILES)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--products", nargs="+", choices=PRODUCTS, default=list(PRODUCTS))
    parser.add_argument("--questions", nargs="+", help="Optional subset in frozen order, with all dependencies included.")
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    subprocess.run(["shasum","-c","dot/round2/evidence/frozen-inputs.sha256"],cwd=ROOT.parent.parent,check=True)
    questions = json.loads(QUESTIONS.read_text())
    if args.questions:
        include = set(args.questions)
        questions = [q for q in questions if q["id"] in include]
        if len(questions) != len(include) or any(q["previous"] and q["previous"] not in include for q in questions):
            raise ValueError("Unknown question or omitted follow-up prerequisite.")
    spec = json.loads(args.config.read_text())[args.profile]
    if spec["parameters"] != {"temperature":0.0,"top_p":1.0,"max_tokens":16384,"reasoning_effort":"high"}:
        raise ValueError("The formal matrix requires the frozen shared request parameters.")
    verify_endpoint(spec)
    matrix(spec,args.profile,args.products,questions,json.loads(GOLD.read_text()),args.destination)


if __name__ == "__main__":
    main()
