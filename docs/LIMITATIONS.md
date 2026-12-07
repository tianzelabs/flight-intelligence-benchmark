# Limitations and known issues

We would rather publish the weaknesses than have someone else find them.

## Gold answers

- The 24 questions were written for this benchmark; DOT publishes data and report tables, not a question bank. Answers are either printed cells (verified against the ATCR PDFs) or derivations from the official microdata. For derived items, gold is our reference implementation, reconciled to official aggregates; an independent second implementation reproduces all 28 items, but both are ours.
- **Q01 has a genuine specification ambiguity.** The report prints one-decimal monthly rates; a simple average of those cells gives AS 76.19, while the exact microdata gives 76.18. Gold uses 76.18. Both readings are defensible.
- Q14 has two possible denominators (181,863 allocated flight-equivalents versus 181,865 delayed arrivals). Both give 23.11% at two decimals; the gold text now names the allocated denominator.
- Q23 and Q24 include a free-text recommendation. Only the numeric and categorical columns are compared exactly; the recommendation is recorded for rubric review and is not part of the pass count.

## Harness

- **The frozen SQL guard was stricter than necessary.** Its function allowlist omitted harmless read-only functions (`EXISTS`, `REGEXP_EXTRACT`, `LPAD`, `STR_POSITION`, `TIMESTAMP_TRUNC`, `DATE_FROM_PARTS`). Attempts rejected only for that reason are reported separately: the as-run score counts them as failures, and the guard-corrected score re-executes the stored SQL under the same boundary with those functions allowed. The corrected figure is a sensitivity check, not a replacement.
- One star-schema attempt used `DATEADD`, which DuckDB does not implement; that is a genuine model error and is not corrected.
- **Transport failures are infrastructure, not answers.** The Qwen4 PolyStrata endpoint returned HTTP 400 `save idx_pool: invalid argument` on 14 attempts in one batch before generating anything. The endpoint was restarted with its conversation cache disabled and those attempts were replayed in a separate batch; the original records are kept. The as-run number still counts the originals as failures, so Qwen4’s primary figure is conservative.
- Some items lack denominator witnesses (Q09, Q12–Q14, Q17, Q19, Q20, Q24) and Q14 has none at all. The exact value comparison still catches wrong answers, but the diagnostic tells you less.
- Truncated (>1000 rows) and interrupted attempts were labelled `request_or_sql_rejection` in the frozen runner; `../grader/hardened.py` re-labels them post hoc.
- The audit forwarder records the system-prompt hash but the frozen runner does not assert it; `../grader/hardened.py` performs that assertion offline and it passes for every request.

## Question design

- The four follow-ups (Q04F, Q07F, Q18F, Q21F) have the same expected values as their standalone twins, so they test context linkage rather than value isolation.
- `semantic.monthly` contains the July aggregate that answers Q16, so the two semantic products can answer it by lookup. That weakens Q16 as a capability signal for those products.
- Q12–Q15 (delay minutes converted to flight-equivalents) failed on both semantic products for every completed profile. Whatever the semantic layer communicates, it did not convey that concept; this is a finding, not a scoring bug.

## Deployment comparisons

- The seven profiles are not a controlled quantization study. Strata, PolyStrata and llama.cpp HIP are different engines; IQ3_XXS also differs in KV type, MTP, expert placement and load mode. Scores are deployment results on one GPU, not a ranking of quantizations in general.
- Each product cell is 28 scored items. A difference of five or fewer passes is inside sampling noise; only larger gaps (for example IQ4_XS 8→16 after the interface fix) should be read as effects.
- **The star product as originally built had an interface defect, not a data defect.** A single arrival-only `on_time` column with no departure counterpart, `HHMM` strings with no format hint, and generic `carrier_code`/`network_code` names caused direction and time-window errors. The rebuild (`experiments/star_v2`) keeps the star structure and fixes only the interface: 71→86 of 196. The original 71 remains the published as-run number; the 86 is a separate follow-up and is labelled as such.
- The first rebuild attempt had a column-rename bug (`marketing_flight_number`→`flight_number`, taxi/divert columns suffixed `_minutes`) that caused binder failures on Q17/Q19/Q24. Those batches are preserved as `star-v2a-prefix*` and excluded from every number; the rebuild was re-gated on parity and on those three questions before rerunning.
- The denormalised wide-table variant (B) scored 32/56 on the two profiles where it ran, against A 28/56 on the same profiles. The difference is within noise, so neither structure is declared better.
- Qwen4 and Qwen3.8 differ ~23× in latency and ~12× in reasoning text at the same requested effort. That is an observed behaviour of these deployments, not an intrinsic model property.
- One GPU, one data set, 24 questions. Nothing here is a general leaderboard.

## Star v3

- The v3 comparison is one official engine tier (Balanced pack) and 28 items per product, so differences of five or fewer passes are inside noise. The +9 over the original star is larger than that; the +3 over raw_semantic is not.
- Four remaining v3 failures are model-side, not schema-side: a short carrier label (Q05), cause code versus name (Q15), an omitted network filter (Q12), and choosing the origin/departure role for arrival questions (Q09/Q10).
- The equivalents fact is built with the report's proportional allocation; its July numerators reconcile to the printed Table 7/7A values in `experiments/star_v3/parity.json`.

## Engine

- The five Qwen4 tiers were also run on PolyStrata to separate engine from model. The build used is the generic GGUF PolyStrata from the 0.2.20 source tree (`sha 472e96d`), the same build behind the published qwen4 row; the named `strata-poly` 0.1.66 would not load Qwen4. The pack-based q4-lite 0.1.75.1 component on the machine is not usable for these tiers: it needs prepared packs and only an IQ3_XXS pack is installed. Accuracy did not change significantly with the engine (paired McNemar p 0.10–1.00); latency fell 1.6–3×. Engine results are reported in `evidence/strata/` and are not merged into the primary matrix.
- Strata's own Qwen4 quality check lists the RX 7900 XT as passing 12 of 36 prompts. Our card is a 7900 XTX on the same architecture and is not on their validated list, so accuracy results here carry that caveat.

## Reporting

- All reported scores are as-run under the frozen protocol, with the two sensitivity passes (guard correction and grading hardening) published beside them. The hardened pass flipped three fail→pass cases (categorical case and one ordering rule) and no pass→fail.
