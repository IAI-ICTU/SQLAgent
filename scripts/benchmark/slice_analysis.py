"""Slice analysis for Spider/BIRD JSONL outputs.

For each (system, slice) bucket compute accuracy + delta vs baseline so
we can see *where* one system beats another, not just the average.

Slices computed (whichever fields are present in the JSONL):

- by `difficulty` (BIRD: simple/moderate/challenging; Spider: not captured).
- by `db_id` (per-schema breakdown).
- per-question delta matrix: which qids does system X fix that Y misses,
  and vice versa.

Usage::

    uv run python -m scripts.benchmark.slice_analysis \\
        --runs benchmark_results/experiments/bird_smoke_starter_vs_retry_20260509_122955/runs/*.jsonl \\
        --label bird_smoke_v1 \\
        --baseline baseline_v1 \\
        --markdown reports/slice_bird_smoke_v1.md
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from scripts.benchmark.evaluate import _resolve_model_for_jsonl
from src.services.pricing import compute_cost_usd


def load_runs(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        model_name = _resolve_model_for_jsonl(path)
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                for outcome in record.get("systems", {}).values():
                    if not isinstance(outcome, dict):
                        continue
                    outcome["model_name"] = model_name
                    if "cost_usd" not in outcome:
                        outcome["cost_usd"] = compute_cost_usd(
                            input_tokens=int(outcome.get("input_tokens", 0) or 0),
                            output_tokens=int(outcome.get("output_tokens", 0) or 0),
                            model_name=model_name,
                        )
                rows.append(record)
    return rows


def valid_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Match ``evaluate.py`` by excluding records whose gold SQL failed."""
    return [row for row in rows if not row.get("gold_error")]


def per_system_global(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "total": 0,
            "correct": 0,
            "latency_ms": [],
            "input_tokens": [],
            "output_tokens": [],
            "costs_usd": [],
            "model_names": set(),
            "errors": 0,
        }
    )
    for r in rows:
        for sname, sres in r.get("systems", {}).items():
            d = out[sname]
            d["total"] += 1
            if sres.get("execution_match"):
                d["correct"] += 1
            if sres.get("execution_error"):
                d["errors"] += 1
            if sres.get("latency_ms") is not None:
                d["latency_ms"].append(sres["latency_ms"])
            if sres.get("input_tokens") is not None:
                d["input_tokens"].append(sres["input_tokens"])
            if sres.get("output_tokens") is not None:
                d["output_tokens"].append(sres["output_tokens"])
            if sres.get("cost_usd") is not None:
                d["costs_usd"].append(sres["cost_usd"])
            if sres.get("model_name"):
                d["model_names"].add(sres["model_name"])
    return out


def per_system_by_slice(rows: list[dict[str, Any]], slice_field: str) -> dict[str, dict[str, dict[str, int]]]:
    """Returns: { system_name: { slice_value: {total, correct} } }."""
    out: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: {"total": 0, "correct": 0}))
    for r in rows:
        sval = r.get(slice_field)
        if sval is None:
            continue
        for sname, sres in r.get("systems", {}).items():
            bucket = out[sname][str(sval)]
            bucket["total"] += 1
            if sres.get("execution_match"):
                bucket["correct"] += 1
    return out


def pairwise_delta_matrix(rows: list[dict[str, Any]], baseline: str) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """For each non-baseline system, partition questions into:
       - recovered: baseline wrong, system correct
       - lost: baseline correct, system wrong
       - both_correct, both_wrong
    Returns: { system_name: { bucket: [{db_id, question_id, question}] } }
    """
    out: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in rows:
        baseline_res = r.get("systems", {}).get(baseline)
        if baseline_res is None:
            continue
        bcorrect = bool(baseline_res.get("execution_match"))
        for sname, sres in r.get("systems", {}).items():
            if sname == baseline:
                continue
            scorrect = bool(sres.get("execution_match"))
            if scorrect and not bcorrect:
                bucket = "recovered"
            elif bcorrect and not scorrect:
                bucket = "lost"
            elif bcorrect and scorrect:
                bucket = "both_correct"
            else:
                bucket = "both_wrong"
            out[sname][bucket].append({
                "db_id": r.get("db_id"),
                "question_id": r.get("question_id"),
                "question": r.get("question"),
            })
    return out


def render_markdown(
    label: str,
    rows: list[dict[str, Any]],
    excluded: int,
    baseline: str,
    global_stats: dict[str, dict[str, Any]],
    by_difficulty: dict[str, dict[str, dict[str, int]]],
    by_db: dict[str, dict[str, dict[str, int]]],
    delta_matrix: dict[str, dict[str, list[dict[str, Any]]]],
) -> str:
    lines: list[str] = []
    lines.append(f"# Slice analysis — {label}")
    lines.append("")
    lines.append(f"- **N questions**: {len(rows)}")
    if excluded:
        lines.append(f"- **Excluded broken gold SQL**: {excluded}")
    lines.append(f"- **Baseline system**: `{baseline}`")
    systems = list(global_stats.keys())
    lines.append(f"- **Systems**: {', '.join(f'`{s}`' for s in systems)}")
    lines.append("")

    # Global accuracy
    lines.append("## Global accuracy")
    lines.append("")
    lines.append("| system | EX accuracy | n correct/total | errors | avg latency ms | avg in tok | avg out tok | cost / 1k | model |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for sname in systems:
        d = global_stats[sname]
        total = d["total"]
        correct = d["correct"]
        acc = correct / total * 100 if total else 0.0
        avg_lat = sum(d["latency_ms"]) / len(d["latency_ms"]) if d["latency_ms"] else 0.0
        avg_in = sum(d["input_tokens"]) / len(d["input_tokens"]) if d["input_tokens"] else 0
        avg_out = sum(d["output_tokens"]) / len(d["output_tokens"]) if d["output_tokens"] else 0
        cost_1k = (sum(d["costs_usd"]) / len(d["costs_usd"]) * 1000) if d["costs_usd"] else 0.0
        models = sorted(d["model_names"])
        model = models[0] if len(models) == 1 else (", ".join(models) if models else "")
        lines.append(
            f"| `{sname}` | {acc:.1f}% | {correct}/{total} | {d['errors']} | {avg_lat:.0f} | {avg_in:.0f} | {avg_out:.0f} | ${cost_1k:.2f} | `{model}` |"
        )
    lines.append("")

    # By difficulty
    if by_difficulty and any(by_difficulty.values()):
        lines.append("## Accuracy by difficulty")
        lines.append("")
        difficulties = sorted({s for sname in by_difficulty for s in by_difficulty[sname]})
        if difficulties:
            header = "| system | " + " | ".join(difficulties) + " |"
            lines.append(header)
            lines.append("|" + "---|" * (len(difficulties) + 1))
            for sname in systems:
                cells = [f"`{sname}`"]
                for d in difficulties:
                    bucket = by_difficulty.get(sname, {}).get(d, {"total": 0, "correct": 0})
                    if bucket["total"] == 0:
                        cells.append("—")
                    else:
                        acc = bucket["correct"] / bucket["total"] * 100
                        cells.append(f"{acc:.1f}% ({bucket['correct']}/{bucket['total']})")
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")

            # Delta vs baseline per difficulty
            lines.append(f"### Δ vs `{baseline}` per difficulty (in pp)")
            lines.append("")
            non_baseline = [s for s in systems if s != baseline]
            if non_baseline:
                header = "| system | " + " | ".join(difficulties) + " |"
                lines.append(header)
                lines.append("|" + "---|" * (len(difficulties) + 1))
                for sname in non_baseline:
                    cells = [f"`{sname}`"]
                    for d in difficulties:
                        b_bucket = by_difficulty.get(baseline, {}).get(d, {"total": 0, "correct": 0})
                        s_bucket = by_difficulty.get(sname, {}).get(d, {"total": 0, "correct": 0})
                        if b_bucket["total"] == 0 or s_bucket["total"] == 0:
                            cells.append("—")
                        else:
                            b_acc = b_bucket["correct"] / b_bucket["total"]
                            s_acc = s_bucket["correct"] / s_bucket["total"]
                            delta = (s_acc - b_acc) * 100
                            cells.append(f"{delta:+.1f}pp")
                    lines.append("| " + " | ".join(cells) + " |")
                lines.append("")

    # By db_id
    if by_db and any(by_db.values()):
        lines.append("## Accuracy by db_id (per-schema)")
        lines.append("")
        dbs = sorted({s for sname in by_db for s in by_db[sname]})
        if dbs:
            header = "| system | " + " | ".join(dbs) + " |"
            lines.append(header)
            lines.append("|" + "---|" * (len(dbs) + 1))
            for sname in systems:
                cells = [f"`{sname}`"]
                for db in dbs:
                    bucket = by_db.get(sname, {}).get(db, {"total": 0, "correct": 0})
                    if bucket["total"] == 0:
                        cells.append("—")
                    else:
                        acc = bucket["correct"] / bucket["total"] * 100
                        cells.append(f"{acc:.1f}% ({bucket['correct']}/{bucket['total']})")
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")

    # Pairwise delta matrix
    lines.append(f"## Per-question delta vs `{baseline}`")
    lines.append("")
    lines.append("Mỗi system phi-baseline phân chia các câu thành 4 nhóm:")
    lines.append("- **recovered**: baseline sai, system này đúng (system thắng)")
    lines.append("- **lost**: baseline đúng, system này sai (system thua)")
    lines.append("- **both_correct**: cả hai đúng")
    lines.append("- **both_wrong**: cả hai sai")
    lines.append("")
    for sname, buckets in delta_matrix.items():
        rec = len(buckets.get("recovered", []))
        lost = len(buckets.get("lost", []))
        bc = len(buckets.get("both_correct", []))
        bw = len(buckets.get("both_wrong", []))
        net = rec - lost
        lines.append(f"### `{sname}` vs `{baseline}`")
        lines.append("")
        lines.append(
            f"- recovered: **{rec}** • lost: **{lost}** • both_correct: {bc} • both_wrong: {bw} • **net: {net:+d}**"
        )
        lines.append("")
        if rec:
            lines.append("**Recovered (system thắng)**:")
            for q in buckets["recovered"][:20]:
                lines.append(f"- `{q['db_id']}` Q{q['question_id']}: {q['question'][:120]}")
            if len(buckets["recovered"]) > 20:
                lines.append(f"- _... và {len(buckets['recovered']) - 20} câu nữa._")
            lines.append("")
        if lost:
            lines.append("**Lost (system thua)**:")
            for q in buckets["lost"][:20]:
                lines.append(f"- `{q['db_id']}` Q{q['question_id']}: {q['question'][:120]}")
            if len(buckets["lost"]) > 20:
                lines.append(f"- _... và {len(buckets['lost']) - 20} câu nữa._")
            lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", required=True, help="JSONL files (supports glob).")
    parser.add_argument("--label", required=True, help="Label for the report.")
    parser.add_argument("--baseline", default="baseline_v1", help="System name to use as baseline for delta.")
    parser.add_argument("--markdown", required=True, help="Path to write markdown summary.")
    parser.add_argument("--out-json", default=None, help="Optional path to write structured JSON.")
    args = parser.parse_args()

    # Expand globs (Windows shells often don't expand them)
    expanded: list[Path] = []
    for r in args.runs:
        matches = glob.glob(r)
        if matches:
            expanded.extend(Path(m) for m in matches)
        else:
            expanded.append(Path(r))
    paths = [p for p in expanded if p.exists()]
    if not paths:
        raise SystemExit(f"No matching JSONL files found from inputs: {args.runs}")

    raw_rows = load_runs(paths)
    rows = valid_rows(raw_rows)
    excluded = len(raw_rows) - len(rows)
    global_stats = per_system_global(rows)
    by_difficulty = per_system_by_slice(rows, "difficulty")
    by_db = per_system_by_slice(rows, "db_id")
    delta = pairwise_delta_matrix(rows, baseline=args.baseline)

    md = render_markdown(args.label, rows, excluded, args.baseline, global_stats, by_difficulty, by_db, delta)
    md_path = Path(args.markdown)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")
    print(f"Slice analysis → {md_path}")

    if args.out_json:
        out_path = Path(args.out_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "label": args.label,
            "n_questions": len(rows),
            "excluded_broken_gold": excluded,
            "baseline": args.baseline,
            "global": {
                s: {
                    "total": d["total"],
                    "correct": d["correct"],
                    "errors": d["errors"],
                    "avg_latency_ms": (sum(d["latency_ms"]) / len(d["latency_ms"])) if d["latency_ms"] else None,
                    "avg_input_tokens": (sum(d["input_tokens"]) / len(d["input_tokens"])) if d["input_tokens"] else None,
                    "avg_output_tokens": (sum(d["output_tokens"]) / len(d["output_tokens"])) if d["output_tokens"] else None,
                    "avg_cost_usd": (sum(d["costs_usd"]) / len(d["costs_usd"])) if d["costs_usd"] else None,
                    "cost_per_1k_queries_usd": (
                        (sum(d["costs_usd"]) / len(d["costs_usd"]) * 1000) if d["costs_usd"] else None
                    ),
                    "model_name": (
                        sorted(d["model_names"])[0]
                        if len(d["model_names"]) == 1
                        else sorted(d["model_names"])
                    ),
                }
                for s, d in global_stats.items()
            },
            "by_difficulty": by_difficulty,
            "by_db": by_db,
            "delta_vs_baseline": {
                s: {bucket: items for bucket, items in buckets.items()}
                for s, buckets in delta.items()
            },
        }
        with out_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        print(f"Slice JSON → {out_path}")


if __name__ == "__main__":
    main()
