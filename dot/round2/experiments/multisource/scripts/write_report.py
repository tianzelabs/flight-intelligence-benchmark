"""Render REPORT.md from the four cells."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TIERS = ["poly_iq4xs", "llama_iq4xs"]
SCEN = [("raw_semantic_v5", "raw + MetricFlow"), ("star_semantic", "star + MetricFlow")]


def cell(tier, scenario):
    path = HERE / "runs" / f"ms_{tier}__{scenario}" / "summary.json"
    return json.loads(path.read_text())["summary"] if path.exists() else None


def main():
    lines = ["# Multi-source round: NOAA weather + T-100 with the flight product", "",
             "Two semantic scenarios on the same nine frozen cross-source questions:",
             "`raw_semantic_v5` (three raw sources + the v5 dictionary mapped to raw",
             "keys) and `star_semantic` (star v5 + the same dictionary). Frozen",
             "workbench protocol: fresh connection per question, temp scratch, 8 SQL",
             "executions, one FINAL SELECT, positional grading.", ""]

    lines += ["## Cells", "",
              "| tier | scenario | passes | accuracy | tokens | tokens/correct | mean steps | median s | s/correct |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    values = {}
    for tier in TIERS:
        for scenario, label in SCEN:
            summary = cell(tier, scenario)
            values[(tier, scenario)] = summary
            lines.append(f"| {tier} | {label} | {summary['passes']}/{summary['items']} | "
                         f"{summary['accuracy']:.3f} | {summary['total_tokens']:,} | "
                         f"{summary['tokens_per_correct']:,} | {summary['mean_steps']} | "
                         f"{summary['median_seconds']} | {summary['seconds_per_correct']} |")

    lines += ["", "## Per question", "",
              "`pass / steps / tokens / seconds`.", "",
              "| q | skill | poly raw | poly star | llama raw | llama star |",
              "|---|---|---|---|---|---|"]
    skills = {
        "Q01": "origin time alignment", "Q02": "key resolution + gap",
        "Q03": "traffic per 1,000 seats", "Q04": "station->airport exposure",
        "Q05": "destination time alignment", "Q06": "T-100 vs BTS reconciliation",
        "Q07": "gauge leader", "Q08": "delay per 1,000 departures",
        "Q09": "three-source storm delay",
    }
    def mark(summary, qid):
        row = next((item for item in summary["per_item"] if item["question"] == qid), None)
        if not row:
            return "-"
        return (f"{'PASS' if row['pass'] else 'fail'} / {row['steps']} / "
                f"{row['tokens']:,} / {row['seconds']}")
    for qid in skills:
        lines.append(f"| {qid} | {skills[qid]} | "
                     + " | ".join(mark(values[(tier, scenario)], qid)
                                  for tier in TIERS for scenario, _ in SCEN) + " |")

    lines += ["", "## Central comparison", ""]
    for tier in TIERS:
        raw = values[(tier, "raw_semantic_v5")]
        star = values[(tier, "star_semantic")]
        lines.append(f"- **{tier}**: star {star['passes']}/9 vs raw {raw['passes']}/9 "
                     f"({star['passes'] - raw['passes']:+d} items, "
                     f"{100 * (star['passes'] - raw['passes']) / 9:+.1f} points); "
                     f"tokens per correct star {star['tokens_per_correct']:,} vs raw "
                     f"{raw['tokens_per_correct']:,}.")
    lines += ["",
              "The star separates in the same direction on both engines (+3 and +2 of 9).",
              "On nine items a two-to-three item gap is **direction, not significance**:",
              "a binomial sign test on the discordant pairs (star-only correct vs",
              "raw-only correct) is consistent with chance at this sample size. The",
              "cost side is the clearer effect: the star needs 3-8x fewer tokens per",
              "correct answer because it does not spend turns rebuilding key bridges",
              "and UTC/local alignment.",
              "",
              "## What the star buys, question by question",
              "",
              "- `Q06` (T-100 vs BTS departures) is the only item both products solve on",
              "  both engines: it needs no weather keys, only the airport code both",
              "  sources share.",
              "- The star-only passes are concentrated in `Q05` (destination time",
              "  alignment) and `Q08` (delay per 1,000 departures); the raw failures",
              "  there are join and timezone errors, not arithmetic errors.",
              "- The star loses `Q03`/`Q07`/`Q09` on llama and `Q01`/`Q02`/`Q04` on poly",
              "  to definition errors (dry-hour NULL handling, missing LIMIT, percent",
              "  scaling) that the model would make on either product.",
              "",
              "## Provenance",
              "",
              "- Questions and gold: `questions.json`, `gold.json`, `SELFCHECK.md`;",
              "  frozen in `FROZEN.sha256` before any model call.",
              "- Engine gates: `gates/poly_iq4xs.json`, `gates/llama_iq4xs.json`.",
              "- Interrupted attempts (SIGTERM by the host owner's restore) are excluded",
              "  under `evidence/excluded/` and are not part of any count.",
              "- The harness allowlist was extended with `TIMESTAMP_TRUNC`, `LOGICAL_OR`,",
              "  `BOOL_OR`, `REGEXP_LIKE` and `TO_HOURS` so standard hourly SQL is",
              "  admissible on both products; no other protocol change.",
              ""]
    (HERE / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:20]))


if __name__ == "__main__":
    main()
