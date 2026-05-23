"""
Summarize benchmark results from one or more JSONL files.

Usage::

    python -m scripts.benchmark.evaluate benchmark_results/concert_singer_*.jsonl
    python -m scripts.benchmark.evaluate --latest
    python -m scripts.benchmark.evaluate --latest --baseline baseline_v1
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from scripts.benchmark.systems import get_benchmark_system
from src.services.pricing import compute_cost_usd, format_cost_usd, lookup_pricing

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_RESULTS_DIR = Path("benchmark_results")


@dataclass
class SystemStats:
    name: str
    total: int = 0
    correct: int = 0
    errors: int = 0
    latencies_ms: list[float] | None = None
    input_tokens: list[int] | None = None
    output_tokens: list[int] | None = None
    tool_calls: list[int] | None = None
    costs_usd: list[float] | None = None
    model_name: str | None = None  # set from meta.json or arg; used for retro-pricing

    def __post_init__(self) -> None:
        self.latencies_ms = []
        self.input_tokens = []
        self.output_tokens = []
        self.tool_calls = []
        self.costs_usd = []

    @property
    def ex_accuracy(self) -> float:
        return (self.correct / self.total) if self.total else 0.0

    def add(self, outcome: dict, *, model_name: str | None = None) -> None:
        self.total += 1
        if outcome.get("execution_match"):
            self.correct += 1
        if outcome.get("execution_error"):
            self.errors += 1
        in_tok = int(outcome.get("input_tokens", 0) or 0)
        out_tok = int(outcome.get("output_tokens", 0) or 0)
        self.latencies_ms.append(float(outcome.get("latency_ms", 0) or 0))
        self.input_tokens.append(in_tok)
        self.output_tokens.append(out_tok)
        self.tool_calls.append(int(outcome.get("tool_calls", 0) or 0))
        # Resolve model: arg first, then sticky on the stats object.
        resolved_model = model_name or self.model_name
        if model_name and not self.model_name:
            self.model_name = model_name
        cost = compute_cost_usd(
            input_tokens=in_tok,
            output_tokens=out_tok,
            model_name=resolved_model,
        )
        self.costs_usd.append(cost)

    def summary_row(self) -> list[str]:
        def _fmt_p(xs: list[float | int], pct: float) -> str:
            if not xs:
                return "-"
            sorted_xs = sorted(xs)
            k = max(0, min(len(sorted_xs) - 1, int(pct * (len(sorted_xs) - 1))))
            return f"{sorted_xs[k]:.0f}"

        def _avg(xs: list[float | int]) -> str:
            return f"{statistics.mean(xs):.1f}" if xs else "-"

        return [
            self.name,
            f"{self.correct}/{self.total}",
            f"{self.ex_accuracy * 100:.1f}%",
            str(self.errors),
            _avg(self.latencies_ms),
            _fmt_p(self.latencies_ms, 0.95),
            _avg(self.input_tokens),
            _avg(self.output_tokens),
            _avg(self.tool_calls),
            self.avg_cost_usd(),
            self.total_cost_usd(),
        ]

    def avg_latency_ms(self) -> str:
        return f"{statistics.mean(self.latencies_ms):.1f}" if self.latencies_ms else "-"

    def p95_latency_ms(self) -> str:
        if not self.latencies_ms:
            return "-"
        sorted_xs = sorted(self.latencies_ms)
        k = max(0, min(len(sorted_xs) - 1, int(0.95 * (len(sorted_xs) - 1))))
        return f"{sorted_xs[k]:.0f}"

    def avg_input_tokens(self) -> str:
        return f"{statistics.mean(self.input_tokens):.1f}" if self.input_tokens else "-"

    def avg_output_tokens(self) -> str:
        return f"{statistics.mean(self.output_tokens):.1f}" if self.output_tokens else "-"

    def avg_tool_calls(self) -> str:
        return f"{statistics.mean(self.tool_calls):.1f}" if self.tool_calls else "-"

    def avg_cost_usd(self) -> str:
        return format_cost_usd(statistics.mean(self.costs_usd), decimals=4) if self.costs_usd else "-"

    def total_cost_usd(self) -> str:
        return format_cost_usd(sum(self.costs_usd), decimals=4) if self.costs_usd else "-"

    def cost_per_1k_queries_usd(self) -> str:
        if not self.costs_usd:
            return "-"
        per_query = statistics.mean(self.costs_usd)
        return format_cost_usd(per_query * 1000, decimals=2)


@dataclass
class BenchmarkSummary:
    total: int = 0
    excluded: int = 0
    system_stats: dict[str, SystemStats] = field(default_factory=dict)
    system_order: list[str] = field(default_factory=list)
    per_db: dict[str, dict[str, SystemStats]] = field(default_factory=dict)
    mismatches: list[dict] = field(default_factory=list)
    broken_gold: list[dict] = field(default_factory=list)


def iter_records(paths: Iterable[Path]) -> Iterable[dict]:
    for path in paths:
        with path.open(encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue
                yield json.loads(line)


def _resolve_model_for_jsonl(path: Path) -> str | None:
    """Look up the model used for a JSONL run via its .meta.json sidecar.

    Newer runs store ``model_name`` as the resolved model at run time. Older
    runs only stored ``model_override``; for those we still fall back to the
    current ``OPENAI_MODEL`` env var.
    """
    meta_path = path.with_suffix(".meta.json")
    model_name: str | None = None
    override: str | None = None
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            model_name = meta.get("model_name") or meta.get("resolved_model")
            override = meta.get("model_override")
        except Exception:
            model_name = None
            override = None
    return model_name or override or os.environ.get("OPENAI_MODEL")


def extract_systems(record: dict) -> dict[str, dict]:
    systems = record.get("systems")
    if isinstance(systems, dict) and systems:
        return systems

    legacy_systems: dict[str, dict] = {}
    for name in ("agent", "baseline"):
        if isinstance(record.get(name), dict):
            legacy_systems[name] = record[name]
    return legacy_systems


def render_table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "(no rows)"
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    sep = "  "
    out = [sep.join(h.ljust(widths[i]) for i, h in enumerate(headers))]
    out.append(sep.join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        out.append(sep.join(row[i].ljust(widths[i]) for i in range(len(headers))))
    return "\n".join(out)


def choose_baseline_name(system_order: list[str], requested: str | None) -> str | None:
    if requested:
        return requested
    for candidate in ("baseline_v1", "baseline"):
        if candidate in system_order:
            return candidate
    return None


def aggregate(paths: list[Path]) -> BenchmarkSummary:
    summary = BenchmarkSummary()
    for path in paths:
        model_for_path = _resolve_model_for_jsonl(path)
        for record in iter_records([path]):
            summary.total += 1
            db_id = record.get("db_id", "?")

            if record.get("gold_error"):
                summary.excluded += 1
                summary.broken_gold.append(record)
                continue

            systems = extract_systems(record)
            if not systems:
                continue

            for name, outcome in systems.items():
                if name not in summary.system_stats:
                    summary.system_stats[name] = SystemStats(name=name)
                    summary.system_order.append(name)
                summary.system_stats[name].add(outcome, model_name=model_for_path)

                db_stats = summary.per_db.setdefault(db_id, {})
                if name not in db_stats:
                    db_stats[name] = SystemStats(name=f"{name}[{db_id}]")
                db_stats[name].add(outcome, model_name=model_for_path)

            if any(not outcome.get("execution_match") for outcome in systems.values()):
                summary.mismatches.append({"db_id": db_id, "question": record.get("question", ""), "systems": systems})

    return summary


def summarize(paths: list[Path], *, baseline: str | None = None) -> None:
    summary = aggregate(paths)

    if summary.total == 0:
        print("No records found.")
        return
    print(render_summary_text(summary, baseline=baseline))


def get_comparison_label(system_name: str) -> str:
    try:
        return get_benchmark_system(system_name).comparison_label
    except ValueError:
        return system_name


def render_summary_text(summary: BenchmarkSummary, *, baseline: str | None = None) -> str:
    headers = [
        "system",
        "correct",
        "EX",
        "errors",
        "lat avg (ms)",
        "lat p95 (ms)",
        "in tok avg",
        "out tok avg",
        "tool calls avg",
        "cost avg",
        "cost total",
    ]
    rows = [summary.system_stats[name].summary_row() for name in summary.system_order]

    lines = [f"=== Benchmark summary ({summary.total} questions, {summary.excluded} excluded as broken gold) ===", ""]
    lines.append(render_table(headers, rows))

    # ----- Cost-focused breakdown (sorted by efficiency) -----
    if any(s.costs_usd for s in summary.system_stats.values()):
        lines.append("")
        lines.append("--- Cost efficiency (sorted by USD per 1k queries) ---")
        eff_headers = ["system", "model", "EX", "cost / 1k queries", "cost total"]
        eff_rows: list[list[str]] = []
        for name in summary.system_order:
            s = summary.system_stats[name]
            eff_rows.append([
                name,
                s.model_name or "(default)",
                f"{s.ex_accuracy * 100:.1f}%",
                s.cost_per_1k_queries_usd(),
                s.total_cost_usd(),
            ])
        # Sort by cost per 1k queries (cheapest first)
        eff_rows.sort(key=lambda r: float(r[3].lstrip("$")) if r[3] != "-" else float("inf"))
        lines.append(render_table(eff_headers, eff_rows))

    baseline_name = choose_baseline_name(summary.system_order, baseline)
    if baseline_name:
        baseline_stats = summary.system_stats.get(baseline_name)
        if baseline_stats is None:
            lines.append(f"\nRequested baseline '{baseline_name}' was not present in the loaded records.")
        else:
            lines.append(f"\nEX delta vs {baseline_name}:")
            for name in summary.system_order:
                if name == baseline_name:
                    continue
                delta = (summary.system_stats[name].ex_accuracy - baseline_stats.ex_accuracy) * 100
                sign = "+" if delta >= 0 else ""
                lines.append(f"  {name}: {sign}{delta:.1f} percentage points")

    if len(summary.per_db) > 1:
        lines.append("\n--- Per-database breakdown ---")
        db_rows: list[list[str]] = []
        for db_id, stats in sorted(summary.per_db.items()):
            for name in summary.system_order:
                if name in stats:
                    db_rows.append(stats[name].summary_row())
        lines.append(render_table(headers, db_rows))

    if summary.broken_gold:
        lines.append(f"\n--- {len(summary.broken_gold)} excluded (broken gold SQL) ---")
        for record in summary.broken_gold[:5]:
            lines.append(f"  [{record.get('db_id', '?')}] {record.get('question', '')}")
            lines.append(f"    gold error: {record.get('gold_error')}")
        if len(summary.broken_gold) > 5:
            lines.append(f"  ... and {len(summary.broken_gold) - 5} more")

    if summary.mismatches:
        lines.append(f"\n--- {len(summary.mismatches)} question(s) with at least one wrong system ---")
        for record in summary.mismatches[:15]:
            status = " ".join(
                f"{name}={'OK' if outcome.get('execution_match') else 'X'}"
                for name, outcome in record["systems"].items()
            )
            lines.append(f"  [{record['db_id']} {status}] {record['question']}")
        if len(summary.mismatches) > 15:
            lines.append(f"  ... and {len(summary.mismatches) - 15} more")

    return "\n".join(lines)


def summary_to_dict(summary: BenchmarkSummary) -> dict[str, Any]:
    return {
        "total": summary.total,
        "excluded": summary.excluded,
        "systems": {
            name: {
                "correct": stats.correct,
                "total": stats.total,
                "ex_accuracy": stats.ex_accuracy,
                "errors": stats.errors,
                "latency_avg_ms": float(stats.avg_latency_ms()) if stats.avg_latency_ms() != "-" else None,
                "latency_p95_ms": float(stats.p95_latency_ms()) if stats.p95_latency_ms() != "-" else None,
                "input_tokens_avg": float(stats.avg_input_tokens()) if stats.avg_input_tokens() != "-" else None,
                "output_tokens_avg": float(stats.avg_output_tokens()) if stats.avg_output_tokens() != "-" else None,
                "tool_calls_avg": float(stats.avg_tool_calls()) if stats.avg_tool_calls() != "-" else None,
                "model_name": stats.model_name,
                "cost_avg_usd": (sum(stats.costs_usd) / len(stats.costs_usd)) if stats.costs_usd else None,
                "cost_total_usd": sum(stats.costs_usd) if stats.costs_usd else None,
                "cost_per_1k_queries_usd": (
                    (sum(stats.costs_usd) / len(stats.costs_usd) * 1000) if stats.costs_usd else None
                ),
            }
            for name, stats in summary.system_stats.items()
        },
        "system_order": summary.system_order,
        "per_db": {
            db_id: {
                name: {
                    "correct": stats.correct,
                    "total": stats.total,
                    "ex_accuracy": stats.ex_accuracy,
                    "errors": stats.errors,
                }
                for name, stats in systems.items()
            }
            for db_id, systems in summary.per_db.items()
        },
        "mismatches": summary.mismatches,
        "broken_gold": summary.broken_gold,
    }


def resolve_paths(args: argparse.Namespace) -> list[Path]:
    if args.latest:
        files = sorted(args.results_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        if not files:
            raise FileNotFoundError(f"No JSONL files in {args.results_dir}")
        return [files[-1]]
    if not args.paths:
        raise SystemExit("Pass JSONL files as positional args, or --latest.")
    return [Path(p) for p in args.paths]


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize Spider benchmark JSONL output.")
    parser.add_argument("paths", nargs="*", help="JSONL result files.")
    parser.add_argument("--latest", action="store_true", help="Use the newest file in --results-dir.")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument(
        "--baseline",
        default=None,
        help="Optional baseline system name to compare EX deltas against.",
    )
    args = parser.parse_args()
    summarize(resolve_paths(args), baseline=args.baseline)


if __name__ == "__main__":
    main()
