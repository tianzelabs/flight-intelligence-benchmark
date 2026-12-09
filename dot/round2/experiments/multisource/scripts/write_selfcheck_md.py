"""Write SELFCHECK.md, the human-readable record of both gold derivations."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def main() -> None:
    gold = json.loads((HERE / "gold.json").read_text())
    check = json.loads((HERE / "SELFCHECK.json").read_text())
    questions = {q["id"]: q for q in json.loads((HERE / "questions.json").read_text())}

    lines = ["# Question self-check: gold vs star", "",
             "For every question the same answer is derived twice:",
             "",
             "1. **Reference (gold).** SQL over the canonical sources in `scripts/gold.py`:",
             "   frozen BTS `source/facts.duckdb`, the published ISD packed strings and the",
             "   published T-100 strings in `source/raw-multisource.duckdb`. The airport <->",
             "   station bridge is derived from `noaa.stations.ICAO` (IATA = ICAO without the",
             "   leading K), not from the star.",
             "2. **Star.** SQL over `source/star-v5.duckdb` in `scripts/selfcheck.py`:",
             "   conformed dimensions, role views and the native-grain facts.",
             "",
             "Both are compared cell by cell (numeric tolerance 0.005 for the stated rounding,",
             "text case-insensitive) and the exact SQL of both derivations is stored in",
             "`SELFCHECK.json`.", "",
             f"Result: **{'PASS' if check['all_match'] else 'FAIL'}** - "
             f"{sum(1 for c in check['comparison'].values() if c['matches_gold'])}/"
             f"{len(check['comparison'])} questions agree.", "",
             "| question | sources | rows | reference = star |", "|---|---|---:|:---:|"]
    for qid in sorted(check["comparison"]):
        item = check["comparison"][qid]
        sources = " + ".join(questions[qid]["source"])
        lines.append(f"| {qid} | {sources} | {item['rows']} | "
                     f"{'yes' if item['matches_gold'] else 'NO'} |")

    lines += ["", "## Reference totals", "",
              "| total | value |", "|---|---:|"]
    for name, value in gold["reconciliation"].items():
        if isinstance(value, float):
            lines.append(f"| {name} | {value:,.2f} |")
        else:
            lines.append(f"| {name} | {value:,} |")

    lines += ["", "## Answers", ""]
    for qid in sorted(gold["answers"]):
        lines.append(f"### {qid}")
        lines.append("")
        rows = gold["answers"][qid]
        columns = list(rows[0].keys())
        lines.append("| " + " | ".join(columns) + " |")
        lines.append("|" + "|".join("---" for _ in columns) + "|")
        for row in rows:
            lines.append("| " + " | ".join(str(row[column]) for column in columns) + " |")
        lines.append("")
    (HERE / "SELFCHECK.md").write_text("\n".join(lines) + "\n")
    print("wrote SELFCHECK.md")


if __name__ == "__main__":
    main()
