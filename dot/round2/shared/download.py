"""Fetch official BTS archives individually, with CRC checks and resumable staging."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import time
import zipfile

from source import archives


def intact(path):
    if not zipfile.is_zipfile(path):
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


def fetch(entry):
    _, _, path, url = entry
    if intact(path):
        return f"verified {path.name}"
    pending = path.with_suffix(".partial")
    for attempt in range(4):
        result = subprocess.run(
            ["curl", "-fLsS", "--max-time", "180", "--connect-timeout", "15",
             "--continue-at", "-", "--output", str(pending), url], capture_output=True, text=True
        )
        if intact(pending):
            pending.replace(path)
            return f"downloaded {path.name} ({path.stat().st_size:,} bytes)"
        if result.returncode == 0:
            pending.unlink(missing_ok=True)
        time.sleep(2**attempt)
    raise RuntimeError(f"{path.name}: integrity check failed after four transfers: {result.stderr.strip()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expanded", action="store_true")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        for result in workers.map(fetch, archives(args.expanded)):
            print(result, flush=True)


if __name__ == "__main__":
    main()
