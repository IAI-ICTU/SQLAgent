"""Error analysis for benchmark JSONL results.

Loads one or more JSONL result files produced by ``scripts.benchmark.run`` and
emits a markdown report with:

- Per-system accuracy (sanity check vs the original summary).
- "Retry recoveries": questions where ``sql_agent_starter`` was wrong but
  ``sql_agent_with_retry`` was right — these quantify the marginal value of
  the L3 outer self-correction loop.
- "Retry losses": questions where starter was right but retry was wrong —
  these expose places where the retry reminder confused a previously correct
  answer.
- Heuristic error bucketing for failed predictions.

Usage::

    # Analyze a single dataset
    python -m scripts.benchmark.error_analysis benchmark_results/experiments/.../runs/bird_financial_*.jsonl

    # Multiple files, write to file
    python -m scripts.benchmark.error_analysis \\
        benchmark_results/experiments/<run>/runs/*.jsonl \\
        --out reports/bird_error_analysis.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


# ---------------------------------------------------------------------------
# Heuristic error classifier
# ---------------------------------------------------------------------------


def classify_error(
    *,
    execution_error: str | None,
    predicted_sql: str,
    gold_sql: str,
    pred_rows: list,
    gold_rows: list,
) -> str:
    """Heuristically bucket why a predicted SQL didn't match gold.

    These categories are the ones used in the thesis error-analysis section.
    Heuristics are intentionally conservative — when uncertain we return
    ``other`` rather than guess.
    """
    if not predicted_sql:
        return "no_sql"

    err = (execution_error or "").lower()
    if err:
        if "column" in err and ("does not exist" in err or "not exist" in err):
            return "schema_linking"  # hallucinated/wrong column
        if "relation" in err and "does not exist" in err:
            return "table_hallucination"
        if "guardrail blocked" in err:
            return "blocked"
        if "syntax error" in err:
            return "syntax_error"
        if "operator does not exist" in err or "type" in err:
            return "type_mismatch"
        if "ambiguous" in err:
            return "ambiguous_column"
        return "execution_error_other"

    # SQL ran but result didn't match gold — semantic error.
    pred_set = {tuple(r) for r in pred_rows}
    gold_set = {tuple(r) for r in gold_rows}

    if not pred_rows and gold_rows:
        return "empty_result"
    if pred_rows and not gold_rows:
        return "extra_rows_vs_empty_gold"

    # Compare aggregation/join counts as a rough heuristic.
    pred_lc = predicted_sql.lower()
    gold_lc = gold_sql.lower()
    pred_has_group = "group by" in pred_lc
    gold_has_group = "group by" in gold_lc
    if pred_has_group != gold_has_group:
        return "aggregation_mismatch"

    pred_joins = len(re.findall(r"\bjoin\b", pred_lc))
    gold_joins = len(re.findall(r"\bjoin\b", gold_lc))
    if pred_joins != gold_joins:
        return "join_mismatch"

    # If shape matches but values differ, often case sensitivity or value
    # filter difference.
    if len(pred_set & gold_set) > 0 and pred_set != gold_set:
        return "partial_overlap"

    return "semantic_other"


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


@dataclass
class SystemTally:
    name: str
    total: int = 0
    correct: int = 0
    error_counts: Counter = field(default_factory=Counter)


@dataclass
class CrossSystemRecord:
    """Per-question summary used to mine retry recoveries / losses."""

    db_id: str
    question_id: int | str | None
    question: str
    gold_sql: str
    difficulty: str | None
    by_system: dict[str, dict]  # system_name -> {match, predicted_sql, error_bucket}


def iter_records(paths: Iterable[Path]) -> Iterable[dict]:
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                yield json.loads(line)


def analyze(paths: list[Path]) -> tuple[dict[str, SystemTally], list[CrossSystemRecord]]:
    tallies: dict[str, SystemTally] = {}
    cross: list[CrossSystemRecord] = []

    for record in iter_records(paths):
        if record.get("gold_error"):
            # Skip broken gold so error categorization isn't polluted.
            continue
        per_system: dict[str, dict] = {}
        for sysname, outcome in record["systems"].items():
            tally = tallies.setdefault(sysname, SystemTally(name=sysname))
            tally.total += 1
            matched = bool(outcome.get("execution_match"))
            if matched:
                tally.correct += 1
                bucket = "correct"
            else:
                bucket = classify_error(
                    execution_error=outcome.get("execution_error"),
                    predicted_sql=outcome.get("predicted_sql", ""),
                    gold_sql=record["gold_sql"],
                    pred_rows=outcome.get("predicted_rows", []),
                    gold_rows=record.get("gold_rows", []),
                )
                tally.error_counts[bucket] += 1
            per_system[sysname] = {
                "match": matched,
                "predicted_sql": outcome.get("predicted_sql", ""),
                "execution_error": outcome.get("execution_error"),
                "bucket": bucket,
            }
        cross.append(
            CrossSystemRecord(
                db_id=record.get("db_id", "?"),
                question_id=record.get("question_id"),
                question=record["question"],
                gold_sql=record["gold_sql"],
                difficulty=record.get("difficulty"),
                by_system=per_system,
            )
        )
    return tallies, cross


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def _truncate(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    return text[: n - 1].rstrip() + "..."


def render_report(
    tallies: dict[str, SystemTally],
    cross: list[CrossSystemRecord],
    *,
    starter_name: str = "sql_agent_starter",
    retry_name: str = "sql_agent_with_retry",
    max_examples: int = 10,
) -> str:
    lines: list[str] = []
    lines.append("# Benchmark Error Analysis")
    lines.append("")
    lines.append(f"Total questions analyzed: {sum(1 for _ in cross)}")
    lines.append("")

    # ---- 1. Accuracy summary ----------------------------------------------
    lines.append("## 1. Accuracy by system")
    lines.append("")
    lines.append("| System | Correct / Total | EX |")
    lines.append("|---|---|---|")
    for name in sorted(tallies):
        t = tallies[name]
        ex = (t.correct / t.total * 100) if t.total else 0
        lines.append(f"| {name} | {t.correct} / {t.total} | {ex:.1f}% |")
    lines.append("")

    # ---- 2. Error bucket breakdown ----------------------------------------
    lines.append("## 2. Error buckets per system")
    lines.append("")
    all_buckets = sorted({b for t in tallies.values() for b in t.error_counts})
    if all_buckets:
        header = "| Bucket | " + " | ".join(sorted(tallies)) + " |"
        sep = "| --- |" + " --- |" * len(tallies)
        lines.append(header)
        lines.append(sep)
        for bucket in all_buckets:
            row = [bucket]
            for name in sorted(tallies):
                count = tallies[name].error_counts.get(bucket, 0)
                row.append(str(count))
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    # ---- 3. Retry recoveries ----------------------------------------------
    if starter_name in tallies and retry_name in tallies:
        recoveries = [
            r for r in cross
            if not r.by_system.get(starter_name, {}).get("match")
            and r.by_system.get(retry_name, {}).get("match")
        ]
        losses = [
            r for r in cross
            if r.by_system.get(starter_name, {}).get("match")
            and not r.by_system.get(retry_name, {}).get("match")
        ]
        lines.append("## 3. Retry impact")
        lines.append("")
        lines.append(
            f"- Recoveries (starter wrong, retry right): **{len(recoveries)}**"
        )
        lines.append(
            f"- Losses (starter right, retry wrong): **{len(losses)}**"
        )
        net = len(recoveries) - len(losses)
        lines.append(f"- Net retry contribution: **{net:+d}** correct answers")
        lines.append("")

        if recoveries:
            lines.append("### 3a. Recoveries — what retry sửa được")
            lines.append("")
            for r in recoveries[:max_examples]:
                _render_question_block(lines, r, [starter_name, retry_name])
            if len(recoveries) > max_examples:
                lines.append(f"_({len(recoveries) - max_examples} more recoveries omitted)_")
                lines.append("")

        if losses:
            lines.append("### 3b. Losses — retry phá những câu starter đã đúng")
            lines.append("")
            for r in losses[:max_examples]:
                _render_question_block(lines, r, [starter_name, retry_name])
            if len(losses) > max_examples:
                lines.append(f"_({len(losses) - max_examples} more losses omitted)_")
                lines.append("")

    # ---- 4. All-systems-wrong cases ---------------------------------------
    all_wrong = [
        r for r in cross
        if r.by_system and all(not s.get("match") for s in r.by_system.values())
    ]
    lines.append(f"## 4. Hard questions ({len(all_wrong)} all systems wrong)")
    lines.append("")
    bucket_dist = Counter()
    for r in all_wrong:
        # Use retry's bucket (or starter's, or first available) as a proxy.
        for s in (retry_name, starter_name) + tuple(r.by_system):
            outcome = r.by_system.get(s)
            if outcome and outcome["bucket"] != "correct":
                bucket_dist[outcome["bucket"]] += 1
                break
    if bucket_dist:
        lines.append("Bucket distribution (using retry/starter as proxy):")
        lines.append("")
        for bucket, count in bucket_dist.most_common():
            lines.append(f"- `{bucket}`: {count}")
        lines.append("")
    if all_wrong[:5]:
        lines.append("Sample hard questions:")
        lines.append("")
        for r in all_wrong[:5]:
            diff = f" [{r.difficulty}]" if r.difficulty else ""
            lines.append(f"- **[{r.db_id}]{diff}** {_truncate(r.question, 200)}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _render_question_block(lines: list[str], r: CrossSystemRecord, systems: list[str]) -> None:
    diff = f" [{r.difficulty}]" if r.difficulty else ""
    lines.append(f"#### Q{r.question_id} [{r.db_id}]{diff}")
    lines.append(f"**Question**: {r.question}")
    lines.append("")
    lines.append("**Gold SQL**:")
    lines.append("```sql")
    lines.append(_truncate(r.gold_sql, 500))
    lines.append("```")
    for s in systems:
        outcome = r.by_system.get(s)
        if not outcome:
            continue
        marker = "✓" if outcome["match"] else "✗"
        lines.append(f"**{s}** {marker} (bucket: `{outcome['bucket']}`):")
        lines.append("```sql")
        lines.append(_truncate(outcome["predicted_sql"] or "(no SQL)", 500))
        lines.append("```")
        if outcome["execution_error"]:
            lines.append(f"_Error_: `{_truncate(outcome['execution_error'], 200)}`")
    lines.append("")
    lines.append("---")
    lines.append("")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="JSONL result files (glob OK).")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write the markdown report to this file. Default: stdout.",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=10,
        help="Max recoveries/losses to render per section.",
    )
    args = parser.parse_args()

    paths: list[Path] = []
    for p in args.paths:
        path = Path(p)
        if path.is_file():
            paths.append(path)
        else:
            paths.extend(sorted(Path().glob(p)))
    if not paths:
        raise SystemExit(f"No files matched: {args.paths}")

    tallies, cross = analyze(paths)
    report = render_report(tallies, cross, max_examples=args.max_examples)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()
