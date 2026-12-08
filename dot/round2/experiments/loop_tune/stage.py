"""Remote supervisor for the Qwen4 Loop parameter sweep on the Strata 0.2.29 stack.

Append-only helper (new file; nothing existing is modified).  Modes:

  capture            capture the live production argv/env (round2_stage_v2)
  stop-production    stop production and wait for VRAM
  launch NAME        start the official 0.1.77 control with tune/NAME/config.json
  gate NAME          /v1/models, one real completion, the engine's own loop/MTP
                     lines, VRAM and RAM peaks -> tune/NAME/gate.json
  stop               stop the engine and wait for VRAM
  restore            restore production and verify a real inference
  status             what is running

The engine argv lives in tune/NAME/config.json ("args" plus "exe"/"log").  The
Loop is passed with the engine's own short spelling (--loop N --loop-file F) and
no qwen4_loop config key, so control 0.1.77 neither rewrites nor strips it and
does not drop --mtp (its Loop drop only fires on the config key).
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

HOME = Path.home()
BASE = HOME / "intelligence-product"
STAGE2 = BASE / "round2_stage_v2.py"
TUNE = HOME / "strata-upgrade-20261208/tune"
TERMINAL = HOME / ".local/share/strata/terminal/0.1.77"
PY = TERMINAL / "python/bin/python3.12"
STRATA = TERMINAL / "strata.py"
GPU = Path("/sys/class/drm/card1/device")
PORT = 18502
MODEL = "qwen4-balanced-strata"
KEY = os.environ.get("STRATA_TUNE_KEY") or "loopback-tune-only"

SMOKE = ("A rail operations desk must decide whether 3,000 daily trains can share 41 tracks "
         "between 06:00 and 22:00. In at most four sentences, name the single constraint that "
         "settles feasibility and how to check it. This is a capability smoke test, not a data question.")


def stage2():
    import importlib.util
    spec = importlib.util.spec_from_file_location("stage2", STAGE2)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def vram():
    return int((GPU / "mem_info_vram_used").read_text())


def meminfo():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            values[parts[0].rstrip(":")] = int(parts[1]) * 1024
    return values


def wait_vram_free(deadline, below=1_500_000_000):
    while time.monotonic() < deadline:
        try:
            if vram() < below:
                return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def alive(pid):
    return Path(f"/proc/{pid}/stat").exists()


def listing():
    request = Request(f"http://127.0.0.1:{PORT}/v1/models", headers={"Authorization": "Bearer " + KEY})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def arm(name):
    return TUNE / name


def control_root(cfg):
    """Which control tree serves this arm: the installed 0.1.77 or the tuning shim."""
    if str(cfg.get("control") or "official") == "shim":
        return TUNE / "control-shim"
    return TERMINAL


def launch(name) -> None:
    folder = arm(name)
    cfgpath = folder / "config.json"
    cfg = json.loads(cfgpath.read_text())
    cfg["api_key"] = KEY
    cfgpath.write_text(json.dumps(cfg, indent=1) + "\n")
    root = control_root(cfg)
    py = root / "python/bin/python3.12"
    strata = root / "strata.py"
    command = [str(py), str(strata), "serve", "--offline", "--profile", str(cfgpath),
               "--host", "127.0.0.1", "--port", str(PORT), "--parallel", "1", "--shutdown-timeout", "5"]
    console = (folder / "console.log").open("ab")
    started = time.time()
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (cfg.get("tune_env") or {}).items()})
    proc = subprocess.Popen(command, cwd=str(HOME), stdout=console, stderr=subprocess.STDOUT,
                            start_new_session=True, env=env)
    (folder / "engine-state.json").write_text(json.dumps(
        {"pid": proc.pid, "port": PORT, "model": MODEL, "command": command,
         "control": str(root), "tune_env": cfg.get("tune_env") or {},
         "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}) + "\n")
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"{name}: control exited during load with {proc.returncode}")
        try:
            if MODEL in {row["id"] for row in listing()["data"]}:
                print(json.dumps({"ready": True, "arm": name, "load_seconds": round(time.time() - started, 1),
                                  "pid": proc.pid, "control": str(root)}))
                return
        except OSError:
            pass
        time.sleep(1)
    proc.kill()
    raise SystemExit(f"{name}: engine did not become ready in 900 s")


def probe(name) -> None:
    """Run the engine binary directly for a short --ids generation and keep its own lines."""
    folder = arm(name)
    cfg = json.loads((folder / "config.json").read_text())
    extra = cfg.get("probe_args") or []
    command = [cfg["exe"], *cfg["args"], *extra, "--ids", "9707,11,220,13", "--max-tokens", "8", "--temp", "0"]
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (cfg.get("tune_env") or {}).items()})
    result = subprocess.run(command, cwd=cfg.get("cwd") or str(HOME), capture_output=True, text=True,
                            timeout=900, env=env)
    text = (result.stdout or "") + (result.stderr or "")
    (folder / "probe.log").write_text(text)
    keep = [line for line in text.splitlines()
            if re.search(r"engine started|loop T=|drafter is off|MTP: weights|MTP init|drafts accepted|ERR |error", line, re.I)]
    print(json.dumps({"arm": name, "return_code": result.returncode, "command": command,
                      "lines": keep[:20]}, indent=1))



def gate(name) -> None:
    folder = arm(name)
    cfg = json.loads((folder / "config.json").read_text())
    record = {"arm": name, "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "model_listed": False, "argv": [cfg["exe"], *cfg["args"]]}
    listing_doc = listing()
    record["models"] = [row["id"] for row in listing_doc["data"]]
    record["model_listed"] = MODEL in record["models"]
    samples = []
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            try:
                samples.append((vram(), meminfo().get("MemAvailable")))
            except Exception:
                pass
            time.sleep(0.5)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    body = {"model": MODEL, "messages": [{"role": "user", "content": SMOKE}],
            "temperature": 0.0, "top_p": 1.0, "max_tokens": 3000, "reasoning_effort": "high", "stream": False}
    request = Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", data=json.dumps(body).encode(),
                      headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    began = time.monotonic()
    try:
        with urlopen(request, timeout=1800) as response:
            status = response.status
            answer = json.load(response)
    except Exception as error:
        status = getattr(error, "code", None)
        answer = {"error": f"{type(error).__name__}: {error}"}
    seconds = round(time.monotonic() - began, 2)
    stop.set()
    thread.join(timeout=3)
    usage = answer.get("usage") or {}
    message = ((answer.get("choices") or [{}])[0] or {}).get("message") or {}
    reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
    completion = usage.get("completion_tokens") or 0
    engine_log = Path(cfg["log"])
    text = engine_log.read_text(errors="replace") if engine_log.exists() else ""
    console = (folder / "console.log").read_text(errors="replace") if (folder / "console.log").exists() else ""
    loop_line = None
    for line in text.splitlines():
        if re.search(r"q4lite: loop T=\d+", line):
            loop_line = line.strip()
    start_line = None
    for line in text.splitlines():
        if "engine started:" in line:
            start_line = line.strip()
    mtp_lines = [line.strip() for line in text.splitlines()
                 if re.search(r"MTP: weights|MTP init|draft layer|drafter is off|mtp", line, re.I)]
    rate_lines = [line.strip() for line in console.splitlines()
                  if re.search(r"\] done: .*tok/s", line)]
    draft_lines = [line.strip() for line in text.splitlines() if "drafts accepted" in line]
    record.update({
        "http_status": status, "seconds": seconds,
        "finish_reason": ((answer.get("choices") or [{}])[0] or {}).get("finish_reason"),
        "usage": usage,
        "reasoning_chars": len(reasoning),
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        "tokens_per_second": round(completion / seconds, 2) if seconds and completion else None,
        "answer_excerpt": (message.get("content") or "")[:300],
        "error": answer.get("error"),
        "loop_engine_line": loop_line,
        "loop_reported": bool(loop_line),
        "engine_start_line": start_line,
        "engine_argv": (start_line.split("engine started:", 1)[1].split() if start_line else None),
        "mtp_lines": mtp_lines[:8],
        "mtp_loaded": any("MTP: weights" in line for line in mtp_lines),
        "mtp_off_line": next((line for line in mtp_lines if "drafter is off" in line), None),
        "draft_lines": draft_lines[-3:],
        "engine_rate_line": rate_lines[-1] if rate_lines else None,
        "vram_peak": max((v for v, _ in samples), default=None),
        "mem_available_min": min((m for _, m in samples if m), default=None),
        "mem_total": meminfo().get("MemTotal"),
        "samples": len(samples),
    })
    (folder / "gate.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: record.get(k) for k in
                      ("arm", "model_listed", "http_status", "seconds", "tokens_per_second",
                       "reasoning_tokens", "loop_engine_line", "loop_reported", "mtp_loaded",
                       "mtp_off_line", "engine_rate_line", "vram_peak", "mem_available_min", "error")},
                     indent=1))


def metrics() -> None:
    request = Request(f"http://127.0.0.1:{PORT}/metrics", headers={"Authorization": "Bearer " + KEY})
    with urlopen(request, timeout=15) as response:
        text = response.read().decode("utf-8", "replace")
    keep = [line.strip() for line in text.splitlines()
            if re.search(r"draft|spec_decode|generated|accepted", line)]
    print(json.dumps({"draft_lines": keep[:40]}, indent=1))


def stop() -> None:
    states = sorted(TUNE.glob("*/engine-state.json"))
    if not states:
        print("no engine state")
        return
    for path in states:
        data = json.loads(path.read_text())
        pid = data["pid"]
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                break
            for _ in range(40):
                if not alive(pid):
                    break
                time.sleep(0.5)
            if not alive(pid):
                break
        path.unlink(missing_ok=True)
    freed = wait_vram_free(time.monotonic() + 60)
    print(json.dumps({"stopped": True, "vram_after_stop": vram(), "vram_freed": freed}))


def status() -> None:
    print(json.dumps({
        "production_unit": subprocess.run(
            ["systemctl", "--user", "is-active", "dot-strata-restored-q4-maint-20261206"],
            capture_output=True, text=True).stdout.strip(),
        "gpu": [vram(), int((GPU / "mem_info_vram_total").read_text())],
        "arms": [p.parent.name for p in TUNE.glob("*/engine-state.json")]} , indent=1))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "status"
    if mode == "launch":
        launch(sys.argv[2])
    elif mode == "probe":
        probe(sys.argv[2])
    elif mode == "gate":
        gate(sys.argv[2])
    elif mode == "stop":
        stop()
    elif mode == "metrics":
        metrics()
    elif mode == "status":
        status()
    elif mode == "capture":
        stage2().capture()
        print("captured")
    elif mode == "stop-production":
        stage2().stop_production()
        print("production stopped")
    elif mode == "restore":
        stage2().restore()
        print("production restored and verified")
    elif mode == "verify":
        stage2().verify_production()
        print("production verified")
    else:
        raise SystemExit(f"unknown mode {mode}")
