"""Multi-step (compound) benchmark for the supervisor-pattern Planner.

Runs the 6 multi-step BIRD financial questions through TWO conditions:

- ``planner_agent``: full supervisor pattern (plan → execute_steps → aggregate)
- ``analysis_agent_few_shot``: single-agent baseline with all specialized
  tools + few-shot prompt (the strongest single agent we have)

For each question we record:

- did the planner produce a plan with ≥ expected number of steps
- which agents were dispatched
- final answer text + tokens + cost
- presence of step errors
- LangSmith trace metadata for cross-comparison

The output JSON is consumed by the report writer in
`reports/planner_compound_task_report.md`.

Usage::

    uv run python -m scripts.manual_test_planner --save reports/planner_bird_multistep.json
    uv run python -m scripts.manual_test_planner --questions 1 --verbose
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
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from scripts.benchmark.analysis_questions import (
    BIRD_FINANCIAL_MULTI_STEP_QUESTIONS,
    MultiStepQuestion,
)
from src.adapters.database import DatabaseConnectionError, PostgresClient
from src.core.observability import (
    build_runnable_config,
    flush_observability,
    get_langsmith_project,
    langsmith_is_enabled,
    langsmith_trace,
)
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.pipelines.agents.nodes.planner_agent import build_planner_agent
from src.pipelines.agents.nodes.sql_agent_with_retry import build_sql_agent_with_retry
from src.services.pricing import compute_cost_usd, format_cost_usd

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s | %(message)s")
for noisy in ("httpx", "httpcore", "openai", "langsmith"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Per-question result
# ---------------------------------------------------------------------------


@dataclass
class QuestionPlannerResult:
    question_id: int
    question: str
    expected_step_count: int
    expected_agent_types: list[str]  # ["sql", "analysis"] etc.
    # Planner-only fields:
    plan_step_count: int = 0
    plan_agent_types: list[str] = field(default_factory=list)
    plan_matches_expected_count: bool = False
    plan_matches_expected_agent_mix: bool = False
    step_errors_count: int = 0
    # Common fields:
    final_answer: str = ""
    final_answer_present: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    elapsed_seconds: float = 0.0
    crashed: bool = False


@dataclass
class ConditionPlannerResult:
    condition: str  # "planner_agent" | "analysis_agent_few_shot"
    results: list[QuestionPlannerResult] = field(default_factory=list)

    def final_answer_rate(self) -> float:
        return sum(1 for r in self.results if r.final_answer_present) / len(self.results) if self.results else 0.0

    def avg_elapsed_seconds(self) -> float:
        return sum(r.elapsed_seconds for r in self.results) / len(self.results) if self.results else 0.0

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

    def crash_rate(self) -> float:
        return sum(1 for r in self.results if r.crashed) / len(self.results) if self.results else 0.0

    # Planner-only metrics — return 0 if condition isn't planner.
    def plan_count_match_rate(self) -> float:
        return (
            sum(1 for r in self.results if r.plan_matches_expected_count) / len(self.results)
            if self.results else 0.0
        )

    def plan_agent_mix_match_rate(self) -> float:
        return (
            sum(1 for r in self.results if r.plan_matches_expected_agent_mix) / len(self.results)
            if self.results else 0.0
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_token_usage(messages: list) -> tuple[int, int]:
    in_tok, out_tok = 0, 0
    for msg in messages:
        if msg.__class__.__name__ != "AIMessage":
            continue
        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok += int(usage.get("input_tokens", 0) or 0)
        out_tok += int(usage.get("output_tokens", 0) or 0)
    return in_tok, out_tok


def _extract_final_answer(messages: list) -> str:
    for msg in reversed(messages):
        if msg.__class__.__name__ != "AIMessage":
            continue
        content = getattr(msg, "content", "") or ""
        tool_calls = getattr(msg, "tool_calls", None) or []
        if content and not tool_calls:
            return str(content).strip()
    return ""


def _format_messages_summary(messages: list) -> str:
    parts = []
    for msg in messages:
        cls = msg.__class__.__name__
        content = str(getattr(msg, "content", "") or "").replace("\n", " ")[:200]
        if isinstance(msg, ToolMessage):
            parts.append(f"  [Tool/{getattr(msg, 'name', '?')}] {content}")
        else:
            tool_calls = getattr(msg, "tool_calls", None) or []
            tail = ""
            if tool_calls:
                names = [tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", None) for tc in tool_calls]
                tail = f" -> tool_calls: {names}"
            parts.append(f"  [{cls}] {content}{tail}")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Per-condition runners
# ---------------------------------------------------------------------------


def _run_planner_question(
    planner: Any,
    q: MultiStepQuestion,
    *,
    trace_project: str | None,
    verbose: bool,
) -> QuestionPlannerResult:
    expected_count = len(q.expected_steps)
    expected_agents = [step[0] for step in q.expected_steps]

    invoke_config = build_runnable_config(
        run_name=f"planner_experiment:bird_financial:planner:Q{q.id}",
        tags=[
            "planner_experiment",
            "dataset:bird_financial_multistep",
            "condition:planner",
            f"qid:{q.id}",
            f"expected_step_count:{expected_count}",
        ],
        metadata={
            "experiment": "planner_compound_multistep",
            "condition": "planner_agent",
            "question_id": q.id,
            "expected_step_count": expected_count,
            "expected_agent_types": expected_agents,
            "question_text": q.text,
        },
    )

    started = time.perf_counter()
    crashed = False
    state: dict[str, Any] = {}
    try:
        with langsmith_trace(project_name=trace_project):
            state = planner.invoke(
                {"messages": [HumanMessage(content=q.text)]},
                config=invoke_config,
            )
    except Exception as exc:
        crashed = True
        print(f"    PLANNER CRASH: {exc}")
        elapsed = time.perf_counter() - started
        return QuestionPlannerResult(
            question_id=q.id, question=q.text,
            expected_step_count=expected_count,
            expected_agent_types=expected_agents,
            elapsed_seconds=round(elapsed, 2),
            crashed=True,
        )
    elapsed = time.perf_counter() - started

    plan = state.get("plan", []) or []
    plan_agent_types = [str(s.get("agent_type", "?")) for s in plan]
    step_errors = state.get("step_errors", []) or []
    messages = state.get("messages", [])
    # Planner accumulates tokens internally on state (specialists' usage is
    # invisible to the outer messages list — we MUST read state fields).
    in_tok = int(state.get("total_input_tokens", 0))
    out_tok = int(state.get("total_output_tokens", 0))
    cost_usd = compute_cost_usd(
        input_tokens=in_tok, output_tokens=out_tok,
        model_name=os.environ.get("OPENAI_MODEL", ""),
    )
    final_answer = _extract_final_answer(messages)

    plan_count_ok = len(plan) == expected_count
    # Mix match: same multiset (count + types), regardless of order
    plan_mix_ok = sorted(plan_agent_types) == sorted(expected_agents)

    if verbose:
        print(_format_messages_summary(messages))

    return QuestionPlannerResult(
        question_id=q.id, question=q.text,
        expected_step_count=expected_count,
        expected_agent_types=expected_agents,
        plan_step_count=len(plan),
        plan_agent_types=plan_agent_types,
        plan_matches_expected_count=plan_count_ok,
        plan_matches_expected_agent_mix=plan_mix_ok,
        step_errors_count=len(step_errors),
        final_answer=final_answer,
        final_answer_present=bool(final_answer),
        input_tokens=in_tok, output_tokens=out_tok,
        cost_usd=cost_usd,
        elapsed_seconds=round(elapsed, 2),
        crashed=False,
    )


def _run_analysis_baseline_question(
    analysis_agent: Any,
    q: MultiStepQuestion,
    *,
    trace_project: str | None,
    verbose: bool,
) -> QuestionPlannerResult:
    expected_count = len(q.expected_steps)
    expected_agents = [step[0] for step in q.expected_steps]

    invoke_config = build_runnable_config(
        run_name=f"planner_experiment:bird_financial:baseline:Q{q.id}",
        tags=[
            "planner_experiment",
            "dataset:bird_financial_multistep",
            "condition:analysis_baseline",
            f"qid:{q.id}",
        ],
        metadata={
            "experiment": "planner_compound_multistep",
            "condition": "analysis_agent_few_shot",
            "question_id": q.id,
            "expected_step_count": expected_count,
            "question_text": q.text,
        },
    )

    started = time.perf_counter()
    crashed = False
    state: dict[str, Any] = {}
    try:
        with langsmith_trace(project_name=trace_project):
            state = analysis_agent.invoke(
                {"messages": [HumanMessage(content=q.text)]},
                config=invoke_config,
            )
    except Exception as exc:
        crashed = True
        print(f"    BASELINE CRASH: {exc}")
        elapsed = time.perf_counter() - started
        return QuestionPlannerResult(
            question_id=q.id, question=q.text,
            expected_step_count=expected_count,
            expected_agent_types=expected_agents,
            elapsed_seconds=round(elapsed, 2),
            crashed=True,
        )
    elapsed = time.perf_counter() - started

    messages = state.get("messages", [])
    in_tok, out_tok = _extract_token_usage(messages)
    cost_usd = compute_cost_usd(
        input_tokens=in_tok, output_tokens=out_tok,
        model_name=os.environ.get("OPENAI_MODEL", ""),
    )
    final_answer = _extract_final_answer(messages)

    if verbose:
        print(_format_messages_summary(messages))

    return QuestionPlannerResult(
        question_id=q.id, question=q.text,
        expected_step_count=expected_count,
        expected_agent_types=expected_agents,
        # Baseline doesn't have a plan — leave plan_* fields zeroed.
        final_answer=final_answer,
        final_answer_present=bool(final_answer),
        input_tokens=in_tok, output_tokens=out_tok,
        cost_usd=cost_usd,
        elapsed_seconds=round(elapsed, 2),
        crashed=False,
    )


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _print_question_summary(label: str, r: QuestionPlannerResult) -> None:
    print(f"\n  Q{r.question_id} [{label}]: {r.question[:90]}...")
    if "planner" in label:
        plan_str = "+".join(r.plan_agent_types) if r.plan_agent_types else "(empty)"
        exp_str = "+".join(r.expected_agent_types)
        print(f"    plan         : {r.plan_step_count} steps ({plan_str}) | expected {r.expected_step_count} ({exp_str})")
        print(f"    count match  : {r.plan_matches_expected_count}    mix match: {r.plan_matches_expected_agent_mix}")
        print(f"    step errors  : {r.step_errors_count}")
    print(f"    final ans    : {'yes' if r.final_answer_present else 'NO'}{' (CRASH)' if r.crashed else ''}")
    answer_preview = r.final_answer[:200].replace("\n", " ")
    if len(r.final_answer) > 200:
        answer_preview += "..."
    print(f"    answer       : {answer_preview or '(none)'}")
    print(f"    tokens/cost  : in={r.input_tokens} out={r.output_tokens} = {format_cost_usd(r.cost_usd)}")
    print(f"    elapsed      : {r.elapsed_seconds:.2f}s")


def _print_condition_summary(cond: ConditionPlannerResult) -> None:
    print(f"\n--- {cond.condition} aggregate (n={len(cond.results)}) ---")
    print(f"  final_answer_rate    : {cond.final_answer_rate() * 100:.1f}%")
    print(f"  crash_rate           : {cond.crash_rate() * 100:.1f}%")
    if any(r.plan_step_count > 0 for r in cond.results):
        print(f"  plan_count_match     : {cond.plan_count_match_rate() * 100:.1f}%")
        print(f"  plan_agent_mix_match : {cond.plan_agent_mix_match_rate() * 100:.1f}%")
    print(f"  avg latency (sec)    : {cond.avg_elapsed_seconds():.2f}")
    print(f"  avg in/out tokens    : {cond.avg_input_tokens():.0f} / {cond.avg_output_tokens():.0f}")
    print(
        f"  cost (avg/total/1k)  : {format_cost_usd(cond.avg_cost_usd())} / "
        f"{format_cost_usd(cond.total_cost_usd())} / "
        f"{format_cost_usd(cond.cost_per_1k_queries_usd(), decimals=2)}"
    )


def _print_compare(planner_cond: ConditionPlannerResult, baseline_cond: ConditionPlannerResult) -> None:
    print(f"\n{'='*80}\nCOMPARE  planner_agent vs analysis_agent_few_shot\n{'='*80}")
    metrics: list[tuple[str, str, Any, Any]] = [
        ("final_answer_rate",     "pct",  planner_cond.final_answer_rate(),     baseline_cond.final_answer_rate()),
        ("crash_rate",            "pct",  planner_cond.crash_rate(),            baseline_cond.crash_rate()),
        ("avg_latency_sec",       "sec",  planner_cond.avg_elapsed_seconds(),   baseline_cond.avg_elapsed_seconds()),
        ("avg_input_tokens",      "tok",  planner_cond.avg_input_tokens(),      baseline_cond.avg_input_tokens()),
        ("avg_output_tokens",     "tok",  planner_cond.avg_output_tokens(),     baseline_cond.avg_output_tokens()),
        ("avg_cost_usd",          "usd",  planner_cond.avg_cost_usd(),          baseline_cond.avg_cost_usd()),
        ("total_cost_usd",        "usd",  planner_cond.total_cost_usd(),        baseline_cond.total_cost_usd()),
        ("cost_per_1k_queries",   "usd2", planner_cond.cost_per_1k_queries_usd(), baseline_cond.cost_per_1k_queries_usd()),
    ]
    print(f"{'metric':>26}  {'planner':>14}  {'baseline':>14}  {'Δ planner-baseline':>22}")
    for name, kind, p, b in metrics:
        if kind == "pct":
            cells = (f"{p * 100:.1f}%", f"{b * 100:.1f}%", f"{(p - b) * 100:+.1f}pp")
        elif kind == "sec":
            cells = (f"{p:.2f}", f"{b:.2f}", f"{p - b:+.2f}")
        elif kind == "tok":
            cells = (f"{p:.0f}", f"{b:.0f}", f"{p - b:+.0f}")
        elif kind == "usd":
            sign = "+" if p - b >= 0 else ""
            cells = (format_cost_usd(p), format_cost_usd(b), f"{sign}{format_cost_usd(p - b)}")
        else:  # usd2
            sign = "+" if p - b >= 0 else ""
            cells = (
                format_cost_usd(p, decimals=2),
                format_cost_usd(b, decimals=2),
                f"{sign}{format_cost_usd(p - b, decimals=2)}",
            )
        print(f"{name:>26}  {cells[0]:>14}  {cells[1]:>14}  {cells[2]:>22}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", nargs="+", type=int, default=None,
                        help="Question IDs to run (1..6). Default: all.")
    parser.add_argument("--verbose", action="store_true",
                        help="Print full message trace per question.")
    parser.add_argument("--save", type=str, default=None,
                        help="Save structured JSON results.")
    parser.add_argument("--planner-only", action="store_true",
                        help="Skip the analysis_agent baseline condition.")
    parser.add_argument("--parallelism", type=int,
                        default=int(os.environ.get("BENCHMARK_PARALLELISM", "1")),
                        help="Run questions in parallel within a condition. Default 1. Max 8.")
    args = parser.parse_args()

    selected = set(args.questions) if args.questions else None
    questions = [q for q in BIRD_FINANCIAL_MULTI_STEP_QUESTIONS if selected is None or q.id in selected]
    if not questions:
        raise SystemExit(f"No questions match {args.questions}")
    parallelism = max(1, min(int(args.parallelism or 1), 8))

    trace_project = get_langsmith_project("benchmark")
    print(f"Dataset       : bird_financial_multistep ({len(questions)} questions)")
    print(f"Conditions    : planner_agent" + ("" if args.planner_only else " + analysis_agent_few_shot"))
    if langsmith_is_enabled():
        print(f"LangSmith     : ON  (project={trace_project!r})")
    else:
        print("LangSmith     : OFF")

    # Pool sized for parallel: each worker may need 2-3 conns concurrently.
    client = PostgresClient(dbname="bird_minidev", max_size=max(5, parallelism * 3))
    try:
        client.check_connection()
    except DatabaseConnectionError as exc:
        raise SystemExit(f"DB connection failed: {exc}")

    # Build specialists ONCE so planner + baseline share them — fair comparison
    sql_agent = build_sql_agent_with_retry(client=client)
    analysis_agent_for_planner = build_analysis_agent(client=client, enable_few_shot=True)
    planner = build_planner_agent(
        client=client, sql_agent=sql_agent, analysis_agent=analysis_agent_for_planner,
    )

    # The baseline reuses the SAME analysis_agent instance with few-shot —
    # same prompt + tools as what the planner dispatches to. Apples-to-apples.
    baseline_agent = analysis_agent_for_planner

    planner_cond = ConditionPlannerResult(condition="planner_agent")
    baseline_cond = ConditionPlannerResult(condition="analysis_agent_few_shot")

    def _run_pool(label: str, runner_fn, agent_obj) -> list:
        """Run questions sequentially or via ThreadPoolExecutor."""
        if parallelism <= 1:
            out = []
            for q in questions:
                r = runner_fn(agent_obj, q, trace_project=trace_project, verbose=args.verbose)
                _print_question_summary(label, r)
                out.append(r)
            return out
        from concurrent.futures import ThreadPoolExecutor, as_completed
        by_qid = {}
        with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix=f"planner-{label}") as ex:
            futures = {
                ex.submit(runner_fn, agent_obj, q, trace_project=trace_project, verbose=args.verbose): q
                for q in questions
            }
            for fut in as_completed(futures):
                q = futures[fut]
                try:
                    r = fut.result()
                    by_qid[q.id] = r
                    _print_question_summary(label, r)
                except Exception as exc:
                    print(f"  Q{q.id} CRASHED in worker: {exc}")
                    by_qid[q.id] = QuestionPlannerResult(
                        question_id=q.id, question=q.text,
                        expected_step_count=len(q.expected_steps),
                        expected_agent_types=[step[0] for step in q.expected_steps],
                        crashed=True,
                    )
        return [by_qid[q.id] for q in questions]

    try:
        print(f"\n{'='*80}\nCONDITION 1/2: planner_agent  (parallelism={parallelism})\n{'='*80}")
        planner_cond.results = _run_pool("planner", _run_planner_question, planner)
        _print_condition_summary(planner_cond)

        if not args.planner_only:
            print(f"\n{'='*80}\nCONDITION 2/2: analysis_agent_few_shot (baseline)  (parallelism={parallelism})\n{'='*80}")
            baseline_cond.results = _run_pool("baseline", _run_analysis_baseline_question, baseline_agent)
            _print_condition_summary(baseline_cond)
            _print_compare(planner_cond, baseline_cond)
    finally:
        flush_observability()
        client.close()

    if args.save:
        save_path = Path(args.save)
        save_path.parent.mkdir(parents=True, exist_ok=True)

        def _condition_payload(c: ConditionPlannerResult) -> dict[str, Any]:
            return {
                "condition": c.condition,
                "metrics": {
                    "final_answer_rate": c.final_answer_rate(),
                    "crash_rate": c.crash_rate(),
                    "plan_count_match_rate": c.plan_count_match_rate(),
                    "plan_agent_mix_match_rate": c.plan_agent_mix_match_rate(),
                    "avg_elapsed_seconds": c.avg_elapsed_seconds(),
                    "avg_input_tokens": c.avg_input_tokens(),
                    "avg_output_tokens": c.avg_output_tokens(),
                    "avg_cost_usd": c.avg_cost_usd(),
                    "total_cost_usd": c.total_cost_usd(),
                    "cost_per_1k_queries_usd": c.cost_per_1k_queries_usd(),
                },
                "results": [asdict(r) for r in c.results],
            }

        payload = {
            "dataset": "bird_financial_multistep",
            "n_questions": len(questions),
            "conditions": [_condition_payload(planner_cond)] +
                          ([_condition_payload(baseline_cond)] if not args.planner_only else []),
        }
        save_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved results to {save_path}")


if __name__ == "__main__":
    main()
