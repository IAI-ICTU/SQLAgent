"""Compound-task benchmark for the Analysis Agent.

Runs a question set against the Analysis Agent and measures three things:

1. **Tool routing accuracy** — did the agent invoke the SPECIFIC specialized
   tool the question is supposed to trigger (or, for negative cases,
   correctly avoid all specialized tools)?
2. **Specialized-tool usage rate** — how often the agent reaches for ANY
   of the three specialized analytical tools versus falling back to plain
   ``execute_sql``.
3. **Final-answer presence + tool-error rate** — did the agent finish
   with a non-empty natural-language answer and no specialized-tool error?

Two question sets are bundled (see ``analysis_questions.py``):
- ``sql_agents``: 5 smoke questions on the in-house schema.
- ``bird_financial``: 14 questions on the BIRD MINIDEV ``financial``
  Czech bank schema (~1.05M transactions). This is the headline
  experiment set — schema is unfamiliar to the agent (no fine-tuning),
  so good routing here demonstrates generalization.

Two conditions can be compared:
- **tools-on**: ``enable_analysis_tools=True`` (default — full system).
- **tools-off**: ``enable_analysis_tools=False`` (ablation — Analysis
  Agent has only ``get_schema``/``execute_sql``/``make_chart``).

Pass ``--compare`` to run both conditions back-to-back on the same
questions and print the side-by-side table — this is the table that
goes into the thesis chapter on compound analytical tasks.

Usage::

    # Smoke (5 questions, sql_agents)
    uv run python -m scripts.manual_test_analysis

    # Headline experiment (14 questions, BIRD financial, both conditions)
    uv run python -m scripts.manual_test_analysis --dataset bird_financial --compare \\
        --save reports/analysis_bird_financial.json

Requires:
- Postgres container running (``docker compose up -d postgres``)
- For ``bird_financial``: ``bird_minidev`` database imported via
  ``scripts.benchmark.convert_bird``
- LLM key configured in ``.env``
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, ToolMessage

from scripts.benchmark.analysis_questions import (
    DATASETS,
    EXECUTE_SQL_ONLY,
    SPECIALIZED_TOOLS,
    AnalysisQuestion,
    get_questions,
)
from src.adapters.database import DatabaseConnectionError, PostgresClient, get_client
from src.adapters.database.base import DatabaseClient
from src.core.observability import (
    build_runnable_config,
    flush_observability,
    get_langsmith_project,
    langsmith_is_enabled,
    langsmith_trace,
)
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.services.pricing import compute_cost_usd, format_cost_usd

load_dotenv(override=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
for noisy in ("httpx", "httpcore", "openai", "langsmith"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Per-question result type
# ---------------------------------------------------------------------------


@dataclass
class ToolOutput:
    """One ToolMessage's content + the tool that produced it."""

    tool_name: str
    content: str  # truncated to keep JSON small


@dataclass
class QuestionRunResult:
    question_id: int
    question: str
    expected_tool: str
    target_table: str
    tools_called: list[str] = field(default_factory=list)
    specialized_tools_called: list[str] = field(default_factory=list)
    expected_tool_used: bool = False
    routing_correct: bool = False  # True if expected_tool used (or for negative case, no specialized tool)
    final_answer: str = ""
    final_answer_present: bool = False
    tool_errors: list[str] = field(default_factory=list)
    tool_outputs: list[ToolOutput] = field(default_factory=list)  # for post-hoc faithfulness check
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model_name: str = ""
    elapsed_seconds: float = 0.0


# ---------------------------------------------------------------------------
# Client builders for the two question-set DBs
# ---------------------------------------------------------------------------


def build_client_for_dataset(dataset: str, *, pool_max_size: int = 5) -> DatabaseClient:
    """Return a DatabaseClient bound to the right Postgres database for the
    chosen question set. ``pool_max_size`` lets parallel callers size the
    connection pool to match the worker count (default 5 = sequential)."""
    if dataset == "sql_agents":
        return get_client()
    if dataset == "bird_financial":
        # BIRD's ``financial`` is one of 11 logical DBs that all share the
        # ``public`` schema in ``bird_minidev``. The agent will see all 75
        # BIRD tables — that's intentional here: it tests whether the
        # specialized tools' table arg routing remains stable on a wide
        # schema. (The numbered benchmark in scripts/benchmark filters via
        # allowed_tables; we deliberately do NOT here.)
        return PostgresClient(dbname="bird_minidev", max_size=pool_max_size)
    raise ValueError(f"Unsupported dataset '{dataset}' for client build")


# ---------------------------------------------------------------------------
# Message-trace introspection
# ---------------------------------------------------------------------------


def _extract_called_tools(messages: list) -> list[str]:
    called: list[str] = []
    for msg in messages:
        for tc in getattr(msg, "tool_calls", None) or []:
            name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", None)
            if name:
                called.append(str(name))
    return called


def _extract_tool_errors(messages: list) -> list[str]:
    """Pick out tool-result messages that look like errors — useful to flag
    tools that ran but returned an error string the agent had to handle."""
    errors: list[str] = []
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        content = str(getattr(msg, "content", "") or "")
        lowered = content.strip().lower()
        if lowered.startswith(("sql error:", "guardrail blocked sql:", "analysis tool error:", "chart tool error:")):
            errors.append(content[:200].replace("\n", " "))
    return errors


_TOOL_OUTPUT_MAX_CHARS = 6000  # cap per-tool to keep JSON file reasonable


def _extract_tool_outputs(messages: list) -> list[ToolOutput]:
    """Capture each ToolMessage's content (truncated) for post-hoc faithfulness check.

    We need the actual numbers/data the agent saw — these are what its final
    natural-language answer should be grounded in. Truncated to keep JSON small;
    6000 chars is enough for our typical execute_sql / specialized tool output.
    """
    outputs: list[ToolOutput] = []
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        name = getattr(msg, "name", "") or "unknown"
        raw = str(getattr(msg, "content", "") or "")
        if len(raw) > _TOOL_OUTPUT_MAX_CHARS:
            raw = raw[:_TOOL_OUTPUT_MAX_CHARS] + f"\n[...truncated from {len(raw)} chars]"
        outputs.append(ToolOutput(tool_name=str(name), content=raw))
    return outputs


def _extract_final_answer(messages: list) -> str:
    for msg in reversed(messages):
        if msg.__class__.__name__ != "AIMessage":
            continue
        content = getattr(msg, "content", "") or ""
        tool_calls = getattr(msg, "tool_calls", None) or []
        if content and not tool_calls:
            return str(content).strip()
    return ""


def _extract_token_usage(messages: list) -> tuple[int, int]:
    """Sum input/output tokens across all AIMessage usage_metadata."""
    in_tok = 0
    out_tok = 0
    for msg in messages:
        if msg.__class__.__name__ != "AIMessage":
            continue
        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok += int(usage.get("input_tokens", 0) or 0)
        out_tok += int(usage.get("output_tokens", 0) or 0)
    return in_tok, out_tok


def _format_messages_summary(messages: list) -> str:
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


# ---------------------------------------------------------------------------
# Per-question runner
# ---------------------------------------------------------------------------


def run_question(
    agent: Any,
    question: AnalysisQuestion,
    *,
    verbose: bool = False,
    dataset: str = "",
    condition: str = "",
    trace_project: str | None = None,
) -> QuestionRunResult:
    print(f"\n  Q{question.id}: {question.text}")
    print(f"    expected: {question.expected_tool}  (table: {question.target_table})")

    invoke_config = build_runnable_config(
        run_name=f"analysis_experiment:{dataset}:{condition}:Q{question.id}",
        tags=[
            "analysis_experiment",
            f"dataset:{dataset}",
            f"condition:{condition}",
            f"expected_tool:{question.expected_tool}",
            f"target_table:{question.target_table}",
            f"qid:{question.id}",
        ],
        metadata={
            "experiment": "compound_analytical_tasks",
            "dataset": dataset,
            "condition": condition,
            "question_id": question.id,
            "expected_tool": question.expected_tool,
            "target_table": question.target_table,
            "question_text": question.text,
        },
    )

    started = time.perf_counter()
    try:
        with langsmith_trace(project_name=trace_project):
            state = agent.invoke(
                {"messages": [HumanMessage(content=question.text)]},
                config=invoke_config,
            )
    except Exception as exc:
        elapsed = time.perf_counter() - started
        print(f"    AGENT ERROR: {exc}")
        return QuestionRunResult(
            question_id=question.id,
            question=question.text,
            expected_tool=question.expected_tool,
            target_table=question.target_table,
            tool_errors=[f"agent invoke crash: {exc}"],
            elapsed_seconds=round(elapsed, 2),
        )
    elapsed = time.perf_counter() - started

    messages = state.get("messages", [])
    called = _extract_called_tools(messages)
    specialized_called = [name for name in called if name in SPECIALIZED_TOOLS]
    tool_errors = _extract_tool_errors(messages)
    tool_outputs = _extract_tool_outputs(messages)
    final_answer = _extract_final_answer(messages)
    in_tok, out_tok = _extract_token_usage(messages)
    model_name = os.environ.get("OPENAI_MODEL", "")
    cost_usd = compute_cost_usd(input_tokens=in_tok, output_tokens=out_tok, model_name=model_name)

    if question.expected_tool == EXECUTE_SQL_ONLY:
        # Negative case: routing is "correct" iff agent did NOT use any
        # specialized tool.
        expected_tool_used = False
        routing_correct = len(specialized_called) == 0
    else:
        expected_tool_used = question.expected_tool in called
        routing_correct = expected_tool_used

    result = QuestionRunResult(
        question_id=question.id,
        question=question.text,
        expected_tool=question.expected_tool,
        target_table=question.target_table,
        tools_called=called,
        specialized_tools_called=specialized_called,
        expected_tool_used=expected_tool_used,
        routing_correct=routing_correct,
        final_answer=final_answer,
        final_answer_present=bool(final_answer),
        tool_errors=tool_errors,
        tool_outputs=tool_outputs,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cost_usd=cost_usd,
        model_name=model_name,
        elapsed_seconds=round(elapsed, 2),
    )

    print(f"    tools called    : {called or '(none)'}")
    print(f"    routing_correct : {routing_correct}")
    if tool_errors:
        print(f"    tool errors     : {tool_errors}")
    answer_preview = final_answer[:200].replace("\n", " ")
    if len(final_answer) > 200:
        answer_preview += "..."
    print(f"    answer          : {answer_preview or '(none)'}")
    print(
        f"    tokens / cost   : in={in_tok} out={out_tok} = {format_cost_usd(cost_usd)}"
    )
    print(f"    elapsed         : {elapsed:.2f}s")

    if verbose:
        print("    Message trace:")
        print(_format_messages_summary(messages))

    return result


# ---------------------------------------------------------------------------
# Condition runner (one full sweep through the dataset under one config)
# ---------------------------------------------------------------------------


@dataclass
class ConditionResult:
    condition: str  # "tools_on" | "tools_off"
    dataset: str
    results: list[QuestionRunResult] = field(default_factory=list)

    def routing_accuracy(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.routing_correct) / len(self.results)

    def specialized_tool_usage_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.specialized_tools_called) / len(self.results)

    def final_answer_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.final_answer_present) / len(self.results)

    def avg_elapsed_seconds(self) -> float:
        if not self.results:
            return 0.0
        return sum(r.elapsed_seconds for r in self.results) / len(self.results)

    def avg_input_tokens(self) -> float:
        return sum(r.input_tokens for r in self.results) / len(self.results) if self.results else 0.0

    def avg_output_tokens(self) -> float:
        return sum(r.output_tokens for r in self.results) / len(self.results) if self.results else 0.0

    def total_cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.results)

    def avg_cost_usd(self) -> float:
        return self.total_cost_usd() / len(self.results) if self.results else 0.0

    def cost_per_1k_queries_usd(self) -> float:
        return self.avg_cost_usd() * 1000


def _condition_label(enable_analysis_tools: bool, enable_few_shot: bool) -> str:
    if not enable_analysis_tools:
        return "tools_off"
    return "tools_on_few_shot" if enable_few_shot else "tools_on"


def run_condition(
    *,
    dataset: str,
    questions: list[AnalysisQuestion],
    enable_analysis_tools: bool,
    verbose: bool,
    enable_few_shot: bool = False,
    trace_project: str | None = None,
    parallelism: int = 1,
) -> ConditionResult:
    condition = _condition_label(enable_analysis_tools, enable_few_shot)
    parallelism = max(1, min(int(parallelism or 1), 8))
    print(f"\n{'='*80}")
    print(f"CONDITION: {condition}  (dataset={dataset}, n={len(questions)}, parallelism={parallelism})")
    print(f"{'='*80}")

    # Pool sized so every worker has 2-3 DB connections (get_schema + execute_sql may overlap).
    pool_size = max(5, parallelism * 3)
    client = build_client_for_dataset(dataset, pool_max_size=pool_size)
    try:
        client.check_connection()
    except DatabaseConnectionError as exc:
        raise SystemExit(f"Database connection failed for dataset={dataset}: {exc}")

    agent = build_analysis_agent(
        client=client,
        enable_analysis_tools=enable_analysis_tools,
        enable_few_shot=enable_few_shot,
    )

    cond = ConditionResult(condition=condition, dataset=dataset)
    if parallelism <= 1:
        # Sequential (existing path, unchanged for reproducibility).
        for q in questions:
            cond.results.append(
                run_question(
                    agent, q,
                    verbose=verbose,
                    dataset=dataset,
                    condition=condition,
                    trace_project=trace_project,
                )
            )
    else:
        # Parallel: ThreadPoolExecutor + sort by qid for deterministic order.
        from concurrent.futures import ThreadPoolExecutor, as_completed
        results_by_qid: dict[int, QuestionRunResult] = {}
        with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix=f"bench-{condition}") as ex:
            futures = {
                ex.submit(
                    run_question, agent, q,
                    verbose=verbose, dataset=dataset, condition=condition,
                    trace_project=trace_project,
                ): q for q in questions
            }
            for fut in as_completed(futures):
                q = futures[fut]
                try:
                    results_by_qid[q.id] = fut.result()
                except Exception as exc:
                    print(f"  Q{q.id} CRASHED in worker thread: {exc}")
                    results_by_qid[q.id] = QuestionRunResult(
                        question_id=q.id, question=q.text,
                        expected_tool=q.expected_tool, target_table=q.target_table,
                        tool_errors=[f"parallel worker crash: {exc}"],
                    )
        cond.results = [results_by_qid[q.id] for q in questions]
    return cond


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def print_condition_summary(cond: ConditionResult) -> None:
    print(f"\n--- {cond.condition} summary (dataset={cond.dataset}, n={len(cond.results)}) ---")
    print(f"{'Q':>3}  {'expected':>20}  {'route_ok':>9}  {'spec_used':>10}  {'ans?':>5}  {'errs':>5}  {'time':>6}  tools called")
    for r in cond.results:
        ok = "yes" if r.routing_correct else "no"
        spec = ", ".join(r.specialized_tools_called) or "-"
        if len(spec) > 30:
            spec = spec[:27] + "..."
        ans = "yes" if r.final_answer_present else "no"
        called = ", ".join(r.tools_called) or "-"
        if len(called) > 30:
            called = called[:27] + "..."
        print(
            f"{r.question_id:>3}  {r.expected_tool:>20}  {ok:>9}  {spec:>10}  "
            f"{ans:>5}  {len(r.tool_errors):>5}  {r.elapsed_seconds:>6.2f}  {called}"
        )

    print(
        f"\n  routing_accuracy        : {cond.routing_accuracy() * 100:.1f}% "
        f"({sum(1 for r in cond.results if r.routing_correct)}/{len(cond.results)})"
    )
    print(
        f"  specialized_tool_usage  : {cond.specialized_tool_usage_rate() * 100:.1f}% "
        f"({sum(1 for r in cond.results if r.specialized_tools_called)}/{len(cond.results)})"
    )
    print(
        f"  final_answer_rate       : {cond.final_answer_rate() * 100:.1f}% "
        f"({sum(1 for r in cond.results if r.final_answer_present)}/{len(cond.results)})"
    )
    print(f"  avg latency (sec)       : {cond.avg_elapsed_seconds():.2f}")
    print(
        f"  avg input/output tokens : {cond.avg_input_tokens():.0f} / {cond.avg_output_tokens():.0f}"
    )
    print(
        f"  cost (avg / total / 1k) : {format_cost_usd(cond.avg_cost_usd())} / "
        f"{format_cost_usd(cond.total_cost_usd())} / {format_cost_usd(cond.cost_per_1k_queries_usd(), decimals=2)}"
    )


def print_compare_table_n(conditions: list[ConditionResult]) -> None:
    """Side-by-side comparison across N conditions (≥ 2). Used by --ablation."""
    if not conditions:
        return
    dataset = conditions[0].dataset
    names = [c.condition for c in conditions]
    print(f"\n{'='*80}")
    print(f"ABLATION  (dataset={dataset}, n_conditions={len(conditions)})")
    print(f"{'='*80}")

    # Per-question routing matrix
    by_id: dict[int, list[QuestionRunResult]] = {}
    for cond in conditions:
        for r in cond.results:
            by_id.setdefault(r.question_id, []).append(r)

    name_w = max(8, *(len(n) for n in names))
    header = f"{'Q':>3}  {'expected':>20}  " + "  ".join(f"{n:>{name_w}}" for n in names)
    print(header)
    for qid in sorted(by_id):
        rs = by_id[qid]
        marks = []
        for r in rs:
            marks.append("yes" if r.routing_correct else "no")
        expected = rs[0].expected_tool
        print(f"{qid:>3}  {expected:>20}  " + "  ".join(f"{m:>{name_w}}" for m in marks))

    # Aggregated metrics row per condition
    print()
    print(f"{'metric':>26}  " + "  ".join(f"{n:>{name_w}}" for n in names))
    metric_funcs = [
        ("routing_accuracy",       "pct",  lambda c: c.routing_accuracy()),
        ("specialized_tool_usage", "pct",  lambda c: c.specialized_tool_usage_rate()),
        ("final_answer_rate",      "pct",  lambda c: c.final_answer_rate()),
        ("avg_latency_sec",        "sec",  lambda c: c.avg_elapsed_seconds()),
        ("avg_input_tokens",       "tok",  lambda c: c.avg_input_tokens()),
        ("avg_output_tokens",      "tok",  lambda c: c.avg_output_tokens()),
        ("avg_cost_usd",           "usd",  lambda c: c.avg_cost_usd()),
        ("total_cost_usd",         "usd",  lambda c: c.total_cost_usd()),
        ("cost_per_1k_queries",    "usd2", lambda c: c.cost_per_1k_queries_usd()),
    ]
    for metric, kind, fn in metric_funcs:
        vals = [fn(c) for c in conditions]
        if kind == "pct":
            cells = [f"{v * 100:.1f}%" for v in vals]
        elif kind == "usd":
            cells = [format_cost_usd(v) for v in vals]
        elif kind == "usd2":
            cells = [format_cost_usd(v, decimals=2) for v in vals]
        elif kind == "tok":
            cells = [f"{v:.0f}" for v in vals]
        else:
            cells = [f"{v:.2f}" for v in vals]
        print(f"{metric:>26}  " + "  ".join(f"{cell:>{name_w}}" for cell in cells))

    # Pairwise deltas vs first condition (typically baseline)
    if len(conditions) >= 2:
        baseline_name = conditions[0].condition
        print(f"\n  Δ vs {baseline_name!r}:")
        for cond in conditions[1:]:
            for metric, kind, fn in metric_funcs:
                d = fn(cond) - fn(conditions[0])
                if kind == "pct":
                    d_str = f"{d * 100:+.1f}pp"
                elif kind in ("usd", "usd2"):
                    sign = "+" if d >= 0 else ""
                    d_str = f"{sign}{format_cost_usd(d)}"
                elif kind == "tok":
                    d_str = f"{d:+.0f}"
                else:
                    d_str = f"{d:+.2f}"
                print(f"    {cond.condition:>22} :: {metric:<26} = {d_str}")


def print_compare_table(on: ConditionResult, off: ConditionResult) -> None:
    print(f"\n{'='*80}")
    print(f"COMPARE  (dataset={on.dataset})")
    print(f"{'='*80}")
    print(f"{'Q':>3}  {'expected':>20}  {'on:route':>9}  {'off:route':>10}  {'on:tools':>30}  {'off:tools':>30}")
    on_by_id = {r.question_id: r for r in on.results}
    off_by_id = {r.question_id: r for r in off.results}
    for qid in sorted(on_by_id):
        on_r = on_by_id[qid]
        off_r = off_by_id.get(qid)
        on_ok = "yes" if on_r.routing_correct else "no"
        off_ok = "yes" if (off_r and off_r.routing_correct) else "no"
        on_t = ", ".join(on_r.tools_called) or "-"
        off_t = ", ".join(off_r.tools_called) if off_r else "-"
        if len(on_t) > 30:
            on_t = on_t[:27] + "..."
        if len(off_t) > 30:
            off_t = off_t[:27] + "..."
        print(f"{qid:>3}  {on_r.expected_tool:>20}  {on_ok:>9}  {off_ok:>10}  {on_t:>30}  {off_t:>30}")

    print()
    metrics = [
        ("routing_accuracy",       on.routing_accuracy(),               off.routing_accuracy()),
        ("specialized_tool_usage", on.specialized_tool_usage_rate(),    off.specialized_tool_usage_rate()),
        ("final_answer_rate",      on.final_answer_rate(),              off.final_answer_rate()),
        ("avg_latency_sec",        on.avg_elapsed_seconds(),            off.avg_elapsed_seconds()),
    ]
    print(f"{'metric':>26}  {'tools_on':>10}  {'tools_off':>10}  {'delta':>10}")
    for name, on_val, off_val in metrics:
        suffix = "%" if "rate" in name or "accuracy" in name or "usage" in name else ""
        on_disp = f"{on_val * 100:.1f}{suffix}" if suffix else f"{on_val:.2f}"
        off_disp = f"{off_val * 100:.1f}{suffix}" if suffix else f"{off_val:.2f}"
        delta_val = on_val - off_val
        delta_disp = f"{delta_val * 100:+.1f}pp" if suffix else f"{delta_val:+.2f}"
        print(f"{name:>26}  {on_disp:>10}  {off_disp:>10}  {delta_disp:>10}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        choices=tuple(DATASETS.keys()),
        default="sql_agents",
        help="Question set to use. Default: sql_agents (smoke). Use bird_financial for the headline experiment.",
    )
    parser.add_argument(
        "--questions",
        nargs="+",
        type=int,
        default=None,
        help="Question IDs to run. Default: all in the chosen dataset.",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Run both conditions (tools_on and tools_off) and print a side-by-side comparison.",
    )
    parser.add_argument(
        "--ablation",
        action="store_true",
        help="Run all three conditions: tools_off, tools_on (no few-shot), tools_on_few_shot. Supersedes --compare.",
    )
    parser.add_argument(
        "--disable-analysis-tools",
        action="store_true",
        help="Run only the tools_off condition. Ignored when --compare or --ablation is set.",
    )
    parser.add_argument(
        "--few-shot",
        action="store_true",
        help="Inject the few-shot tool-routing block into the analysis prompt. Ignored when --compare or --ablation is set.",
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
        help="Optional path to save structured JSON results.",
    )
    parser.add_argument(
        "--parallelism",
        type=int,
        default=int(os.environ.get("BENCHMARK_PARALLELISM", "1")),
        help="Run questions in parallel within a condition. Default 1 (sequential). Max 8.",
    )
    args = parser.parse_args()

    all_questions = list(get_questions(args.dataset))
    if args.questions:
        selected = set(args.questions)
        questions = [q for q in all_questions if q.id in selected]
        if not questions:
            raise SystemExit(f"No questions match IDs {args.questions} in dataset '{args.dataset}'.")
    else:
        questions = all_questions

    trace_project = get_langsmith_project("benchmark")
    if args.ablation:
        mode_str = "ablation (tools_off + tools_on + tools_on_few_shot)"
    elif args.compare:
        mode_str = "compare (tools_on + tools_off)"
    else:
        flags = []
        if args.disable_analysis_tools:
            flags.append("tools off")
        if args.few_shot:
            flags.append("few-shot on")
        mode_str = ("single (" + ", ".join(flags) + ")") if flags else "single (tools on, no few-shot)"
    print(f"Dataset       : {args.dataset}  ({len(questions)} question(s))")
    print(f"Mode          : {mode_str}")
    if langsmith_is_enabled():
        print(f"LangSmith     : ON  (project={trace_project!r})")
    else:
        print("LangSmith     : OFF  (set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env to enable)")

    conditions: list[ConditionResult] = []
    try:
        if args.ablation:
            for tools_on, fs in [(False, False), (True, False), (True, True)]:
                cond = run_condition(
                    dataset=args.dataset, questions=questions,
                    enable_analysis_tools=tools_on,
                    enable_few_shot=fs,
                    verbose=args.verbose,
                    trace_project=trace_project,
                    parallelism=args.parallelism,
                )
                conditions.append(cond)
                print_condition_summary(cond)
            print_compare_table_n(conditions)
        elif args.compare:
            on = run_condition(
                dataset=args.dataset, questions=questions,
                enable_analysis_tools=True, verbose=args.verbose,
                trace_project=trace_project,
                parallelism=args.parallelism,
            )
            conditions.append(on)
            print_condition_summary(on)
            off = run_condition(
                dataset=args.dataset, questions=questions,
                enable_analysis_tools=False, verbose=args.verbose,
                trace_project=trace_project,
                parallelism=args.parallelism,
            )
            conditions.append(off)
            print_condition_summary(off)
            print_compare_table(on, off)
        else:
            cond = run_condition(
                dataset=args.dataset, questions=questions,
                enable_analysis_tools=not args.disable_analysis_tools,
                enable_few_shot=args.few_shot,
                verbose=args.verbose,
                trace_project=trace_project,
                parallelism=args.parallelism,
            )
            conditions.append(cond)
            print_condition_summary(cond)
    finally:
        flush_observability()

    if args.save:
        save_path = Path(args.save)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "dataset": args.dataset,
            "n_questions": len(questions),
            "conditions": [
                {
                    "condition": c.condition,
                    "metrics": {
                        "routing_accuracy": c.routing_accuracy(),
                        "specialized_tool_usage_rate": c.specialized_tool_usage_rate(),
                        "final_answer_rate": c.final_answer_rate(),
                        "avg_elapsed_seconds": c.avg_elapsed_seconds(),
                        "avg_input_tokens": c.avg_input_tokens(),
                        "avg_output_tokens": c.avg_output_tokens(),
                        "avg_cost_usd": c.avg_cost_usd(),
                        "total_cost_usd": c.total_cost_usd(),
                        "cost_per_1k_queries_usd": c.cost_per_1k_queries_usd(),
                    },
                    "results": [asdict(r) for r in c.results],
                }
                for c in conditions
            ],
        }
        with save_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        print(f"\nSaved results to {save_path}")


if __name__ == "__main__":
    main()
