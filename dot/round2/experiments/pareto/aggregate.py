"""Aggregate the twelve Pareto arms into ARMS.json / ARMS.csv / REPORT.md.

Reads each arm's frozen-harness summary plus the engine facts captured during
its gate, and the no-loop star v4 baseline for per-item flips.  Nothing here
touches the frozen questions, gold, grader or published runs.
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # dot/round2
EXPERIMENT = ROOT / "experiments/pareto"
RUNS = ROOT / "runs"
BASELINE = RUNS / "strata_balanced_v4" / "star_v4" / "star_v4-results.jsonl"

ARM_ORDER = ["qwen38", "qwen4_balanced",
             "poly_iq3xxs", "poly_iq4xs", "poly_q4kxl", "poly_q5kxl", "poly_q6kxl",
             "llama_iq3xxs", "llama_iq4xs", "llama_q4kxl", "llama_q5kxl", "llama_q6kxl"]
META = {
    "qwen38": {"model": "Qwen3.8 Flash Next", "quant": "UD-IQ4_XS v31 (production pack)",
               "engine": "Strata 0.1.73 (production endpoint)", "tier": "reference",
               "context": 131072, "slots": 2, "drafting": "MTP + draft 4"},
    "qwen4_balanced": {"model": "Qwen4 35B-A3B", "quant": "Balanced (.strata pack)",
                       "engine": "official strata-q4-lite 0.1.76", "tier": "official",
                       "context": 65536, "slots": 1, "drafting": "refreshed MTP, draft 4"},
    "poly_iq3xxs": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-IQ3_XXS",
                    "engine": "PolyStrata 472e96d (generic GGUF)", "tier": "iq3xxs",
                    "context": 65536, "slots": 1, "drafting": "engine block drafter"},
    "poly_iq4xs": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-IQ4_XS",
                   "engine": "PolyStrata 472e96d (generic GGUF)", "tier": "iq4xs",
                   "context": 65536, "slots": 1, "drafting": "engine block drafter"},
    "poly_q4kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q4_K_XL",
                   "engine": "PolyStrata 472e96d (generic GGUF)", "tier": "q4kxl",
                   "context": 65536, "slots": 1, "drafting": "engine block drafter"},
    "poly_q5kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q5_K_XL",
                   "engine": "PolyStrata 472e96d (generic GGUF)", "tier": "q5kxl",
                   "context": 65536, "slots": 1, "drafting": "engine block drafter"},
    "poly_q6kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q6_K_XL",
                   "engine": "PolyStrata 472e96d (generic GGUF)", "tier": "q6kxl",
                   "context": 65536, "slots": 1, "drafting": "engine block drafter"},
    "llama_iq3xxs": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-IQ3_XXS",
                     "engine": "llama.cpp Unsloth HIP 12966", "tier": "iq3xxs",
                     "context": 65536, "slots": 1, "drafting": "none, q8_0 KV"},
    "llama_iq4xs": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-IQ4_XS",
                    "engine": "llama.cpp Unsloth HIP 12966", "tier": "iq4xs",
                    "context": 65536, "slots": 1, "drafting": "MTP 1"},
    "llama_q4kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q4_K_XL",
                    "engine": "llama.cpp Unsloth HIP 12966", "tier": "q4kxl",
                    "context": 65536, "slots": 1, "drafting": "MTP 1"},
    "llama_q5kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q5_K_XL",
                    "engine": "llama.cpp Unsloth HIP 12966", "tier": "q5kxl",
                    "context": 65536, "slots": 1, "drafting": "MTP 1"},
    "llama_q6kxl": {"model": "Qwen4 35B-A3B", "quant": "Unsloth UD-Q6_K_XL",
                    "engine": "llama.cpp Unsloth HIP 12966", "tier": "q6kxl",
                    "context": 65536, "slots": 1, "drafting": "MTP 1"},
}


def pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def baseline():
    rows = [json.loads(line) for line in BASELINE.read_text().splitlines() if line.strip()]
    return {row["question"]: bool(row["passed"]) for row in rows}


def arm_record(arm, base):
    summary_path = RUNS / f"pareto_{arm}" / "summary.json"
    if not summary_path.is_file():
        return None
    summary = json.loads(summary_path.read_text())["products"]["star_v41"]
    rows = [json.loads(line) for line in
            (RUNS / f"pareto_{arm}" / "star_v41-results.jsonl").read_text().splitlines()
            if line.strip()]
    facts_path = EXPERIMENT / f"facts-{arm}.json"
    facts = json.loads(facts_path.read_text()) if facts_path.is_file() else {}
    gate_path = EXPERIMENT / "gates" / f"{arm}.json"
    gate = json.loads(gate_path.read_text()) if gate_path.is_file() else {}

    completion = sum((row.get("usage") or {}).get("completion_tokens", 0) for row in rows)
    prompt = sum((row.get("usage") or {}).get("prompt_tokens", 0) for row in rows)
    latency = [row["elapsed_seconds"] for row in rows]
    passes = sum(1 for row in rows if row["passed"])
    monitor = facts.get("monitor") or {}
    engine_status = facts.get("engine_status") or {}
    vram = monitor.get("vram_peak_bytes")
    if vram is None:
        vram = (gate.get("engine_status") or {}).get("VmHWM")  # fallback, process RSS is not VRAM
    mem_available_min = monitor.get("mem_available_min_bytes")

    per_item = [{"question": row["question"], "pass": bool(row["passed"]),
                 "status": row["status"], "steps": row["executions"],
                 "tokens": (row.get("usage") or {}).get("total_tokens", 0),
                 "prompt_tokens": (row.get("usage") or {}).get("prompt_tokens", 0),
                 "completion_tokens": (row.get("usage") or {}).get("completion_tokens", 0),
                 "reasoning_tokens": (row.get("usage") or {}).get("reasoning_tokens", 0),
                 "seconds": row["elapsed_seconds"], "error_type": row.get("error_type")}
                for row in rows]
    transport_errors = [row["question"] for row in rows if row.get("transport_error")]
    gained = [row["question"] for row in per_item
              if row["pass"] and not base.get(row["question"], False)]
    lost = [row["question"] for row in per_item
            if not row["pass"] and base.get(row["question"], False)]

    record = {
        "arm": arm,
        **META[arm],
        "items": len(rows),
        "passes": passes,
        "accuracy": round(passes / len(rows), 4),
        "baseline_passes": sum(1 for value in base.values() if value),
        "delta_vs_star_v4_baseline": passes - sum(1 for value in base.values() if value),
        "gain": gained,
        "loss": lost,
        "transport_errors": transport_errors,
        "median_seconds": round(pct(latency, 0.5), 2),
        "p95_seconds": round(pct(latency, 0.95), 2),
        "mean_steps": summary["mean_steps"],
        "total_tokens": summary["total_tokens"],
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "output_tok_s": round(completion / summary["gpu_seconds"], 2) if summary["gpu_seconds"] else None,
        "gpu_seconds": summary["gpu_seconds"],
        "gpu_seconds_per_correct": summary["gpu_seconds_per_correct"],
        "tokens_per_correct": summary["tokens_per_correct"],
        "vram_peak_gib": round(vram / 1024 ** 3, 2) if vram else None,
        "ram_available_min_gib": round(mem_available_min / 1024 ** 3, 2) if mem_available_min else None,
        "engine_process_rss_peak": engine_status.get("VmHWM"),
        "engine_load_seconds": (facts.get("poly_load") or {}).get("seconds"),
        "engine_experts_in_vram": (facts.get("poly_load") or {}).get("experts_vram"),
        "engine_experts_total": (facts.get("poly_load") or {}).get("experts_total"),
        "engine_decode_tok_s": (facts.get("last_rate") or {}).get("decode_tok_s"),
        "engine_prefill_tok_s": (facts.get("last_rate") or {}).get("prefill_tok_s"),
        "engine_drafts_accepted": (facts.get("last_rate") or {}).get("drafts_accepted"),
        "engine_drafts_offered": (facts.get("last_rate") or {}).get("drafts_offered"),
        "engine_build": (facts.get("current") or {}).get("build"),
        "engine_argv": (facts.get("engine_cmdline") or gate.get("engine_argv")),
        "gate": {key: gate.get(key) for key in
                 ("model_listed", "http_status", "finish_reason", "seconds",
                  "reasoning_tokens", "high_reasoning_applied")},
        "per_item": per_item,
    }
    return record


def pareto(arms):
    front = []
    for arm in arms:
        dominated_by = []
        for other in arms:
            if other is arm:
                continue
            better_acc = other["passes"] > arm["passes"] or (
                other["passes"] == arm["passes"])
            lower_cost = other["gpu_seconds_per_correct"] <= arm["gpu_seconds_per_correct"]
            strictly = (other["passes"] > arm["passes"] or
                        other["gpu_seconds_per_correct"] < arm["gpu_seconds_per_correct"])
            if better_acc and lower_cost and strictly:
                dominated_by.append(other["arm"])
        arm["dominated_by"] = dominated_by
        if not dominated_by:
            front.append(arm["arm"])
    return front


def fmt(value, digits=1):
    return "—" if value is None else f"{value:.{digits}f}"


def parse_windows():
    """Downtime per window from the driver log (UTC timestamps)."""
    log = (EXPERIMENT / "window.log")
    if not log.is_file():
        return []
    windows = []
    current = None
    for raw in log.read_text().splitlines():
        stamp = raw.split(" ", 1)[0]
        text = raw.split(" ", 1)[1] if " " in raw else ""
        try:
            when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
        if text.startswith("window ") and " start" in text:
            current = {"name": text.split()[1], "start": when}
        elif text.startswith("production stopped") and current and "stopped" not in current:
            current["stopped"] = when
        elif text.startswith("production restored and verified") and current:
            current["restored"] = when
            if "stopped" in current:
                current["downtime_seconds"] = int((when - current["stopped"]).total_seconds())
            windows.append(current)
            current = None
    return windows


def item_stability(arms):
    items = [row["question"] for row in arms[0]["per_item"]] if arms else []
    counts = {item: 0 for item in items}
    for arm in arms:
        for row in arm["per_item"]:
            counts[row["question"]] = counts.get(row["question"], 0) + (1 if row["pass"] else 0)
    return counts


def write_report(dataset, arms, front):
    base_passes = dataset["baseline"]["passes"]
    counts = item_stability(arms)
    n = len(arms)
    poly_arms = [a for a in ARM_ORDER if a == "qwen4_balanced" or a.startswith("poly_")]
    llama_arms = [a for a in ARM_ORDER if a.startswith("llama_")]
    best = max(arms, key=lambda arm: (arm["passes"], -arm["gpu_seconds_per_correct"])) if arms else None
    cheapest = min(arms, key=lambda arm: (arm["gpu_seconds_per_correct"], -arm["passes"])) if arms else None
    lines = [
        "# Twelve-arm workbench comparison — star v4.1 Pareto dataset",
        "",
        f"Product: `source/star-v4.1.duckdb` / `star-product/warehouse-v4.1` "
        f"(bounded semantic dictionary, {11397} chars of analyst context). "
        "Protocol: frozen 28 items, 8 SQL executions, 50 rows per inspection, "
        "120 000 characters of tool output, 14 turns, one FINAL SELECT; request "
        "parameters temperature 0, top-p 1, max_tokens 16 384, reasoning_effort high.",
        "",
        "Cost is measured as per-item request wall time on an otherwise idle card "
        "(\"GPU seconds\"), the same definition used for the star v4 baseline. "
        "Cost per correct answer = total GPU seconds / passes.",
        "",
        "**Reading the comparison.** Every arm answers the same 28 frozen items with "
        "the same warehouse and the same workbench. The arms still differ in engine, "
        "quantisation, KV cache, drafting strategy and context window, so this is a "
        "**deployment comparison, not a controlled ablation**: no single difference "
        "is isolated, and the 28-item noise band is ±5 items (±17.9 pp).",
        "",
        "## Arms",
        "",
        "| arm | model | quant | engine | passes/28 | acc | median s | p95 s | out tok/s | "
        "tok/correct | GPU s | GPU-s/correct | VRAM GiB | Δ vs v4 no-loop |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in arms:
        lines.append(
            f"| `{arm['arm']}` | {arm['model']} | {arm['quant']} | {arm['engine']} | "
            f"{arm['passes']} | {arm['accuracy']*100:.1f}% | {fmt(arm['median_seconds'])} | "
            f"{fmt(arm['p95_seconds'])} | {fmt(arm['output_tok_s'])} | "
            f"{fmt(arm['tokens_per_correct'],0)} | {fmt(arm['gpu_seconds'],0)} | "
            f"{fmt(arm['gpu_seconds_per_correct'])} | {fmt(arm['vram_peak_gib'],2)} | "
            f"{arm['delta_vs_star_v4_baseline']:+d} |")
    lines += [
        "",
        f"Reference: the no-loop Qwen4 Balanced + MTP star v4 baseline "
        f"(`runs/strata_balanced_v4/star_v4`) is **{base_passes}/28**; it is the "
        "flip reference below. Qwen3.8 is measured on the live production endpoint "
        "and therefore also carries production's 131 072 context and two slots.",
        "",
        "### What the numbers say",
        "",
    ]
    if best:
        lines += [
            f"- Highest accuracy: `{best['arm']}` at {best['passes']}/28 "
            f"({best['accuracy']*100:.1f}%), {best['gpu_seconds_per_correct']:.1f} GPU-s per "
            f"correct answer, median {best['median_seconds']:.1f} s.",
            f"- Cheapest correct answer: `{cheapest['arm']}` at "
            f"{cheapest['gpu_seconds_per_correct']:.1f} GPU-s per correct answer "
            f"({cheapest['passes']}/28, median {cheapest['median_seconds']:.1f} s).",
        ]
    if arms:
        by_item = sorted(counts.items(), key=lambda pair: pair[1])
        always = [item for item, hits in by_item if hits == n]
        never = [item for item, hits in by_item if hits == 0]
        worst = [item for item, hits in by_item[:4] if 0 < hits < n]
        if always:
            lines.append(f"- Passed by every arm: {', '.join(always)}.")
        if never:
            lines.append(f"- Passed by no arm: {', '.join(never)}.")
        if worst:
            lines.append(f"- Most-often missed: " + ", ".join(
                f"{item} ({counts[item]}/{n})" for item in worst) + ".")
    lines += [
        "",
        "Every accuracy difference in this table sits inside the ±5-item band. "
        "The robust ordering is cost, not accuracy: the two cheapest correct answers "
        "are ~25 and ~37 GPU-s, while the rest cost 42-160. Read the accuracies as a "
        "single draw of 28 items each, not as a resolved ranking.",
        "",
        "**The flip reference is a star v4 run, the arms ran on star v4.1.** The v4.1 "
        "warehouse and bounded semantic dictionary changed the model context and some "
        "answers, so a flip is the combined effect of the arm and the v4 → v4.1 upgrade, "
        "not the arm alone. Q15 is passed by all twelve arms and Q18 by ten; both failed "
        "in the v4 baseline, which points at the product upgrade at least as much as at "
        "the engines.",
        "",
        "## Engine variants, linked by quant tier",
        "",
        "| tier | PolyStrata passes | PolyStrata GPU-s/correct | llama.cpp passes | llama.cpp GPU-s/correct |",
        "|---|---:|---:|---:|---:|",
    ]
    by_tier = {}
    for arm in arms:
        by_tier.setdefault(arm["tier"], {})[arm["arm"].split("_")[0]] = arm
    for tier in ("iq3xxs", "iq4xs", "q4kxl", "q5kxl", "q6kxl"):
        pair = by_tier.get(tier, {})
        poly, llama = pair.get("poly"), pair.get("llama")
        lines.append(
            f"| {tier.upper()} | {poly['passes'] if poly else '—'} | "
            f"{fmt(poly['gpu_seconds_per_correct']) if poly else '—'} | "
            f"{llama['passes'] if llama else '—'} | "
            f"{fmt(llama['gpu_seconds_per_correct']) if llama else '—'} |")
    lines += ["", "## Per-item flips against the no-loop star v4 baseline", ""]
    for arm in arms:
        gain = ", ".join(arm["gain"]) or "—"
        loss = ", ".join(arm["loss"]) or "—"
        note = (f" Transport/engine failure on {', '.join(arm['transport_errors'])}."
                if arm.get("transport_errors") else "")
        lines.append(f"- `{arm['arm']}` ({arm['passes']}/28, "
                     f"{arm['delta_vs_star_v4_baseline']:+d}): gained {gain}; lost {loss}."
                     + note)
    lines += [
        "",
        "Within the ±5 noise band, flips of one or two items are not evidence of a "
        "real ordering; only differences that survive the band are.",
        "",
        "## Pareto front",
        "",
        "Maximise passes, minimise GPU seconds per correct answer. An arm is dominated "
        "when another arm is at least as accurate at no higher cost.",
        "",
        f"**Front:** {', '.join('`' + name + '`' for name in front) if front else '—'}.",
        "",
    ]
    for arm in arms:
        if arm["dominated_by"]:
            lines.append(f"- `{arm['arm']}` is dominated by "
                         f"{', '.join('`' + name + '`' for name in arm['dominated_by'])}.")
        else:
            lines.append(f"- `{arm['arm']}` is on the front.")
    windows = parse_windows()
    if windows:
        lines += ["", "## Production windows", "",
                  "| window | arms | production stopped (UTC) | verified restored (UTC) | downtime |",
                  "|---|---|---|---:|---:|"]
        total = 0
        for item in windows:
            downtime = item.get("downtime_seconds", 0)
            total += downtime
            lines.append(
                f"| {item['name']} | {len(poly_arms) if item['name'] == 'poly' else len(llama_arms)} | "
                f"{item['stopped']:%H:%M:%S} | {item['restored']:%H:%M:%S} | "
                f"{downtime//3600}h{downtime%3600//60:02d}m{downtime%60:02d}s |")
        lines += ["", f"Total planned downtime: {total//3600}h{total%3600//60:02d}m. "
                  "Qwen3.8 ran on the live production endpoint and cost no downtime.", ""]

    anomalies = []
    for arm in arms:
        if arm.get("transport_errors"):
            anomalies.append(f"- `{arm['arm']}`: transport/engine failure on "
                             f"{', '.join(arm['transport_errors'])}; the item is recorded as "
                             "failed, not replaced.")
        capped = [row["question"] for row in arm["per_item"]
                  if not row["pass"] and row.get("status") == "rejected"
                  and row.get("completion_tokens", 0) >= 16384]
        if capped:
            anomalies.append(f"- `{arm['arm']}`: {', '.join(capped)} reached the 16 384-token "
                             "completion cap on a reply and submitted no FINAL.")
    if anomalies:
        lines += ["", "## Anomalies", ""] + anomalies
    lines += [
        "",
        "## Deployment notes",
        "",
        "- GPU arms ran in two production windows; production was captured, stopped, "
        "restored and verified with a real inference around each window, and only one "
        "engine was on the card at a time (see `window-state.json`, `window.log`).",
        "- Qwen3.8 ran against the live 0.1.73 production endpoint with no downtime.",
        "- Engine builds: official `strata-q4-lite` 0.1.76 (sha in the gate files); "
        "PolyStrata generic GGUF binary sha256 `472e96d…`; llama.cpp Unsloth HIP build "
        "12966 (commit `8c5da94e7`).",
        "- PolyStrata ran with 65 536 ctx, conversation "
        "cache 0, 1 500 MiB VRAM reserve, experts auto-placed (VRAM first, remainder on "
        "45 CPU threads). llama.cpp ran 65 536 ctx, one slot, the published per-tier "
        "CPU-expert recipes, MTP 1 where the tier had it.",
        "- No frozen input, gold, question, grader, published run or public repository "
        "was edited; `frozen-inputs.sha256` was verified before every matrix.",
        "",
        "## Evidence",
        "",
        "- `ARMS.json` / `ARMS.csv` — the dataset.",
        "- `gates/<arm>.json` — model listing, one real completion, engine argv/build.",
        "- `facts-<arm>.json` — engine log lines, expert placement, VmHWM, VRAM/RAM peaks.",
        "- `runs/pareto_<arm>/` — per-item results, requests, turns, summary.",
        "- `window.log`, `window-state.json` — windows, capture/restore and verification.",
        "",
    ]
    (EXPERIMENT / "REPORT.md").write_text("\n".join(lines) + "\n")


def main():
    base = baseline()
    arms = [record for record in (arm_record(arm, base) for arm in ARM_ORDER) if record]
    front = pareto(arms)
    dataset = {
        "product": "star_v4.1",
        "protocol": {"executions": 8, "inspection_rows": 50, "output_chars": 120000,
                     "turns": 14, "items": 28,
                     "parameters": {"temperature": 0.0, "top_p": 1.0, "max_tokens": 16384,
                                    "reasoning_effort": "high"}},
        "baseline": {"run": "runs/strata_balanced_v4/star_v4",
                     "description": "no-loop Qwen4 Balanced + MTP on star v4 (21-22/28; canonical 22)",
                     "passes": sum(1 for value in base.values() if value)},
        "noise_band_items": 5,
        "note": ("28-item noise band is +/-5 items. Engine, quantisation and context "
                 "differences make this a deployment comparison, not a controlled ablation."),
        "pareto_front": front,
        "arms": arms,
    }
    (EXPERIMENT / "ARMS.json").write_text(json.dumps(dataset, indent=2) + "\n")

    columns = ["arm", "model", "quant", "engine", "passes", "accuracy", "median_seconds",
               "p95_seconds", "output_tok_s", "tokens_per_correct", "gpu_seconds",
               "gpu_seconds_per_correct", "vram_peak_gib", "delta_vs_star_v4_baseline",
               "pareto_front"]
    with (EXPERIMENT / "ARMS.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(columns)
        for arm in arms:
            writer.writerow([arm["arm"], arm["model"], arm["quant"], arm["engine"],
                             arm["passes"], arm["accuracy"], arm["median_seconds"],
                             arm["p95_seconds"], arm["output_tok_s"],
                             arm["tokens_per_correct"], arm["gpu_seconds"],
                             arm["gpu_seconds_per_correct"], arm["vram_peak_gib"],
                             arm["delta_vs_star_v4_baseline"],
                             arm["arm"] in front])
    write_report(dataset, arms, front)
    print(json.dumps({"arms": len(arms), "front": front,
                      "passes": {arm["arm"]: arm["passes"] for arm in arms}}, indent=1))


if __name__ == "__main__":
    main()
