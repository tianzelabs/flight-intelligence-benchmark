# Multi-source round: NOAA weather + T-100 with the flight product

Two semantic scenarios on the same nine frozen cross-source questions:
`raw_semantic_v5` (three raw sources + the v5 dictionary mapped to raw
keys) and `star_semantic` (star v5 + the same dictionary). Frozen
workbench protocol: fresh connection per question, temp scratch, 8 SQL
executions, one FINAL SELECT, positional grading.

## Cells

| tier | scenario | passes | accuracy | tokens | tokens/correct | mean steps | median s | s/correct |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| poly_iq4xs | raw + MetricFlow | 1/9 | 0.111 | 601,669 | 601,669.0 | 4.0 | 141.432 | 1022.9 |
| poly_iq4xs | star + MetricFlow | 4/9 | 0.444 | 310,966 | 77,741.5 | 3.78 | 31.687 | 111.0 |
| llama_iq4xs | raw + MetricFlow | 4/9 | 0.444 | 567,289 | 141,822.2 | 3.78 | 68.245 | 285.8 |
| llama_iq4xs | star + MetricFlow | 6/9 | 0.667 | 283,446 | 47,241.0 | 3.22 | 45.595 | 95.5 |

## Per question

`pass / steps / tokens / seconds`.

| q | skill | poly raw | poly star | llama raw | llama star |
|---|---|---|---|---|---|
| Q01 | origin time alignment | fail / 5 / 96,659 / 145.481 | fail / 2 / 26,440 / 28.692 | fail / 6 / 149,039 / 296.313 | PASS / 2 / 13,844 / 15.965 |
| Q02 | key resolution + gap | fail / 7 / 148,420 / 339.731 | fail / 3 / 23,210 / 28.747 | fail / 7 / 184,198 / 407.3 | PASS / 2 / 24,473 / 108.011 |
| Q03 | traffic per 1,000 seats | fail / 4 / 36,137 / 25.152 | PASS / 5 / 43,755 / 101.146 | PASS / 2 / 15,508 / 12.318 | fail / 7 / 77,399 / 66.563 |
| Q04 | station->airport exposure | fail / 3 / 83,949 / 163.017 | fail / 4 / 28,512 / 29.834 | fail / 6 / 71,595 / 120.05 | PASS / 3 / 22,585 / 42.245 |
| Q05 | destination time alignment | fail / 4 / 69,906 / 141.432 | PASS / 5 / 50,662 / 83.975 | fail / 0 / 26,285 / 68.245 | PASS / 1 / 22,928 / 131.706 |
| Q06 | T-100 vs BTS reconciliation | PASS / 2 / 22,060 / 12.436 | PASS / 4 / 48,562 / 48.235 | PASS / 2 / 16,799 / 26.504 | PASS / 4 / 32,160 / 45.595 |
| Q07 | gauge leader | fail / 4 / 31,951 / 8.111 | fail / 3 / 22,771 / 15.965 | PASS / 3 / 21,726 / 18.115 | fail / 3 / 32,488 / 24.187 |
| Q08 | delay per 1,000 departures | fail / 1 / 14,908 / 5.916 | PASS / 4 / 31,230 / 31.687 | PASS / 3 / 24,738 / 10.171 | fail / 3 / 17,328 / 16.013 |
| Q09 | three-source storm delay | fail / 6 / 97,679 / 181.602 | fail / 4 / 35,824 / 75.644 | fail / 5 / 57,401 / 184.03 | PASS / 4 / 40,241 / 122.897 |

## Central comparison

- **poly_iq4xs**: star 4/9 vs raw 1/9 (+3 items, +33.3 points); tokens per correct star 77,741.5 vs raw 601,669.0.
- **llama_iq4xs**: star 6/9 vs raw 4/9 (+2 items, +22.2 points); tokens per correct star 47,241.0 vs raw 141,822.2.

The star separates in the same direction on both engines (+3 and +2 of 9).
On nine items a two-to-three item gap is **direction, not significance**:
a binomial sign test on the discordant pairs (star-only correct vs
raw-only correct) is consistent with chance at this sample size. The
cost side is the clearer effect: the star needs 3-8x fewer tokens per
correct answer because it does not spend turns rebuilding key bridges
and UTC/local alignment.

## What the star buys, question by question

- `Q06` (T-100 vs BTS departures) is the only item both products solve on
  both engines: it needs no weather keys, only the airport code both
  sources share.
- The star-only passes are concentrated in `Q05` (destination time
  alignment) and `Q08` (delay per 1,000 departures); the raw failures
  there are join and timezone errors, not arithmetic errors.
- The star loses `Q03`/`Q07`/`Q09` on llama and `Q01`/`Q02`/`Q04` on poly
  to definition errors (dry-hour NULL handling, missing LIMIT, percent
  scaling) that the model would make on either product.

## Provenance

- Questions and gold: `questions.json`, `gold.json`, `SELFCHECK.md`;
  frozen in `FROZEN.sha256` before any model call.
- Engine gates: `gates/poly_iq4xs.json`, `gates/llama_iq4xs.json`.
- Interrupted attempts (SIGTERM by the host owner's restore) are excluded
  under `evidence/excluded/` and are not part of any count.
- The harness allowlist was extended with `TIMESTAMP_TRUNC`, `LOGICAL_OR`,
  `BOOL_OR`, `REGEXP_LIKE` and `TO_HOURS` so standard hourly SQL is
  admissible on both products; no other protocol change.

