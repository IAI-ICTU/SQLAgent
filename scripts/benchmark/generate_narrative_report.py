"""Auto-generate a narrative thesis-style report from aggregated benchmark JSON.

Reads:
- ``reports/{kind}_aggregated.json`` (current run, just produced)
- ``reports/{kind}_aggregated_prev.json`` (previous run, optional — for diff section)

Outputs:
- ``reports/{kind}_report_{timestamp}.md`` (timestamped, kept as history)
- ``reports/{kind}_report_latest.md`` (always-latest, symlink-style overwrite)

Sections:
1. Executive summary (auto-generated from numbers)
2. Headline metrics table (mean ± std)
3. Δ vs baseline condition (delta of means)
4. Most flaky questions (X/N consistency analysis)
5. Best / worst per-question case studies
6. Cost analysis paragraph
7. Δ vs previous run (if prev exists)
8. Limitations (auto from sample size, n_runs)

Usage::

    uv run python -m scripts.benchmark.generate_narrative_report --kind compound
    uv run python -m scripts.benchmark.generate_narrative_report --kind planner
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


ROOT = Path(__file__).resolve().parent.parent.parent
REPORTS = ROOT / "reports"


def load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


def fmt_metric(key: str, mean: float, std: float = 0.0) -> str:
    if "rate" in key or "accuracy" in key or "usage" in key:
        return f"**{mean * 100:.1f}%** ± {std * 100:.1f}pp"
    if key.endswith("cost_usd"):
        return f"**${mean:.4f}** ± ${std:.4f}"
    if "1k" in key:
        return f"**${mean:.2f}** ± ${std:.2f}"
    if "tokens" in key:
        return f"**{mean:.0f}** ± {std:.0f}"
    if "elapsed" in key or "latency" in key:
        return f"**{mean:.2f}s** ± {std:.2f}s"
    return f"**{mean:.4f}** ± {std:.4f}"


def fmt_delta(key: str, delta: float) -> str:
    sign = "+" if delta >= 0 else ""
    if "rate" in key or "accuracy" in key or "usage" in key:
        return f"{sign}{delta * 100:.1f}pp"
    if "1k" in key:
        return f"{sign}${delta:.2f}"
    if "cost" in key:
        return f"{sign}${delta:.4f}"
    if "tokens" in key:
        return f"{sign}{delta:.0f}"
    if "elapsed" in key or "latency" in key:
        return f"{sign}{delta:.2f}s"
    return f"{sign}{delta:.4f}"


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------


def primary_metric_key(kind: str) -> str:
    if kind == "compound":
        return "routing_accuracy"
    if kind == "retry":
        return "recovery_rate"
    return "final_answer_rate"  # planner + fallback


def build_summary(kind: str, agg: dict) -> str:
    conditions = agg.get("conditions", [])
    if not conditions:
        return "_(no conditions)_"
    primary = primary_metric_key(kind)
    # Best condition by primary metric
    scored = []
    for c in conditions:
        m = c["metrics_agg"].get(primary)
        if not m:
            continue
        scored.append((c["condition"], m["mean"], m["std"], c))
    if not scored:
        return "_(no primary metric)_"
    scored.sort(key=lambda x: -x[1])
    best_name, best_mean, best_std, best_cond = scored[0]
    baseline = conditions[0]
    baseline_m = baseline["metrics_agg"].get(primary)
    if not baseline_m or baseline["condition"] == best_name:
        delta_str = ""
    else:
        delta = (best_mean - baseline_m["mean"]) * 100
        combined_std = ((best_std ** 2 + baseline_m["std"] ** 2) ** 0.5) * 100
        if abs(delta) > 2 * combined_std and combined_std > 0:
            verdict = "**decisively significant**"
        elif abs(delta) > combined_std and combined_std > 0:
            verdict = "*suggestive (delta > 1σ, but not 2σ)*"
        else:
            verdict = "*not significant (overlap with baseline)*"
        delta_str = f", **{'+' if delta>=0 else ''}{delta:.1f}pp** vs baseline `{baseline['condition']}` ({verdict})"

    cost_m = best_cond["metrics_agg"].get("cost_per_1k_queries_usd", {})
    cost_str = f", cost **${cost_m.get('mean', 0):.2f}/1k** ± ${cost_m.get('std', 0):.2f}" if cost_m else ""

    lat_m = best_cond["metrics_agg"].get("avg_elapsed_seconds", {})
    lat_str = f", latency {lat_m.get('mean', 0):.2f}s" if lat_m else ""

    return (
        f"**Headline (n={agg.get('n_runs')} runs × {agg.get('n_questions')} questions, dataset `{agg.get('dataset')}`)**: "
        f"`{best_name}` đạt {primary} {best_mean*100:.1f}% ± {best_std*100:.1f}pp{delta_str}{cost_str}{lat_str}."
    )


def build_metrics_table(agg: dict) -> str:
    conditions = agg.get("conditions", [])
    if not conditions:
        return ""
    metric_keys: list[str] = []
    for c in conditions:
        for k in c["metrics_agg"].keys():
            if k not in metric_keys:
                metric_keys.append(k)
    lines = ["| metric | " + " | ".join(c["condition"] for c in conditions) + " |"]
    lines.append("|" + "---|" * (len(conditions) + 1))
    for k in metric_keys:
        row = [k]
        for c in conditions:
            m = c["metrics_agg"].get(k)
            row.append(fmt_metric(k, m["mean"], m["std"]) if m else "—")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def build_delta_table(agg: dict) -> str:
    conditions = agg.get("conditions", [])
    if len(conditions) < 2:
        return "_(only 1 condition — no delta to compute)_"
    baseline = conditions[0]
    metric_keys: list[str] = []
    for c in conditions:
        for k in c["metrics_agg"].keys():
            if k not in metric_keys:
                metric_keys.append(k)
    lines = [f"_Baseline: `{baseline['condition']}`_", ""]
    lines.append("| metric | " + " | ".join(c["condition"] for c in conditions[1:]) + " |")
    lines.append("|" + "---|" * len(conditions))
    for k in metric_keys:
        bm = baseline["metrics_agg"].get(k)
        if not bm:
            continue
        row = [k]
        for c in conditions[1:]:
            om = c["metrics_agg"].get(k)
            if not om:
                row.append("—")
            else:
                row.append(fmt_delta(k, om["mean"] - bm["mean"]))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def build_flaky_section(agg: dict) -> str:
    """Per-condition flaky questions (correct in some runs, not others)."""
    out: list[str] = []
    n_runs = agg.get("n_runs", 0)
    for c in agg.get("conditions", []):
        flaky: list[tuple[int, str, int]] = []
        for q in c.get("per_question", []):
            # Find any bool field with consistency check
            for fld in ("routing_correct", "plan_matches_expected_count", "plan_matches_expected_agent_mix"):
                cnt = q.get(f"{fld}_count")
                n = q.get(f"{fld}_n_runs")
                if cnt is None or n is None or n < 2:
                    continue
                if 0 < cnt < n:
                    flaky.append((q["question_id"], (q.get("question") or "")[:80], cnt))
                    break
        if not flaky:
            out.append(f"### `{c['condition']}`\n\n_(consistent — no flaky questions across {n_runs} runs)_")
            continue
        out.append(f"### `{c['condition']}` — {len(flaky)} flaky question(s)\n")
        out.append("| qid | hits/N | question |")
        out.append("|---|---|---|")
        for qid, qtext, hits in flaky[:10]:
            out.append(f"| Q{qid} | {hits}/{n_runs} 🟡 | {qtext}… |")
    return "\n".join(out)


def build_case_studies(agg: dict, kind: str) -> str:
    """Best/worst-case question across conditions."""
    out: list[str] = []
    # For each question, compute "consistency score" per condition
    # Best = all-pass on best condition, all-fail on baseline (huge delta)
    # Worst = all-fail across all conditions (systematic weakness)
    conditions = agg.get("conditions", [])
    if not conditions:
        return "_(no data)_"

    # Get question text from first condition's per_question
    q_text_map = {q["question_id"]: q.get("question", "") for q in conditions[0].get("per_question", [])}

    n_runs = agg.get("n_runs", 1)

    # Determine bool field name based on kind
    if kind == "compound":
        field = "routing_correct"
    elif kind == "retry":
        field = "recovered"
    else:
        field = "plan_matches_expected_count"

    # Question stats: per qid, list of (condition, hits, n_runs)
    qid_stats: dict[int, list[tuple[str, int, int]]] = {}
    for c in conditions:
        for q in c.get("per_question", []):
            qid = q.get("question_id")
            cnt = q.get(f"{field}_count")
            n = q.get(f"{field}_n_runs")
            if cnt is None or n is None:
                continue
            qid_stats.setdefault(qid, []).append((c["condition"], cnt, n))

    # Best lift = max(hits across conditions) - min(hits across conditions)
    lifts = []
    for qid, stats in qid_stats.items():
        if not stats:
            continue
        hit_counts = [s[1] for s in stats]
        lift = max(hit_counts) - min(hit_counts)
        all_fail = all(c == 0 for c in hit_counts)
        lifts.append((qid, lift, all_fail, stats))

    # Best-lift question
    biggest = sorted(lifts, key=lambda x: -x[1])
    if biggest and biggest[0][1] > 0:
        qid, lift, _, stats = biggest[0]
        out.append("### 🏆 Câu hỏi với lift lớn nhất (chỗ benchmark cải thiện nhiều nhất)\n")
        out.append(f"**Q{qid}**: {q_text_map.get(qid, '')[:200]}\n")
        for cname, hits, n in stats:
            marker = "🟢" if hits == n else ("🔴" if hits == 0 else "🟡")
            out.append(f"- `{cname}`: {hits}/{n} {marker}")
        out.append("")

    # All-fail questions
    all_fails = [q for q in lifts if q[2]]
    if all_fails:
        out.append(f"### 🔴 Câu hỏi systematic weakness (TẤT CẢ conditions fail)\n")
        out.append(f"_{len(all_fails)} câu fail ở mọi condition × mọi run — chỉ ra limitation chung của benchmark setup:_\n")
        for qid, _, _, _ in all_fails[:5]:
            out.append(f"- **Q{qid}**: {q_text_map.get(qid, '')[:150]}")
        out.append("")

    return "\n".join(out) if out else "_(no notable cases)_"


def build_cost_analysis(agg: dict) -> str:
    conditions = agg.get("conditions", [])
    if not conditions:
        return ""
    rows = []
    for c in conditions:
        cost = c["metrics_agg"].get("cost_per_1k_queries_usd", {})
        primary = (
            c["metrics_agg"].get("routing_accuracy")
            or c["metrics_agg"].get("recovery_rate")
            or c["metrics_agg"].get("final_answer_rate")
        )
        if cost and primary:
            rows.append((c["condition"], cost["mean"], primary["mean"]))
    if not rows:
        return ""
    rows.sort(key=lambda x: x[1])  # by cost asc
    cheapest = rows[0]
    most_acc = max(rows, key=lambda x: x[2])
    text = (
        f"- 💰 **Rẻ nhất**: `{cheapest[0]}` — ${cheapest[1]:.2f}/1k queries\n"
        f"- 🎯 **Accuracy cao nhất**: `{most_acc[0]}` — {most_acc[2]*100:.1f}% với cost ${most_acc[1]:.2f}/1k\n"
    )
    if cheapest[0] != most_acc[0]:
        cost_premium = (most_acc[1] / cheapest[1] - 1) * 100
        acc_gain = (most_acc[2] - cheapest[2]) * 100
        text += f"- ⚖️ **Trade-off**: chọn accuracy cao nhất phải trả thêm **{cost_premium:.0f}%** cost cho **{acc_gain:+.1f}pp** accuracy gain.\n"
    else:
        text += "- ⚖️ **Pareto win**: condition rẻ nhất CŨNG là accuracy cao nhất.\n"
    return text


def build_diff_section(agg: dict, prev: dict | None) -> str:
    if not prev:
        return "_(không có lần benchmark trước để so sánh)_"
    out: list[str] = []
    prev_conds = {c["condition"]: c for c in prev.get("conditions", [])}
    cur_conds = {c["condition"]: c for c in agg.get("conditions", [])}

    out.append(f"_So với run trước ({prev.get('n_runs')} runs vs hiện tại {agg.get('n_runs')} runs)._\n")
    common = [c for c in cur_conds if c in prev_conds]
    if not common:
        return "_(không có condition chung giữa 2 lần)_"
    metric_keys = ["routing_accuracy", "final_answer_rate", "cost_per_1k_queries_usd", "avg_elapsed_seconds"]
    out.append("| condition | metric | trước | sau | Δ |")
    out.append("|---|---|---|---|---|")
    for cname in common:
        for k in metric_keys:
            pm = prev_conds[cname]["metrics_agg"].get(k)
            cm = cur_conds[cname]["metrics_agg"].get(k)
            if not pm or not cm:
                continue
            delta = cm["mean"] - pm["mean"]
            arrow = "⬆️" if delta > 0.005 else ("⬇️" if delta < -0.005 else "→")
            out.append(
                f"| `{cname}` | {k} | "
                f"{fmt_metric(k, pm['mean'], pm['std']).replace('**','')} | "
                f"{fmt_metric(k, cm['mean'], cm['std']).replace('**','')} | "
                f"{arrow} {fmt_delta(k, delta)} |"
            )
    return "\n".join(out)


def build_limitations(agg: dict) -> str:
    n_runs = agg.get("n_runs", 0)
    n_q = agg.get("n_questions", 0)
    notes = []
    if n_runs < 3:
        notes.append(f"- **Sample size**: chỉ n={n_runs} run. Khuyến nghị ≥ 3 cho mean ± std defendable. Variance có thể bị under-estimate.")
    if n_q < 20:
        notes.append(f"- **Question count**: n_q={n_q} nhỏ. Per-condition delta < 10pp cần thận trọng khi claim significance.")
    notes.append(f"- **Variance threshold**: delta < combined std → không reject null hypothesis. Áp dụng cho mọi sub-pp claim.")
    notes.append(f"- **No final-answer correctness ground truth** (chỉ đo tool routing / plan structure).")
    notes.append(f"- **Cost ước lượng** dựa trên `src/services/pricing.py` table (gpt-5.4-mini-2026-03-17).")
    return "\n".join(notes)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def render(kind: str, agg: dict, prev: dict | None) -> str:
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    lines: list[str] = []
    lines.append(f"# 📊 Benchmark report — `{kind}`\n")
    lines.append(f"_Generated: {ts}_\n")
    lines.append("## 1. Executive Summary\n")
    lines.append(build_summary(kind, agg) + "\n")
    lines.append("## 2. Metrics (mean ± std)\n")
    lines.append(build_metrics_table(agg) + "\n")
    lines.append("## 3. Δ vs baseline condition\n")
    lines.append(build_delta_table(agg) + "\n")
    lines.append("## 4. Flaky questions (consistency analysis)\n")
    lines.append(build_flaky_section(agg) + "\n")
    lines.append("## 5. Per-question case studies\n")
    lines.append(build_case_studies(agg, kind) + "\n")
    lines.append("## 6. Cost analysis\n")
    lines.append(build_cost_analysis(agg) + "\n")
    lines.append("## 7. Δ vs previous benchmark run\n")
    lines.append(build_diff_section(agg, prev) + "\n")
    lines.append("## 8. Limitations\n")
    lines.append(build_limitations(agg) + "\n")
    lines.append("---\n_Auto-generated by `scripts/benchmark/generate_narrative_report.py`. Source: `reports/" + kind + "_aggregated.json`._\n")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", choices=["compound", "planner", "retry"], required=True)
    p.add_argument("--agg-path", default=None,
                   help="Path to aggregated JSON. Default: reports/{kind}_aggregated.json")
    p.add_argument("--prev-path", default=None,
                   help="Path to previous aggregated JSON for diff. Default: reports/{kind}_aggregated_prev.json")
    p.add_argument("--out-dir", default="reports",
                   help="Where to write the report. Default: reports/")
    args = p.parse_args()

    agg_path = Path(args.agg_path) if args.agg_path else REPORTS / f"{args.kind}_aggregated.json"
    prev_path = Path(args.prev_path) if args.prev_path else REPORTS / f"{args.kind}_aggregated_prev.json"
    agg = load(agg_path)
    if not agg:
        raise SystemExit(f"Aggregated JSON not found: {agg_path}")
    prev = load(prev_path)

    md = render(args.kind, agg, prev)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts_tag = time.strftime("%Y%m%d_%H%M%S")
    ts_path = out_dir / f"{args.kind}_report_{ts_tag}.md"
    latest_path = out_dir / f"{args.kind}_report_latest.md"
    ts_path.write_text(md, encoding="utf-8")
    latest_path.write_text(md, encoding="utf-8")
    print(f"Narrative report → {ts_path}")
    print(f"Latest copy     → {latest_path}")


if __name__ == "__main__":
    main()
