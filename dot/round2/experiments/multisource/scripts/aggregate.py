"""Aggregate the multi-source cells into RESULTS.csv / RESULTS.json / RESULTS.md.

Reads each `runs/ms_<tier>__<scenario>/summary.json` and its results file.
Writes only under experiments/multisource.
"""
from __future__ import annotations

import csv
import glob
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
RUNS = HERE / "runs"
SCENARIOS = {"raw_semantic_v5": "raw_semantic_v5", "star_semantic": "star_v5"}
TIERS = ["poly_iq4xs", "llama_iq4xs"]


def load(tier, scenario):
    folder = RUNS / f"ms_{tier}__{scenario}"
    summary = folder / "summary.json"
    if not summary.is_file():
        return None
    record = json.loads(summary.read_text())
    results = sorted(folder.glob("*-results.jsonl"))
    rows = [json.loads(line) for line in results[0].read_text().splitlines() if line.strip()]
    record["rows"] = rows
    return record


def main():
    cells = []
    for tier in TIERS:
        for scenario in SCENARIOS:
            record = load(tier, scenario)
            if record:
                cells.append({"tier": tier, "scenario": scenario, **record})
    payload = {"cells": [{key: value for key, value in cell.items() if key != "rows"}
                         for cell in cells],
               "per_item": {f"{cell['tier']}__{cell['scenario']}": cell["rows"] for cell in cells}}
    (HERE / "RESULTS.json").write_text(json.dumps(payload, indent=2) + "\n")

    with (HERE / "RESULTS.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["tier", "scenario", "items", "passes", "accuracy", "total_tokens",
                         "tokens_per_correct", "mean_steps", "median_seconds",
                         "seconds_per_correct"])
        for cell in cells:
            summary = cell.get("summary", {})
            writer.writerow([cell["tier"], cell["scenario"], summary.get("items"),
                             summary.get("passes"), summary.get("accuracy"),
                             summary.get("total_tokens"), summary.get("tokens_per_correct"),
                             summary.get("mean_steps"), summary.get("median_seconds"),
                             summary.get("seconds_per_correct")])

    lines = ["# Multi-source matrix", "",
             "| tier | scenario | passes | accuracy | tokens/correct | mean steps | median s | s/correct |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for cell in cells:
        summary = cell.get("summary", {})
        lines.append(f"| {cell['tier']} | {cell['scenario']} | {summary.get('passes')}/"
                     f"{summary.get('items')} | {summary.get('accuracy')} | "
                     f"{summary.get('tokens_per_correct')} | {summary.get('mean_steps')} | "
                     f"{summary.get('median_seconds')} | {summary.get('seconds_per_correct')} |")
    lines += ["", "## Per question", ""]
    question_ids = sorted({row["question"] for cell in cells for row in cell["rows"]})
    header = "| question | " + " | ".join(f"{c['tier']} {c['scenario']}" for c in cells) + " |"
    lines += [header, "|" + "---|" * (len(cells) + 1)]
    for qid in question_ids:
        marks = []
        for cell in cells:
            row = next((item for item in cell["rows"] if item["question"] == qid), None)
            marks.append("P" if row and row["passed"] else ("." if row else "-"))
        lines.append(f"| {qid} | " + " | ".join(marks) + " |")
    lines += ["", "## Central comparison", ""]
    for tier in TIERS:
        raw = next((c for c in cells if c["tier"] == tier and c["scenario"] == "raw_semantic_v5"), None)
        star = next((c for c in cells if c["tier"] == tier and c["scenario"] == "star_semantic"), None)
        if raw and star:
            lines.append(f"- **{tier}**: raw_semantic_v5 {raw['summary']['passes']}/"
                         f"{raw['summary']['items']} vs star_semantic "
                         f"{star['summary']['passes']}/{star['summary']['items']} "
                         f"({star['summary']['passes'] - raw['summary']['passes']:+d} items).")
    (HERE / "RESULTS.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
