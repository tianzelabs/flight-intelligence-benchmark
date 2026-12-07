"""Install the pinned extensions through DuckDB's signed repositories."""
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    path = ROOT / "data/extensions"
    path.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(config={"extension_directory": str(path)}) as db:
        db.execute("INSTALL ui; INSTALL httpfs; INSTALL ai FROM community; INSTALL clickhouse_scanner FROM community")
        db.execute("LOAD ui; LOAD ai; LOAD clickhouse_scanner")
        print(f"DuckDB {duckdb.__version__}: official UI, native AI, native ClickHouse scanner")
