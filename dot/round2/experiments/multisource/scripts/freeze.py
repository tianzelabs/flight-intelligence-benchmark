"""Write the freeze manifest for the multi-source round.

Everything the questions, gold, products and build depend on is hashed:
questions, gold, both derivations, the raw and star databases, the warehouse-v5
project and the downloaded source files.  Run once before the first model call;
verify with `shasum -a 256 -c FROZEN.sha256` from this directory.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


FIXED = [
    "questions.json", "gold.json", "SELFCHECK.json", "SELFCHECK.md", "PARITY.md",
    "SOURCES.md", "BUS-MATRIX.md", "PHASES-1-3.md",
    "scripts/gold.py", "scripts/selfcheck.py", "scripts/parity.py",
    "scripts/build_raw.py", "scripts/build_star_v5.py", "scripts/build_v5_dictionary.py",
    "scripts/phase1_profile.py", "scripts/write_selfcheck_md.py",
    "harness/engine.py", "harness/session.py", "harness/run.py", "harness/grade.py",
    "harness/model-config.json",
    "artifacts/airports.json", "artifacts/profile.json", "artifacts/data-files.json",
    "../../source/raw-multisource.duckdb", "../../source/star-v5.duckdb",
    "../../source/star-v5-semantic.duckdb",
]
GLOBS = ["warehouse-v5/**/*.yml", "warehouse-v5/**/*.sql", "warehouse-v5/**/*.md",
         "data/noaa-july/*.csv", "data/t100/*.csv"]


def main() -> None:
    entries = []
    for name in FIXED:
        path = (HERE / name).resolve()
        if path.is_file():
            entries.append((Path(os.path.relpath(path, HERE.resolve())), sha256(path)))
        else:
            raise FileNotFoundError(name)
    for pattern in GLOBS:
        folder = HERE / "warehouse-v5" if pattern.startswith("warehouse-v5") else HERE
        for path in sorted(folder.glob(pattern.replace("warehouse-v5/", ""))):
            relative = Path(os.path.relpath(path, HERE.resolve()))
            entry = (relative, sha256(path))
            if entry not in entries:
                entries.append(entry)
    entries.sort(key=lambda item: str(item[0]))
    lines = [f"{digest}  {name}" for name, digest in entries]
    (HERE / "FROZEN.sha256").write_text("\n".join(lines) + "\n")
    print(f"frozen {len(lines)} files")


if __name__ == "__main__":
    main()
