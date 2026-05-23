from __future__ import annotations

from typing import Any, Callable

from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.pipelines.agents.nodes.brainstorm_agent import build_brainstorm_agent
from src.pipelines.agents.nodes.planner_agent import build_planner_agent
from src.pipelines.agents.nodes.schema_advisor_agent import build_schema_advisor_agent
from src.pipelines.agents.nodes.sql_agent import build_sql_agent, build_sql_agent_structured_schema
from src.pipelines.agents.nodes.sql_agent_with_retry import build_sql_agent_with_retry
from src.pipelines.agents.profiles import (
    DEFAULT_AGENT_NAME,
    SQLAgentProfile,
    get_sql_agent_profile,
    list_sql_agent_profiles,
)


_BUILDERS: dict[str, Callable[..., Any]] = {
    "sql_agent_starter":     build_sql_agent,
    "sql_agent_with_retry":  build_sql_agent_with_retry,
    "sql_agent_structured_schema": build_sql_agent_structured_schema,
    "analysis_agent":        build_analysis_agent,
    "schema_advisor_agent":  build_schema_advisor_agent,
    "brainstorm_agent":      build_brainstorm_agent,
    "planner_agent":         build_planner_agent,
}


def build_agent_by_name(
    name: str = DEFAULT_AGENT_NAME,
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float | None = None,
) -> Any:
    profile = get_sql_agent_profile(name)
    builder = _BUILDERS.get(name, build_sql_agent)
    return builder(
        client=client,
        model=model or profile.model,
        llm=llm,
        temperature=profile.temperature if temperature is None else temperature,
        prompt=profile.prompt,
    )


def get_default_agent_name() -> str:
    return DEFAULT_AGENT_NAME


__all__ = [
    "SQLAgentProfile",
    "build_agent_by_name",
    "get_default_agent_name",
    "get_sql_agent_profile",
    "list_sql_agent_profiles",
]
