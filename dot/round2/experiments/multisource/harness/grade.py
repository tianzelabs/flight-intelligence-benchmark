"""Positional grader, matching the frozen protocol.

The frozen v2 grader compares the FINAL rows by position, not by the model's
aliases: shape first, then values.  This module does the same for the
cross-source set, with a tolerance that matches the rounding the question fixes
(0.005 for two decimals, 0.05 for one).  Column names are recorded for audit but
do not gate, exactly as in the frozen grader.
"""
from __future__ import annotations

TOLERANCE = 0.0051


def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def grade(question_id, columns, rows, target):
    result = {"question": question_id, "result_pass": False, "failures": [],
              "returned_columns": list(columns or [])}
    if not target:
        result["failures"].append("no gold")
        return result
    if columns is None:
        result["failures"].append("no result columns")
        return result
    width = len(target[0])
    if len(rows) != len(target) or any(len(row) != width for row in rows):
        result["failures"].append(
            f"shape {len(rows)}x{[len(r) for r in rows][:4]} != {len(target)}x{width}")
        return result

    for row_number, (got, want) in enumerate(zip(rows, target)):
        for position, (value, expected) in enumerate(zip(got, want.values())):
            if _numeric(expected):
                same = value is not None and _numeric(value) and \
                    abs(float(value) - float(expected)) <= TOLERANCE
            else:
                same = str(value).strip().lower() == str(expected).strip().lower()
            if not same:
                result["failures"].append(
                    f"row {row_number} col {position}: {value!r} != {expected!r}")
        if len(result["failures"]) > 8:
            break
    result["result_pass"] = not result["failures"]
    return result
