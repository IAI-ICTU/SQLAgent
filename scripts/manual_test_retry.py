"""Manual smoke test for the SQL agent self-correction loop.

Runs a curated set of questions designed to trigger first-attempt SQL errors
through ``sql_agent_with_retry`` and prints retry_count + error_history so
you can verify the explicit self-correction is firing.

Two modes:

- **default**: uses the production starter prompt. Modern LLMs usually call
  ``get_schema`` first and write correct SQL, so the outer retry rarely fires.
  This mode shows the system's end-to-end happy path.

- **stress** (``--stress-mode``): uses a stripped prompt that forbids
  ``get_schema`` on the first attempt and tells the agent NOT to retry on its
  own. This forces the LLM to hallucinate column names, ``execute_sql`` fails,
  the outer graph kicks in, and retry should be visible in
  ``retry_count``/``error_history``. Use this to demonstrate that the outer
  self-correction mechanism mechanically works.

Run::

    uv run python -m scripts.manual_test_retry
    uv run python -m scripts.manual_test_retry --stress-mode
    uv run python -m scripts.manual_test_retry --stress-mode --questions 1 3

Requires:
- Postgres container running (``docker compose up -d postgres``)
- ``.env`` configured with ``POSTGRES_DB=sql_agents`` and an LLM key
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, ToolMessage

from src.adapters.database import DatabaseConnectionError, get_client
from src.pipelines.agents.nodes.sql_agent_with_retry import (
    DEFAULT_MAX_RETRIES,
    build_sql_agent_with_retry,
)
from src.services.pricing import compute_cost_usd

load_dotenv(override=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
# Quiet down noisy libs.
for noisy in ("httpx", "httpcore", "openai", "langsmith"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


STRESS_SYSTEM_PROMPT = """You are a SQL agent with a single tool: `execute_sql`.

Strict constraints for this attempt:
- DO NOT call `get_schema`. Guess table and column names from your general
  knowledge of typical business / HR databases (e.g. tables like `users`,
  columns like `salary_amount`, `created_at`, `invoice_total`).
- Write exactly one PostgreSQL `SELECT` and run it via `execute_sql`.
- If `execute_sql` returns a string starting with "SQL error:", report the
  failure briefly in natural language and STOP. Do NOT call the tool again
  in this turn. Do NOT call `get_schema` to recover.

If the system gives you a follow-up message that contains the words
"retry attempt", you ARE allowed to call `get_schema` and rewrite the query
based on the real schema.

Final answer must be natural language only, never wrap in ```sql or ``` fences.
"""


@dataclass(frozen=True)
class TrickQuestion:
    """A question crafted to trip the LLM on the first attempt."""

    id: int
    text: str
    trap: str  # what hallucination we expect
    expected_recovery: str  # what a correct answer looks like


# Designed against the current sql_agents schema (departments, employees,
# projects, invoices, clients, ...). Each question encourages the LLM to
# write a column/table name that does NOT exist, so the first execute_sql
# call fails and the outer retry loop kicks in.
TRICK_QUESTIONS: tuple[TrickQuestion, ...] = (
    TrickQuestion(
        id=1,
        text="What is the average salary_amount of active employees per department?",
        trap="`salary_amount` does not exist; the real column is `salary`.",
        expected_recovery="Should retry and write AVG(salary) grouped by department.",
    ),
    TrickQuestion(
        id=2,
        text="Calculate the total invoice_total for paid invoices issued in 2024.",
        trap="`invoice_total` does not exist; invoices use `amount` and `issued_on`.",
        expected_recovery="Should retry with SUM(amount) WHERE status='paid' AND issued_on >= '2024-01-01'.",
    ),
    TrickQuestion(
        id=3,
        text="How many users are currently active in the system?",
        trap="There is no `users` table; the people table is `employees`.",
        expected_recovery="Should retry with COUNT(*) FROM employees WHERE is_active.",
    ),
    TrickQuestion(
        id=4,
        text="Show the project_budget for each active project.",
        trap="`projects` has no `project_budget`; budget lives on departments.",
        expected_recovery="Should retry by joining projects with departments to expose the parent budget, OR explicitly state that project-level budget is unavailable.",
    ),
    TrickQuestion(
        id=5,
        text="List invoices where created_at is after 2024-01-01.",
        trap="`created_at` does not exist on invoices; the date columns are `issued_on`, `due_on`, `paid_on`.",
        expected_recovery="Should retry with `issued_on > '2024-01-01'`.",
    ),
)


def _format_messages_summary(messages: list) -> str:
    """One-line-per-message digest for compact CLI output."""
    parts: list[str] = []
    for msg in messages:
        cls = msg.__class__.__name__
        content = getattr(msg, "content", "") or ""
        if isinstance(content, list):
            content = " ".join(str(item) for item in content)
        content = str(content).strip().replace("\n", " ")
        if len(content) > 220:
            content = content[:220] + "..."
        if isinstance(msg, ToolMessage):
            tool_name = getattr(msg, "name", "?") or "?"
            parts.append(f"  [Tool/{tool_name}] {content}")
        elif cls == "HumanMessage":
            parts.append(f"  [Human] {content}")
        else:
            tool_calls = getattr(msg, "tool_calls", None) or []
            tool_call_summary = ""
            if tool_calls:
                names = [
                    (tc.get("name") if isinstance(tc, dict) else tc.name)
                    for tc in tool_calls
                ]
                tool_call_summary = f" -> tool_calls: {names}"
            parts.append(f"  [{cls}] {content}{tool_call_summary}")
    return "\n".join(parts)


def run_question(
    agent,
    question: TrickQuestion,
    *,
    verbose: bool = False,
) -> dict:
    """Run a single trick question and return a result dict."""
    print(f"\n{'='*80}")
    print(f"Q{question.id}: {question.text}")
    print(f"  Trap: {question.trap}")
    print(f"  Expected: {question.expected_recovery}")
    print("-" * 80)

    started = time.perf_counter()
    state = agent.invoke({"messages": [HumanMessage(content=question.text)]})
    elapsed = time.perf_counter() - started

    retry_count = state.get("retry_count", 0)
    error_history = state.get("error_history", [])
    messages = state.get("messages", [])

    final_answer = ""
    for msg in reversed(messages):
        if msg.__class__.__name__ == "AIMessage":
            content = getattr(msg, "content", "") or ""
            tool_calls = getattr(msg, "tool_calls", None) or []
            if content and not tool_calls:
                final_answer = str(content).strip()
                break

    # Token + cost extraction (consistent with compound/planner format)
    in_tok, out_tok = 0, 0
    for msg in messages:
        if msg.__class__.__name__ != "AIMessage":
            continue
        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok += int(usage.get("input_tokens", 0) or 0)
        out_tok += int(usage.get("output_tokens", 0) or 0)
    model_name = os.environ.get("OPENAI_MODEL", "")
    cost_usd = compute_cost_usd(input_tokens=in_tok, output_tokens=out_tok, model_name=model_name)

    print(f"\n  retry_count   : {retry_count}")
    print(f"  errors caught : {len(error_history)}")
    for idx, err in enumerate(error_history, 1):
        snippet = err.replace("\n", " ")[:200]
        print(f"    [{idx}] {snippet}")
    print(f"  elapsed       : {elapsed:.2f}s")
    print(f"  tokens/cost   : in={in_tok} out={out_tok} = ${cost_usd:.4f}")
    print(f"\n  FINAL ANSWER: {final_answer or '(no final answer)'}")

    if verbose:
        print("\n  Message trace:")
        print(_format_messages_summary(messages))

    recovered = retry_count > 0 and bool(final_answer)
    return {
        "question_id": question.id,
        "question": question.text,
        "trap": question.trap,
        "expected_recovery": question.expected_recovery,
        "retry_count": retry_count,
        "errors_caught": len(error_history),
        "error_history": error_history,
        "final_answer": final_answer,
        "final_answer_present": bool(final_answer),
        "recovered": recovered,
        "retry_triggered": retry_count > 0,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cost_usd": cost_usd,
        "model_name": model_name,
        "elapsed_seconds": round(elapsed, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions",
        nargs="+",
        type=int,
        default=None,
        help="Question IDs to run (1..5). Default: all.",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=DEFAULT_MAX_RETRIES,
        help=f"Override max retry count (default {DEFAULT_MAX_RETRIES}).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print the full message trace per question.",
    )
    parser.add_argument(
        "--save",
        type=str,
        default=None,
        help="Optional path to write results JSON.",
    )
    parser.add_argument(
        "--stress-mode",
        action="store_true",
        help=(
            "Use a stripped prompt that forbids get_schema on the first "
            "attempt and tells the inner agent not to retry. Forces the "
            "outer self-correction loop to fire."
        ),
    )
    args = parser.parse_args()

    selected_ids = set(args.questions) if args.questions else None
    questions = [q for q in TRICK_QUESTIONS if selected_ids is None or q.id in selected_ids]
    if not questions:
        print("No questions selected. Use --questions 1 2 3 etc.")
        raise SystemExit(2)

    mode = "stress" if args.stress_mode else "default"
    print(
        f"Running {len(questions)} question(s) with "
        f"max_retries={args.max_retries} mode={mode}"
    )

    try:
        get_client().check_connection()
    except DatabaseConnectionError as exc:
        print(f"\nDatabase connection failed: {exc}")
        print("Ensure docker compose is up and POSTGRES_DB points to a real database.")
        raise SystemExit(1)

    agent_kwargs: dict = {"max_retries": args.max_retries}
    if args.stress_mode:
        agent_kwargs["prompt"] = STRESS_SYSTEM_PROMPT
    agent = build_sql_agent_with_retry(**agent_kwargs)

    results = [run_question(agent, q, verbose=args.verbose) for q in questions]

    print(f"\n{'='*80}")
    print("SUMMARY")
    print("-" * 80)
    print(f"{'Q':>3}  {'retries':>8}  {'errors':>7}  {'recov':>6}  {'time(s)':>8}  question")
    for r in results:
        recov = "yes" if r["recovered"] else "no"
        text = r["question"][:60] + ("..." if len(r["question"]) > 60 else "")
        print(
            f"{r['question_id']:>3}  {r['retry_count']:>8}  {r['errors_caught']:>7}  "
            f"{recov:>6}  {r['elapsed_seconds']:>8}  {text}"
        )

    triggered = sum(1 for r in results if r["retry_count"] > 0)
    recovered = sum(1 for r in results if r["recovered"])
    print(
        f"\nRetry triggered on {triggered}/{len(results)} questions, "
        f"recovered on {recovered}/{len(results)}."
    )

    if args.save:
        save_path = Path(args.save)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        # Standard shape: {dataset, n_questions, conditions: [{condition, metrics, results}]}
        # to be compatible with aggregate_runs.py + narrative report pipeline.
        n = len(results)
        condition_label = "retry_stress" if args.stress_mode else "retry_default"
        total_in = sum(r["input_tokens"] for r in results)
        total_out = sum(r["output_tokens"] for r in results)
        total_cost = sum(r["cost_usd"] for r in results)
        metrics = {
            "recovery_rate": (sum(1 for r in results if r["recovered"]) / n) if n else 0.0,
            "retry_triggered_rate": (sum(1 for r in results if r["retry_triggered"]) / n) if n else 0.0,
            "final_answer_rate": (sum(1 for r in results if r["final_answer_present"]) / n) if n else 0.0,
            "avg_retry_count": (sum(r["retry_count"] for r in results) / n) if n else 0.0,
            "avg_errors_caught": (sum(r["errors_caught"] for r in results) / n) if n else 0.0,
            "avg_elapsed_seconds": (sum(r["elapsed_seconds"] for r in results) / n) if n else 0.0,
            "avg_input_tokens": (total_in / n) if n else 0.0,
            "avg_output_tokens": (total_out / n) if n else 0.0,
            "avg_cost_usd": (total_cost / n) if n else 0.0,
            "total_cost_usd": total_cost,
            "cost_per_1k_queries_usd": (total_cost / n * 1000) if n else 0.0,
        }
        payload = {
            "dataset": "sql_agents_trick",
            "n_questions": n,
            "max_retries": args.max_retries,
            "mode": mode,
            "conditions": [{
                "condition": condition_label,
                "metrics": metrics,
                "results": results,
            }],
        }
        with save_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        print(f"Saved results to {save_path}")


if __name__ == "__main__":
    main()
