"""Pydantic-style request/response models for the FastAPI router."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.domains.database import ColumnInfo, ForeignKeyInfo, QueryResult, SchemaInfo, TableInfo


# ---------------------------------------------------------------------------
# Schema introspection
# ---------------------------------------------------------------------------


class ColumnDTO(BaseModel):
    name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool
    default: str | None = None


class ForeignKeyDTO(BaseModel):
    column: str
    ref_table: str
    ref_column: str


class TableDTO(BaseModel):
    name: str
    schema_name: str = Field(alias="schema")
    columns: list[ColumnDTO]
    foreign_keys: list[ForeignKeyDTO]
    row_count: int | None = None
    is_internal: bool = False

    model_config = {"populate_by_name": True}


class SchemaDTO(BaseModel):
    schema_name: str = Field(alias="schema")
    tables: list[TableDTO]

    model_config = {"populate_by_name": True}


def serialize_column(c: ColumnInfo) -> ColumnDTO:
    return ColumnDTO(
        name=c.name,
        data_type=c.data_type,
        is_nullable=c.is_nullable,
        is_primary_key=c.is_primary_key,
        default=c.default,
    )


def serialize_fk(f: ForeignKeyInfo) -> ForeignKeyDTO:
    return ForeignKeyDTO(column=f.column, ref_table=f.ref_table, ref_column=f.ref_column)


def serialize_table(t: TableInfo, *, is_internal: bool = False) -> TableDTO:
    return TableDTO(
        name=t.name,
        schema=t.schema,
        columns=[serialize_column(c) for c in t.columns],
        foreign_keys=[serialize_fk(f) for f in t.foreign_keys],
        row_count=t.row_count,
        is_internal=is_internal,
    )


def serialize_schema(s: SchemaInfo, *, internal_tables: set[str] | None = None) -> SchemaDTO:
    internal_tables = internal_tables or set()
    return SchemaDTO(
        schema=s.schema,
        tables=[
            serialize_table(t, is_internal=t.name.lower() in internal_tables)
            for t in s.tables
        ],
    )


class QueryResultDTO(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool = False
    sql: str | None = None


def serialize_query_result(result: QueryResult, sql: str | None = None) -> QueryResultDTO:
    return QueryResultDTO(
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        truncated=result.truncated,
        sql=sql,
    )


# ---------------------------------------------------------------------------
# Query / agent invocation
# ---------------------------------------------------------------------------


AgentName = Literal["sql", "analysis", "schema", "brainstorm", "planner"]
IntentName = Literal["chat", "sql", "analysis", "schema", "brainstorm", "planner"]
ModelOverrideKey = Literal["orchestrator", "sql", "analysis", "schema", "brainstorm", "planner"]


class PlannerPlanStepDTO(BaseModel):
    step_id: int = Field(ge=1, le=20)
    description: str = Field(min_length=1, max_length=1200)
    agent_type: Literal["sql", "analysis"]
    depends_on: list[int] = Field(default_factory=list)


class QueryRequest(BaseModel):
    """A natural-language question for the orchestrator to dispatch."""

    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default="default-thread", min_length=1, max_length=120)
    user_id: str = Field(default="demo-user", min_length=1, max_length=120)
    memory_enabled: bool = True
    force_agent: AgentName | None = None
    model_overrides: dict[ModelOverrideKey, str] = Field(default_factory=dict)
    approved_plan: list[PlannerPlanStepDTO] | None = None
    history: list[dict[str, str]] = Field(default_factory=list)


class AgentRequest(BaseModel):
    """Direct invocation of a specific agent (bypasses the orchestrator)."""

    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default="default-thread", min_length=1, max_length=120)
    user_id: str = Field(default="demo-user", min_length=1, max_length=120)
    memory_enabled: bool = True
    model: str | None = Field(default=None, max_length=120)
    approved_plan: list[PlannerPlanStepDTO] | None = None
    history: list[dict[str, str]] = Field(default_factory=list)


class PlannerPlanRequest(BaseModel):
    """Plan-only request used for human-in-the-loop approval."""

    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default="default-thread", min_length=1, max_length=120)
    user_id: str = Field(default="demo-user", min_length=1, max_length=120)
    memory_enabled: bool = True
    model: str | None = Field(default=None, max_length=120)
    history: list[dict[str, str]] = Field(default_factory=list)


class PlannerPlanResponse(BaseModel):
    question: str
    steps: list[PlannerPlanStepDTO]
    errors: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    model: str | None = None


class RouteResponse(BaseModel):
    intent: IntentName
    agent: str
    confidence: float
    reason: str
    method: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: dict[str, Any]
