"""Loopback mock used only to smoke-test the harness end to end.

It returns the star derivation recorded in SELFCHECK.json for the question text
it receives.  It is never used for a measured run.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parents[1]
import os
SET = os.environ.get("MS_SET", "nine")
FOLDER = EXPERIMENT / "poc" if SET == "poc" else EXPERIMENT
MODEL = "mock-star"
QUESTIONS = {q["question"]: q["id"] for q in json.loads((FOLDER / "questions.json").read_text())}
if SET == "poc":
    _check = json.loads((FOLDER / "SELFCHECK.json").read_text())
    _base = json.loads((EXPERIMENT / "SELFCHECK.json").read_text())["questions"]
    SQL = {"P01": _base["Q04"], "P02": _base["Q01"], "P03": _base["Q03"],
           "P04": _check["p04_sql"], "P05": _base["Q05"], "P06": _base["Q06"]}
else:
    SQL = json.loads((EXPERIMENT / "SELFCHECK.json").read_text())["questions"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"data": [{"id": MODEL}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(size))
        question = ""
        for message in request.get("messages", []):
            if message.get("role") == "user":
                question = message.get("content", "")
        qid = None
        for text, identifier in QUESTIONS.items():
            if text in question:
                qid = identifier
                break
        content = f"FINAL\n{SQL[qid]}" if qid else "FINAL\nSELECT 'unknown question' AS clarification"
        body = json.dumps({
            "id": "mock", "object": "chat.completion", "model": MODEL,
            "choices": [{"index": 0,
                         "message": {"role": "assistant", "content": content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18999
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
