"""Compute Pareto frontier (accuracy vs cost) across systems and conditions.

Inputs supported:

- Aggregated compound JSON (output of `aggregate_runs.py`) — fields are
  `metrics_agg.{routing_accuracy|cost_per_1k_queries_usd}.mean`.
- Slice analysis JSON (output of `slice_analysis.py`) — fields are
  `global.{system}.{correct|total|avg_latency_ms}` plus we compute cost
  via `compute_cost_usd()` if input/output tokens are present, otherwise
  caller passes a CSV mapping system → cost_per_1k.

Output:

- Markdown table sorted by accuracy desc, with "Pareto-optimal" flag
  (no other system dominates on both accuracy and cost).
- CSV with raw numbers for external plotting.

Usage::

    uv run python -m scripts.benchmark.pareto_table \\
        --inputs reports/compound_aggregated.json reports/planner_aggregated.json reports/slice_bird_smoke_v1.json \\
        --markdown reports/pareto_table.md \\
        --csv reports/pareto_table.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from src.services.pricing import compute_cost_usd  # noqa: E402


@dataclass
class SystemPoint:
    label: str  # condition or system name
    source: str  # which dataset/run this comes from
    accuracy_pct: float
    cost_per_1k_usd: float
    avg_latency_ms: float | None = None
    n_questions: int | None = None


def from_aggregated_compound(path: Path) -> list[SystemPoint]:
    """Reads aggregate_runs.py output (compound / planner / retry)."""
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    dataset = data.get("dataset") or path.stem
    n = data.get("n_questions")
    pts: list[SystemPoint] = []
    for cond in data.get("conditions", []):
        m = cond.get("metrics_agg", {})
        # Pick primary "accuracy-like" metric in priority order:
        # routing_accuracy (compound) → recovery_rate (retry) → final_answer_rate (planner).
        primary_key = None
        for k in ("routing_accuracy", "recovery_rate", "final_answer_rate"):
            if k in m and m[k].get("mean") is not None:
                primary_key = k
                break
        acc = m[primary_key]["mean"] if primary_key else None
        cost = m.get("cost_per_1k_queries_usd", {}).get("mean")
        latency = m.get("avg_elapsed_seconds", {}).get("mean")
        if acc is None or cost is None:
            continue
        pts.append(SystemPoint(
            label=cond["condition"],
            source=dataset,
            accuracy_pct=acc * 100.0,
            cost_per_1k_usd=cost,
            avg_latency_ms=(latency * 1000) if latency is not None else None,
            n_questions=n,
        ))
    return pts


def from_slice_jsonl(path: Path, model_name: str | None = None) -> list[SystemPoint]:
    """Reads slice_analysis.py JSON output. Computes cost from token sums."""
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    label_root = data.get("label") or path.stem
    pts: list[SystemPoint] = []
    for sname, d in data.get("global", {}).items():
        total = d.get("total") or 0
        correct = d.get("correct") or 0
        if total == 0:
            continue
        acc = correct / total
        avg_in = d.get("avg_input_tokens") or 0
        avg_out = d.get("avg_output_tokens") or 0
        cost_per_1k = d.get("cost_per_1k_queries_usd")
        if cost_per_1k is None:
            resolved_model = model_name or d.get("model_name")
            if isinstance(resolved_model, list):
                resolved_model = resolved_model[0] if resolved_model else None
            cost_per_q = (
                compute_cost_usd(input_tokens=int(avg_in), output_tokens=int(avg_out), model_name=resolved_model)
                if (avg_in or avg_out)
                else 0.0
            )
            cost_per_1k = cost_per_q * 1000
        pts.append(SystemPoint(
            label=sname,
            source=label_root,
            accuracy_pct=acc * 100.0,
            cost_per_1k_usd=cost_per_1k,
            avg_latency_ms=d.get("avg_latency_ms"),
            n_questions=total,
        ))
    return pts


def is_pareto_optimal(point: SystemPoint, all_points: list[SystemPoint]) -> bool:
    """Pareto: no other point dominates this on BOTH accuracy AND cost."""
    for other in all_points:
        if other is point:
            continue
        if other.source != point.source:
            continue  # only compare within the same dataset
        better_or_equal_acc = other.accuracy_pct >= point.accuracy_pct
        better_or_equal_cost = other.cost_per_1k_usd <= point.cost_per_1k_usd
        strictly_better = (other.accuracy_pct > point.accuracy_pct) or (other.cost_per_1k_usd < point.cost_per_1k_usd)
        if better_or_equal_acc and better_or_equal_cost and strictly_better:
            return False
    return True


def render_markdown(points: list[SystemPoint]) -> str:
    lines: list[str] = []
    lines.append("# Pareto frontier — accuracy vs cost")
    lines.append("")
    lines.append("Một system là **Pareto-optimal** nếu không system nào *trong cùng dataset* vừa accurate ≥ vừa cost ≤ và strict-better ít nhất 1 trong 2.")
    lines.append("")
    # Group by source
    by_source: dict[str, list[SystemPoint]] = {}
    for p in points:
        by_source.setdefault(p.source, []).append(p)

    for source, pts in by_source.items():
        lines.append(f"## Dataset: `{source}` (n={pts[0].n_questions})")
        lines.append("")
        lines.append("| system / condition | accuracy | cost / 1k queries | avg latency | Pareto-optimal? |")
        lines.append("|---|---|---|---|---|")
        # Sort by accuracy desc
        for p in sorted(pts, key=lambda x: x.accuracy_pct, reverse=True):
            optimal = is_pareto_optimal(p, pts)
            lat_str = f"{p.avg_latency_ms:.0f}ms" if p.avg_latency_ms is not None else "—"
            lines.append(
                f"| `{p.label}` | {p.accuracy_pct:.1f}% | ${p.cost_per_1k_usd:.2f} | {lat_str} | {'✅' if optimal else '—'} |"
            )
        lines.append("")
    return "\n".join(lines)


def write_csv(points: list[SystemPoint], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["source", "label", "accuracy_pct", "cost_per_1k_usd", "avg_latency_ms", "n_questions", "pareto_optimal"])
        for p in points:
            writer.writerow([
                p.source, p.label,
                f"{p.accuracy_pct:.4f}",
                f"{p.cost_per_1k_usd:.6f}",
                f"{p.avg_latency_ms:.2f}" if p.avg_latency_ms is not None else "",
                p.n_questions if p.n_questions is not None else "",
                "1" if is_pareto_optimal(p, points) else "0",
            ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True, help="Aggregated JSON files (compound/planner) or slice JSON files.")
    parser.add_argument("--model", default=None, help="Model name to compute cost for slice JSON (default: env OPENAI_MODEL).")
    parser.add_argument("--markdown", required=True, help="Path to write markdown table.")
    parser.add_argument("--csv", default=None, help="Optional CSV path for external plotting.")
    args = parser.parse_args()

    points: list[SystemPoint] = []
    for inp in args.inputs:
        path = Path(inp)
        if not path.exists():
            print(f"WARN: {path} not found, skipping.")
            continue
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        # Detect format
        if "conditions" in data and any("metrics_agg" in c for c in data["conditions"]):
            points.extend(from_aggregated_compound(path))
        elif "global" in data and "by_difficulty" in data:
            points.extend(from_slice_jsonl(path, args.model))
        else:
            print(f"WARN: {path} has unknown shape, skipping.")

    if not points:
        raise SystemExit("No points extracted.")

    md_path = Path(args.markdown)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(points), encoding="utf-8")
    print(f"Pareto markdown → {md_path}")

    if args.csv:
        csv_path = Path(args.csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        write_csv(points, csv_path)
        print(f"Pareto CSV → {csv_path}")


if __name__ == "__main__":
    main()
