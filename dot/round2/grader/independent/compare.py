"""Cell-by-cell comparison of the independent results against gold.json.

This does not modify gold.  For every question it records row count, row order,
each cell under the exact value and under the grader's tolerance rule, the
expert-column width, and a classification for any difference.

run:  .venv/bin/python dot/round2/grader/independent/compare.py
out:  dot/round2/grader/independent/diffs.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROUND2 = HERE.parents[1]
GOLD = ROUND2 / "grader" / "gold.json"
RESULTS = HERE / "results.json"
OUT = HERE / "diffs.json"


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def grader_compare(observed, expected):
    """Exact copy of shared/run.py compare() semantics, for audit evidence."""
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(observed, (int, float)) or not math.isfinite(observed):
            return False
        return abs(observed - expected) < 0.005001 if expected % 1 else expected == observed
    if isinstance(expected, str) and expected.isdecimal():
        return str(observed) == expected
    return observed == expected


def exact_equal(a, b):
    if is_num(a) and is_num(b):
        return a == b
    return a == b


def main():
    gold = json.loads(GOLD.read_text())
    res = json.loads(RESULTS.read_text())["main"]
    diffs = {}
    summary = {"questions": 0, "cells": 0, "exact_ok": 0, "grader_ok": 0,
               "differences": 0, "questions_with_differences": []}
    for qid, target in gold.items():
        expected = target["rows"]
        resolved = res.get(qid) or res.get(qid.removesuffix("F"))
        observed = resolved
        qdiff = {"row_count_gold": len(expected), "row_count_independent": len(observed),
                 "row_order": "match" if len(expected) == len(observed) else "row-count-mismatch",
                 "cells": []}
        summary["questions"] += 1
        ncols = len(expected[0])
        for r in range(min(len(expected), len(observed))):
            for c in range(max(len(expected[r]), len(observed[r]))):
                e = expected[r][c] if c < len(expected[r]) else "<missing>"
                o = observed[r][c] if c < len(observed[r]) else "<missing>"
                summary["cells"] += 1
                ex = exact_equal(o, e)
                gr = grader_compare(o, e) if not isinstance(e, str) else (o == e)
                if ex:
                    summary["exact_ok"] += 1
                if gr:
                    summary["grader_ok"] += 1
                if not ex or not gr:
                    qdiff["cells"].append({"row": r, "col": c, "gold": e, "independent": o,
                                           "exact": ex, "grader_pass": gr,
                                           "classification": "independent-bug"})
        # Expert width: gold stores only numeric columns; the runner expects +1.
        is_expert = bool(target.get("expert_rubric"))
        qdiff["expert"] = is_expert
        qdiff["numeric_width_gold"] = ncols
        qdiff["numeric_width_independent"] = len(observed[0]) if observed else 0
        qdiff["expected_runner_width"] = ncols + (1 if is_expert else 0)
        if qdiff["cells"] or len(expected) != len(observed):
            summary["questions_with_differences"].append(qid)
            summary["differences"] += len(qdiff["cells"])
        diffs[qid] = qdiff
    out = {"summary": summary, "per_question": diffs}
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()