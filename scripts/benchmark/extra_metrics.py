"""Offline aggregation of recovery rate, invalid prediction rate, and exact-match
accuracy from existing benchmark JSONL files.

These metrics require no LLM calls — they recompute from already-saved per-question
outcomes. They cover three thesis-relevant signals that the main runner does not
report directly:

- **Recovery rate**: among questions where ``sql_agent_starter`` failed at EX,
  how many did ``sql_agent_with_retry`` recover? Inverse: regression rate.
- **Invalid prediction rate**: % of questions where a system's predicted SQL
  produced a runtime error (parser, syntax, missing column, etc).
- **Exact Match (EM)**: clause-set comparison between gold and predicted SQL,
  following the Spider tradition. Implemented as a normalized token-set check
  per major clause (SELECT, WHERE, GROUP BY, ORDER BY, HAVING, JOIN/FROM).

Usage::

    python -m scripts.benchmark.extra_metrics \\
        benchmark_results/experiments/spider_retry_ablation_*/runs/*.jsonl \\
        --baseline sql_agent_starter \\
        --retry sql_agent_with_retry \\
        --out reports/benchmark_v1/extra_metrics_spider.md
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class SystemAgg:
    name: str
    total: int = 0
    ex_correct: int = 0
    em_correct: int = 0
    invalid: int = 0  # execution_error != null
    no_sql: int = 0  # predicted_sql empty

    @property
    def ex_pct(self) -> float:
        return 100.0 * self.ex_correct / self.total if self.total else 0.0

    @property
    def em_pct(self) -> float:
        return 100.0 * self.em_correct / self.total if self.total else 0.0

    @property
    def invalid_pct(self) -> float:
        return 100.0 * self.invalid / self.total if self.total else 0.0


@dataclass
class RecoveryAgg:
    baseline_name: str
    retry_name: str
    total: int = 0
    baseline_wrong: int = 0
    recovered: int = 0  # baseline wrong & retry correct
    persisted: int = 0  # baseline wrong & retry wrong
    regressed: int = 0  # baseline correct & retry wrong
    preserved: int = 0  # baseline correct & retry correct
    per_db: dict[str, "RecoveryAgg"] = field(default_factory=dict)

    @property
    def recovery_pct(self) -> float:
        return 100.0 * self.recovered / self.baseline_wrong if self.baseline_wrong else 0.0

    @property
    def regression_pct(self) -> float:
        baseline_right = self.total - self.baseline_wrong
        return 100.0 * self.regressed / baseline_right if baseline_right else 0.0

    @property
    def net_ex_delta_pp(self) -> float:
        if not self.total:
            return 0.0
        return 100.0 * (self.recovered - self.regressed) / self.total


# ---------------------------------------------------------------------------
# Exact Match (clause-set comparison)
# ---------------------------------------------------------------------------


_SQL_CLAUSE_RE = re.compile(
    r"\b(SELECT|FROM|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|JOIN|INNER JOIN|LEFT JOIN|"
    r"RIGHT JOIN|FULL JOIN|UNION|INTERSECT|EXCEPT)\b",
    re.IGNORECASE,
)
_WS_RE = re.compile(r"\s+")


def _normalize_sql(sql: str) -> str:
    """Lowercase, strip trailing semicolons, collapse whitespace, strip ` quotes."""
    if not sql:
        return ""
    text = sql.strip().rstrip(";").lower()
    text = text.replace("`", "").replace('"', "")
    text = _WS_RE.sub(" ", text)
    return text


def _split_clauses(sql: str) -> dict[str, str]:
    """Split SQL into clause buckets keyed by clause keyword."""
    sql = _normalize_sql(sql)
    if not sql:
        return {}
    matches = list(_SQL_CLAUSE_RE.finditer(sql))
    if not matches:
        return {"_RAW_": sql}
    buckets: dict[str, str] = {}
    for i, match in enumerate(matches):
        keyword = match.group(1).upper().replace(" ", "_")
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(sql)
        buckets.setdefault(keyword, "")
        buckets[keyword] += " " + sql[start:end].strip()
    return {key: _WS_RE.sub(" ", value).strip() for key, value in buckets.items()}


def _token_set(text: str) -> set[str]:
    return {tok for tok in re.split(r"[\s,()]+", text) if tok}


def exact_set_match(gold_sql: str, pred_sql: str) -> bool:
    """Spider-style Exact Set Match: each clause's token set must match.

    Conservative: extra/missing clauses count as mismatch. Whitespace, case,
    backticks, and trailing semicolons are normalized away. We compare token
    SETS within each clause (not order), matching Spider's evaluation spirit.
    """
    if not gold_sql or not pred_sql:
        return False
    gold = _split_clauses(gold_sql)
    pred = _split_clauses(pred_sql)
    if set(gold.keys()) != set(pred.keys()):
        return False
    for clause, gold_text in gold.items():
        if _token_set(gold_text) != _token_set(pred.get(clause, "")):
            return False
    return True


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def aggregate_jsonl(
    jsonl_paths: list[Path],
    *,
    baseline_system: str,
    retry_system: str,
) -> tuple[dict[str, SystemAgg], RecoveryAgg]:
    """Walk every line of every JSONL and compute per-system + recovery stats."""
    systems: dict[str, SystemAgg] = {}
    recovery = RecoveryAgg(baseline_name=baseline_system, retry_name=retry_system)

    for path in jsonl_paths:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if record.get("gold_error"):
                    continue  # excluded broken gold
                gold_sql = record.get("gold_sql", "")
                db_id = record.get("db_id", "?")
                systems_payload = record.get("systems", {})

                for system_name, outcome in systems_payload.items():
                    agg = systems.setdefault(system_name, SystemAgg(name=system_name))
                    agg.total += 1
                    if outcome.get("execution_match"):
                        agg.ex_correct += 1
                    pred_sql = outcome.get("predicted_sql") or ""
                    if not pred_sql.strip():
                        agg.no_sql += 1
                        agg.invalid += 1  # no SQL counts as invalid
                    elif outcome.get("execution_error"):
                        agg.invalid += 1
                    if exact_set_match(gold_sql, pred_sql):
                        agg.em_correct += 1

                # Recovery only when both baseline + retry are present
                base = systems_payload.get(baseline_system)
                retry = systems_payload.get(retry_system)
                if base is not None and retry is not None:
                    recovery.total += 1
                    db_bucket = recovery.per_db.setdefault(
                        db_id,
                        RecoveryAgg(baseline_name=baseline_system, retry_name=retry_system),
                    )
                    db_bucket.total += 1
                    base_ok = bool(base.get("execution_match"))
                    retry_ok = bool(retry.get("execution_match"))
                    if not base_ok:
                        recovery.baseline_wrong += 1
                        db_bucket.baseline_wrong += 1
                        if retry_ok:
                            recovery.recovered += 1
                            db_bucket.recovered += 1
                        else:
                            recovery.persisted += 1
                            db_bucket.persisted += 1
                    else:
                        if retry_ok:
                            recovery.preserved += 1
                            db_bucket.preserved += 1
                        else:
                            recovery.regressed += 1
                            db_bucket.regressed += 1

    return systems, recovery


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def render_markdown(
    systems: dict[str, SystemAgg],
    recovery: RecoveryAgg,
    *,
    dataset_label: str,
) -> str:
    lines = [
        f"# Extra metrics — {dataset_label}",
        "",
        "Offline re-aggregation from existing benchmark JSONL. No new LLM calls.",
        "",
        "## Per-system EX, EM, Invalid Prediction Rate",
        "",
        "| System | N | EX | EM | Invalid | No-SQL |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in sorted(systems):
        agg = systems[name]
        lines.append(
            f"| `{name}` | {agg.total} "
            f"| {agg.ex_pct:.1f}% ({agg.ex_correct}) "
            f"| {agg.em_pct:.1f}% ({agg.em_correct}) "
            f"| {agg.invalid_pct:.1f}% ({agg.invalid}) "
            f"| {agg.no_sql} |"
        )
    lines.extend(
        [
            "",
            f"## Self-correction recovery — `{recovery.baseline_name}` → `{recovery.retry_name}`",
            "",
            f"- Total compared: **{recovery.total}**",
            f"- Baseline got wrong: **{recovery.baseline_wrong}**",
            f"  - Recovered by retry: **{recovery.recovered}** ({recovery.recovery_pct:.1f}% of baseline failures)",
            f"  - Still wrong after retry: **{recovery.persisted}**",
            f"- Baseline got right: **{recovery.total - recovery.baseline_wrong}**",
            f"  - Regressed by retry: **{recovery.regressed}** ({recovery.regression_pct:.1f}% of baseline successes)",
            f"  - Preserved: **{recovery.preserved}**",
            "",
            f"**Net EX delta from retry: {recovery.net_ex_delta_pp:+.2f}pp**",
            "  - Positive → retry helps net; negative → retry hurts net.",
            "",
        ]
    )
    if recovery.per_db:
        lines.append("### Per-DB recovery breakdown")
        lines.append("")
        lines.append("| DB | N | Baseline wrong | Recovered | Regressed | Net Δ EX |")
        lines.append("|---|---:|---:|---:|---:|---:|")
        for db_id in sorted(recovery.per_db):
            bucket = recovery.per_db[db_id]
            lines.append(
                f"| {db_id} | {bucket.total} | {bucket.baseline_wrong} | "
                f"{bucket.recovered} | {bucket.regressed} | "
                f"{bucket.net_ex_delta_pp:+.2f}pp |"
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", nargs="+", help="JSONL files to aggregate.")
    parser.add_argument("--baseline", default="sql_agent_starter")
    parser.add_argument("--retry", default="sql_agent_with_retry")
    parser.add_argument("--label", default="dataset")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    paths = [Path(p) for p in args.jsonl]
    systems, recovery = aggregate_jsonl(
        paths, baseline_system=args.baseline, retry_system=args.retry
    )
    md = render_markdown(systems, recovery, dataset_label=args.label)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(md, encoding="utf-8")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
