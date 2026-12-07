"""Read-only fingerprint of the live test host Strata process and its authenticated model listing."""
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.request import Request, urlopen

UNIT = "dot-strata-restored-q4-maint-20261206.service"
PRESET = Path.home() / ".local/state/strata/mi-presets/v31-iq4-xs-2x128k-batch-mtp.json"


def shell(*args):
    return subprocess.check_output(args, text=True).strip()


def process(pid):
    return Path("/proc") / str(pid)


def args(pid):
    return [part.decode() for part in (process(pid) / "cmdline").read_bytes().split(b"\x00") if part]


def value(argv, option):
    return argv[argv.index(option) + 1]


def main():
    raw = PRESET.read_bytes()
    options = json.loads(raw)
    pid = int(shell("systemctl", "--user", "show", UNIT, "--property=MainPID", "--value"))
    argv = args(pid)
    children = shell("ps", "-o", "pid=", "--ppid", str(pid)).split()
    child, engine = next((child, args(child)) for child in children if "--max-context" in args(child))
    listener = f"{value(argv,'--host')}:{value(argv,'--port')}"
    request = Request(f"http://{listener}/v1/models", headers={"Authorization": "Bearer " + options["api_key"]})
    with urlopen(request, timeout=10) as response:
        names = [entry["id"] for entry in json.load(response)["data"]]
    if options["model_name"] not in names:
        raise ValueError("The live listener does not list the model in the running process preset.")
    gpu = Path("/sys/class/drm/card1/device")
    past = Path.home() / "intelligence-product/q4-maint-20261206/private-launch.json"
    print(json.dumps({
        "unit": UNIT, "active": shell("systemctl", "--user", "is-active", UNIT),
        "pid": pid, "engine_pid": int(child), "listener": listener, "model": options["model_name"],
        "preset_sha256": hashlib.sha256(raw).hexdigest(),
        "argv_sha256": hashlib.sha256((process(pid)/"cmdline").read_bytes()).hexdigest(),
        "cwd": str((process(pid)/"cwd").resolve()),
        "parallel": int(value(argv,"--parallel")), "context": int(value(engine,"--max-context")),
        "reasoning_effort": options["reasoning_effort"], "engine_batch": int(value(engine,"--batch")),
        "mtp": "--mtp" in engine, "batch_mtp": "--batch-mtp" in engine, "authenticated_list": True,
        "previous_one_shot_restart_file_exists": past.exists(),
        "gpu": {key: int((gpu/key).read_text()) for key in
                ("gpu_busy_percent","mem_info_vram_used","mem_info_vram_total")},
        "queue": {status: len(list((Path.home()/f"ocr-queue/{status}").glob("*.json")))
                  for status in ("in","running")},
    },indent=2))


if __name__ == "__main__":
    main()
