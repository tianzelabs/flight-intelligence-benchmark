# POC self-check: gold vs star

Result: **PASS** - 6/6 agree.

| question | rows | reference = star |
|---|---:|:---:|
| P01 | 5 | yes |
| P02 | 2 | yes |
| P03 | 4 | yes |
| P04 | 4 | yes |
| P05 | 1 | yes |
| P06 | 15 | yes |

Reference SQL: `scripts/poc_build.py` plus the gold module it imports.
Star SQL: `SELFCHECK.json` (P04 inline, the others mapped from the
nine-question star check in the parent `SELFCHECK.json`).
