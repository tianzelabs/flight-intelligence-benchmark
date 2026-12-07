# Data, weights and attribution

## Flight data

Source: **U.S. Bureau of Transportation Statistics, On-Time Performance** (Marketing and Reporting Carrier universes), months 2023-01 through 2024-12.

- Public domain U.S. government data; not redistributed here.
- Every archive URL, byte count, row count and SHA-256 is recorded in `dot/round2/evidence/source.json`; per-month totals are in `dot/round2/evidence/monthly-facts.csv`.
- Fetch with `python dot/round2/shared/download.py --expanded`.

## Official statistics

Source: **U.S. Department of Transportation, Air Travel Consumer Report** (September 2024 revised 2-4-2025 for July 2024 data; August 2024 for June 2024 data).

- Used as the external control for gold answers.
- Table and page references are attached to each question in `dot/round2/grader/gold.json` (`anchors`).
- `dot/round2/evidence/report-reconciliation.json` records every control and its expected/observed values.

## Model weights

Not redistributed. The quantizations tested are Unsloth GGUF releases of Qwen3.8 Flash Next and Qwen4 35B-A3B (`UD-IQ3_XXS`, `UD-IQ4_XS`, `UD-Q4_K_XL`, `UD-Q5_K_XL`, `UD-Q6_K_XL`), identified by SHA-256 in `dot/round2/evidence/reproducibility.json`. Their licences are those of the upstream model releases.

## Code

MIT, see `LICENSE`.

## Citation

If you use this benchmark or its questions, cite the repository and note that the gold answers are published, so the set is not a blind test after publication.
