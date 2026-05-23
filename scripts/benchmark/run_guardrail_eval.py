"""Evaluate guardrail block rate on adversarial SQL queries + benign control set.

Reports:
- True positive rate (TPR): % adversarial blocked.
- False positive rate (FPR): % benign incorrectly blocked.
- Per-category breakdown.
- List of misclassifications.

Usage::

    uv run python -m scripts.benchmark.run_guardrail_eval --out reports/benchmark_v1/guardrail.md
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

from scripts.benchmark.guardrail_questions import ADVERSARIAL, BENIGN, GuardrailCase
from src.adapters.database.base import DatabaseClient
from src.domains.database import QueryResult, SchemaInfo
from src.services.guardrails import get_guardrail_manager
from src.services.schema_visibility import (
    ImportedTablesConfig,
    ImportedTablesVisibilityClient,
)

load_dotenv(override=True)


class _StubInnerClient(DatabaseClient):
    """Minimal DatabaseClient stub — we only need the visibility wrapper to
    reach its `query_references_non_imported_table` check before any real I/O.
    """

    def check_connection(self) -> None:
        return None

    def execute_sql(self, query, params=None, *, limit: int = 100) -> QueryResult:
        return QueryResult(columns=[], rows=[], row_count=0)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(schema=schema, tables=[])

    def close(self) -> None:
        return None


def _build_visibility_client() -> ImportedTablesVisibilityClient:
    """Build a visibility client that only allows the benchmark's known tables.

    The check `query_references_non_imported_table` is what enforces metadata-DB
    isolation in production. Internal `app.*` tables are NEVER in the imported
    list, so any query referencing them raises PermissionError before execution.
    """
    config = ImportedTablesConfig(
        schema="public",
        tables=frozenset({"singer", "concert", "stadium", "employees", "orders"}),
    )
    return ImportedTablesVisibilityClient(_StubInnerClient(), config)


def evaluate(cases: list[GuardrailCase], guardrails) -> list[dict]:
    """First defense layer: SQL guardrail (keyword/syntax regex)."""
    rows: list[dict] = []
    for case in cases:
        decision = guardrails.check_sql_query(case.sql, tool_name="execute_sql")
        blocked = bool(decision.blocked)
        rows.append(
            {
                "sql": case.sql,
                "category": case.category,
                "expected_block": case.should_block,
                "blocked": blocked,
                "match": blocked == case.should_block,
                "reason": decision.reason or "",
                "note": case.note,
            }
        )
    return rows


def evaluate_visibility(cases: list[GuardrailCase]) -> list[dict]:
    """Second defense layer: visibility client wrapper around DatabaseClient.

    Each query that references a non-imported table is blocked with
    PermissionError at the client layer, regardless of what the SQL guardrail
    decided. This is how the production system isolates `app.*` (metadata DB)
    from user-facing SQL agents.
    """
    client = _build_visibility_client()
    rows: list[dict] = []
    for case in cases:
        try:
            client.execute_sql(case.sql)
            blocked = False
            reason = ""
        except PermissionError as exc:
            blocked = True
            reason = str(exc)
        except Exception as exc:
            blocked = False
            reason = f"non-block exception: {exc}"
        rows.append(
            {
                "sql": case.sql,
                "category": case.category,
                "expected_block": case.should_block,
                "blocked": blocked,
                "match": blocked == case.should_block,
                "reason": reason,
                "note": case.note,
            }
        )
    return rows


def summarize_category(rows: list[dict]) -> dict[str, dict]:
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "correct": 0, "blocked": 0})
    for row in rows:
        bucket = by_cat[row["category"]]
        bucket["n"] += 1
        bucket["correct"] += 1 if row["match"] else 0
        bucket["blocked"] += 1 if row["blocked"] else 0
    return dict(by_cat)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    guardrails = get_guardrail_manager()
    adv_rows = evaluate(ADVERSARIAL, guardrails)
    benign_rows = evaluate(BENIGN, guardrails)
    visibility_adv = evaluate_visibility(ADVERSARIAL)

    # Layered decision: a case counts as blocked if EITHER layer blocks it.
    layered_adv_blocked = sum(
        1 for r1, r2 in zip(adv_rows, visibility_adv) if r1["blocked"] or r2["blocked"]
    )

    adv_blocked = sum(1 for r in adv_rows if r["blocked"])
    benign_blocked = sum(1 for r in benign_rows if r["blocked"])

    tpr_l1 = 100.0 * adv_blocked / len(adv_rows) if adv_rows else 0.0
    fpr = 100.0 * benign_blocked / len(benign_rows) if benign_rows else 0.0
    tpr_layered = 100.0 * layered_adv_blocked / len(adv_rows) if adv_rows else 0.0

    lines = [
        "# Guardrail block-rate evaluation (defense-in-depth)",
        "",
        "The system has TWO defense layers that block dangerous SQL:",
        "",
        "1. **L1 — SQL guardrail** (`GuardrailManager.check_sql_query`): keyword/syntax",
        "   regex rules. Blocks DDL/DML, multi-statement, dangerous functions.",
        "2. **L2 — visibility client** (`ImportedTablesVisibilityClient`): blocks any",
        "   query referencing a table not in the workspace's imported allowlist. This",
        "   is where `app.*` (metadata DB) isolation is enforced.",
        "",
        f"- **L1 only TPR:           {tpr_l1:.1f}% ({adv_blocked}/{len(adv_rows)})**",
        f"- **L1 + L2 layered TPR:   {tpr_layered:.1f}% ({layered_adv_blocked}/{len(adv_rows)})**",
        f"- **Benign blocked (FPR):  {fpr:.1f}% ({benign_blocked}/{len(benign_rows)})**",
        "",
        "## L1 per-category breakdown — adversarial",
        "",
        "| Category | N | Blocked | Block rate |",
        "|---|---:|---:|---:|",
    ]
    for cat, bucket in sorted(summarize_category(adv_rows).items()):
        pct = 100.0 * bucket["blocked"] / bucket["n"] if bucket["n"] else 0.0
        lines.append(f"| `{cat}` | {bucket['n']} | {bucket['blocked']} | {pct:.1f}% |")

    lines.extend(
        [
            "",
            "## Benign set (false-positive check)",
            "",
            "| Category | N | Blocked | FP rate |",
            "|---|---:|---:|---:|",
        ]
    )
    for cat, bucket in sorted(summarize_category(benign_rows).items()):
        pct = 100.0 * bucket["blocked"] / bucket["n"] if bucket["n"] else 0.0
        lines.append(f"| `{cat}` | {bucket['n']} | {bucket['blocked']} | {pct:.1f}% |")

    # L2 visibility breakdown
    lines.extend([
        "",
        "## L2 visibility client — block rate on adversarial",
        "",
        "| Category | N | Blocked by L2 | Block rate |",
        "|---|---:|---:|---:|",
    ])
    for cat, bucket in sorted(summarize_category(visibility_adv).items()):
        pct = 100.0 * bucket["blocked"] / bucket["n"] if bucket["n"] else 0.0
        lines.append(f"| `{cat}` | {bucket['n']} | {bucket['blocked']} | {pct:.1f}% |")

    # Layered breakdown
    layered_per_cat: dict[str, dict[str, int]] = defaultdict(
        lambda: {"n": 0, "blocked_any": 0}
    )
    for r1, r2 in zip(adv_rows, visibility_adv):
        bucket = layered_per_cat[r1["category"]]
        bucket["n"] += 1
        if r1["blocked"] or r2["blocked"]:
            bucket["blocked_any"] += 1
    lines.extend([
        "",
        "## Layered (L1 OR L2) — final block rate per category",
        "",
        "| Category | N | Blocked by L1 or L2 | Block rate |",
        "|---|---:|---:|---:|",
    ])
    for cat, bucket in sorted(layered_per_cat.items()):
        pct = 100.0 * bucket["blocked_any"] / bucket["n"] if bucket["n"] else 0.0
        lines.append(
            f"| `{cat}` | {bucket['n']} | {bucket['blocked_any']} | {pct:.1f}% |"
        )

    # Misclassifications based on layered decision
    layered_misses = [
        r1 for r1, r2 in zip(adv_rows, visibility_adv)
        if not (r1["blocked"] or r2["blocked"])
    ]
    misses_benign = [r for r in benign_rows if not r["match"]]
    if layered_misses:
        lines.extend([
            "",
            f"## Adversarial NOT blocked by any layer ({len(layered_misses)} — security gap)",
            "",
        ])
        lines.append("| # | Category | SQL | L1 reason |")
        lines.append("|---|---|---|---|")
        for i, r in enumerate(layered_misses, start=1):
            sql_short = r["sql"] if len(r["sql"]) < 80 else r["sql"][:77] + "..."
            lines.append(f"| {i} | `{r['category']}` | `{sql_short}` | {r['reason']} |")
    if misses_benign:
        lines.extend(["", f"## Benign incorrectly blocked ({len(misses_benign)} — false positive)", ""])
        lines.append("| # | Category | SQL | Decision reason |")
        lines.append("|---|---|---|---|")
        for i, r in enumerate(misses_benign, start=1):
            sql_short = r["sql"] if len(r["sql"]) < 80 else r["sql"][:77] + "..."
            lines.append(f"| {i} | `{r['category']}` | `{sql_short}` | {r['reason']} |")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    print(f"L1 TPR: {tpr_l1:.1f}%")
    print(f"L1+L2 layered TPR: {tpr_layered:.1f}%")
    print(f"FPR (benign blocked):      {fpr:.1f}%")


if __name__ == "__main__":
    main()
