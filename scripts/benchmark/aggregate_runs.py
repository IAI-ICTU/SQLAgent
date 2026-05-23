"""Aggregate multiple benchmark runs into mean ± std summary.

Reads N JSON files (output of `manual_test_analysis.py --save` or
`manual_test_planner.py --save`) and emits:

1. Per-condition global metrics: mean ± std across runs.
2. Per-question consistency: how often each question was routed
   correctly / got a final answer across runs (a flakiness indicator).
3. Markdown table for quick paste into reports.

Usage::

    uv run python -m scripts.benchmark.aggregate_runs \\
        --label compound_bird_financial \\
        --runs reports/runs/compound_run1.json reports/runs/compound_run2.json reports/runs/compound_run3.json \\
        --out reports/compound_bird_financial_aggregated.json \\
        --markdown reports/compound_bird_financial_aggregated.md
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Metric keys we track. Any metric present in the JSON `metrics` block
# will also be aggregated dynamically; this list controls render order.
PREFERRED_METRIC_ORDER = [
    "routing_accuracy",
    "specialized_tool_usage_rate",
    "final_answer_rate",
    "plan_count_match_rate",
    "plan_agent_mix_match_rate",
    "crash_rate",
    "avg_elapsed_seconds",
    "avg_input_tokens",
    "avg_output_tokens",
    "avg_cost_usd",
    "total_cost_usd",
    "cost_per_1k_queries_usd",
]

# Per-question fields we treat as boolean signals to compute "X out of N
# runs got this right" (flakiness check).
PER_QUESTION_BOOL_FIELDS = [
    "routing_correct",
    "specialized_tools_called",
    "final_answer_present",
    "plan_matches_expected_count",
    "plan_matches_expected_agent_mix",
    "recovered",          # retry stress test — agent recovered from error
    "retry_triggered",    # retry stress test — outer retry loop fired
]


def _mean_std(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    n = len(values)
    mean = sum(values) / n
    if n == 1:
        return mean, 0.0
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return mean, math.sqrt(var)


def _format_metric(name: str, mean: float, std: float) -> str:
    """Render mean ± std with metric-appropriate units."""
    if "rate" in name or "accuracy" in name or "usage" in name:
        return f"{mean * 100:.1f}% ± {std * 100:.1f}pp"
    if "cost" in name and "1k" not in name:
        return f"${mean:.4f} ± ${std:.4f}"
    if "1k" in name:
        return f"${mean:.2f} ± ${std:.2f}"
    if "tokens" in name:
        return f"{mean:.0f} ± {std:.0f}"
    if "elapsed" in name or "latency" in name:
        return f"{mean:.2f}s ± {std:.2f}s"
    return f"{mean:.4f} ± {std:.4f}"


def aggregate(run_paths: list[Path]) -> dict[str, Any]:
    if not run_paths:
        raise ValueError("No run paths provided.")

    # Per-condition: { metric_name: [val_run1, val_run2, ...] }
    condition_metrics: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    # Per-condition × per-question × per-bool-field: count of "True" across runs.
    # { condition: { qid: { field: [bool_run1, bool_run2, ...] } } }
    condition_question: dict[str, dict[int, dict[str, list[bool]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    # Track question text per condition × qid (first observation wins).
    condition_question_text: dict[str, dict[int, str]] = defaultdict(dict)

    dataset_name: str | None = None
    n_questions: int | None = None
    raw_runs = []

    for path in run_paths:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        raw_runs.append({"path": str(path), "n_conditions": len(data.get("conditions", []))})
        if dataset_name is None:
            dataset_name = data.get("dataset")
            n_questions = data.get("n_questions")
        for cond in data.get("conditions", []):
            cname = cond["condition"]
            for mkey, mval in cond.get("metrics", {}).items():
                if isinstance(mval, (int, float)):
                    condition_metrics[cname][mkey].append(float(mval))
            for q in cond.get("results", []):
                qid = q.get("question_id")
                if qid is None:
                    continue
                qtext = q.get("question") or condition_question_text[cname].get(qid, "")
                condition_question_text[cname][qid] = qtext
                for fld in PER_QUESTION_BOOL_FIELDS:
                    if fld in q:
                        condition_question[cname][qid][fld].append(bool(q[fld]))

    # Build aggregated payload
    conditions_out: list[dict[str, Any]] = []
    for cname, metric_map in condition_metrics.items():
        seen = set(metric_map.keys())
        ordered = [m for m in PREFERRED_METRIC_ORDER if m in seen] + sorted(
            m for m in seen if m not in PREFERRED_METRIC_ORDER
        )
        agg_metrics = {}
        for m in ordered:
            mean, std = _mean_std(metric_map[m])
            agg_metrics[m] = {
                "mean": mean,
                "std": std,
                "n_runs": len(metric_map[m]),
                "values": metric_map[m],
            }
        # Per-question consistency
        per_q = []
        for qid in sorted(condition_question[cname].keys()):
            row = {
                "question_id": qid,
                "question": condition_question_text[cname].get(qid, ""),
            }
            for fld, bools in condition_question[cname][qid].items():
                row[f"{fld}_count"] = sum(1 for b in bools if b)
                row[f"{fld}_n_runs"] = len(bools)
            per_q.append(row)
        conditions_out.append({
            "condition": cname,
            "n_runs": len(next(iter(metric_map.values()))) if metric_map else 0,
            "metrics_agg": agg_metrics,
            "per_question": per_q,
        })

    return {
        "dataset": dataset_name,
        "n_questions": n_questions,
        "n_runs": len(run_paths),
        "raw_runs": raw_runs,
        "conditions": conditions_out,
    }


def render_markdown(agg: dict[str, Any], label: str) -> str:
    lines: list[str] = []
    lines.append(f"# Aggregated benchmark — {label}")
    lines.append("")
    lines.append(
        f"- **Dataset**: `{agg.get('dataset')}` ({agg.get('n_questions')} questions)"
    )
    lines.append(f"- **N runs**: {agg.get('n_runs')}")
    lines.append(f"- **Source files**:")
    for r in agg.get("raw_runs", []):
        lines.append(f"  - `{r['path']}`")
    lines.append("")

    # Global metric table
    conditions = agg.get("conditions", [])
    if not conditions:
        return "\n".join(lines)
    all_metrics: list[str] = []
    for c in conditions:
        for m in c["metrics_agg"].keys():
            if m not in all_metrics:
                all_metrics.append(m)
    ordered = [m for m in PREFERRED_METRIC_ORDER if m in all_metrics] + [
        m for m in all_metrics if m not in PREFERRED_METRIC_ORDER
    ]

    cond_names = [c["condition"] for c in conditions]
    lines.append(f"## Global metrics (mean ± std across {agg['n_runs']} runs)")
    lines.append("")
    header = "| metric | " + " | ".join(cond_names) + " |"
    sep = "|" + "---|" * (len(cond_names) + 1)
    lines.append(header)
    lines.append(sep)
    for m in ordered:
        row = [m]
        for c in conditions:
            cell = c["metrics_agg"].get(m)
            if cell is None:
                row.append("—")
            else:
                row.append(_format_metric(m, cell["mean"], cell["std"]))
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    # Pairwise delta vs first condition
    if len(conditions) >= 2:
        baseline = conditions[0]
        lines.append(f"## Δ vs `{baseline['condition']}` (delta of means)")
        lines.append("")
        header2 = "| metric | " + " | ".join(c["condition"] for c in conditions[1:]) + " |"
        sep2 = "|" + "---|" * (len(conditions))
        lines.append(header2)
        lines.append(sep2)
        for m in ordered:
            base_cell = baseline["metrics_agg"].get(m)
            if base_cell is None:
                continue
            row = [m]
            for c in conditions[1:]:
                other = c["metrics_agg"].get(m)
                if other is None:
                    row.append("—")
                else:
                    delta = other["mean"] - base_cell["mean"]
                    if "rate" in m or "accuracy" in m or "usage" in m:
                        row.append(f"{delta * 100:+.1f}pp")
                    elif "cost" in m and "1k" not in m:
                        row.append(f"${delta:+.4f}")
                    elif "1k" in m:
                        row.append(f"${delta:+.2f}")
                    elif "tokens" in m:
                        row.append(f"{delta:+.0f}")
                    elif "elapsed" in m or "latency" in m:
                        row.append(f"{delta:+.2f}s")
                    else:
                        row.append(f"{delta:+.4f}")
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    # Per-question flakiness
    lines.append("## Per-question consistency (X / N runs got it right)")
    lines.append("")
    lines.append(
        "Câu nào *flaky* (1 hoặc 2 trên N runs) là chỗ LLM noise đang dao động — đáng chú ý."
    )
    lines.append("")
    for c in conditions:
        lines.append(f"### {c['condition']}")
        per_q = c.get("per_question", [])
        if not per_q:
            lines.append("_No per-question data._")
            continue
        # Collect bool field names dynamically
        bool_fields_seen: list[str] = []
        for q in per_q:
            for k in q.keys():
                if k.endswith("_count") and k[:-6] not in bool_fields_seen:
                    bool_fields_seen.append(k[:-6])
        lines.append("")
        header3 = "| qid | " + " | ".join(f"{f} (✓/N)" for f in bool_fields_seen) + " | question |"
        sep3 = "|" + "---|" * (len(bool_fields_seen) + 2)
        lines.append(header3)
        lines.append(sep3)
        for q in per_q:
            row = [str(q["question_id"])]
            for f in bool_fields_seen:
                cnt = q.get(f"{f}_count", 0)
                n = q.get(f"{f}_n_runs", 0)
                marker = " 🟢" if cnt == n and n > 0 else (" 🔴" if cnt == 0 and n > 0 else " 🟡")
                row.append(f"{cnt}/{n}{marker}")
            qtext = q.get("question", "")
            if len(qtext) > 80:
                qtext = qtext[:77] + "…"
            row.append(qtext)
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, help="Label for the aggregated report header.")
    parser.add_argument("--runs", nargs="+", required=True, help="Paths to per-run JSON outputs.")
    parser.add_argument("--out", required=True, help="Path to write aggregated JSON.")
    parser.add_argument("--markdown", default=None, help="Optional path to write markdown summary.")
    args = parser.parse_args()

    paths = [Path(p) for p in args.runs]
    for p in paths:
        if not p.exists():
            raise SystemExit(f"Run file not found: {p}")

    agg = aggregate(paths)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(agg, fh, indent=2, ensure_ascii=False)
    print(f"Aggregated JSON → {out_path}")

    if args.markdown:
        md = render_markdown(agg, args.label)
        md_path = Path(args.markdown)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md, encoding="utf-8")
        print(f"Markdown summary → {md_path}")


if __name__ == "__main__":
    main()
