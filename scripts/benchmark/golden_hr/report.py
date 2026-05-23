"""Render a markdown report from a golden_hr JSONL results file.

Sections:
1. Aggregate metrics
2. Per-question matrix (routing / SQL exec / execution match / faithfulness)
3. Failure cases — each failure annotated with the most likely cause
4. Cost & latency breakdown

Usage::

    uv run python -m scripts.benchmark.golden_hr.report benchmark_results/golden_hr_<ts>.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _load_results(jsonl_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _pct(v: float | None) -> str:
    return f"{v * 100:.1f}%" if v is not None else "n/a"


def _aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results)
    if n == 0:
        return {"n_questions": 0}
    strict = [r for r in results if r.get("strict_execution", True)]
    strict_n = len(strict)
    faith_scores = [
        r["faithfulness_score"] for r in results if r.get("faithfulness_score") is not None
    ]
    return {
        "n_questions": n,
        "routing_accuracy": sum(1 for r in results if r.get("routing_correct")) / n,
        "schema_use_rate": sum(1 for r in results if r.get("schema_use_called")) / n,
        "sql_execution_success_rate": sum(1 for r in results if r.get("sql_execution_success")) / n,
        "execution_accuracy_strict": (
            sum(1 for r in strict if r.get("execution_match")) / strict_n if strict_n else None
        ),
        "execution_accuracy_strict_label": (
            f"{sum(1 for r in strict if r.get('execution_match'))}/{strict_n}"
            if strict_n
            else "0/0"
        ),
        "execution_accuracy_lenient": (
            sum(1 for r in strict if r.get("result_rowset_match")) / strict_n if strict_n else None
        ),
        "execution_accuracy_lenient_label": (
            f"{sum(1 for r in strict if r.get('result_rowset_match'))}/{strict_n}"
            if strict_n
            else "0/0"
        ),
        "hallucination_rate": sum(1 for r in results if r.get("has_hallucination")) / n,
        "clarification_rate": sum(1 for r in results if r.get("clarification_asked")) / n,
        "final_answer_presence_rate": sum(1 for r in results if r.get("final_answer_present")) / n,
        "faithfulness_macro": (
            sum(faith_scores) / len(faith_scores) if faith_scores else None
        ),
        "n_with_answer_numbers": len(faith_scores),
        "avg_latency_seconds": sum(float(r.get("latency_seconds", 0) or 0) for r in results) / n,
        "total_cost_usd": round(sum(float(r.get("cost_usd", 0) or 0) for r in results), 4),
        "total_input_tokens": sum(int(r.get("input_tokens", 0) or 0) for r in results),
        "total_output_tokens": sum(int(r.get("output_tokens", 0) or 0) for r in results),
    }


def _classify_failure(r: dict[str, Any]) -> list[str]:
    """Return a list of issue tags for the question. Empty means perfect pass."""
    issues: list[str] = []
    if not r.get("routing_correct"):
        issues.append(
            f"routing_wrong(expected={r['expected_intent']},actual={r['actual_intent']})"
        )
    if r.get("agent_error"):
        issues.append(f"agent_crash({r['agent_error'][:60]})")
    elif not r.get("predicted_sql"):
        issues.append("no_sql_produced")
    else:
        if not r.get("sql_execution_success"):
            err = (r.get("execution_error") or "")[:60]
            issues.append(f"sql_runtime_error({err})")
        if r.get("has_hallucination"):
            issues.append(f"hallucinated_tables({','.join(r.get('hallucinated_tables', []))})")
        if r.get("strict_execution", True) and not r.get("execution_match"):
            if r.get("sql_execution_success"):
                pred_n = len(r.get("predicted_rows") or [])
                gold_n = len(r.get("gold_rows") or [])
                if r.get("result_rowset_match"):
                    issues.append(
                        f"column_order_diff(rows={pred_n}, data matches but column position differs)"
                    )
                else:
                    issues.append(f"result_mismatch(pred_rows={pred_n} gold_rows={gold_n})")
    if not r.get("schema_use_called"):
        issues.append("no_get_schema_call")
    if r.get("final_answer_present"):
        score = r.get("faithfulness_score")
        if score is not None and score < 1.0:
            unmatched = r.get("unmatched_numbers") or []
            preview = ", ".join(str(n) for n in unmatched[:3])
            issues.append(f"faithfulness<1.0(unmatched={preview})")
    if r.get("clarification_asked"):
        issues.append("asked_for_clarification")
    return issues


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------


def render(results: list[dict[str, Any]], *, source: Path, meta: dict[str, Any]) -> str:
    agg = _aggregate(results)
    lines: list[str] = []

    lines.append(f"# Golden-HR Benchmark Report")
    lines.append("")
    lines.append(f"- **Source**: `{source.name}`")
    lines.append(f"- **Model**: `{meta.get('model_name', 'unknown')}`")
    lines.append(f"- **Database**: `{meta.get('database', '?')}` (schema `{meta.get('schema_name', 'public')}`)")
    lines.append(f"- **N questions run**: {agg['n_questions']} / {meta.get('n_questions_total', '?')}")
    lines.append("")

    # ---------- Aggregate ----------
    lines.append("## 1. Aggregate metrics")
    lines.append("")
    lines.append("| Metric | Value | Notes |")
    lines.append("|---|---|---|")
    lines.append(
        f"| **routing_accuracy** | {_pct(agg['routing_accuracy'])} | "
        f"% câu được orchestrator route đúng intent (sql/analysis) |"
    )
    lines.append(
        f"| **schema_use_rate** | {_pct(agg['schema_use_rate'])} | "
        f"% câu agent gọi `get_schema` trước khi sinh SQL |"
    )
    lines.append(
        f"| **sql_execution_success** | {_pct(agg['sql_execution_success_rate'])} | "
        f"% câu SQL chạy không lỗi runtime |"
    )
    lines.append(
        f"| **execution_accuracy (strict)** | {_pct(agg['execution_accuracy_strict'])} "
        f"({agg['execution_accuracy_strict_label']}) | "
        f"result khớp positional (column order + values), chuẩn BIRD/Spider |"
    )
    lines.append(
        f"| **execution_accuracy (lenient)** | {_pct(agg['execution_accuracy_lenient'])} "
        f"({agg['execution_accuracy_lenient_label']}) | "
        f"row data khớp, bỏ qua column order/name — \"kết quả bảng đúng\" theo framework |"
    )
    lines.append(
        f"| **hallucination_rate** | {_pct(agg['hallucination_rate'])} | "
        f"% câu SQL tham chiếu bảng không tồn tại |"
    )
    lines.append(
        f"| **final_answer_presence** | {_pct(agg['final_answer_presence_rate'])} | "
        f"% câu agent có trả final answer |"
    )
    lines.append(
        f"| **faithfulness (macro)** | {_pct(agg['faithfulness_macro'])} | "
        f"trung bình {agg['n_with_answer_numbers']}/{agg['n_questions']} câu có số trong answer |"
    )
    lines.append(
        f"| **clarification_rate** | {_pct(agg['clarification_rate'])} | "
        f"% câu agent hỏi lại thay vì trả lời |"
    )
    lines.append(
        f"| avg_latency (s) | {agg['avg_latency_seconds']:.2f} | giây/câu |"
    )
    lines.append(
        f"| total_cost (USD) | ${agg['total_cost_usd']:.4f} | "
        f"{agg['total_input_tokens']:,} in / {agg['total_output_tokens']:,} out tokens |"
    )
    lines.append("")

    lines.append("### Cách đọc một câu được coi là \"đúng\"")
    lines.append("")
    lines.append(
        "Một câu trả lời chỉ tính là đúng khi thỏa **tất cả** điều kiện:"
    )
    lines.append("")
    lines.append(
        "1. `routing_correct` — orchestrator route đúng agent.\n"
        "2. `sql_execution_success` — SQL chạy không lỗi.\n"
        "3. `execution_match` — result set khớp gold (cho câu strict).\n"
        "4. `faithfulness ≥ 1.0` — mọi số trong final answer đều có gốc trong tool output.\n"
        "5. Không có `hallucinated_tables`."
    )
    lines.append("")

    # ---------- Per-question matrix ----------
    lines.append("## 2. Per-question matrix")
    lines.append("")
    lines.append(
        "| ID | Difficulty | Expected | Actual | route | schema | sql_exec | exec_strict | exec_lenient | faith | hall | issues |"
    )
    lines.append(
        "|---|---|---|---|---|---|---|---|---|---|---|---|"
    )
    for r in results:
        score = r.get("faithfulness_score")
        faith = f"{score * 100:.0f}%" if score is not None else "—"
        strict_tag = (
            "✔" if r.get("execution_match")
            else ("✗" if r.get("strict_execution", True) else "n/a")
        )
        lenient_tag = (
            "✔" if r.get("result_rowset_match")
            else ("✗" if r.get("strict_execution", True) else "n/a")
        )
        issues = _classify_failure(r)
        issues_str = "; ".join(issues) if issues else "—"
        lines.append(
            f"| {r['question_id']} | {r.get('difficulty', '')} | "
            f"`{r['expected_intent']}` | `{r['actual_intent']}` | "
            f"{'✔' if r.get('routing_correct') else '✗'} | "
            f"{'✔' if r.get('schema_use_called') else '✗'} | "
            f"{'✔' if r.get('sql_execution_success') else '✗'} | "
            f"{strict_tag} | "
            f"{lenient_tag} | "
            f"{faith} | "
            f"{'⚠' if r.get('has_hallucination') else '—'} | "
            f"{issues_str} |"
        )
    lines.append("")

    # ---------- Failure detail ----------
    failures = [r for r in results if _classify_failure(r)]
    lines.append(f"## 3. Failure & issue details ({len(failures)} câu có vấn đề)")
    lines.append("")
    if not failures:
        lines.append("_Không có câu nào fail. Hệ thống vượt qua toàn bộ benchmark._")
    else:
        for r in failures:
            issues = _classify_failure(r)
            lines.append(f"### Q{r['question_id']} — `{r.get('difficulty', '')}` — {r.get('category', '')}")
            lines.append("")
            lines.append(f"**Câu hỏi**: {r['question']}")
            lines.append("")
            lines.append(f"**Vấn đề**: {'; '.join(issues)}")
            lines.append("")
            lines.append(f"- Expected intent: `{r['expected_intent']}` → Actual: `{r['actual_intent']}` (confidence={r.get('routing_confidence', 0):.2f}, method={r.get('routing_method', '?')})")
            lines.append(f"- Tools called: {r.get('tools_called') or '[]'}")
            if r.get("predicted_sql"):
                lines.append("- **Predicted SQL**:")
                lines.append(f"  ```sql\n  {r['predicted_sql']}\n  ```")
            else:
                lines.append("- **Predicted SQL**: _(none)_")
            lines.append("- **Gold SQL**:")
            lines.append(f"  ```sql\n  {r['gold_sql']}\n  ```")
            if r.get("execution_error"):
                lines.append(f"- Execution error: `{r['execution_error']}`")
            if r.get("hallucinated_tables"):
                lines.append(f"- Hallucinated tables: `{r['hallucinated_tables']}`")
            if r.get("unmatched_numbers"):
                lines.append(f"- Unmatched numbers in answer: `{r['unmatched_numbers']}`")
            if r.get("final_answer"):
                ans = r["final_answer"]
                if len(ans) > 600:
                    ans = ans[:600] + "..."
                lines.append("- **Final answer**:")
                lines.append("")
                lines.append("  > " + ans.replace("\n", "\n  > "))
            lines.append("")

    # ---------- Cost & latency breakdown ----------
    lines.append("## 4. Cost & latency per question")
    lines.append("")
    lines.append("| ID | latency (s) | input_tok | output_tok | cost (USD) |")
    lines.append("|---|---|---|---|---|")
    for r in results:
        lines.append(
            f"| {r['question_id']} | {float(r.get('latency_seconds', 0)):.2f} | "
            f"{int(r.get('input_tokens', 0)):,} | {int(r.get('output_tokens', 0)):,} | "
            f"${float(r.get('cost_usd', 0)):.4f} |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "_Generated by `scripts/benchmark/golden_hr/report.py`. "
        f"Source: `{source.name}`._"
    )

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="JSONL output from run.py")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Markdown output path. Default <source_stem>.md under reports/",
    )
    args = parser.parse_args()

    if not args.source.exists():
        print(f"Source JSONL not found: {args.source}")
        return 1

    meta_path = args.source.with_suffix(".meta.json")
    meta: dict[str, Any] = {}
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    results = _load_results(args.source)
    md = render(results, source=args.source, meta=meta)

    out_path = args.out or Path("reports") / f"{args.source.stem}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    print(f"Report written: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
