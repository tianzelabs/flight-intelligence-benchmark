"""Freeze the six-question POC (written relative to poc/)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "poc"

FILES = [
    "questions.json", "gold.json", "SELFCHECK.json", "SELFCHECK.md",
    "../scripts/poc_build.py", "../scripts/poc_selfcheck.py",
    "../scripts/build_raw_semantic_v5.py", "../scripts/gold.py", "../scripts/selfcheck.py",
    "../harness/engine.py", "../harness/session.py", "../harness/run.py", "../harness/grade.py",
    "../harness/model-config.json",
    "../artifacts/airports.json", "../artifacts/profile.json",
    "../../../source/star-v5.duckdb", "../../../source/raw-multisource.duckdb",
    "../../../source/raw-semantic-v5.duckdb",
]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    lines = []
    for name in FILES:
        path = (HERE / name).resolve()
        lines.append(f"{sha256(path)}  {Path(os.path.relpath(path, HERE.resolve()))}")
    (HERE / "FROZEN.sha256").write_text("\n".join(sorted(lines, key=lambda line: line.split("  ")[1])) + "\n")
    print(f"frozen {len(lines)} files")


if __name__ == "__main__":
    main()
