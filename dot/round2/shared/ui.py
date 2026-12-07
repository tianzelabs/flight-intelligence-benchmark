"""Seed a pinned-format official DuckDB notebook and start its local UI."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import uuid

import duckdb

from engine import EXT, PRODUCTS, ROOT, quote, setup

MORE = """-- Run this cell to see the last recorded answer, generated SQL and execution status.
SELECT started_at, question, profile, model, status, previous_trace_id, candidate_sql, results, error
FROM dot_runs WHERE question_id='interactive' ORDER BY started_at DESC LIMIT 10;
"""

RAW_CELL = """SELECT table_schema,table_name,column_name,data_type
FROM information_schema.columns WHERE table_schema='bts'
  AND table_catalog=current_database()
ORDER BY table_name,ordinal_position;"""
SEMANTIC_CELLS = [
    "SELECT metric,formula,description FROM semantic.metric_formulas ORDER BY metric;",
    """SELECT month,scheduled_flights,on_time_flights,round(100*on_time_rate,2) AS on_time_pct
FROM semantic.monthly WHERE month >= DATE '2024-01-01' ORDER BY month;""",
    """SELECT month,network_code,marketed_flights,round(100*marketed_on_time_rate,2) AS on_time_pct
FROM semantic.monthly_network WHERE month >= DATE '2024-01-01' AND network_code='AS' ORDER BY month;""",
]
SQL = {
    "raw_only": [RAW_CELL],
    "raw_metadata": [RAW_CELL, "SELECT relation,field,type,description FROM metadata.dictionary ORDER BY relation,field;"],
    "raw_semantic": [RAW_CELL, *SEMANTIC_CELLS],
    "star_semantic": ["SELECT * FROM semantic.validated_joins ORDER BY fact_key;", *SEMANTIC_CELLS],
}


def notebook(product):
    folder, file, _, title = PRODUCTS[product]
    workflow = (ROOT / "shared/query.sql").read_text()
    interactive = """-- Set a configured profile and edit the question.
-- Keep the session ID for follow-ups. Change it to start a new conversation.
SET VARIABLE dot_profile = 'qwen38';
SET VARIABLE dot_question = 'How many operations were scheduled in February 2024 in the reporting operating-carrier data?';
SET VARIABLE dot_question_id = 'interactive';
SET VARIABLE dot_session = 'notebook-session-1';
SET VARIABLE dot_batch = 'notebook';
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM dot_profiles WHERE profile=getvariable('dot_profile'))
            THEN error('Select a configured model profile and restart with --config if needed.') END;
"""
    cells = [*SQL[product],
             "SELECT profile,model,base_url,parameters FROM dot_profiles ORDER BY profile;",
             interactive + workflow, MORE]
    name = Path(file).stem
    return title, {
        "cells": [{"query": sql, "useDatabase": name, "cellId": number, "isActive": number == 1}
                  for number, sql in enumerate(cells, start=1)],
        "currentDatabase": name, "viewMode": {"mode": "default"}, "version": 1,
        "notebookSerializationFormat": 3,
    }


def seed(product, refresh=False):
    folder, _, _, _ = PRODUCTS[product]
    path = ROOT / folder
    home = path / "ui-state"
    ui_dir = home / ".duckdb/extension_data/ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    file = ui_dir / "ui.db"
    with duckdb.connect(str(file)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS notebooks(id UUID PRIMARY KEY, name VARCHAR NOT NULL, created TIMESTAMP NOT NULL);
        CREATE TABLE IF NOT EXISTS notebook_versions(notebook_id UUID, version INTEGER, title VARCHAR NOT NULL,
            json VARCHAR NOT NULL, created TIMESTAMP NOT NULL, expires TIMESTAMP, PRIMARY KEY(notebook_id,version));
        CREATE TABLE IF NOT EXISTS current_notebook_id(id UUID NOT NULL);
        CREATE TABLE IF NOT EXISTS has_onboarded(has_onboarded BOOLEAN);
        """)
        internal = f"bts_operations_{product}"
        notebook_id = uuid.uuid5(uuid.NAMESPACE_URL, f"urn:flight-intelligence:round2:{product}")
        title, payload = notebook(product)
        document = json.dumps(payload, indent=2)
        (path / "notebook.duckdb-ui.json").write_text(document + "\n")
        stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        if not db.execute("SELECT count(*) FROM notebooks WHERE id=?", [notebook_id]).fetchone()[0]:
            db.execute("BEGIN")
            db.execute("INSERT INTO notebooks VALUES (?,?,?)", [notebook_id, internal, stamp])
            db.execute("INSERT INTO notebook_versions VALUES (?,?,?,?,?,NULL)",
                       [notebook_id, 1, title, document, stamp])
            db.execute("INSERT INTO current_notebook_id VALUES (?)", [notebook_id])
            db.execute("INSERT INTO has_onboarded VALUES (true)")
            db.execute("COMMIT")
        elif refresh:
            version, existing = db.execute(
                "SELECT version,json FROM notebook_versions WHERE notebook_id=? ORDER BY version DESC LIMIT 1",
                [notebook_id],
            ).fetchone()
            payload["version"] = version + 1
            if json.loads(existing)["cells"] != payload["cells"]:
                db.execute("BEGIN")
                db.execute("UPDATE notebook_versions SET expires=current_timestamp + INTERVAL 7 DAY "
                           "WHERE notebook_id=? AND version=?", [notebook_id, version])
                db.execute("INSERT INTO notebook_versions VALUES (?,?,?,?,?,NULL)",
                           [notebook_id, version + 1, title, json.dumps(payload), stamp])
                db.execute("COMMIT")
    return notebook_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--seed-only", action="store_true")
    parser.add_argument("--refresh-notebook", action="store_true")
    args = parser.parse_args()
    ident = seed(args.product, args.refresh_notebook)
    if args.seed_only:
        print(ident)
        return
    config = json.loads(args.config.read_text()) if args.config else None
    _, _, port, title = PRODUCTS[args.product]
    with setup(args.product, config) as db:
        db.execute("LOAD ui")
        db.execute(f"SET ui_local_port={port}")
        print(db.execute("CALL start_ui_server()").fetchone()[0], flush=True)
        slug = title.lower().replace(" ", "-")
        print(f"{title} · http://localhost:{port}/notebooks/{slug}-{ident}", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            db.execute("CALL stop_ui_server()")


if __name__ == "__main__":
    main()
