"""Run both Phase 4 cells one question at a time, surviving engine restarts.

Another worker's cleanup has been SIGTERMing whatever engine is current.  Each
question is a separate harness invocation (~30 s) with its own temp destination;
if the endpoint is down, the driver stops the stale engine and relaunches the
arm before retrying that question.  Results are merged into one cell directory
per scenario only when all nine questions are present.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
RUNS = HERE / "runs"
TMP = RUNS / "tmp"
MODEL = "qwen4-iq4xs-strata"
URL = "http://127.0.0.1:18801/v1"
KEY_ENV = "DOT_UNSLOTH_API_KEY"

CELLS = [("star_semantic", "star_v5"), ("raw_semantic_v5", "raw_semantic_v5")]
QUESTIONS = [f"Q{n:02d}" for n in range(1, 10)]


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def endpoint_up():
    try:
        with urllib.request.urlopen(f"{URL}/models", timeout=4) as response:
            return response.status == 200 and any(
                row["id"] == MODEL for row in json.load(response)["data"])
    except Exception:
        return False


def ensure_engine():
    if endpoint_up():
        return True
    ssh = ["ssh", "-o", "BatchMode=yes", "qwen-host"]
    subprocess.run(ssh + ["cd ~/intelligence-product && python3 pareto_stage.py stop-engine"],
                   capture_output=True, text=True, timeout=120)
    for attempt in range(3):
        out = subprocess.run(
            ssh + ["cd ~/intelligence-product && python3 pareto_stage.py launch poly_iq4xs"],
            capture_output=True, text=True, timeout=420)
        log(f"launch attempt {attempt + 1}: {out.stdout.strip()[:160]}")
        for _ in range(30):
            if endpoint_up():
                return True
            time.sleep(2)
    return False


def run_one(product, qid, destination):
    env = dict(os.environ, MS_SET=os.environ.get("MS_SET", "nine"))
    command = [sys.executable, str(HERE / "harness/run.py"), "--profile", "poly_iq4xs",
               "--product", product, "--questions", qid, "--destination", str(destination)]
    result = subprocess.run(command, capture_output=True, text=True, env=env,
                            cwd=str(ROOT.parent.parent), timeout=900)
    return result.returncode, result.stdout + result.stderr


def merge(scenario, product, parts):
    cell = RUNS / f"ms_poly_iq4xs__{scenario}"
    cell.mkdir(exist_ok=True)
    for kind in ("results", "requests", "turns"):
        target = cell / f"{product}-{kind}.jsonl"
        with target.open("w") as out:
            for part in parts:
                source = part / f"{product}-{kind}.jsonl"
                if source.exists():
                    out.write(source.read_text())
    shutil.copyfile(parts[0] / "config.json", cell / "config.json")
    rows = [json.loads(line) for line in (cell / f"{product}-results.jsonl").read_text().splitlines()
            if line.strip()]
    passes = sum(1 for row in rows if row["passed"])
    tokens = sum((row.get("usage") or {}).get("total_tokens", 0) for row in rows)
    latencies = sorted(row["elapsed_seconds"] for row in rows)
    summary = {
        "items": len(rows), "passes": passes,
        "accuracy": round(passes / len(rows), 4),
        "total_tokens": tokens,
        "tokens_per_correct": round(tokens / passes, 1) if passes else None,
        "mean_steps": round(sum(row["executions"] for row in rows) / len(rows), 2),
        "median_seconds": latencies[len(latencies) // 2],
        "p95_seconds": latencies[min(len(latencies) - 1, int(round(0.95 * (len(latencies) - 1))))],
        "seconds_per_correct": round(sum(latencies) / passes, 1) if passes else None,
        "per_item": [{"question": row["question"], "pass": row["passed"],
                      "status": row["status"], "steps": row["executions"],
                      "tokens": (row.get("usage") or {}).get("total_tokens", 0),
                      "seconds": row["elapsed_seconds"],
                      "failures": row.get("failures", [])} for row in rows],
    }
    (cell / "summary.json").write_text(json.dumps(
        {"batch": cell.name, "profile": "poly_iq4xs", "product": product, "summary": summary},
        indent=2) + "\n")
    log(f"merged {cell.name}: {passes}/{len(rows)}")


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    for scenario, product in CELLS:
        if (RUNS / f"ms_poly_iq4xs__{scenario}" / "summary.json").exists():
            log(f"{scenario} already complete")
            continue
        parts = []
        for qid in QUESTIONS:
            destination = TMP / f"{scenario}__{qid}"
            if destination.exists():
                shutil.rmtree(destination)
            done = False
            for attempt in range(1, 4):
                if not ensure_engine():
                    log("engine unavailable")
                    break
                code, output = run_one(product, qid, destination)
                if code == 0:
                    done = True
                    break
                log(f"{scenario} {qid} attempt {attempt} failed")
                time.sleep(5)
            if not done:
                log(f"GIVING UP on {scenario} {qid}")
                return 1
            parts.append(destination)
            log(f"{scenario} {qid} done")
            time.sleep(5)
        merge(scenario, product, parts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
