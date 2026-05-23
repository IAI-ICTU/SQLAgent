from functools import lru_cache
from typing import Any

from langgraph.prebuilt import create_react_agent

from src.services.model_providers import build_env_chat_model
from src.pipelines.agents.config import MODEL_NAME, TEMPERATURE
from src.pipelines.agents.prompts.starter import STARTER_SYSTEM_PROMPT
from src.pipelines.agents.tools.sql_tools import build_sql_tools
from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient


def build_sql_agent(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = TEMPERATURE,
    prompt: str = STARTER_SYSTEM_PROMPT,
    schema_format: str = "markdown",
) -> Any:
    """
    Construct the SQL agent.

    Args:
        client: PostgreSQL client. Defaults to the module-level singleton.
        model: Override the OpenAI model name.
        temperature: Sampling temperature. Defaults to 0.1.
        prompt: System prompt used by the ReAct agent.
    """
    resolved_llm = llm or build_env_chat_model(model_ref=model or MODEL_NAME, task="sql", temperature=temperature)
    db_client = client or get_client()
    tools = build_sql_tools(db_client, schema_format=schema_format)
    return create_react_agent(model=resolved_llm, tools=tools, prompt=prompt)


def build_sql_agent_structured_schema(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = TEMPERATURE,
    prompt: str = STARTER_SYSTEM_PROMPT,
) -> Any:
    """SQL agent variant whose get_schema tool returns JSON instead of markdown."""
    return build_sql_agent(
        client=client,
        model=model,
        llm=llm,
        temperature=temperature,
        prompt=prompt,
        schema_format="json",
    )


@lru_cache(maxsize=1)
def get_default_sql_agent() -> Any:
    return build_sql_agent()


class _LazyAgentProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(get_default_sql_agent(), name)


sql_agent = _LazyAgentProxy()
