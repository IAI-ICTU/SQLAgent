from typing import TypedDict


class AgentState(TypedDict, total=False):
    messages: list
    last_sql: str | None
    last_result: str | None
    error: str | None
