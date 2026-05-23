"""Run the golden_hr benchmark end-to-end through the full orchestrator pipeline.

For each question we capture:

- routing_correct        : did orchestrator route to the expected intent (sql/analysis)?
- schema_use_called      : did the agent invoke ``get_schema`` at least once?
- sql_execution_success  : did the predicted SQL execute without error?
- execution_match        : does the predicted result set equal the gold result set?
- hallucinated_tables    : tables referenced in predicted SQL that don't exist.
- faithfulness_score     : fraction of numbers (≥2 digits) in final_answer that
                            match a number in any tool output (verbatim or ±1%).
- clarification_asked    : heuristic — agent asked a clarifying question instead
                            of answering.
- latency_seconds, input_tokens, output_tokens, cost_usd

Results are written to ``benchmark_results/golden_hr_<timestamp>.jsonl``.
A summary table is printed to stdout. Use ``report.py`` to render the full
markdown report.

Usage::

    uv run python -m scripts.benchmark.golden_hr.run                 # all 30
    uv run python -m scripts.benchmark.golden_hr.run --limit 3       # smoke
    uv run python -m scripts.benchmark.golden_hr.run --ids 1,5,27    # specific
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv(override=True)

from scripts.benchmark.faithfulness_check import extract_numbers, is_match
from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient, QueryResult
from src.pipelines.agents.registry import build_agent_by_name
from src.services.orchestrator import classify_intent
from src.services.pricing import compute_cost_usd

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
for noisy in ("httpx", "httpcore", "openai", "langsmith"):
    logging.getLogger(noisy).setLevel(logging.ERROR)


QUESTIONS_PATH = Path("scripts/benchmark/golden_hr/questions.json")
RESULTS_DIR = Path("benchmark_results")
SCHEMA_NAME = "public"
_TOOL_OUTPUT_MAX_CHARS = 6000


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclass
class ToolOutput:
    tool_name: str
    content: str


@dataclass
class QuestionResult:
    question_id: int
    question: str
    category: str
    difficulty: str
    expected_intent: str
    strict_execution: bool

    # Routing
    actual_intent: str = ""
    actual_agent: str = ""
    routing_confidence: float = 0.0
    routing_method: str = ""
    routing_correct: bool = False

    # SQL produced + tools used
    predicted_sql: str = ""
    tools_called: list[str] = field(default_factory=list)
    schema_use_called: bool = False

    # Execution
    sql_execution_success: bool = False
    execution_error: str | None = None
    predicted_rows: list[list[Any]] = field(default_factory=list)
    predicted_columns: list[str] = field(default_factory=list)

    # Gold
    gold_sql: str = ""
    gold_rows: list[list[Any]] = field(default_factory=list)
    gold_columns: list[str] = field(default_factory=list)
    gold_error: str | None = None

    # Correctness
    execution_match: bool = False        # strict positional: same column order + same values
    result_rowset_match: bool = False    # lenient: same row values regardless of column position
    row_count_match: bool = False

    # Hallucination (table-level)
    referenced_tables: list[str] = field(default_factory=list)
    hallucinated_tables: list[str] = field(default_factory=list)
    has_hallucination: bool = False

    # Final answer + faithfulness
    final_answer: str = ""
    final_answer_present: bool = False
    answer_numbers: list[float] = field(default_factory=list)
    tool_numbers_count: int = 0
    matched_numbers: list[float] = field(default_factory=list)
    unmatched_numbers: list[float] = field(default_factory=list)
    faithfulness_score: float | None = None  # None if no numbers in answer
    clarification_asked: bool = False

    # Cost / latency
    latency_seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model_name: str = ""

    # Errors
    agent_error: str | None = None


# ---------------------------------------------------------------------------
# Message-trace helpers
# ---------------------------------------------------------------------------


def _extract_tool_calls(messages: list) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for msg in messages:
        for tc in getattr(msg, "tool_calls", None) or []:
            name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", None)
            args = tc.get("args") if isinstance(tc, dict) else getattr(tc, "args", None)
            calls.append({"name": str(name or ""), "args": args or {}})
    return calls


def _extract_last_executed_sql(tool_calls: list[dict[str, Any]]) -> str:
    for tc in reversed(tool_calls):
        if tc["name"] == "execute_sql":
            args = tc.get("args") or {}
            if isinstance(args, dict) and "query" in args:
                return str(args["query"])
    return ""


def _extract_tool_outputs(messages: list) -> list[ToolOutput]:
    out: list[ToolOutput] = []
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        raw = str(getattr(msg, "content", "") or "")
        if len(raw) > _TOOL_OUTPUT_MAX_CHARS:
            raw = raw[:_TOOL_OUTPUT_MAX_CHARS] + f"\n[...truncated from {len(raw)} chars]"
        out.append(ToolOutput(tool_name=str(getattr(msg, "name", "") or "unknown"), content=raw))
    return out


def _extract_final_answer(messages: list) -> str:
    for msg in reversed(messages):
        if not isinstance(msg, AIMessage):
            continue
        content = getattr(msg, "content", "") or ""
        if isinstance(content, list):
            content = " ".join(str(item) for item in content)
        if content and not (getattr(msg, "tool_calls", None) or []):
            return str(content).strip()
    return ""


def _extract_token_usage(messages: list) -> tuple[int, int]:
    in_tok = 0
    out_tok = 0
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok += int(usage.get("input_tokens", 0) or 0)
        out_tok += int(usage.get("output_tokens", 0) or 0)
    return in_tok, out_tok


# ---------------------------------------------------------------------------
# Hallucination detector — table-level
# ---------------------------------------------------------------------------


_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN|UPDATE|INTO)\s+(?:(?:[a-zA-Z_][\w]*)\.)?([a-zA-Z_][\w]*)",
    re.IGNORECASE,
)

# CTE definitions: ``WITH name AS (...)`` or ``, name AS (...)`` after the
# initial WITH. The optional ``(col_list)`` between name and AS is allowed.
_CTE_DEF_RE = re.compile(
    r"(?:\bWITH\b|,)\s+(?:RECURSIVE\s+)?([a-zA-Z_]\w*)\s*(?:\([^)]*\))?\s*AS\s*\(",
    re.IGNORECASE,
)


def _extract_cte_names(sql: str) -> set[str]:
    """Return the set of CTE aliases defined by ``WITH name AS (...)``.

    These are valid table-like identifiers within the query and should not be
    flagged as hallucinations even though they aren't in the physical schema.
    """
    return {name.lower() for name in _CTE_DEF_RE.findall(sql or "")}


def _detect_hallucinated_tables(sql: str, known_tables: set[str]) -> tuple[list[str], list[str]]:
    if not sql:
        return [], []
    cte_names = _extract_cte_names(sql)
    refs = [name.lower() for name in _TABLE_REF_RE.findall(sql)]
    referenced: list[str] = []
    seen: set[str] = set()
    for name in refs:
        if name in seen:
            continue
        seen.add(name)
        referenced.append(name)
    hallucinated = [
        name for name in referenced
        if name not in known_tables and name not in cte_names
    ]
    return referenced, hallucinated


# ---------------------------------------------------------------------------
# Result execution + comparison
# ---------------------------------------------------------------------------


def _rows_to_lists(result: QueryResult | None) -> tuple[list[list[Any]], list[str]]:
    if result is None:
        return [], []
    cols = result.columns
    rows = [[r.get(c) for c in cols] for r in result.rows]
    return rows, cols


def _safe_execute(client: DatabaseClient, sql: str) -> tuple[QueryResult | None, str | None]:
    try:
        return client.execute_sql(sql, limit=500), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _execution_match(
    pred_rows: list[list[Any]],
    gold_rows: list[list[Any]],
    gold_sql: str,
) -> bool:
    """Strict positional match — same column order, same values, BIRD/Spider convention."""
    if not pred_rows and not gold_rows:
        return True
    if len(pred_rows) != len(gold_rows):
        return False
    pred_repr = [tuple(str(c) for c in row) for row in pred_rows]
    gold_repr = [tuple(str(c) for c in row) for row in gold_rows]
    if re.search(r"\bORDER\s+BY\b", gold_sql, re.IGNORECASE):
        return pred_repr == gold_repr
    return sorted(pred_repr) == sorted(gold_repr)


def _result_rowset_match(
    pred_rows: list[list[Any]],
    gold_rows: list[list[Any]],
    gold_sql: str,
) -> bool:
    """Lenient match — same row values regardless of column position/name.

    This catches the case where the agent returns the right data but ordered
    columns differently (e.g. ``name, dept, salary`` vs ``name, salary, dept``).
    The user's framework treats this as "kết quả bảng đúng" because the data
    answers the question; column order is cosmetic.
    """
    if not pred_rows and not gold_rows:
        return True
    if len(pred_rows) != len(gold_rows):
        return False
    pred_norm = [tuple(sorted(str(c) for c in row)) for row in pred_rows]
    gold_norm = [tuple(sorted(str(c) for c in row)) for row in gold_rows]
    if re.search(r"\bORDER\s+BY\b", gold_sql, re.IGNORECASE):
        return pred_norm == gold_norm
    return sorted(pred_norm) == sorted(gold_norm)


# ---------------------------------------------------------------------------
# Faithfulness + clarification
# ---------------------------------------------------------------------------


def _compute_faithfulness(
    final_answer: str,
    tool_outputs: list[ToolOutput],
) -> tuple[list[float], list[float], list[float], int, float | None]:
    """Return (answer_nums, matched, unmatched, tool_num_count, score|None)."""
    answer_nums = extract_numbers(final_answer)
    tool_text = "\n".join(o.content for o in tool_outputs)
    tool_nums = extract_numbers(tool_text)
    matched: list[float] = []
    unmatched: list[float] = []
    for n in answer_nums:
        if is_match(n, tool_nums):
            matched.append(n)
        else:
            unmatched.append(n)
    score = (len(matched) / len(answer_nums)) if answer_nums else None
    return answer_nums, matched, unmatched, len(tool_nums), score


_CLARIFY_CUES = (
    "bạn có thể",
    "có thể làm rõ",
    "cần làm rõ",
    "bạn muốn",
    "ý bạn là",
    "could you clarify",
    "do you mean",
    "which",
)


def _looks_like_clarification(final_answer: str, predicted_sql: str) -> bool:
    if predicted_sql:
        return False
    if not final_answer:
        return False
    low = final_answer.lower()
    if "?" not in low:
        return False
    return any(cue in low for cue in _CLARIFY_CUES)


# ---------------------------------------------------------------------------
# Run one question
# ---------------------------------------------------------------------------


def run_one_question(
    question: dict[str, Any],
    *,
    client: DatabaseClient,
    known_tables: set[str],
    model_name: str,
) -> QuestionResult:
    result = QuestionResult(
        question_id=int(question["id"]),
        question=str(question["question"]),
        category=str(question.get("category", "")),
        difficulty=str(question.get("difficulty", "")),
        expected_intent=str(question["expected_intent"]),
        strict_execution=bool(question.get("strict_execution", True)),
        gold_sql=str(question["gold_sql"]),
        model_name=model_name,
    )

    # 1. Routing
    decision = classify_intent(result.question)
    result.actual_intent = decision.intent
    result.actual_agent = decision.agent
    result.routing_confidence = float(decision.confidence)
    result.routing_method = decision.method
    result.routing_correct = decision.intent == result.expected_intent

    # 2. Agent invocation
    if decision.intent == "chat":
        # No agent; orchestrator would respond directly. Skip SQL pipeline.
        result.final_answer = "(orchestrator routed to chat; no agent invoked)"
        result.final_answer_present = True
        return _finalize_gold(result, client)

    agent_name = decision.agent
    try:
        agent = build_agent_by_name(agent_name, client=client)
    except Exception as exc:
        result.agent_error = f"build_agent_by_name failed: {exc}"
        return _finalize_gold(result, client)

    started = time.perf_counter()
    try:
        state = agent.invoke({"messages": [HumanMessage(content=result.question)]})
    except Exception as exc:
        result.agent_error = f"agent.invoke failed: {exc}"
        result.latency_seconds = round(time.perf_counter() - started, 3)
        return _finalize_gold(result, client)
    result.latency_seconds = round(time.perf_counter() - started, 3)

    messages = state.get("messages", [])

    # 3. Trace introspection
    tool_calls = _extract_tool_calls(messages)
    result.tools_called = [tc["name"] for tc in tool_calls]
    result.schema_use_called = "get_schema" in result.tools_called
    result.predicted_sql = _extract_last_executed_sql(tool_calls)
    tool_outputs = _extract_tool_outputs(messages)
    result.final_answer = _extract_final_answer(messages)
    result.final_answer_present = bool(result.final_answer)
    in_tok, out_tok = _extract_token_usage(messages)
    result.input_tokens = in_tok
    result.output_tokens = out_tok
    result.cost_usd = round(
        compute_cost_usd(input_tokens=in_tok, output_tokens=out_tok, model_name=model_name),
        6,
    )

    # 4. Execute predicted SQL
    if result.predicted_sql:
        pred_result, pred_error = _safe_execute(client, result.predicted_sql)
        result.execution_error = pred_error
        result.sql_execution_success = pred_error is None
        result.predicted_rows, result.predicted_columns = _rows_to_lists(pred_result)
    else:
        result.execution_error = "no SQL produced"
        result.sql_execution_success = False

    # 5. Hallucination
    refs, hallucinated = _detect_hallucinated_tables(result.predicted_sql, known_tables)
    result.referenced_tables = refs
    result.hallucinated_tables = hallucinated
    result.has_hallucination = bool(hallucinated)

    # 6. Faithfulness
    answer_nums, matched, unmatched, tool_n_count, score = _compute_faithfulness(
        result.final_answer, tool_outputs
    )
    result.answer_numbers = answer_nums
    result.tool_numbers_count = tool_n_count
    result.matched_numbers = matched
    result.unmatched_numbers = unmatched
    result.faithfulness_score = score
    result.clarification_asked = _looks_like_clarification(result.final_answer, result.predicted_sql)

    # 7. Gold comparison
    return _finalize_gold(result, client)


def _finalize_gold(result: QuestionResult, client: DatabaseClient) -> QuestionResult:
    gold_query, gold_error = _safe_execute(client, result.gold_sql)
    result.gold_rows, result.gold_columns = _rows_to_lists(gold_query)
    result.gold_error = gold_error
    if result.sql_execution_success:
        result.execution_match = _execution_match(
            result.predicted_rows, result.gold_rows, result.gold_sql
        )
        result.result_rowset_match = _result_rowset_match(
            result.predicted_rows, result.gold_rows, result.gold_sql
        )
        result.row_count_match = len(result.predicted_rows) == len(result.gold_rows)
    return result


# ---------------------------------------------------------------------------
# Summary printing
# ---------------------------------------------------------------------------


def _print_per_question_line(r: QuestionResult) -> None:
    intent_tag = "OK " if r.routing_correct else "MIS"
    exec_tag = "OK " if r.execution_match else ("RUN" if r.sql_execution_success else "ERR")
    sch_tag = "Y" if r.schema_use_called else "N"
    hall_tag = "Y" if r.has_hallucination else "N"
    faith_str = f"{r.faithfulness_score * 100:4.0f}%" if r.faithfulness_score is not None else "  -- "
    print(
        f"  Q{r.question_id:2d} [{r.difficulty[:6]:6}] "
        f"route={intent_tag}({r.actual_intent:>8}) "
        f"sch={sch_tag} exec={exec_tag} hall={hall_tag} "
        f"faith={faith_str} {r.latency_seconds:5.1f}s "
        f"${r.cost_usd:.4f}"
    )


def _aggregate(results: list[QuestionResult]) -> dict[str, Any]:
    n = len(results)
    if n == 0:
        return {}
    strict = [r for r in results if r.strict_execution]
    strict_n = len(strict)
    n_with_answer_nums = sum(1 for r in results if r.faithfulness_score is not None)
    faith_scores = [r.faithfulness_score for r in results if r.faithfulness_score is not None]
    return {
        "n_questions": n,
        "schema_use_rate": sum(1 for r in results if r.schema_use_called) / n,
        "sql_execution_success_rate": sum(1 for r in results if r.sql_execution_success) / n,
        "execution_accuracy_strict": (
            sum(1 for r in strict if r.execution_match) / strict_n if strict_n else None
        ),
        "execution_accuracy_strict_count": (
            f"{sum(1 for r in strict if r.execution_match)}/{strict_n}" if strict_n else "0/0"
        ),
        "execution_accuracy_lenient": (
            sum(1 for r in strict if r.result_rowset_match) / strict_n if strict_n else None
        ),
        "execution_accuracy_lenient_count": (
            f"{sum(1 for r in strict if r.result_rowset_match)}/{strict_n}" if strict_n else "0/0"
        ),
        "routing_accuracy": sum(1 for r in results if r.routing_correct) / n,
        "hallucination_rate": sum(1 for r in results if r.has_hallucination) / n,
        "clarification_rate": sum(1 for r in results if r.clarification_asked) / n,
        "final_answer_presence_rate": sum(1 for r in results if r.final_answer_present) / n,
        "faithfulness_macro": (
            sum(faith_scores) / len(faith_scores) if faith_scores else None
        ),
        "n_with_answer_numbers": n_with_answer_nums,
        "avg_latency_seconds": sum(r.latency_seconds for r in results) / n,
        "total_cost_usd": round(sum(r.cost_usd for r in results), 4),
        "total_input_tokens": sum(r.input_tokens for r in results),
        "total_output_tokens": sum(r.output_tokens for r in results),
    }


def _print_aggregate(agg: dict[str, Any]) -> None:
    def pct(v: float | None) -> str:
        return f"{v * 100:.1f}%" if v is not None else "n/a"

    print("\n=== Aggregate ===")
    print(f"  n_questions               : {agg['n_questions']}")
    print(f"  routing_accuracy          : {pct(agg['routing_accuracy'])}")
    print(f"  schema_use_rate           : {pct(agg['schema_use_rate'])}")
    print(f"  sql_execution_success     : {pct(agg['sql_execution_success_rate'])}")
    print(
        f"  execution_accuracy(strict): {pct(agg['execution_accuracy_strict'])} "
        f"({agg['execution_accuracy_strict_count']})  [positional column match]"
    )
    print(
        f"  execution_accuracy(lenient): {pct(agg['execution_accuracy_lenient'])} "
        f"({agg['execution_accuracy_lenient_count']}) [row data match, column-order agnostic]"
    )
    print(f"  hallucination_rate        : {pct(agg['hallucination_rate'])}")
    print(f"  final_answer_presence     : {pct(agg['final_answer_presence_rate'])}")
    print(
        f"  faithfulness(macro)       : {pct(agg['faithfulness_macro'])} "
        f"(on {agg['n_with_answer_numbers']}/{agg['n_questions']} questions with numbers in answer)"
    )
    print(f"  clarification_rate        : {pct(agg['clarification_rate'])}")
    print(f"  avg_latency_seconds       : {agg['avg_latency_seconds']:.2f}")
    print(
        f"  total_cost_usd            : ${agg['total_cost_usd']:.4f} "
        f"({agg['total_input_tokens']} in / {agg['total_output_tokens']} out tokens)"
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _select_questions(
    all_questions: list[dict[str, Any]],
    limit: int | None,
    ids: set[int] | None,
) -> list[dict[str, Any]]:
    if ids:
        return [q for q in all_questions if int(q["id"]) in ids]
    if limit is not None:
        return all_questions[:limit]
    return all_questions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N questions (smoke).")
    parser.add_argument("--ids", type=str, default=None, help="Comma-separated question ids to run.")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output JSONL path. Default benchmark_results/golden_hr_<ts>.jsonl",
    )
    args = parser.parse_args()

    payload = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    all_questions = payload["questions"]
    selected_ids: set[int] | None = None
    if args.ids:
        selected_ids = {int(s.strip()) for s in args.ids.split(",") if s.strip()}
    questions = _select_questions(all_questions, args.limit, selected_ids)

    if not questions:
        print("No questions selected.")
        return 1

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = args.output or (RESULTS_DIR / f"golden_hr_{int(time.time())}.jsonl")
    meta_path = out_path.with_suffix(".meta.json")

    client = get_client()
    client.check_connection()
    schema_info = client.introspect(SCHEMA_NAME)
    known_tables = {t.name.lower() for t in schema_info.tables}
    model_name = os.environ.get("OPENAI_MODEL", "unknown")

    print(f"Golden_hr benchmark — {len(questions)} questions, model={model_name}")
    print(f"  Output: {out_path}")
    print(f"  Schema: public ({len(known_tables)} tables)")

    results: list[QuestionResult] = []
    with out_path.open("w", encoding="utf-8") as f_out:
        for i, q in enumerate(questions, 1):
            print(f"\n[{i}/{len(questions)}] Q{q['id']}: {q['question']}")
            res = run_one_question(
                q, client=client, known_tables=known_tables, model_name=model_name
            )
            results.append(res)
            f_out.write(json.dumps(asdict(res), default=str, ensure_ascii=False) + "\n")
            f_out.flush()
            _print_per_question_line(res)

    agg = _aggregate(results)

    meta = {
        "run_started_unix": int(time.time()),
        "schema_source": payload.get("schema_source"),
        "database": payload.get("database"),
        "n_questions_total": len(all_questions),
        "n_questions_run": len(questions),
        "model_name": model_name,
        "schema_name": SCHEMA_NAME,
        "aggregate": agg,
    }
    meta_path.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )

    _print_aggregate(agg)
    print(f"\nResults: {out_path}")
    print(f"Meta   : {meta_path}")
    print(f"Render markdown: uv run python -m scripts.benchmark.golden_hr.report {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
