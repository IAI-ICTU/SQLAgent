from functools import lru_cache
from typing import Any

from langgraph.prebuilt import create_react_agent

from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.config import MODEL_NAME
from src.pipelines.agents.prompts.schema_advisor import SCHEMA_ADVISOR_SYSTEM_PROMPT
from src.pipelines.agents.tools.sql_tools import build_schema_advisor_tools
from src.services.model_providers import build_env_chat_model


def build_schema_advisor_agent(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = 0.2,
    prompt: str = SCHEMA_ADVISOR_SYSTEM_PROMPT,
) -> Any:
    resolved_llm = llm or build_env_chat_model(model_ref=model or MODEL_NAME, task="schema", temperature=temperature)
    db_client = client or get_client()
    tools = build_schema_advisor_tools(db_client)
    return create_react_agent(model=resolved_llm, tools=tools, prompt=prompt)


@lru_cache(maxsize=1)
def get_default_schema_advisor_agent() -> Any:
    return build_schema_advisor_agent()
