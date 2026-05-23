from functools import lru_cache
from typing import Any

from langgraph.prebuilt import create_react_agent

from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.config import MODEL_NAME
from src.pipelines.agents.prompts.brainstorm import BRAINSTORM_SYSTEM_PROMPT
from src.pipelines.agents.tools.sql_tools import build_brainstorm_tools
from src.services.model_providers import build_env_chat_model


def build_brainstorm_agent(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = 0.6,
    prompt: str = BRAINSTORM_SYSTEM_PROMPT,
) -> Any:
    resolved_llm = llm or build_env_chat_model(model_ref=model or MODEL_NAME, task="brainstorm", temperature=temperature)
    db_client = client or get_client()
    tools = build_brainstorm_tools(db_client)
    return create_react_agent(model=resolved_llm, tools=tools, prompt=prompt)


@lru_cache(maxsize=1)
def get_default_brainstorm_agent() -> Any:
    return build_brainstorm_agent()
