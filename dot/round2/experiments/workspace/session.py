"""Interactive DuckDB workspace session: protocol, budgets, execution, audit, grading.

One question = one fresh DuckDB connection = one fresh temp schema.  The model
may run up to 8 SQL executions (SELECT or session-local TEMP DDL), receives the
column names and at most 50 rows per inspection, and must finish with a single
FINAL SELECT that the frozen grader scores.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from threading import Timer
import time
from urllib.parse import urlparse
import uuid

import duckdb

from workspace_engine import ROOT, created_temp_name, guard, setup

MARKER = "\nCURRENT QUESTION\n"
QUESTIONS = ROOT / "shared/questions.json"
GOLD = ROOT / "grader/gold.json"
PROFILES = ROOT / "shared/model-config.json"

BASE_PROMPT = (
    "You are answering one business question in a private, read-only DuckDB workspace. "
    "Reply exactly as the protocol below requires: INSPECT or FINAL on its own first line, then "
    "exactly one read-only SQL statement. Output no prose outside the SQL. "
    "Use the supplied logical schema and fully qualified table names. "
    "Provide the requested columns in the requested order. "
    "Use clear, unique aliases. Do not query system catalogs or outside files. "
    "A reference such as that carrier or its flights needs a named carrier in the question "
    "or the provided previous context. Do not broaden an unresolved reference to all carriers. "
    "If an essential reference is unresolved, reply FINAL with a single string literal SELECT "
    "with alias clarification and no FROM clause. "
)
PROTOCOL = (
    "INTERACTIVE WORKSPACE PROTOCOL\n"
    "In this session you have a private DuckDB workspace and up to 8 SQL executions before your final answer. "
    "To inspect data, reply with INSPECT on its own first line followed by exactly one SQL statement; "
    "you receive the column names, up to 50 rows and the elapsed time, or the exact error text, and may "
    "then correct your logic. You may create session-local scratch relations with "
    "CREATE TEMP TABLE <name> AS SELECT ..., CREATE TEMP VIEW <name> AS SELECT ..., or "
    "CREATE OR REPLACE TEMP VIEW <name> AS SELECT ... and read them in later steps; base relations stay "
    "read-only. Do not create persistent objects and do not write files. When you are ready, reply with "
    "FINAL on its own first line followed by the single SELECT whose result answers the question. The "
    "FINAL result is graded exactly as the question requests: columns, order, rounding, sorting. No SQL "
    "may follow FINAL. If you exhaust the execution or output budget, submit FINAL with the best answer "
    "you have."
)
LIMITS = {"executions": 8, "inspection_rows": 50, "output_chars": 120000, "turns": 14}
EXECUTION_TIMEOUT_SECONDS = 300
FINAL_ROW_LIMIT = 1000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def line(file, item):
    file.write(json.dumps(item, default=str) + "\n")
    file.flush()


def left(text, width):
    return text if len(text) <= width else text[:width]


def system_prompt(context):
    return BASE_PROMPT + "\n" + PROTOCOL + "\n" + context


def _frozen_grade():
    """Load the frozen grader from shared_v2/run.py without copying its logic."""
    shared = ROOT / "shared_v2"
    sys.path.insert(0, str(shared))
    try:
        spec = importlib.util.spec_from_file_location("frozen_shared_run", shared / "run.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["frozen_shared_run"] = module
        spec.loader.exec_module(module)
        return module.grade
    finally:
        sys.path.remove(str(shared))


grade = _frozen_grade()


def unfence(text):
    match = re.match(r"^```[A-Za-z0-9_]*[ \t]*\n(.*?)\n```$", text, re.S)
    return match.group(1).strip() if match else text


def parse_reply(content):
    """Return (marker, sql, error).  A reply without a valid marker is a protocol error."""
    if not isinstance(content, str) or not content.strip():
        return None, None, "The reply was empty."
    text = unfence(content.strip())
    match = re.match(r"(?is)^(INSPECT|FINAL)\b[ \t]*[:\-]?[ \t]*(?:\n|$)", text)
    if not match:
        match = re.match(r"(?is)^(INSPECT|FINAL)\b[ \t]*[:\-][ \t]*", text)
    if not match:
        return None, None, "The reply must begin with INSPECT or FINAL on its own line."
    marker, rest = match.group(1).upper(), text[match.end():].strip()
    if rest.startswith("```"):
        rest = unfence(rest)
    if not rest:
        return None, None, "No SQL statement followed the INSPECT or FINAL marker."
    return marker, rest, None


class Endpoint:
    """Loopback OpenAI-compatible chat endpoint with the frozen request parameters."""

    def __init__(self, spec):
        self.spec = spec
        url = urlparse(spec["base_url"])
        if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1") or url.path != "/v1":
            raise ValueError("A local loopback /v1 endpoint is required.")
        self.host, self.port = url.hostname, url.port
        self.token = os.environ.get(spec["api_key_env"])
        if not self.token:
            raise ValueError(f"Missing environment credential {spec['api_key_env']}")
        self.parameters = spec["parameters"]
        if self.parameters != {"temperature": 0.0, "top_p": 1.0, "max_tokens": 16384,
                               "reasoning_effort": "high"}:
            raise ValueError("The formal run requires the frozen shared request parameters.")

    def _request(self, method, path, body=None, timeout=60):
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            connection.request(method, path, body, {
                "Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def verify(self):
        status, data = self._request("GET", "/v1/models")
        if status != 200 or self.spec["model"] not in {row["id"] for row in json.loads(data)["data"]}:
            raise ValueError("Live endpoint does not list the configured model ID.")

    def chat(self, messages):
        body = {"model": self.spec["model"], **self.parameters, "stream": False, "messages": messages}
        encoded = json.dumps(body, separators=(",", ":")).encode()
        started = time.monotonic()
        status, data = self._request("POST", "/v1/chat/completions", encoded, timeout=600)
        elapsed = round(time.monotonic() - started, 3)
        try:
            payload = json.loads(data)
        except ValueError:
            payload = None
        return {"status": status, "body": payload, "request_sha256": digest(encoded),
                "parameters": dict(self.parameters), "elapsed_seconds": elapsed}


def _execute(db, sql, limit):
    """Run one statement with a hard deadline.  Returns (columns, rows, more, seconds)."""
    deadline = Timer(EXECUTION_TIMEOUT_SECONDS, db.interrupt)
    deadline.daemon = True
    deadline.start()
    started = time.monotonic()
    try:
        cursor = db.execute(sql)
        if cursor.description is None:
            return [], [], False, round(time.monotonic() - started, 3)
        columns = [item[0] for item in cursor.description]
        rows = cursor.fetchmany(limit)
        more = cursor.fetchone() is not None if len(rows) == limit else False
        return columns, rows, more, round(time.monotonic() - started, 3)
    finally:
        deadline.cancel()


def _tool_output(step, columns, rows, more, seconds, temp_name=None):
    if temp_name is not None:
        return f"STEP {step} RESULT\nCreated session-local TEMP relation: {temp_name}\n"
    shown = f" (first {len(rows)} rows; more rows exist)" if more else f" ({len(rows)} rows)"
    return (f"STEP {step} RESULT\nCOLUMNS: {json.dumps(columns)}\n"
            f"ROWS{shown}: {json.dumps(rows, default=str)}\nELAPSED: {seconds}s\n")


class Session:
    def __init__(self, db, endpoint, product, question, previous_text, question_id, trace_id,
                 parent_trace, target, limits, requests_file, turns_file):
        self.db = db
        self.endpoint = endpoint
        self.product = product
        self.question = question
        self.previous_text = previous_text
        self.qid = question_id
        self.trace_id = trace_id
        self.parent_trace = parent_trace
        self.target = target
        self.limits = dict(LIMITS, **limits)
        self.requests_file = requests_file
        self.turns_file = turns_file
        self.temp_relations = set()
        self.executions = 0
        self.output_chars = 0
        self.turns_used = 0
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "reasoning_tokens": 0}
        self.exhausted = set()
        self.turns = []
        self.started = None

    def _record_usage(self, usage):
        if not usage:
            return
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            self.usage[key] += int(usage.get(key) or 0)
        details = usage.get("completion_tokens_details") or {}
        self.usage["reasoning_tokens"] += int(details.get("reasoning_tokens") or 0)

    def _send(self, content, category, sql=None, status=None, columns=None, rows=None, more=None,
              seconds=None, error=None, usage=None):
        """Append one runner-visible turn record and count it as tool output."""
        self.output_chars += len(content)
        record = {"product": self.product, "question": self.qid, "turn": self.turns_used,
                  "category": category, "marker": None, "sql": sql, "status": status,
                  "columns": columns or [], "row_count": len(rows) if rows is not None else 0,
                  "more_rows": more, "execution_seconds": seconds, "error": error,
                  "output_chars_cumulative": self.output_chars, "usage": usage}
        line(self.turns_file, record)
        self.turns.append(record)
        return content

    def _protocol_error(self, content, error):
        self._send(content, "protocol_error", status="rejected", error=error)
        return ("The previous reply could not be used: " + error +
                " Reply with INSPECT or FINAL on its own first line, then exactly one SQL statement.")

    def _refuse(self, reason):
        self.exhausted.add(reason)
        self._send("", "budget_refused", status="rejected", error=f"{reason} budget exhausted")
        if reason == "executions":
            return ("No SQL executions remain (8/8 used). You must reply FINAL now with the best "
                    "final SELECT you have.")
        return ("The accumulated tool-output budget (120000 characters) is exhausted. You must reply "
                "FINAL now with the best final SELECT you have.")

    def _guard_rejected(self, error, sql):
        self._send("", "guard_rejected", sql=sql, status="rejected", error=error)
        return ("The statement was rejected by the read-only guard and was NOT executed. " + error)

    def _inspection_feedback(self, step, sql, temp_name=None):
        columns, rows, more, seconds = _execute(self.db, sql, self.limits["inspection_rows"])
        if temp_name is not None:
            self.temp_relations.add(temp_name)
            content = _tool_output(step, [], [], False, seconds, temp_name=temp_name)
        else:
            content = _tool_output(step, columns, rows, more, seconds)
            self._send(content, "inspection", sql=sql, status="ok", columns=columns, rows=rows,
                       more=more, seconds=seconds)
            return content
        self._send(content, "inspection", sql=sql, status="ok", columns=[], rows=[], more=False,
                   seconds=seconds)
        return content

    def _execute_error(self, step, sql, error):
        content = (f"STEP {step} ERROR\nSQL execution failed with this exact error:\n{error}\n")
        self._send(content, "inspection", sql=sql, status="error", error=error)
        return content

    def _cap(self, content):
        remaining = self.limits["output_chars"] - self.output_chars
        suffix = "\n[OUTPUT TRUNCATED: character budget exhausted; submit FINAL now.]\n"
        if remaining <= 0:
            self.exhausted.add("output_chars")
            return suffix.strip()
        if len(content) > remaining:
            self.exhausted.add("output_chars")
            keep = max(0, remaining - len(suffix))
            return content[:keep] + suffix
        return content

    def _final(self, sql):
        error = guard(sql, self.product, self.temp_relations, final=True)
        if error:
            self._send("", "final", sql=sql, status="rejected", error=error)
            return "rejected", [], error
        try:
            columns, rows, more, seconds = _execute(self.db, sql, FINAL_ROW_LIMIT + 1)
            if len(rows) > FINAL_ROW_LIMIT:
                self._send("", "final", sql=sql, status="truncated", columns=columns,
                           rows=rows[:FINAL_ROW_LIMIT], seconds=seconds)
                return "truncated", rows[:FINAL_ROW_LIMIT], None
            self._send("", "final", sql=sql, status="ok", columns=columns, rows=rows,
                       seconds=seconds)
            return "ok", rows, None
        except duckdb.Error as error:
            self._send("", "final", sql=sql, status="failed", error=str(error))
            return "failed", [], str(error)

    def run(self):
        messages = [
            {"role": "system", "content": system_prompt(self.db.execute(
                "SELECT context FROM dot_model_context").fetchone()[0])},
            {"role": "user", "content": self.previous_text + MARKER + self.question},
        ]
        final_status, final_rows, final_error, final_sql = "rejected", [], "No final answer submitted.", None
        transport_error = None
        self.started = time.monotonic()
        for turn in range(1, self.limits["turns"] + 1):
            self.turns_used = turn
            if turn == self.limits["turns"]:
                messages.append({"role": "user", "content":
                                 "LAST TURN. Reply FINAL now with your best final SELECT."})
            response = self.endpoint.chat(messages)
            payload = response["body"]
            line(self.requests_file, {
                "product": self.product, "question": self.qid, "turn": turn,
                "request_sha256": response["request_sha256"], "parameters": response["parameters"],
                "model": self.endpoint.spec["model"], "http_status": response["status"],
                "elapsed_seconds": response["elapsed_seconds"],
                "messages": len(messages),
            })
            if response["status"] != 200 or not isinstance(payload, dict) or "choices" not in payload:
                transport_error = (f"endpoint transport or protocol error: http status {response['status']} "
                                   f"{json.dumps(payload, default=str)[:400] if payload else ''}".strip())
                break
            choice = payload["choices"][0]
            message = choice.get("message") or {}
            content = message.get("content")
            usage = payload.get("usage")
            self._record_usage(usage)
            if choice.get("finish_reason") == "length":
                self._send("", "truncated_reply", status="rejected", error="token limit reached", usage=usage)
                break
            marker, sql, error = parse_reply(content)
            if error:
                feedback = self._protocol_error(content, error)
                messages += [{"role": "assistant", "content": content if isinstance(content, str) else ""},
                             {"role": "user", "content": self._cap(feedback)}]
                continue
            if marker == "FINAL":
                final_sql = sql
                final_status, final_rows, final_error = self._final(sql)
                break
            if self.executions >= self.limits["executions"]:
                feedback = self._refuse("executions")
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": self._cap(feedback)}]
                continue
            if self.output_chars >= self.limits["output_chars"]:
                feedback = self._refuse("output_chars")
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": self._cap(feedback)}]
                continue
            guard_error = guard(sql, self.product, self.temp_relations, final=False)
            if guard_error:
                feedback = self._guard_rejected(guard_error, sql)
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": self._cap(feedback)}]
                continue
            self.executions += 1
            temp_name = created_temp_name(sql)
            try:
                tool_feedback = self._inspection_feedback(self.executions, sql, temp_name=temp_name)
            except duckdb.Error as error:
                tool_feedback = self._execute_error(self.executions, sql, str(error))
            if self.executions >= self.limits["executions"]:
                self.exhausted.add("executions")
            # Append the model's own reply, then the tool result as a user turn.
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": self._cap(tool_feedback)}]
        elapsed = round(time.monotonic() - self.started, 3)
        return self._result(final_status, final_sql, final_rows, final_error, transport_error, elapsed)

    def _result(self, final_status, final_sql, final_rows, final_error, transport_error, elapsed):
        """One immutable session record for the runner and the grader."""
        return {
            "product": self.product,
            "question": self.qid,
            "status": final_status,
            "sql": final_sql,
            "rows": final_rows,
            "error": final_error,
            "transport_error": transport_error,
            "turns": self.turns_used,
            "executions": self.executions,
            "tool_output_chars": self.output_chars,
            "elapsed_seconds": elapsed,
            "usage": dict(self.usage),
            "temp_relations": sorted(self.temp_relations),
            "exhausted": sorted(self.exhausted),
        }
