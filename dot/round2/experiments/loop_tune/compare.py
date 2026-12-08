"""Pareto table for the Qwen4 Loop sweep against the no-loop star v4 baseline.

Reads the frozen run summaries (never writes them), the per-arm engine configs and
gates, and prints/writes comparison.json plus PARETO.md.

Usage: .venv/bin/python dot/round2/experiments/loop_tune/compare.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # dot/round2
EXPERIMENT = ROOT / "experiments/loop_tune"
REMOTE_TUNE = EXPERIMENT / "remote"
BASELINE = ROOT / "runs/strata_balanced_v4/star_v4/summary.json"
REFERENCE = ROOT / "runs/strata_balanced_loop_v4_0229/star_v4/summary.json"
ARMS = ("loop2_universal", "loop2_compact", "loop3", "loop2_mtp")
ONE_SHOT = ROOT / "runs/loop_tune_one_shot/star_v4/summary.json"
KEYS = ("items", "passes", "accuracy", "total_tokens", "tokens_per_correct", "mean_steps",
        "median_seconds", "p95_seconds", "gpu_seconds", "gpu_seconds_per_correct")


def product(path):
    return json.loads(path.read_text())["products"]["star_v4"]


def flips(base, other):
    a = {row["question"]: row["pass"] for row in base["per_item"]}
    b = {row["question"]: row["pass"] for row in other["per_item"]}
    return [{"question": q, "baseline": a[q], "arm": b[q],
             "direction": "gained" if b[q] and not a[q] else "lost"}
            for q in a if a[q] != b[q]]


def sidecar(arm):
    gate = EXPERIMENT / "gates" / f"{arm}-engine.json"
    monitor = EXPERIMENT / f"monitor-{arm}.json"
    record = {}
    if gate.is_file():
        g = json.loads(gate.read_text())
        record.update({k: g.get(k) for k in ("loop_engine_line", "mtp_loaded", "mtp_off_line",
                                             "engine_rate_line", "vram_peak", "mem_available_min",
                                             "tokens_per_second")})
    if monitor.is_file():
        m = json.loads(monitor.read_text())
        record["vram_peak_run"] = m.get("vram_peak_bytes")
        record["mem_available_min_run"] = m.get("mem_available_min_bytes")
    return record


def main() -> None:
    base = product(BASELINE)
    report = {"baseline_no_loop": {k: base[k] for k in KEYS},
              "reference_loop2_official_0229": {k: product(REFERENCE)[k] for k in KEYS}
              if REFERENCE.is_file() else None,
              "arms": {}, "notes": []}
    for arm in ARMS:
        path = ROOT / f"runs/loop_tune_{arm}/star_v4/summary.json"
        if not path.is_file():
            report["arms"][arm] = {"missing": str(path)}
            continue
        run = product(path)
        report["arms"][arm] = {
            "summary": {k: run[k] for k in KEYS},
            "delta_passes_vs_no_loop": run["passes"] - base["passes"],
            "flips_vs_no_loop": flips(base, run),
            "sidecar": sidecar(arm),
        }
    # Pareto front on (passes, gpu_seconds_per_correct) over every measured point
    points = {"no_loop_baseline": (base["passes"], base["gpu_seconds_per_correct"])}
    if report["reference_loop2_official_0229"]:
        points["loop2_official_0229"] = (report["reference_loop2_official_0229"]["passes"],
                                         report["reference_loop2_official_0229"]["gpu_seconds_per_correct"])
    for arm, data in report["arms"].items():
        if "summary" in data:
            points[arm] = (data["summary"]["passes"], data["summary"]["gpu_seconds_per_correct"])
    mtp_only = ROOT / "runs/loop_tune_noloop_mtp/star_v4/summary.json"
    if mtp_only.is_file():
        m = json.loads(mtp_only.read_text())["products"]["star_v4"]
        points["noloop_mtp_rerun"] = (m["passes"], m["gpu_seconds_per_correct"])
    front = []
    for arm, (p, c) in points.items():
        if not any(op >= p and oc <= c and (op > p or oc < c) for other, (op, oc) in points.items()
                   if other != arm):
            front.append(arm)
    report["pareto_front"] = front
    report["pareto_points"] = {k: {"passes": v[0], "gpu_seconds_per_correct": v[1]} for k, v in points.items()}
    if ONE_SHOT.is_file():
        shot = json.loads(ONE_SHOT.read_text())["products"]["star_v4"]
        report["one_shot"] = {k: shot.get(k) for k in
                              ("items", "passes", "accuracy", "prompt_tokens", "completion_tokens",
                               "total_tokens", "tokens_per_correct", "median_seconds", "p95_seconds",
                               "gpu_seconds", "gpu_seconds_per_correct", "output_tokens_per_second")}
        report["one_shot"]["flips_vs_no_loop"] = flips(base, {"per_item": shot["per_item"]})
    out = EXPERIMENT / "comparison.json"
    out.write_text(json.dumps(report, indent=2) + "\n")

    rows = ["| configuration | passes/28 | vs no-loop | GPU s | s / correct | median s | p95 s | tokens | tok / correct | VRAM peak GiB |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for name, data in [("no-loop (baseline)", {"summary": report["baseline_no_loop"], "delta_passes_vs_no_loop": 0}),
                       ("loop2 official 0229", {"summary": report["reference_loop2_official_0229"],
                                                "delta_passes_vs_no_loop": (report["reference_loop2_official_0229"] or {}).get("passes", 0) - base["passes"]}),
                       *[(arm, d) for arm, d in report["arms"].items() if "summary" in d]]:
        s = data["summary"]
        if not s:
            continue
        vram = (data.get("sidecar") or {}).get("vram_peak_run") or (data.get("sidecar") or {}).get("vram_peak")
        rows.append("| {} | {} | {:+#d} | {:.0f} | {:.1f} | {:.1f} | {:.1f} | {} | {:.0f} | {} |".format(
            name, s["passes"], data["delta_passes_vs_no_loop"], s["gpu_seconds"],
            s["gpu_seconds_per_correct"], s["median_seconds"], s["p95_seconds"],
            s["total_tokens"], s["tokens_per_correct"],
            round(vram / 2**30, 2) if vram else "-"))
    text = "\n".join(rows) + f"\n\nPareto front (accuracy vs GPU seconds per correct): {', '.join(front) or 'none'}\n"
    mtp_only = ROOT / "runs/loop_tune_noloop_mtp/star_v4/summary.json"
    if mtp_only.is_file():
        m = json.loads(mtp_only.read_text())["products"]["star_v4"]
        text += ("\nNo-loop + MTP rerun (speed reference): {}/28, {:.0f} GPU s, {:.1f} s/correct, "
                 "median {:.1f} s, p95 {:.1f} s, {} tokens.\n").format(
            m["passes"], m["gpu_seconds"], m["gpu_seconds_per_correct"], m["median_seconds"],
            m["p95_seconds"], m["total_tokens"])
    if report.get("one_shot"):
        s = report["one_shot"]
        text += ("\nOne-shot star v4 (same engine, one request per question): {}/28, {:.0f} GPU s, "
                 "{:.1f} s/correct, median {:.1f} s, p95 {:.1f} s, prompt {} / completion {} tokens, "
                 "{:.1f} output tok/s, {:.0f} completion tokens per correct.\n").format(
            s["passes"], s["gpu_seconds"] or 0, s["gpu_seconds_per_correct"] or 0,
            s["median_seconds"] or 0, s["p95_seconds"] or 0, s["prompt_tokens"], s["completion_tokens"],
            s["output_tokens_per_second"] or 0, s["tokens_per_correct"] or 0)
    (EXPERIMENT / "PARETO.md").write_text(text)
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
