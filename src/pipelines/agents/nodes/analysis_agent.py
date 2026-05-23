from functools import lru_cache
from typing import Any

from langgraph.prebuilt import create_react_agent

from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.config import MODEL_NAME
from src.pipelines.agents.prompts.analysis import (
    ANALYSIS_FEW_SHOT_BLOCK,
    ANALYSIS_SYSTEM_PROMPT,
)
from src.pipelines.agents.tools.analysis_tools import build_analysis_tools
from src.pipelines.agents.tools.chart_tools import build_chart_tools
from src.pipelines.agents.tools.sql_tools import build_sql_tools
from src.services.model_providers import build_env_chat_model


def build_analysis_agent(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = 0.3,
    prompt: str = ANALYSIS_SYSTEM_PROMPT,
    enable_analysis_tools: bool = True,
    enable_few_shot: bool = True,
) -> Any:
    resolved_llm = llm or build_env_chat_model(model_ref=model or MODEL_NAME, task="analysis", temperature=temperature)
    db_client = client or get_client()
    tools = build_sql_tools(db_client) + build_chart_tools()
    if enable_analysis_tools:
        tools = tools + build_analysis_tools(db_client)
    final_prompt = prompt
    if enable_few_shot:
        # Append few-shot block AFTER the main prompt so the routing
        # heuristics there serve as a refresher right before the model
        # starts reasoning.
        final_prompt = prompt.rstrip() + "\n\n" + ANALYSIS_FEW_SHOT_BLOCK
    return create_react_agent(model=resolved_llm, tools=tools, prompt=final_prompt)


@lru_cache(maxsize=1)
def get_default_analysis_agent() -> Any:
    return build_analysis_agent()
