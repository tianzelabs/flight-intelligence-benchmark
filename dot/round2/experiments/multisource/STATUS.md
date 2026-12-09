# Status: POC ready, waiting for the GPU

## Built for the two-scenario POC (owner scope, 2026-12-09)

- Six questions in `poc/questions.json`, chosen for skill coverage:
  - `P01` station -> airport key resolution (+ traffic volume weighting)
  - `P02` hourly -> flight time alignment (origin departures)
  - `P03` monthly traffic normalisation (delay minutes per 1,000 T-100 seats)
  - `P04` carrier name -> code join (T-100 legal names vs BTS reporting codes)
  - `P05` hourly -> flight time alignment (destination arrivals)
  - `P06` monthly traffic normalisation / reconciliation (T-100 vs BTS departures)
- `poc/gold.json` from the canonical sources; `poc/SELFCHECK.md` proves the same
  six answers from star v5 (**6/6**).
- `source/raw-semantic-v5.duckdb` + product `raw_semantic_v5`: the v5 dictionary
  mapped to raw keys (formula per raw column, join recipes, station bridge with
  the July UTC offset, carrier code/name/DOT bridge). Context 11,995 chars.
- `poc/FROZEN.sha256` covers 19 files and verifies.
- Harness smoke on the six-question set: 6/6 through a loopback mock.

## Blocker

`qwen-host` is still occupied by another actor's window: engine `poly_q4kxl`
(pid 3005055, port 18499), `monitor.sh` running, an ESTABLISHED client
connection, `~/pareto-window/poly_q4kxl__raw_only/monitor.csv` written every
minute. Stopping it would break their cell and the one-engine rule.

Needed: either permission to stop the abandoned/foreign engine, a slot when the
other window ends, or an instruction to use `poly_q4kxl` and label the tier
truthfully. Nothing else is outstanding.
