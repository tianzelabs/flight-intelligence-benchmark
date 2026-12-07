# LinkedIn draft (English)

We gave seven Qwen deployments the same 24 airline-operations questions, on the same data, with the same prompts. Then we changed only one thing: how much of the business meaning they could see.

The model mattered less than we expected. The semantics mattered more.

## 1. Qwen4 vs Qwen3.8 Flash Next: “parity” did not survive contact with real questions

Same GPU, same 784 attempts, temperature 0, high reasoning. Qwen4 answered in 7 seconds; Qwen3.8 took 172.

Qwen3.8 got 60/112. Qwen4 got 40/112.

That is not a reasoning-effort bug. Both were asked for high effort, and a probe on the restarted endpoint confirmed high produced 2.4× the reasoning of low. Qwen4 simply produced about one-twelfth the deliberation text, and never truncated. On questions where you must choose the right denominator, join the right universe, and then compute a delta, short and confident lost to slow and explicit.

## 2. Brute force vs modelling: the dictionary did nothing, the metric definition did

Four products, identical data, identical questions:

• raw detail only — 44%
• raw + full official column dictionary — 39%
• raw + MetricFlow metric definitions — 48%
• dbt star schema + MetricFlow — 39%

Telling the model what a column *means* changed nothing. Telling it that on-time rate is `sum(on_time) / sum(platform operations)`, not the average of monthly rates, helped every model.

And the physical star schema did not add accuracy on top of the semantics. As first built it scored below “raw + MetricFlow” on all seven deployments — but that was our interface, not the star. When we rebuilt it with explicit arrival/departure flags, TIME clocks and unambiguous carrier/network names, it moved from 71/196 to 86/196, essentially level with the semantic-only product (85/196).

The lesson is not “star schemas don’t work”. It is that a data model without unambiguous names and units is itself a source of wrong answers — and the model will happily use `on_time` for departures if nothing tells it not to.

## 3. The intelligence product can be small, disposable, and separate from the warehouse

A warehouse should be heavy and built once. The part that answers a question should not be a dashboard that pre-answers everything.

In this test each product is: one DuckDB file, one semantic catalog compressed to ~1.4 KB of metric formulas, and a notebook. No BI server. 13.9M flight records, ~2 GB. The model chooses which tables and columns it needs, writes one read-only SELECT, and the answer comes back in 7–170 seconds depending on the deployment.

That is the shape I care about: semantic layer + LLM + UI, packaged together, cheap enough to throw away and rebuild for the next question — not another dashboard.

Caveats, because they matter: one GPU, one dataset, 24 questions authored for this test, and the quantized profiles differ in engine, KV type and MTP, so they are deployment comparisons, not a pure quantization ranking. Gold answers are published, so this is a one-off benchmark, not a reusable blind test.

Code, questions, gold, per-attempt SQL and the full matrix: https://github.com/tianzelabs/flight-intelligence-benchmark

#DataEngineering #LLM #DuckDB #MetricFlow #dbt #AI
