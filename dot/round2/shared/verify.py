"""Exercise four notebook setups and the native request path against an offline fixture."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import tempfile
from threading import Thread

from engine import PRODUCTS, ROOT, guard, setup
from run import MARKER, grade, matrix, verify_endpoint
from ui import SQL, seed

QUESTIONS = [
    {"id":"fixture_baseline","question":"Count the October 2024 flight rows in the reporting table.","previous":None},
    {"id":"fixture_followup","question":"Repeat that count for November 2024.","previous":"fixture_baseline"},
    {"id":"fixture_isolated","question":"Count the February 2024 flight rows in the reporting table.","previous":None},
]


@contextmanager
def mock():
    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send({"data":[{"id":"offline-fixture"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            context = body["messages"][0]["content"]
            prior, question = body["messages"][1]["content"].rsplit(MARKER,1)
            month = next(m for name,m in (("October",10),("November",11),("February",2)) if name in question)
            if bool(prior) != (month==11):
                self.send({"error":"unexpected continuity"},422)
                return
            table, field = ("analytics.flights_wide","flight_date") if "analytics.flights_wide(" in context else (
                "bts.flights","FlightDate"
            )
            sql = f"SELECT count(*) AS scheduled FROM {table} WHERE year({field})=2024 AND month({field})={month}"
            self.send({"model":"offline-fixture","choices":[{"message":{"content":sql},"finish_reason":"stop"}]})

        def send(self, doc, status=200):
            data = json.dumps(doc).encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1",0),Endpoint) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        os.environ["DOT_FIXTURE_TOKEN"] = "mock"
        spec = {"base_url":f"http://127.0.0.1:{server.server_port}/v1","model":"offline-fixture",
                "api_key_env":"DOT_FIXTURE_TOKEN","parameters":{"temperature":0.0,"top_p":1.0,
                                                               "max_tokens":16384,"reasoning_effort":"high"}}
        try:
            yield spec
        finally:
            server.shutdown()


def native_metricflow_parity(db, prefix):
    observed = {}
    for key, name, sql, marketed in (
        ("operating","mf-clickhouse-query.log",
         "SELECT month,scheduled_flights,cancelled_flights,on_time_rate,cancellation_rate FROM semantic.monthly",
         False),
        ("marketing","mf-marketing-query.log",
         "SELECT month,network_code,marketed_flights,marketed_on_time_rate FROM semantic.monthly_network",
         True),
    ):
        local = {}
        for date, *fields in db.execute(sql).fetchall():
            group = (date.strftime("%Y-%m-%d"),)
            if marketed:
                group += (fields.pop(0),)
            local[group] = tuple(fields)
        actual = {}
        for line in (ROOT/"evidence"/f"{prefix}-{name}").read_text().splitlines():
            if not line.startswith(("2023-","2024-")):
                continue
            date, *cells = line.split()
            group = (date.split("T",1)[0],)
            if marketed:
                group += (cells.pop(0),)
            count_columns = 1 if marketed else 2
            actual[group] = tuple(int(val) if i<count_columns else float(val) for i,val in enumerate(cells))
        assert set(actual)==set(local),(prefix,key,len(actual),len(local))
        for group, row in actual.items():
            assert all(abs(a-b)<=0.00000055 for a,b in zip(row,local[group])),(prefix,key,group,row,local[group])
        observed[key] = len(actual)
    return observed


def verify_notebooks():
    controls = {}
    contexts = {}
    with tempfile.TemporaryDirectory(dir=ROOT/"evidence") as tmp:
        for product in PRODUCTS:
            file = Path(tmp)/f"{product}.duckdb"
            ident = seed(product,refresh=True)
            with setup(product,trace_database=file) as db:
                context = db.execute("SELECT context FROM dot_model_context").fetchone()[0]
                contexts[product] = context
                assert not any(term in context for term in (
                    "official-gold", "grader/gold", "Previous question:", "432073", "463055"
                ))
                assert guard("SELECT * FROM information_schema.columns",product)
                assert guard("SELECT * FROM dot_runs",product)
                assert guard("SELECT * FROM source_data.bts.flights",product)
                assert guard("SELECT * FROM monthly.reporting_2024_07",product)
                assert bool(guard("SELECT * FROM metadata.dictionary",product)) == (product!="raw_metadata")
                assert bool(guard("SELECT * FROM semantic.metric_formulas",product)) == (
                    product not in ("raw_semantic","star_semantic")
                )
                assert guard("SELECT 1 INTO x FROM bts.flights",product)
                assert hasattr(ident,"hex")
                cells = [db.execute(sql).fetchall() for sql in SQL[product]]
                controls[product] = {"id":str(ident),"cell_rows":[len(rows) for rows in cells],
                                     "catalog_characters":len(context)}
                if product=="raw_metadata":
                    assert len(cells[1])==228
                if product=="raw_only":
                    assert "metadata." not in context and "semantic." not in context
                    assert "scheduled service" not in context.lower()
                if product in ("raw_semantic","star_semantic"):
                    assert len(cells[1])>=10
                    controls[product]["semantic_results"] = cells[1:]
                    controls[product]["live_metricflow_parity_groups"] = native_metricflow_parity(
                        db,"raw" if product=="raw_semantic" else "star"
                    )
        assert contexts["raw_metadata"].startswith(contexts["raw_only"])
        assert controls["raw_semantic"]["semantic_results"] == controls["star_semantic"]["semantic_results"]
    return controls


def verify_grader():
    target = {"rows":[["AA",110,75.2]],"grain":"one row by network","previous":None,"expert_rubric":[]}
    assert grade("Q01",[("AA",110,75.2)],target,"ok",None,None,None)["result_pass"]
    assert grade("Q01",[("AA",109,75.2)],target,"ok",None,None,None)["error_type"]=="business_denominator"
    assert grade("Q01",[("DL",110,75.2)],target,"ok",None,None,None)["error_type"]=="business_grain"
    assert grade("Q01",[("AA",110,75.2)],target,"ok","unexpected",None,None)["error_type"]=="continuity"
    assert grade("Q01",[],target,"failed",None,None,"Binder Error")["error_type"]=="query_execution"


def main():
    report = ROOT/"evidence/tooling-verification.json"
    controls = verify_notebooks()
    verify_grader()
    fixture = ROOT/"evidence/offline-fixture"
    with mock() as spec:
        verify_endpoint(spec)
        matrix(spec,"offline",list(PRODUCTS),QUESTIONS,None,fixture)
    emitted = [json.loads(row) for row in (fixture/"requests.jsonl").read_text().splitlines()]
    result = [json.loads(row) for row in (fixture/"results.jsonl").read_text().splitlines()]
    assert len(emitted)==len(result)==12
    assert all(r["http_status"]==200 for r in emitted)
    for i in range(0,len(result),3):
        base,continued,fresh = result[i:i+3]
        assert base["status"]==continued["status"]==fresh["status"]=="ok"
        assert continued["previous_trace_id"]==base["trace_id"]
        assert base["previous_trace_id"] is None and fresh["previous_trace_id"] is None
        assert fresh["rows"][0][0]>0
    report.write_text(json.dumps({"products":controls,"fixture_requests":len(emitted),
                                  "grader_assertions":5},indent=2,default=str)+"\n")
    print(report)


if __name__ == "__main__":
    main()
