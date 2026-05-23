"""Post-hoc numerical faithfulness check on compound-task benchmark output.

The Analysis Agent produces a natural-language final_answer that should be
**grounded** in the data its tools returned. We measure faithfulness by
checking how many distinct numbers in the answer can be matched back to a
number that appeared in any tool output during the same turn.

Approach (deterministic, rule-based):

1. From each ``QuestionRunResult.final_answer``, extract distinct numbers
   ≥ 2 digits (filters out small ints like "1", "2" that are usually just
   list counters or trivially derivable).
2. From all ``tool_outputs[*].content`` of that result, extract the same
   way.
3. For each answer-number, mark it MATCHED if any tool-number is within
   a ±1% tolerance (handles rounding) OR matches verbatim.
4. ``faithfulness_score = matched / total`` (per question). Macro average
   per condition.

This is the "Option A" check from the thesis discussion: deterministic,
post-hoc, no LLM-as-judge, runs against the saved JSON in seconds.

Limitations (documented in chapter 5):
- Misses qualitative claims (e.g. "xu hướng tăng", "áp đảo") — those need
  LLM-as-judge for a complete picture.
- Numbers under 10 are excluded; small counts like "10 outliers" still
  pass (≥ 2 digits).
- Percentages: "+57.1%" extracts as 57.1 — matched if 57.1 appears in
  tool output, otherwise unmatched (LLM may have computed it).

Usage::

    uv run python -m scripts.benchmark.faithfulness_check \\
        reports/analysis_bird_financial_ablation.json \\
        --out reports/faithfulness_report.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


# Match: 12, 12.5, 12,345, 12,345.67, 0.22, 8.556. Anchored to word edges so we
# don't match the digits embedded in identifiers like "Q1" or "MINIDEV_2".
_NUMBER_RE = re.compile(r"(?<![A-Za-z\w])-?\d{1,3}(?:[,]\d{3})*(?:\.\d+)?(?![A-Za-z])|(?<![A-Za-z\w])-?\d{2,}(?:\.\d+)?(?![A-Za-z])")
_MIN_DIGITS = 2  # require at least 2 digits to skip noise like "1", "2"
_TOLERANCE = 0.01  # ±1% — handles "8.556" -> "8.56"


# ---------------------------------------------------------------------------
# Number extraction & matching
# ---------------------------------------------------------------------------


def _normalize_number_str(token: str) -> float | None:
    """Strip thousands separators, parse to float. Returns None on bad input."""
    cleaned = token.replace(",", "").replace("_", "")
    try:
        value = float(cleaned)
    except (TypeError, ValueError):
        return None
    return value


def extract_numbers(text: str) -> list[float]:
    """Return distinct numbers ≥ MIN_DIGITS digits in ``text``.

    Distinct after normalization (so "8,556" and "8556" collapse to one).
    """
    if not text:
        return []
    raw_tokens = _NUMBER_RE.findall(text)
    out: list[float] = []
    seen: set[float] = set()
    for tok in raw_tokens:
        # Count digits (ignore separators and decimals) to enforce min-digits
        digit_count = sum(1 for ch in tok if ch.isdigit())
        if digit_count < _MIN_DIGITS:
            continue
        value = _normalize_number_str(tok)
        if value is None:
            continue
        # Round to avoid float precision noise in deduplication
        key = round(value, 4)
        if key in seen:
            continue
        seen.add(key)
        out.append(value)
    return out


def is_match(answer_num: float, tool_nums: list[float], tolerance: float = _TOLERANCE) -> bool:
    """True iff ``answer_num`` matches any tool number verbatim or within ±tolerance.

    Verbatim match handles big counts (e.g. 87400). Tolerance handles
    rounded display (e.g. answer "8.56" vs tool "8.556").
    """
    for tool_num in tool_nums:
        if answer_num == tool_num:
            return True
        # Use absolute difference for small numbers (where 1% may be < float precision),
        # relative difference for big ones.
        if abs(tool_num) >= 1:
            rel_diff = abs(answer_num - tool_num) / abs(tool_num)
            if rel_diff <= tolerance:
                return True
        else:
            if abs(answer_num - tool_num) <= tolerance:
                return True
    return False


# ---------------------------------------------------------------------------
# Per-question + per-condition faithfulness
# ---------------------------------------------------------------------------


@dataclass
class QuestionFaithfulness:
    question_id: int
    question: str
    expected_tool: str
    tool_outputs_present: bool
    answer_numbers: list[float]
    tool_numbers: list[float]
    matched: list[float]
    unmatched: list[float]
    faithfulness_score: float  # nan if no answer numbers


def evaluate_question(result: dict[str, Any]) -> QuestionFaithfulness:
    answer = result.get("final_answer", "") or ""
    tool_outputs = result.get("tool_outputs", []) or []
    tool_text = "\n".join(o.get("content", "") for o in tool_outputs)

    answer_nums = extract_numbers(answer)
    tool_nums = extract_numbers(tool_text)

    matched: list[float] = []
    unmatched: list[float] = []
    for num in answer_nums:
        if is_match(num, tool_nums):
            matched.append(num)
        else:
            unmatched.append(num)

    score = (len(matched) / len(answer_nums)) if answer_nums else float("nan")

    return QuestionFaithfulness(
        question_id=int(result.get("question_id", -1)),
        question=str(result.get("question", "")),
        expected_tool=str(result.get("expected_tool", "")),
        tool_outputs_present=bool(tool_outputs),
        answer_numbers=answer_nums,
        tool_numbers=tool_nums,
        matched=matched,
        unmatched=unmatched,
        faithfulness_score=score,
    )


@dataclass
class ConditionFaithfulness:
    condition: str
    questions: list[QuestionFaithfulness]

    def macro_avg(self) -> float:
        scores = [q.faithfulness_score for q in self.questions if not _isnan(q.faithfulness_score)]
        return mean(scores) if scores else float("nan")

    def total_matched(self) -> int:
        return sum(len(q.matched) for q in self.questions)

    def total_numbers(self) -> int:
        return sum(len(q.answer_numbers) for q in self.questions)

    def micro_avg(self) -> float:
        total = self.total_numbers()
        return (self.total_matched() / total) if total else float("nan")


def _isnan(x: float) -> bool:
    return x != x


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------


def render_markdown(
    *,
    source_json: Path,
    dataset: str,
    n_questions: int,
    conditions: list[ConditionFaithfulness],
) -> str:
    lines: list[str] = []
    lines.append("# Faithfulness Check — Numerical citation analysis")
    lines.append("")
    lines.append(f"**Source**: [{source_json.name}]({source_json.as_posix()})")
    lines.append(f"**Dataset**: `{dataset}` ({n_questions} questions per condition)")
    lines.append("")
    lines.append("**Method (Option A — deterministic post-hoc)**:")
    lines.append("")
    lines.append("1. Extract distinct numbers (≥ 2 digits) from agent's `final_answer`.")
    lines.append("2. Extract numbers from concatenated `tool_outputs[*].content` of the same turn.")
    lines.append("3. Mark each answer-number MATCHED iff any tool-number matches verbatim or within ±1% (handles rounding).")
    lines.append("4. `faithfulness = matched / total` per question; aggregate macro + micro per condition.")
    lines.append("")
    lines.append("> Limitations: misses qualitative claims (\"áp đảo\", \"xu hướng tăng\"). For those, see future LLM-as-judge work.")
    lines.append("")

    # ----- Aggregate table -----
    lines.append("## 1. Faithfulness per condition")
    lines.append("")
    lines.append("| Condition | Macro avg | Micro avg | Matched / Total | Questions with answer numbers |")
    lines.append("|---|---|---|---|---|")
    for cond in conditions:
        macro = cond.macro_avg()
        micro = cond.micro_avg()
        macro_str = f"{macro * 100:.1f}%" if not _isnan(macro) else "n/a"
        micro_str = f"{micro * 100:.1f}%" if not _isnan(micro) else "n/a"
        with_nums = sum(1 for q in cond.questions if q.answer_numbers)
        lines.append(
            f"| `{cond.condition}` | {macro_str} | {micro_str} | "
            f"{cond.total_matched()} / {cond.total_numbers()} | {with_nums} / {len(cond.questions)} |"
        )
    lines.append("")
    lines.append("- **Macro avg**: trung bình faithfulness_score qua các câu (mỗi câu cân bằng).")
    lines.append("- **Micro avg**: tổng matched / tổng numbers across all questions (câu có nhiều số ảnh hưởng nhiều).")

    # ----- Per-question matrix -----
    lines.append("")
    lines.append("## 2. Per-question faithfulness across conditions")
    lines.append("")
    cond_names = [c.condition for c in conditions]
    by_qid: dict[int, dict[str, QuestionFaithfulness]] = {}
    for cond in conditions:
        for q in cond.questions:
            by_qid.setdefault(q.question_id, {})[cond.condition] = q

    header = "| Q | expected | " + " | ".join(cond_names) + " |"
    sep = "|---|---|" + "|".join(["---"] * len(cond_names)) + "|"
    lines.append(header)
    lines.append(sep)
    for qid in sorted(by_qid):
        row = by_qid[qid]
        any_q = next(iter(row.values()))
        cells = []
        for cn in cond_names:
            q = row.get(cn)
            if q is None:
                cells.append("-")
            elif _isnan(q.faithfulness_score):
                cells.append("(no nums)")
            else:
                cells.append(
                    f"{q.faithfulness_score * 100:.0f}% ({len(q.matched)}/{len(q.answer_numbers)})"
                )
        lines.append(f"| {qid} | {any_q.expected_tool} | " + " | ".join(cells) + " |")

    # ----- Unmatched numbers detail -----
    lines.append("")
    lines.append("## 3. Unmatched numbers per question (potential hallucinations)")
    lines.append("")
    lines.append("Showing only questions with at least one unmatched number, grouped by condition.")
    for cond in conditions:
        problematic = [q for q in cond.questions if q.unmatched]
        if not problematic:
            continue
        lines.append("")
        lines.append(f"### Condition `{cond.condition}` — {len(problematic)} câu có số không match")
        lines.append("")
        for q in problematic:
            lines.append(f"- **Q{q.question_id}** (expected `{q.expected_tool}`):")
            unmatched_str = ", ".join(_fmt_num(n) for n in q.unmatched[:10])
            if len(q.unmatched) > 10:
                unmatched_str += ", ..."
            lines.append(f"  - Unmatched ({len(q.unmatched)}): {unmatched_str}")
            lines.append(
                f"  - Matched ({len(q.matched)}/{len(q.answer_numbers)}) "
                f"({q.faithfulness_score * 100:.0f}%)"
            )

    # ----- Footer -----
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "*Sinh tự động bởi `scripts/benchmark/faithfulness_check.py`. "
        "Chạy lại: `uv run python -m scripts.benchmark.faithfulness_check "
        f"{source_json.as_posix()}`*"
    )
    return "\n".join(lines) + "\n"


def _fmt_num(value: float) -> str:
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.4g}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="JSON file produced by manual_test_analysis.py")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output Markdown report path. Default: <source>_faithfulness.md",
    )
    parser.add_argument(
        "--print-summary",
        action="store_true",
        default=True,
        help="Print summary table to stdout (default on).",
    )
    args = parser.parse_args()

    if not args.source.exists():
        raise SystemExit(f"Source JSON not found: {args.source}")

    payload = json.loads(args.source.read_text(encoding="utf-8"))
    dataset = payload.get("dataset", "unknown")
    n_questions = int(payload.get("n_questions", 0))

    conditions: list[ConditionFaithfulness] = []
    for cond in payload.get("conditions", []):
        cond_name = str(cond.get("condition", ""))
        evaluated = [evaluate_question(r) for r in cond.get("results", [])]
        conditions.append(ConditionFaithfulness(condition=cond_name, questions=evaluated))

    if not conditions:
        raise SystemExit("No conditions found in source JSON.")

    if args.print_summary:
        print()
        print(f"=== Faithfulness — dataset={dataset}, n={n_questions} ===")
        print(f"{'condition':>22}  {'macro':>8}  {'micro':>8}  matched/total")
        for cond in conditions:
            macro = cond.macro_avg()
            micro = cond.micro_avg()
            macro_str = f"{macro * 100:.1f}%" if not _isnan(macro) else "n/a"
            micro_str = f"{micro * 100:.1f}%" if not _isnan(micro) else "n/a"
            print(
                f"{cond.condition:>22}  {macro_str:>8}  {micro_str:>8}  "
                f"{cond.total_matched()}/{cond.total_numbers()}"
            )

    out_path = args.out or args.source.with_name(args.source.stem + "_faithfulness.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        render_markdown(
            source_json=args.source,
            dataset=dataset,
            n_questions=n_questions,
            conditions=conditions,
        ),
        encoding="utf-8",
    )
    print(f"\nReport written to {out_path}")


if __name__ == "__main__":
    main()
