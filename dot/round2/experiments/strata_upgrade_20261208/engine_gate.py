"""Remote A/B gate for the production Qwen3.8 engine: same preset args, one engine at a time.

Runs on the test host host.  Reads the production preset, writes a gate profile that
differs only in `exe` (absolute path to the engine under test), log path, port and
a loopback-only placeholder key, starts it through `strata.py serve` (the same
control path the production unit uses), waits for /v1/models, sends one real
high-reasoning completion while sampling VRAM, records the engine's own rate line,
then stops the engine and waits for VRAM to be released.

Usage:  python3 engine_gate.py <engine-dir> <label> <port>
"""
from __future__ import annotations

import hashlib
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
TERMINAL = HOME / ".local/share/strata/terminal/0.1.70"
PY = TERMINAL / "python/bin/python3.12"
STRATA = TERMINAL / "strata.py"
PRESET = HOME / ".local/state/strata/mi-presets/v31-iq4-xs-2x128k-batch-mtp.json"
WORK = HOME / "strata-upgrade-20261208"
OUT = WORK / "gates"
GPU = Path("/sys/class/drm/card1/device")

PROMPT = ("A rail operations desk must decide whether 3,000 daily trains can share 41 tracks "
          "between 06:00 and 22:00. In at most four sentences, name the single constraint that "
          "settles feasibility and how to check it. This is a capability smoke test, not a data question.")
PARAMS = {"temperature": 0.0, "top_p": 1.0, "max_tokens": 3000, "reasoning_effort": "high", "stream": False}
PLACEHOLDER_KEY = "loopback-gate-only"


def vram():
    return int((GPU / "mem_info_vram_used").read_text())


def meminfo():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            values[parts[0].rstrip(":")] = int(parts[1]) * 1024
    return values


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def wait_vram_free(deadline, below=1_500_000_000):
    while time.monotonic() < deadline:
        try:
            if vram() < below:
                return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def models(port, key):
    request = Request(f"http://127.0.0.1:{port}/v1/models", headers={"Authorization": "Bearer " + key})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def main() -> None:
    engine_dir = Path(sys.argv[1]).resolve()
    label = sys.argv[2]
    port = int(sys.argv[3])
    OUT.mkdir(parents=True, exist_ok=True)
    preset = json.loads(PRESET.read_text())
    log = OUT / f"{label}-engine.log"
    if log.exists():
        log.unlink()

    profile = json.loads(json.dumps(preset))
    profile["exe"] = str(engine_dir / "strata")
    profile["cwd"] = str(engine_dir)
    profile["log"] = str(log)
    profile["port"] = port
    profile["host"] = "127.0.0.1"
    profile["api_key"] = PLACEHOLDER_KEY
    profile["parallel"] = 2
    vision = dict(profile.get("vision") or {})
    if vision:
        vision["exe"] = str(engine_dir / "strata-vision")
        vision["cpu_exe"] = str(engine_dir / "strata-vision")
        profile["vision"] = vision
    profile_path = OUT / f"{label}-profile.json"
    profile_path.write_text(json.dumps(profile, indent=1) + "\n")

    command = [str(PY), str(STRATA), "serve", "--offline", "--profile", str(profile_path),
               "--host", "127.0.0.1", "--port", str(port), "--parallel", "2", "--shutdown-timeout", "5"]
    log_handle = log.open("ab")
    started = time.time()
    proc = subprocess.Popen(command, cwd=str(HOME), stdout=log_handle, stderr=subprocess.STDOUT,
                            start_new_session=True)
    record = {"label": label, "engine_dir": str(engine_dir), "engine_sha256": sha(engine_dir / "strata"),
              "profile": str(profile_path), "port": port, "prompt": PROMPT, "params": PARAMS,
              "command": command, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        model = preset["model_name"]
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"engine exited during load with {proc.returncode}")
            try:
                listing = models(port, PLACEHOLDER_KEY)
                if model in {row["id"] for row in listing["data"]}:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError("engine did not become ready in 600 s")
        record["load_seconds"] = round(time.time() - started, 1)
        record["models"] = [row["id"] for row in listing["data"]]
        record["vram_after_load"] = vram()
        time.sleep(3)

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
        body = {"model": model, "messages": [{"role": "user", "content": PROMPT}], **PARAMS}
        request = Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                          headers={"Authorization": "Bearer " + PLACEHOLDER_KEY,
                                   "Content-Type": "application/json"})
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
        record.update({
            "http_status": status, "seconds": seconds,
            "finish_reason": ((answer.get("choices") or [{}])[0] or {}).get("finish_reason"),
            "usage": usage,
            "reasoning_chars": len(reasoning),
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "tokens_per_second": round(completion / seconds, 2) if seconds and completion else None,
            "answer_excerpt": (message.get("content") or "")[:300],
            "error": answer.get("error"),
            "vram_peak": max((v for v, _ in samples), default=None),
            "mem_available_min": min((m for _, m in samples if m), default=None),
            "samples": len(samples),
        })
        time.sleep(1)
        text = log.read_text(errors="replace") if log.exists() else ""
        rate_lines = [line.strip() for line in text.splitlines() if "generated in" in line]
        record["engine_rate_line"] = rate_lines[-1] if rate_lines else None
        error_lines = [line.strip() for line in text.splitlines()
                       if re.search(r"\b(ERR|error|panic|abort|unsupported)\b", line, re.I)]
        record["engine_error_lines"] = error_lines[-5:]
    finally:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            for _ in range(40):
                if proc.poll() is not None:
                    break
                time.sleep(0.5)
            if proc.poll() is not None:
                break
        log_handle.close()
        freed = wait_vram_free(time.monotonic() + 60)
        record["vram_after_stop"] = vram()
        record["vram_freed"] = freed
        record["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        (OUT / f"{label}.json").write_text(json.dumps(record, indent=2) + "\n")
        profile_path.unlink(missing_ok=True)
        print(json.dumps({k: record.get(k) for k in
                          ("label", "http_status", "seconds", "load_seconds", "tokens_per_second",
                           "vram_peak", "vram_freed", "engine_rate_line", "error")}, indent=1))


if __name__ == "__main__":
    main()
