from __future__ import annotations

import re
from pathlib import Path

from scripts.benchmark.evaluate import BenchmarkSummary, aggregate, get_comparison_label

DEFAULT_COMPARISON_PATH = Path("scripts/benchmark/COMPARISON.md")


def build_quantitative_section(summary: BenchmarkSummary, *, source_name: str) -> str:
    rows = [
        "| Phương pháp | EX acc. | Errors | Latency avg (ms) | Latency p95 (ms) | In tok avg | Out tok avg | Tool calls avg |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for system_name in summary.system_order:
        stats = summary.system_stats[system_name]
        rows.append(
            "| "
            + " | ".join(
                [
                    get_comparison_label(system_name),
                    f"{stats.ex_accuracy * 100:.1f}%",
                    str(stats.errors),
                    stats.avg_latency_ms(),
                    stats.p95_latency_ms(),
                    stats.avg_input_tokens(),
                    stats.avg_output_tokens(),
                    stats.avg_tool_calls(),
                ]
            )
            + " |"
        )

    table = "\n".join(rows)
    return (
        "## 2. So sánh kết quả benchmark (quantitative)\n\n"
        f"Số liệu được cập nhật tự động từ `{source_name}`.\n\n"
        f"{table}\n\n"
        "**Ghi chú cột**\n\n"
        "- **EX acc.**: Execution Accuracy — khớp kết quả thực thi (order-insensitive trừ khi gold có `ORDER BY`).\n"
        "- **Errors**: số câu SQL chạy ra lỗi.\n"
        "- **Latency**: thời gian end-to-end một câu hỏi.\n"
        "- **In/Out tok avg**: token input/output trung bình mỗi câu.\n"
        "- **Tool calls avg**: số lần gọi tool trung bình.\n\n"
    )


def update_comparison_report(
    result_path: Path,
    *,
    comparison_path: Path = DEFAULT_COMPARISON_PATH,
) -> None:
    update_comparison_report_from_paths(
        [result_path],
        source_name=result_path.name,
        comparison_path=comparison_path,
    )


def update_comparison_report_from_paths(
    result_paths: list[Path],
    *,
    source_name: str,
    comparison_path: Path = DEFAULT_COMPARISON_PATH,
) -> None:
    summary = aggregate(result_paths)
    update_comparison_report_from_summary(
        summary,
        source_name=source_name,
        comparison_path=comparison_path,
    )


def update_comparison_report_from_summary(
    summary: BenchmarkSummary,
    *,
    source_name: str,
    comparison_path: Path = DEFAULT_COMPARISON_PATH,
) -> None:
    if summary.total == 0:
        return

    content = comparison_path.read_text(encoding="utf-8")
    replacement = build_quantitative_section(summary, source_name=source_name)
    pattern = r"(?ms)^## 2\..*?(?=^## 3\.)"
    updated, n_subs = re.subn(pattern, replacement, content, count=1)
    if n_subs == 0:
        # Template doesn't have a "## 2. ... ## 3." anchor — fall back to
        # appending the table at the end so a stale or restructured
        # COMPARISON.md still gets the latest numbers instead of silently
        # being skipped.
        if not content.endswith("\n"):
            content += "\n"
        updated = content + "\n" + replacement
    comparison_path.write_text(updated, encoding="utf-8")
