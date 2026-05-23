"""
Entry point — run a single natural-language question through the SQL agent.

Usage::

    python main.py
    python main.py "How many active employees are in Engineering?"
    python main.py --agent sql_agent_starter "How many active employees are in Engineering?"
    python main.py --list-agents
"""
import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv

from src.adapters.database import DatabaseConnectionError, get_client
from src.core.configs import config
from src.core.observability import (
    build_runnable_config,
    flush_observability,
    get_langsmith_project,
    langsmith_trace,
    merge_metadata,
    merge_tags,
)
from src.pipelines.agents.profiles import DEFAULT_AGENT_NAME, list_sql_agent_profiles
from src.pipelines.agents.registry import build_agent_by_name

load_dotenv(override=True)


DEFAULT_QUESTION = "How many active employees work in the Engineering department?"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one SQL agent profile against a question.")
    parser.add_argument("question", nargs="*", help="Natural-language question to answer.")
    parser.add_argument(
        "--agent",
        default=DEFAULT_AGENT_NAME,
        help="Agent profile name to run.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the model for the selected agent profile.",
    )
    parser.add_argument(
        "--list-agents",
        action="store_true",
        help="Print the available SQL agent profiles and exit.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.list_agents:
        print("Available SQL agent profiles:\n")
        for profile in list_sql_agent_profiles():
            print(f"- {profile.name}: {profile.description}")
        return

    question = " ".join(args.question) or DEFAULT_QUESTION

    print(f"\n>>> Question: {question}\n")
    print(f">>> Agent: {args.agent}\n")

    try:
        get_client().check_connection()
    except DatabaseConnectionError as exc:
        print(f"Database connection failed:\n{exc}")
        raise SystemExit(1)

    agent = build_agent_by_name(args.agent, model=args.model)
    trace_tags = merge_tags(["cli", "agent", args.agent])
    trace_metadata = merge_metadata(
        {
            "entrypoint": "main.py",
            "agent_name": args.agent,
            "model_override": args.model or "",
            "postgres_db": config.POSTGRES_DB,
        }
    )
    invoke_config = build_runnable_config(
        run_name=f"cli:{args.agent}",
        tags=trace_tags,
        metadata=trace_metadata,
    )

    try:
        with langsmith_trace(project_name=get_langsmith_project("app")):
            result = agent.invoke({"messages": [("user", question)]}, config=invoke_config)
    finally:
        flush_observability()

    for msg in result["messages"]:
        role = msg.__class__.__name__
        content = getattr(msg, "content", "")
        tool_calls = getattr(msg, "tool_calls", None)
        print(f"--- {role} ---")
        if content:
            print(content)
        if tool_calls:
            for tc in tool_calls:
                name = tc.get("name") if isinstance(tc, dict) else tc.name
                args = tc.get("args") if isinstance(tc, dict) else tc.args
                print(f"[tool call] {name}({args})")
        print()


if __name__ == "__main__":
    main()
