"""Compare the Loop run against the no-loop star v4 baseline, per item and in totals."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # dot/round2
BASELINE = ROOT / "runs/strata_balanced_v4/star_v4/summary.json"
CANDIDATE = ROOT / "runs/strata_balanced_loop_v4_0229/star_v4/summary.json"


def product(path):
    return json.loads(path.read_text())["products"]["star_v4"]


def main() -> None:
    base = product(BASELINE)
    loop = product(CANDIDATE)
    base_items = {row["question"]: row for row in base["per_item"]}
    loop_items = {row["question"]: row for row in loop["per_item"]}
    flips = []
    for qid in base_items:
        a, b = base_items[qid], loop_items[qid]
        if a["pass"] != b["pass"]:
            flips.append({"question": qid, "baseline_pass": a["pass"], "loop_pass": b["pass"],
                          "direction": "gained" if b["pass"] else "lost"})
    table = []
    for qid, a in base_items.items():
        b = loop_items[qid]
        table.append({"question": qid, "base_pass": a["pass"], "loop_pass": b["pass"],
                      "base_steps": a["steps"], "loop_steps": b["steps"],
                      "base_tokens": a["tokens"], "loop_tokens": b["tokens"],
                      "base_seconds": a["seconds"], "loop_seconds": b["seconds"]})
    report = {
        "baseline": {k: base[k] for k in ("items", "passes", "accuracy", "total_tokens",
                                          "tokens_per_correct", "mean_steps", "median_seconds",
                                          "p95_seconds", "gpu_seconds", "gpu_seconds_per_correct")},
        "loop": {k: loop[k] for k in ("items", "passes", "accuracy", "total_tokens",
                                      "tokens_per_correct", "mean_steps", "median_seconds",
                                      "p95_seconds", "gpu_seconds", "gpu_seconds_per_correct")},
        "delta": {
            "passes": loop["passes"] - base["passes"],
            "total_tokens": loop["total_tokens"] - base["total_tokens"],
            "total_tokens_pct": round(100 * (loop["total_tokens"] - base["total_tokens"]) / base["total_tokens"], 1),
            "gpu_seconds": round(loop["gpu_seconds"] - base["gpu_seconds"], 1),
            "gpu_seconds_pct": round(100 * (loop["gpu_seconds"] - base["gpu_seconds"]) / base["gpu_seconds"], 1),
            "mean_steps": round(loop["mean_steps"] - base["mean_steps"], 2),
            "median_seconds_pct": round(100 * (loop["median_seconds"] - base["median_seconds"]) / base["median_seconds"], 1),
        },
        "flips": flips,
        "items": table,
    }
    out = Path(__file__).resolve().parent / "comparison.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("baseline", "loop", "delta", "flips")}, indent=1))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
