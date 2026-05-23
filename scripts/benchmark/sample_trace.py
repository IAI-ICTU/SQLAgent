"""Capture detailed trace of ONE benchmark question for UI visualization.

Outputs a structured JSON trace showing:
- System prompt (what the agent sees)
- User question
- For compound: every tool call + tool result + AI thinking message
- For planner: phase-by-phase (plan → step1 → step2 → ... → aggregate)
  with each phase's prompts/inputs/outputs + specialist inner trace

Usage::

    uv run python -m scripts.benchmark.sample_trace \\
        --kind compound \\
        --condition tools_on_few_shot \\
        --question-id 1 \\
        --out reports/runs/sample_compound_q1.json

    uv run python -m scripts.benchmark.sample_trace \\
        --kind planner \\
        --condition planner_agent \\
        --question-id 1 \\
        --out reports/runs/sample_planner_q1.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage

from scripts.benchmark.analysis_questions import (
    BIRD_FINANCIAL_MULTI_STEP_QUESTIONS,
    get_questions,
)
from src.adapters.database import PostgresClient
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.pipelines.agents.nodes.planner_agent import (
    _format_prior_results,
    _safe_parse_plan,
    DEFAULT_MAX_STEPS,
)
from src.pipelines.agents.prompts.analysis import (
    ANALYSIS_FEW_SHOT_BLOCK,
    ANALYSIS_SYSTEM_PROMPT,
)
from src.pipelines.agents.prompts.planner import (
    PLANNER_AGGREGATOR_PROMPT,
    PLANNER_SYSTEM_PROMPT,
)
from src.pipelines.agents.config import MODEL_NAME
from src.services.model_providers import build_env_chat_model
from src.services.pricing import compute_cost_usd

load_dotenv(override=True)


# ---------------------------------------------------------------------------
# Trace data model
# ---------------------------------------------------------------------------


@dataclass
class TraceItem:
    """One item within a phase: a message or a tool result."""
    type: str  # system_message | human_message | ai_message | tool_message
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_name: str | None = None
    tool_call_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class TracePhase:
    """A logical phase of the run."""
    phase: str  # react_loop | plan | step | aggregate
    title: str  # human-friendly label
    description: str = ""
    step_id: int | None = None
    agent_type: str | None = None  # for planner steps
    items: list[TraceItem] = field(default_factory=list)


@dataclass
class Trace:
    kind: str
    question_id: int
    question_text: str
    condition: str
    started_at: float
    elapsed_seconds: float = 0.0
    phases: list[TracePhase] = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    cost_usd: float = 0.0
    model_name: str = ""
    # Result metadata for context
    result_meta: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Message → TraceItem converter
# ---------------------------------------------------------------------------


def message_to_items(messages: list[Any], drop_system: bool = False) -> list[TraceItem]:
    """Convert a list of LangChain messages to trace items."""
    items: list[TraceItem] = []
    for msg in messages:
        cls = msg.__class__.__name__
        content = ""
        raw = getattr(msg, "content", "")
        if isinstance(raw, str):
            content = raw
        elif isinstance(raw, list):
            parts: list[str] = []
            for p in raw:
                if isinstance(p, dict):
                    parts.append(str(p.get("text", p)))
                else:
                    parts.append(str(p))
            content = "\n".join(parts)
        else:
            content = str(raw)

        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok = int(usage.get("input_tokens", 0) or 0)
        out_tok = int(usage.get("output_tokens", 0) or 0)

        if cls == "SystemMessage":
            if drop_system:
                continue
            items.append(TraceItem(type="system_message", content=content))
        elif cls == "HumanMessage":
            items.append(TraceItem(type="human_message", content=content))
        elif cls == "AIMessage":
            tcs = []
            for tc in getattr(msg, "tool_calls", None) or []:
                tcs.append({
                    "id": tc.get("id"),
                    "name": tc.get("name"),
                    "args": tc.get("args", {}),
                })
            items.append(TraceItem(
                type="ai_message",
                content=content,
                tool_calls=tcs,
                input_tokens=in_tok,
                output_tokens=out_tok,
            ))
        elif cls == "ToolMessage":
            items.append(TraceItem(
                type="tool_message",
                content=content,
                tool_name=getattr(msg, "name", None),
                tool_call_id=getattr(msg, "tool_call_id", None),
            ))
        else:
            items.append(TraceItem(type=f"unknown:{cls}", content=content))
    return items


def sum_usage(items: list[TraceItem]) -> tuple[int, int]:
    return (
        sum(it.input_tokens for it in items),
        sum(it.output_tokens for it in items),
    )


# ---------------------------------------------------------------------------
# Compound runner
# ---------------------------------------------------------------------------


def trace_compound(
    question_id: int | None,
    condition: str,
    dataset: str = "bird_financial",
    custom_text: str | None = None,
) -> Trace:
    """Run a compound trace. Either pick a preset question_id from the dataset,
    or pass custom_text for an ad-hoc free-form question."""
    if custom_text and custom_text.strip():
        q_id = question_id if question_id is not None else 0
        q_text = custom_text.strip()
        expected_tool = "(custom — no ground truth)"
        target_table = "(custom)"
    else:
        questions = list(get_questions(dataset))
        q = next((x for x in questions if x.id == question_id), None)
        if q is None:
            raise SystemExit(f"Question id={question_id} not found in dataset {dataset}")
        q_id, q_text = q.id, q.text
        expected_tool, target_table = q.expected_tool, q.target_table

    # Condition → flags
    enable_tools = condition in ("tools_on", "tools_on_few_shot")
    enable_few_shot = condition == "tools_on_few_shot"

    # System prompt (what the agent sees)
    sys_prompt = ANALYSIS_SYSTEM_PROMPT
    if enable_few_shot:
        sys_prompt = sys_prompt.rstrip() + "\n\n" + ANALYSIS_FEW_SHOT_BLOCK

    client = PostgresClient(dbname="bird_minidev")
    agent = build_analysis_agent(
        client=client, enable_analysis_tools=enable_tools, enable_few_shot=enable_few_shot,
    )

    started = time.time()
    state = agent.invoke({"messages": [HumanMessage(content=q_text)]})
    elapsed = time.time() - started

    messages = state.get("messages", [])
    raw_items = message_to_items(messages, drop_system=True)
    # Prepend system prompt (create_react_agent doesn't put it in state.messages)
    items = [TraceItem(type="system_message", content=sys_prompt)] + raw_items

    in_tok, out_tok = sum_usage(items)
    model = os.environ.get("OPENAI_MODEL", "")
    cost = compute_cost_usd(input_tokens=in_tok, output_tokens=out_tok, model_name=model)

    # Result meta
    tools_called: list[str] = []
    for it in items:
        if it.type == "ai_message" and it.tool_calls:
            for tc in it.tool_calls:
                tools_called.append(tc.get("name", ""))
    specialized = [t for t in tools_called if t in {"detect_anomalies", "compare_periods", "decompose_change"}]
    final_answer = ""
    for it in reversed(items):
        if it.type == "ai_message" and not it.tool_calls and it.content:
            final_answer = it.content
            break

    is_custom = bool(custom_text and custom_text.strip())
    if is_custom:
        expected_tool_used = None
        routing_correct = None
    elif expected_tool == "execute_sql_only":
        routing_correct = len(specialized) == 0
        expected_tool_used = False
    else:
        expected_tool_used = expected_tool in tools_called
        routing_correct = expected_tool_used

    return Trace(
        kind="compound",
        question_id=q_id,
        question_text=q_text,
        condition=condition,
        started_at=started,
        elapsed_seconds=round(elapsed, 2),
        phases=[
            TracePhase(
                phase="react_loop",
                title=f"Analysis Agent ReAct loop ({condition})",
                description=f"Single agent invocation with tools={'on' if enable_tools else 'off'}, few_shot={'on' if enable_few_shot else 'off'}{' [CUSTOM question]' if is_custom else ''}",
                items=items,
            ),
        ],
        total_input_tokens=in_tok,
        total_output_tokens=out_tok,
        cost_usd=round(cost, 6),
        model_name=model,
        result_meta={
            "expected_tool": expected_tool,
            "target_table": target_table,
            "is_custom": is_custom,
            "tools_called": tools_called,
            "specialized_tools_called": specialized,
            "expected_tool_used": expected_tool_used,
            "routing_correct": routing_correct,
            "final_answer": final_answer[:500] + ("..." if len(final_answer) > 500 else ""),
        },
    )


# ---------------------------------------------------------------------------
# Planner runner (re-implements supervisor pattern to instrument each phase)
# ---------------------------------------------------------------------------


def trace_planner(
    question_id: int | None,
    condition: str = "planner_agent",
    custom_text: str | None = None,
) -> Trace:
    is_custom = bool(custom_text and custom_text.strip())
    if is_custom:
        q_id = question_id if question_id is not None else 0
        q_text = custom_text.strip()
        expected_steps: list[tuple[str, str]] = []
    else:
        q = next((x for x in BIRD_FINANCIAL_MULTI_STEP_QUESTIONS if x.id == question_id), None)
        if q is None:
            raise SystemExit(f"Multi-step question id={question_id} not found")
        q_id, q_text = q.id, q.text
        expected_steps = list(q.expected_steps)
    expected_agent_types = [step[0] for step in expected_steps]

    client = PostgresClient(dbname="bird_minidev")
    model = os.environ.get("OPENAI_MODEL", "")
    started = time.time()
    phases: list[TracePhase] = []

    if condition == "analysis_agent_few_shot":
        # Run as single-agent baseline (no planner). Same as compound but on multi-step question.
        agent = build_analysis_agent(client=client, enable_analysis_tools=True, enable_few_shot=True)
        sys_prompt = ANALYSIS_SYSTEM_PROMPT.rstrip() + "\n\n" + ANALYSIS_FEW_SHOT_BLOCK
        state = agent.invoke({"messages": [HumanMessage(content=q_text)]})
        msgs = state.get("messages", [])
        raw = message_to_items(msgs, drop_system=True)
        items = [TraceItem(type="system_message", content=sys_prompt)] + raw
        phases.append(TracePhase(
            phase="react_loop",
            title="Single agent ReAct (baseline)",
            description=f"analysis_agent_few_shot with full question in context, no decomposition{' [CUSTOM]' if is_custom else ''}",
            items=items,
        ))
        in_tok, out_tok = sum_usage(items)
        final_answer = ""
        for it in reversed(items):
            if it.type == "ai_message" and not it.tool_calls and it.content:
                final_answer = it.content; break
    else:
        # ---- planner_agent ----
        # Phase 1: plan
        planner_llm = build_env_chat_model(
            model_ref=model or MODEL_NAME, task="planner", temperature=0.0,
        )
        plan_sys = PLANNER_SYSTEM_PROMPT
        plan_user = f"Decompose this question into steps:\n\n{q_text}"
        plan_response = planner_llm.invoke([
            SystemMessage(content=plan_sys),
            HumanMessage(content=plan_user),
        ])
        plan_raw = (
            plan_response.content if isinstance(plan_response.content, str) else str(plan_response.content)
        )
        plan_usage = getattr(plan_response, "usage_metadata", None) or {}
        plan_items = [
            TraceItem(type="system_message", content=plan_sys),
            TraceItem(type="human_message", content=plan_user),
            TraceItem(
                type="ai_message", content=plan_raw,
                input_tokens=int(plan_usage.get("input_tokens", 0) or 0),
                output_tokens=int(plan_usage.get("output_tokens", 0) or 0),
            ),
        ]
        plan = _safe_parse_plan(plan_raw)
        plan = plan[:DEFAULT_MAX_STEPS]
        for i, st in enumerate(plan, start=1):
            st.setdefault("step_id", i)
            st.setdefault("agent_type", "sql")
            st.setdefault("depends_on", [])
            st.setdefault("description", "(no description)")
        phases.append(TracePhase(
            phase="plan", title="Phase 1 — Plan (Planner LLM)",
            description=f"Decomposed into {len(plan)} step(s): {[s.get('agent_type') for s in plan]}",
            items=plan_items,
        ))

        # Phase 2..N+1: each step
        analysis_specialist = build_analysis_agent(
            client=client, enable_analysis_tools=True, enable_few_shot=True,
        )
        # SQL specialist: lazy import to avoid heavy boot if not needed
        from src.pipelines.agents.nodes.sql_agent_with_retry import build_sql_agent_with_retry
        sql_specialist = build_sql_agent_with_retry(client=client)

        step_results: dict[int, str] = {}
        for step in plan:
            sid = int(step.get("step_id"))
            agent_type = step.get("agent_type", "sql").lower()
            description = step.get("description", "")
            prior_context = _format_prior_results(plan, step_results, step)
            specialist_input = (
                f"User's original question: {q_text}\n\n"
                f"{prior_context}\n\n"
                f"Now execute this step ({sid}/{len(plan)}):\n{description}"
            )
            agent = sql_specialist if agent_type == "sql" else analysis_specialist
            specialist_sys = ANALYSIS_SYSTEM_PROMPT.rstrip() + "\n\n" + ANALYSIS_FEW_SHOT_BLOCK if agent_type == "analysis" else "(SQL agent system prompt — see src/pipelines/agents/prompts/starter.py)"
            res_state = agent.invoke({"messages": [HumanMessage(content=specialist_input)]})
            inner_msgs = res_state.get("messages", [])
            inner_items = [TraceItem(type="system_message", content=specialist_sys)] + message_to_items(inner_msgs, drop_system=True)
            # Capture step's final answer
            step_answer = ""
            for it in reversed(inner_items):
                if it.type == "ai_message" and not it.tool_calls and it.content:
                    step_answer = it.content; break
            step_results[sid] = step_answer or "(no answer)"

            phases.append(TracePhase(
                phase="step", title=f"Phase {sid + 1} — Step {sid}/{len(plan)} ({agent_type})",
                description=f"Description: {description}",
                step_id=sid, agent_type=agent_type, items=inner_items,
            ))

        # Phase N+2: aggregate
        agg_sys = PLANNER_AGGREGATOR_PROMPT
        result_block = "\n\n".join(
            f"### Step {s.get('step_id')} (agent: {s.get('agent_type')})\n"
            f"Task: {s.get('description')}\n"
            f"Result: {step_results.get(int(s.get('step_id', -1)), '(missing)')}"
            for s in plan
        )
        agg_user = (
            f"User's question: {q_text}\n\n"
            f"Step results:\n{result_block}\n\n"
            f"Now produce the final answer."
        )
        agg_response = planner_llm.invoke([
            SystemMessage(content=agg_sys),
            HumanMessage(content=agg_user),
        ])
        agg_raw = (
            agg_response.content if isinstance(agg_response.content, str) else str(agg_response.content)
        )
        agg_usage = getattr(agg_response, "usage_metadata", None) or {}
        agg_items = [
            TraceItem(type="system_message", content=agg_sys),
            TraceItem(type="human_message", content=agg_user),
            TraceItem(
                type="ai_message", content=agg_raw,
                input_tokens=int(agg_usage.get("input_tokens", 0) or 0),
                output_tokens=int(agg_usage.get("output_tokens", 0) or 0),
            ),
        ]
        phases.append(TracePhase(
            phase="aggregate", title=f"Phase {len(plan) + 2} — Aggregate (Planner LLM)",
            description="Combine step results into final natural-language answer",
            items=agg_items,
        ))

        final_answer = agg_raw
        # Sum tokens across all phases
        in_tok = 0; out_tok = 0
        for ph in phases:
            a, b = sum_usage(ph.items)
            in_tok += a; out_tok += b

    elapsed = time.time() - started
    cost = compute_cost_usd(input_tokens=in_tok, output_tokens=out_tok, model_name=model)
    return Trace(
        kind="planner",
        question_id=q_id,
        question_text=q_text,
        condition=condition,
        started_at=started,
        elapsed_seconds=round(elapsed, 2),
        phases=phases,
        total_input_tokens=in_tok,
        total_output_tokens=out_tok,
        cost_usd=round(cost, 6),
        model_name=model,
        result_meta={
            "expected_step_count": len(expected_steps),
            "expected_agent_types": expected_agent_types,
            "expected_steps": expected_steps,
            "is_custom": is_custom,
            "final_answer": final_answer[:500] + ("..." if len(final_answer) > 500 else ""),
        },
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def list_questions(kind: str) -> list[dict[str, Any]]:
    if kind == "compound":
        return [{"id": q.id, "text": q.text, "expected_tool": q.expected_tool, "target_table": q.target_table}
                for q in get_questions("bird_financial")]
    elif kind == "planner":
        return [{"id": q.id, "text": q.text, "expected_steps": q.expected_steps}
                for q in BIRD_FINANCIAL_MULTI_STEP_QUESTIONS]
    return []


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", choices=["compound", "planner"], required=True)
    p.add_argument("--condition", required=False, default=None,
                   help="compound: tools_off|tools_on|tools_on_few_shot. planner: planner_agent|analysis_agent_few_shot.")
    p.add_argument("--question-id", type=int, required=False, default=None,
                   help="Preset question ID from dataset. Skip when using --question-text.")
    p.add_argument("--question-text", type=str, required=False, default=None,
                   help="Ad-hoc question text. When set, --question-id is ignored (no ground truth).")
    p.add_argument("--out", required=False, default=None, help="Write JSON trace here.")
    p.add_argument("--list", action="store_true", help="List available questions for this kind and exit.")
    args = p.parse_args()

    if args.list:
        qs = list_questions(args.kind)
        out = {"kind": args.kind, "questions": qs}
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Wrote {args.out}")
        else:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    if args.question_id is None and not args.question_text:
        raise SystemExit("Either --question-id or --question-text required (or use --list)")

    condition = args.condition or ("tools_on_few_shot" if args.kind == "compound" else "planner_agent")
    if args.kind == "compound":
        trace = trace_compound(args.question_id, condition, custom_text=args.question_text)
    else:
        trace = trace_planner(args.question_id, condition, custom_text=args.question_text)

    payload = asdict(trace)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Trace → {out_path}")
        print(f"  phases: {len(trace.phases)}  |  items: {sum(len(p.items) for p in trace.phases)}")
        print(f"  tokens in/out: {trace.total_input_tokens}/{trace.total_output_tokens}  |  ${trace.cost_usd:.4f}")
        print(f"  elapsed: {trace.elapsed_seconds}s")
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
