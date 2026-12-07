"""Post-hoc guard correction: re-execute attempts rejected only by the function allowlist.

The frozen engine and runner are untouched. Each rejected candidate SQL whose named
function is a harmless read-only function missing from the original allowlist is
executed against the same product snapshot and graded with the runner's own grader.
"""
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "dot/round2/shared"))
sys.path.insert(0, str(ROOT / "dot/round2/evidence"))
import engine  # noqa: E402
import run as runner  # noqa: E402

CORRECTED = set(engine.FUNCTIONS) | {
    "EXISTS", "REGEXP_EXTRACT", "PAD", "TIMESTAMP_TRUNC", "STR_POSITION", "DATE_FROM_PARTS",
    "DATE_TRUNC", "STRING_SPLIT", "REGEXP_EXTRACT_ALL", "ARRAY_LENGTH", "LIST_VALUE",
}
PROFILES = ["qwen38", "qwen4", "unsloth_iq4xs", "unsloth_iq3xxs", "unsloth_q4kxl", "unsloth_q5kxl", "unsloth_q6kxl"]
GOLD = json.loads((ROOT / "dot/round2/grader/gold.json").read_text())


def function_of(error):
    marker = "Function is outside the analytical allowlist: "
    return error.split(marker, 1)[1].strip() if marker in (error or "") else None


def main():
    output = {"corrected_allowlist_adds": sorted(CORRECTED - set(engine.FUNCTIONS)), "profiles": {}}
    for profile in PROFILES:
        rows_out = []
        for batch in sorted((ROOT / "dot/round2/runs" / profile).glob("b*")):
            if not (batch / "results.jsonl").is_file():
                continue
            rows = [json.loads(line) for line in (batch / "results.jsonl").read_text().splitlines() if line.strip()]
            for row in rows:
                if row["status"] == "ok":
                    continue
                function = function_of(row.get("error"))
                candidate = row.get("sql")
                item = {"batch": batch.name, "product": row["product"], "question": row["question"],
                        "function": function, "original_error": row.get("error"),
                        "correctable": bool(function and function in CORRECTED)}
                if item["correctable"] and candidate:
                    path = batch / f"{row['product']}.guardfix.duckdb"
                    connection = engine.setup(row["product"], None, path)
                    try:
                        result = connection.execute(candidate).fetchall()
                        grade = runner.grade(row["question"], result, GOLD[row["question"]], "ok",
                                             row.get("previous_trace_id"), row.get("previous_trace_id"), None)
                        item.update(executed=True, result_pass=grade["result_pass"],
                                    grain=grade["grain_witness_pass"], denominator=grade["denominator_witness_pass"],
                                    error_type=grade["error_type"], rows=len(result),
                                    executed_rows=result[:50])
                    except duckdb.Error as error:
                        item.update(executed=False, result_pass=False, execution_error=str(error),
                                    error_type="query_execution")
                    finally:
                        connection.close()
                        path.unlink(missing_ok=True)
                else:
                    item.update(executed=False, result_pass=False, error_type="uncorrectable")
                rows_out.append(item)
        base = [json.loads(line) for batch in sorted((ROOT / "dot/round2/runs" / profile).glob("b*"))
                if (batch / "results.jsonl").is_file()
                for line in (batch / "results.jsonl").read_text().splitlines() if line.strip()]
        original = sum(1 for row in base if row.get("result_pass"))
        corrected = original + sum(1 for row in rows_out if row.get("result_pass"))
        output["profiles"][profile] = {"attempts": len(base), "original_passes": original,
                                       "corrected_passes": corrected,
                                       "corrections": rows_out}
    (ROOT / "dot/round2/evidence/guardfix.json").write_text(json.dumps(output, indent=1, default=str) + "\n")
    for profile, data in output["profiles"].items():
        print(profile, data["attempts"], data["original_passes"], data["corrected_passes"])


if __name__ == "__main__":
    main()
