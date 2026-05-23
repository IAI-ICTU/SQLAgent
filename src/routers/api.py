"""
FastAPI router for the multi-agent NL-to-SQL system.

Endpoints
---------

- `GET  /api/health`            — connectivity check (DB ping).
- `GET  /api/schema`            — JSON-serialized schema introspection.
- `GET  /api/agents`            — list available agent profiles.
- `POST /api/route`             — orchestrator decision only (no execution).
- `POST /api/query`             — orchestrator decides + streams the chosen agent (SSE).
- `POST /api/agents/{name}`     — directly stream a specific agent (SSE).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database import (
    DatabaseConnectionError,
    get_client,
)
from src.adapters.database.base import DatabaseClient
from src.auth.db import get_session
from src.auth.deps import active_db_client, current_user, require_chat_run
from src.auth.models import User
from src.auth.roles import Role
from src.core.configs import llm_config
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.pipelines.agents.nodes.planner_agent import (
    build_planner_agent,
    generate_planner_decision,
    prepare_planner_context,
)
from src.pipelines.agents.nodes.sql_agent_with_retry import build_sql_agent_with_retry
from src.pipelines.agents.profiles import get_sql_agent_profile, list_sql_agent_profiles
from src.pipelines.agents.registry import build_agent_by_name
from src.routers.schemas import (
    AgentRequest,
    AgentName,
    HealthResponse,
    PlannerPlanRequest,
    PlannerPlanResponse,
    QueryResultDTO,
    QueryRequest,
    RouteResponse,
    SchemaDTO,
    serialize_query_result,
    serialize_schema,
)
from src.routers.streaming import (
    AGENT_FOR_INTENT,
    classify_intent,
    friendly_llm_error,
    sse_event,
    stream_agent_events,
    strip_noop_schema_sql_artifacts,
    strip_sql_artifacts,
)
from src.services.guardrails import GuardrailDecision, get_guardrail_manager
from src.services.knowledge import KnowledgeService
from src.services.db_freshness import DB_FRESHNESS_METADATA_KEY, DatabaseFreshnessSignal, build_database_freshness_signal
from src.services.memory import get_memory_manager
from src.services.model_providers import ModelProviderError, build_user_chat_model
from src.services.schema_visibility import filter_internal_schema, internal_table_names, is_internal_table
from src.services.workspaces import WorkspaceContext

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["agents"])


_SHORT_TO_PROFILE: dict[AgentName, str] = {
    "sql":        "sql_agent_with_retry",
    "analysis":   "analysis_agent",
    "schema":     "schema_advisor_agent",
    "brainstorm": "brainstorm_agent",
    "planner":    "planner_agent",
}

# Keys allowed in QueryRequest.model_overrides — the routed agent's short
# name plus the orchestrator (used by classify_intent's LLM fallback and the
# direct chat stream).
_MODEL_OVERRIDE_KEYS: frozenset[str] = frozenset(_SHORT_TO_PROFILE.keys()) | {"orchestrator"}
_MAX_HISTORY_MESSAGES = 8
_MAX_HISTORY_MESSAGE_CHARS = 1200
_MAX_CONTEXT_BLOCK_CHARS = 12000
_FRESHNESS_REQUIRED_TOOLS: dict[str, set[str]] = {
    "sql": {"execute_sql"},
    "analysis": {"execute_sql"},
    "schema": {"get_schema"},
    "brainstorm": {"get_schema"},
    # Planner invokes specialist agents internally; nested tool calls are not
    # guaranteed to surface as top-level SSE tool events, so do not enforce a
    # single freshness tool at this wrapper layer.
    "planner": set(),
}


def _implicit_model_ref(user: User) -> str | None:
    if str(getattr(user, "model_provider_mode", "direct") or "direct").lower() == "openrouter":
        return None
    return llm_config.sql_model


async def _build_user_agent_llm(
    db: AsyncSession,
    user: User,
    *,
    short_name: str,
    model_ref: str | None,
    temperature: float,
    max_tokens: int | None = None,
) -> Any:
    has_explicit_model = bool(model_ref)
    return await build_user_chat_model(
        db,
        user,
        model_ref=model_ref or _implicit_model_ref(user),
        task=short_name,
        temperature=temperature,
        max_tokens=max_tokens,
        allow_unregistered_openai=not has_explicit_model,
    )


async def _build_runtime_agent(
    *,
    db: AsyncSession,
    user: User,
    client: DatabaseClient,
    profile: str,
    short_name: str,
    primary_llm: Any,
    primary_model_ref: str | None,
    model_overrides: dict[str, str] | None = None,
) -> Any:
    """Build an app-runtime agent using the current user's provider keys.

    Most agents can be built by injecting one user-scoped LLM. Planner is a
    supervisor graph, so its internal SQL/Analysis specialists must also be
    constructed with user-scoped LLMs; otherwise UI/API traffic can accidentally
    fall back to environment credentials.
    """
    if profile != "planner_agent":
        return build_agent_by_name(profile, client=client, model=primary_model_ref or None, llm=primary_llm)

    overrides = model_overrides or {}
    planner_profile = get_sql_agent_profile("planner_agent")
    sql_profile = get_sql_agent_profile("sql_agent_with_retry")
    analysis_profile = get_sql_agent_profile("analysis_agent")

    sql_model_ref = overrides.get("sql") or primary_model_ref
    analysis_model_ref = overrides.get("analysis") or primary_model_ref
    sql_llm = await _build_user_agent_llm(
        db,
        user,
        short_name="sql",
        model_ref=sql_model_ref,
        temperature=sql_profile.temperature,
    )
    analysis_llm = await _build_user_agent_llm(
        db,
        user,
        short_name="analysis",
        model_ref=analysis_model_ref,
        temperature=analysis_profile.temperature,
    )
    sql_agent = build_sql_agent_with_retry(
        client=client,
        model=sql_model_ref,
        llm=sql_llm,
        temperature=sql_profile.temperature,
        prompt=sql_profile.prompt,
    )
    analysis_agent = build_analysis_agent(
        client=client,
        model=analysis_model_ref,
        llm=analysis_llm,
        temperature=analysis_profile.temperature,
        prompt=analysis_profile.prompt,
        enable_few_shot=True,
    )
    return build_planner_agent(
        client=client,
        model=primary_model_ref,
        llm=primary_llm,
        temperature=planner_profile.temperature,
        prompt=planner_profile.prompt,
        sql_agent=sql_agent,
        analysis_agent=analysis_agent,
    )


CHAT_SYSTEM_PROMPT = """You are the conversational mode of SQL Agents.
Talk naturally with the user and follow their language/style instructions.
Stay within the SQL Agents product scope: short greetings, capability questions, and language/style instructions.
Do not claim you queried the database, do not call tools, and do not invent database results.
Do not answer general programming, creative writing, news, medical, legal, finance, travel, or other non-database questions.
If the user asks for multi-step planning, tell them to turn on Plan mode. If they ask for database facts, SQL generation, analysis, schema advice, or brainstorming, briefly ask them to make that data task explicit so the router can use the right agent.
"""

SCOPE_REFUSAL_TEXT = (
    "Câu hỏi của bạn nằm ngoài phạm vi của hệ thống NL-to-SQL này. "
    "Tôi chỉ có thể giúp về: truy vấn dữ liệu, phân tích kết quả, "
    "tư vấn schema, hoặc gợi ý câu hỏi dữ liệu. "
    "Bạn có thể đặt một câu hỏi về dữ liệu trong database không?"
)

SCOPE_SUGGESTIONS = [
    "Có bao nhiêu nhân viên?",
    "Phân tích xu hướng lương theo phòng ban",
    "Schema public có những bảng nào?",
]


# ---------------------------------------------------------------------------
# Health & schema
# ---------------------------------------------------------------------------


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    db_status: dict = {"connected": False}
    try:
        get_client().check_connection()
        db_status = {"connected": True}
        return HealthResponse(status="ok", database=db_status)
    except DatabaseConnectionError as exc:
        db_status = {"connected": False, "error": str(exc)}
        return HealthResponse(status="degraded", database=db_status)


@router.get("/schema", response_model=SchemaDTO)
def get_schema(
    schema: str = "public",
    include_internal: bool = False,
    user: User = Depends(current_user),
    client: DatabaseClient = Depends(active_db_client),
) -> SchemaDTO:
    if include_internal and user.role != Role.ADMIN:
        raise HTTPException(status_code=403, detail="admin role required")
    try:
        info = client.introspect(schema)
    except DatabaseConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("schema introspection failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not include_internal:
        info = filter_internal_schema(info)
    return serialize_schema(info, internal_tables=internal_table_names() if include_internal else None)


@router.get("/tables/preview", response_model=QueryResultDTO)
def preview_table(
    table: str,
    schema: str = "public",
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    client: DatabaseClient = Depends(active_db_client),
) -> QueryResultDTO:
    if user.role != Role.ADMIN and is_internal_table(table):
        raise HTTPException(status_code=404, detail=f"table '{table}' not found in schema '{schema}'")
    try:
        info = client.introspect(schema)
        table_info = next((t for t in info.tables if t.name == table), None)
        if table_info is None:
            raise HTTPException(status_code=404, detail=f"table '{table}' not found in schema '{info.schema}'")

        sql = _preview_sql(client, info.schema, table_info.name, limit)
        result = client.execute_sql(sql, limit=limit)
    except HTTPException:
        raise
    except DatabaseConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("table preview failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return serialize_query_result(result, sql=sql)


def _preview_sql(client: DatabaseClient, schema: str, table: str, limit: int) -> str:
    client_name = type(client).__name__.lower()
    double_quote = '"'
    if "mysql" in client_name:
        from_clause = f"{_quote_identifier(schema, '`')}.{_quote_identifier(table, '`')}"
    elif "sqlite" in client_name:
        from_clause = _quote_identifier(table, double_quote)
    else:
        from_clause = f"{_quote_identifier(schema, double_quote)}.{_quote_identifier(table, double_quote)}"
    return f"SELECT * FROM {from_clause} LIMIT {int(limit)}"


def _quote_identifier(value: str, quote: str) -> str:
    escaped = value.replace(quote, quote * 2)
    return f"{quote}{escaped}{quote}"


# ---------------------------------------------------------------------------
# Agent registry
# ---------------------------------------------------------------------------


@router.get("/agents")
def list_agents(_user: User = Depends(current_user)) -> dict:
    profiles = list_sql_agent_profiles()
    return {
        "agents": [
            {
                "name": p.name,
                "description": p.description,
                "model": p.model,
                "temperature": p.temperature,
            }
            for p in profiles
        ],
        "intent_to_agent": AGENT_FOR_INTENT,
    }


@router.post("/route", response_model=RouteResponse)
async def route_only(
    req: QueryRequest,
    user: User = Depends(current_user),
    _: WorkspaceContext = Depends(require_chat_run),
    db: AsyncSession = Depends(get_session),
) -> RouteResponse:
    user_id = user.id
    guardrails = get_guardrail_manager()
    input_decision = guardrails.check_input(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if input_decision.blocked:
        raise HTTPException(status_code=400, detail=input_decision.reason)

    scope_decision = guardrails.check_scope(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if scope_decision.blocked:
        return RouteResponse(
            intent="chat",
            agent=AGENT_FOR_INTENT["chat"],
            confidence=1.0,
            reason=scope_decision.reason,
            method="scope_guardrail",
        )

    orchestrator_llm = None
    orchestrator_model_override = (req.model_overrides or {}).get("orchestrator") or None
    if orchestrator_model_override:
        try:
            orchestrator_llm = await build_user_chat_model(
                db,
                user,
                model_ref=orchestrator_model_override,
                task="orchestrator",
                temperature=0.0,
                max_tokens=200,
            )
        except ModelProviderError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    decision = classify_intent(req.question, llm=orchestrator_llm)
    short_name = "orchestrator" if decision.intent == "chat" else decision.intent
    routing_decision = guardrails.check_routing(
        req.question,
        target_short=short_name,
        confidence=decision.confidence,
        method=decision.method,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if routing_decision.action == "route_chat":
        return RouteResponse(
            intent="chat",
            agent=AGENT_FOR_INTENT["chat"],
            confidence=float(routing_decision.metadata.get("confidence", decision.confidence)),
            reason=f"{decision.reason}; guardrail: {routing_decision.reason}",
            method="guardrail",
        )
    return RouteResponse(
        intent=decision.intent,
        agent=decision.agent,
        confidence=decision.confidence,
        reason=decision.reason,
        method=decision.method,
    )


# ---------------------------------------------------------------------------
# Streaming endpoints
# ---------------------------------------------------------------------------


def _build_messages(
    question: str,
    history: list[dict[str, str]],
    memory_context: str = "",
) -> list[tuple[str, str]]:
    msgs: list[tuple[str, str]] = []
    if memory_context:
        msgs.append(("system", _trim_for_context(memory_context, _MAX_CONTEXT_BLOCK_CHARS)))
    for h in history[-_MAX_HISTORY_MESSAGES:]:  # cap context
        role = h.get("role", "user")
        content = h.get("content", "")
        if not content:
            continue
        if role not in {"user", "assistant", "system"}:
            role = "user"
        msgs.append((role, _trim_for_context(content, _MAX_HISTORY_MESSAGE_CHARS)))
    msgs.append(("user", question))
    return msgs


def _langchain_messages_from_tuples(messages: list[tuple[str, str]]) -> list[Any]:
    converted: list[Any] = []
    for role, content in messages:
        if role == "system":
            converted.append(SystemMessage(content=content))
        elif role == "assistant":
            converted.append(AIMessage(content=content))
        else:
            converted.append(HumanMessage(content=content))
    return converted


def _trim_for_context(value: str, max_chars: int) -> str:
    text = value or ""
    if len(text) <= max_chars:
        return text
    suffix = f"\n\n[truncated to {max_chars} characters to fit model context]"
    return text[: max(0, max_chars - len(suffix))].rstrip() + suffix


@router.post("/planner/plan", response_model=PlannerPlanResponse)
async def preview_planner_plan(
    req: PlannerPlanRequest,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_run),
    client: DatabaseClient = Depends(active_db_client),
    db: AsyncSession = Depends(get_session),
) -> PlannerPlanResponse:
    """Generate a Planner plan only; no SQL/Analysis specialist is executed."""
    user_id = user.id
    guardrails = get_guardrail_manager()
    input_decision = guardrails.check_input(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if input_decision.blocked:
        raise HTTPException(status_code=400, detail=input_decision.reason)

    scope_decision = guardrails.check_scope(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if scope_decision.blocked:
        raise HTTPException(status_code=400, detail=scope_decision.reason)

    try:
        profile_config = get_sql_agent_profile("planner_agent")
        planner_llm = await _build_user_agent_llm(
            db,
            user,
            short_name="planner",
            model_ref=req.model,
            temperature=profile_config.temperature,
        )
    except ModelProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        memory = get_memory_manager(db, workspace)
        memory_ctx = await memory.prepare_context(
            thread_id=req.thread_id,
            user_id=user_id,
            query=req.question,
            enabled=req.memory_enabled,
        )
        freshness_signal = await _prepare_database_freshness_signal(
            memory,
            thread_id=req.thread_id,
            user_id=user_id,
            client=client,
        )
        freshness_block = freshness_signal.to_prompt_block()
        memory_block = memory.context_block(memory_ctx)
        knowledge_block = await _load_knowledge_block(
            db,
            user_id=user_id,
            workspace_id=workspace.workspace_id,
            question=req.question,
        )
        context_block = _merge_context_blocks(freshness_block, memory_block, knowledge_block)
        preview_messages = _langchain_messages_from_tuples(
            _build_messages(req.question, req.history, context_block)
        )
        schema_context, conversation_context = prepare_planner_context(client, preview_messages)
        steps, clarification, errors, _, _ = generate_planner_decision(
            planner_llm,
            req.question,
            schema_context=schema_context,
            conversation_context=conversation_context,
        )
    except Exception as exc:
        logger.exception("planner preview failed")
        raise HTTPException(status_code=500, detail=f"planner preview failed: {exc}") from exc

    return PlannerPlanResponse(
        question=req.question,
        steps=steps,
        errors=errors,
        needs_clarification=clarification is not None and not steps,
        clarification_question=(clarification or {}).get("question"),
        clarification_options=(clarification or {}).get("options", []),
        model=req.model,
    )


@router.post("/query")
async def query_with_orchestrator(
    req: QueryRequest,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_run),
    client: DatabaseClient = Depends(active_db_client),
    db: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """Classify, then stream the chosen agent."""
    user_id = user.id
    guardrails = get_guardrail_manager()
    input_decision = guardrails.check_input(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if input_decision.blocked:
        return _guardrail_block_response(
            question=req.question,
            decision=input_decision,
        )

    scope_decision = guardrails.check_scope(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if scope_decision.blocked:
        return _scope_refusal_response(
            question=req.question,
            decision=scope_decision,
            agent="orchestrator",
        )

    memory = get_memory_manager(db, workspace)
    memory_ctx = await memory.prepare_context(
        thread_id=req.thread_id,
        user_id=user_id,
        query=req.question,
        enabled=req.memory_enabled,
    )
    freshness_signal = await _prepare_database_freshness_signal(
        memory,
        thread_id=req.thread_id,
        user_id=user_id,
        client=client,
    )
    freshness_block = freshness_signal.to_prompt_block()
    memory_block = memory.context_block(memory_ctx)
    knowledge_block = await _load_knowledge_block(db, user_id=user_id, workspace_id=workspace.workspace_id, question=req.question)
    memory_block = _merge_context_blocks(freshness_block, memory_block, knowledge_block)
    user_turn_id = await memory.record_turn(
        thread_id=req.thread_id,
        user_id=user_id,
        role="user",
        content=req.question,
        agent=None,
        metadata={"source": "query"},
        enabled=req.memory_enabled,
    )

    overrides = req.model_overrides or {}
    orchestrator_model_override = overrides.get("orchestrator") or None

    if req.force_agent:
        intent = req.force_agent
        decision = None
        agent_profile = _SHORT_TO_PROFILE[intent]
        route_confidence = 1.0
        route_reason = "force_agent override"
        route_method = "forced"
        route_guardrail = None
    else:
        routing_llm = None
        if orchestrator_model_override:
            try:
                routing_llm = await build_user_chat_model(
                    db,
                    user,
                    model_ref=orchestrator_model_override,
                    task="orchestrator",
                    temperature=0.0,
                    max_tokens=200,
                )
            except ModelProviderError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        decision = classify_intent(req.question, model=orchestrator_model_override, llm=routing_llm)
        intent = decision.intent  # type: ignore[assignment]
        agent_profile = decision.agent
        route_confidence = decision.confidence
        route_reason = decision.reason
        route_method = decision.method
        short_for_guard = "orchestrator" if intent == "chat" else intent
        route_guardrail = guardrails.check_routing(
            req.question,
            target_short=short_for_guard,
            confidence=route_confidence,
            method=route_method,
            thread_id=req.thread_id,
            user_id=user_id,
        )
        if route_guardrail.action == "route_chat":
            intent = "chat"  # type: ignore[assignment]
            agent_profile = AGENT_FOR_INTENT["chat"]
            route_confidence = float(route_guardrail.metadata.get("confidence", route_confidence))
            route_reason = f"{route_reason}; guardrail: {route_guardrail.reason}"
            route_method = "guardrail"

    short_name = "orchestrator" if intent == "chat" else intent
    model_override = overrides.get(short_name) if short_name in _MODEL_OVERRIDE_KEYS else None
    chat_llm = None
    agent_llm = None
    try:
        if intent == "chat":
            has_explicit_model = bool(model_override)
            chat_llm = await build_user_chat_model(
                db,
                user,
                model_ref=model_override or _implicit_model_ref(user),
                task="orchestrator",
                temperature=0.7,
                max_tokens=min(llm_config.openai_max_tokens, 1200),
                allow_unregistered_openai=not has_explicit_model,
            )
        else:
            has_explicit_model = bool(model_override)
            profile_config = get_sql_agent_profile(agent_profile)
            agent_llm = await build_user_chat_model(
                db,
                user,
                model_ref=model_override or _implicit_model_ref(user),
                task=short_name,
                temperature=profile_config.temperature,
                allow_unregistered_openai=not has_explicit_model,
            )
    except ModelProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def event_source():
        events: list[dict] = []
        route_payload: dict | None = {
            "agent": "orchestrator",
            "type": "route",
            "question": req.question,
            "intent": intent,
            "agent_profile": agent_profile,
            "target_short": short_name,
            "confidence": route_confidence,
            "reason": route_reason,
            "method": route_method,
            "model": model_override,
            "db_freshness": freshness_signal.to_event(),
        }
        if route_guardrail is not None and route_guardrail.action != "allow":
            route_payload["guardrail"] = route_guardrail.to_event()

        # Emit routing decision first so the UI can light up the right node.
        events.append(route_payload)
        yield sse_event(route_payload)

        def event_sink(ev: dict) -> None:
            events.append(ev)

        if intent == "chat":
            async for chunk in _stream_direct_chat(
                req.question,
                req.history,
                model=model_override or None,
                llm=chat_llm,
                memory_context=memory_block,
                event_sink=event_sink,
            ):
                yield chunk
            await _schedule_memory_after_response(
                memory,
                thread_id=req.thread_id,
                user_id=user_id,
                user_turn_id=user_turn_id,
                question=req.question,
                route=route_payload or {},
                events=events,
                enabled=req.memory_enabled,
                freshness_signal=freshness_signal,
            )
            return

        try:
            agent = await _build_runtime_agent(
                db=db,
                user=user,
                client=client,
                profile=agent_profile,
                short_name=short_name,
                primary_llm=agent_llm,
                primary_model_ref=model_override or None,
                model_overrides=overrides,
            )
        except Exception as exc:
            logger.exception("failed to build agent")
            err = {"agent": short_name, "type": "error",
                   "message": f"build agent failed: {exc}"}
            event_sink(err)
            yield sse_event(err)
            await _schedule_memory_after_response(
                memory,
                thread_id=req.thread_id,
                user_id=user_id,
                user_turn_id=user_turn_id,
                question=req.question,
                route=route_payload or {},
                events=events,
                enabled=req.memory_enabled,
                freshness_signal=freshness_signal,
            )
            return

        messages = _build_messages(req.question, req.history, memory_block)
        approved_plan = [step.model_dump() for step in (req.approved_plan or [])]
        async for chunk in stream_agent_events(
            agent,
            short_name=short_name,
            messages=messages,
            initial_state={"approved_plan": approved_plan} if short_name == "planner" and approved_plan else None,
            event_sink=event_sink,
            required_tool_names=_required_tools_for_freshness(short_name, freshness_signal),
            freshness_reason=freshness_signal.reason,
        ):
            yield chunk
        await _schedule_memory_after_response(
            memory,
            thread_id=req.thread_id,
            user_id=user_id,
            user_turn_id=user_turn_id,
            question=req.question,
            route=route_payload or {},
            events=events,
            enabled=req.memory_enabled,
            freshness_signal=freshness_signal,
        )

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _guardrail_block_response(
    *,
    question: str,
    decision: GuardrailDecision,
) -> StreamingResponse:
    async def event_source():
        started = time.monotonic()
        route_payload = {
            "agent": "orchestrator",
            "type": "route",
            "question": question,
            "intent": "chat",
            "agent_profile": AGENT_FOR_INTENT["chat"],
            "target_short": "orchestrator",
            "confidence": 1.0,
            "reason": decision.reason,
            "method": "guardrail",
            "model": None,
            "guardrail": decision.to_event(),
        }
        yield sse_event(route_payload)
        yield sse_event({
            "agent": "orchestrator",
            "type": "guardrail",
            "guardrail": decision.to_event(),
        })
        yield sse_event({"agent": "orchestrator", "type": "start"})
        content = _guardrail_message(decision)
        yield sse_event({"agent": "orchestrator", "type": "token", "content": content})
        yield sse_event({"agent": "orchestrator", "type": "message", "content": content})
        elapsed_ms = int((time.monotonic() - started) * 1000)
        yield sse_event({"agent": "orchestrator", "type": "done", "elapsed_ms": elapsed_ms})

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _guardrail_message(decision: GuardrailDecision) -> str:
    return (
        "I cannot process that request because it violates a system guardrail "
        f"({decision.reason}). You can ask a normal chat question or a read-only database question."
    )


def _scope_refusal_response(
    *,
    question: str,
    decision: GuardrailDecision,
    agent: str = "orchestrator",
) -> StreamingResponse:
    async def event_source():
        started = time.monotonic()
        route_payload = {
            "agent": "orchestrator",
            "type": "route",
            "question": question,
            "intent": "chat" if agent == "orchestrator" else agent,
            "agent_profile": AGENT_FOR_INTENT["chat"] if agent == "orchestrator" else _SHORT_TO_PROFILE.get(agent, agent),
            "target_short": agent,
            "confidence": 1.0,
            "reason": decision.reason,
            "method": "scope_guardrail",
            "model": None,
            "guardrail": decision.to_event(),
        }
        yield sse_event(route_payload)
        yield sse_event({
            "agent": agent,
            "type": "scope_block",
            "content": SCOPE_REFUSAL_TEXT,
            "suggestions": SCOPE_SUGGESTIONS,
            "guardrail": decision.to_event(),
        })
        yield sse_event({"agent": agent, "type": "message", "content": SCOPE_REFUSAL_TEXT})
        elapsed_ms = int((time.monotonic() - started) * 1000)
        yield sse_event({"agent": agent, "type": "done", "elapsed_ms": elapsed_ms})

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream_direct_chat(
    question: str,
    history: list[dict[str, str]],
    *,
    model: str | None = None,
    llm=None,
    memory_context: str = "",
    event_sink=None,
):
    """Stream normal LLM chat without invoking any DB/tool-backed agent."""
    started = time.monotonic()
    start_ev = {"agent": "orchestrator", "type": "start"}
    if event_sink:
        event_sink(start_ev)
    yield sse_event(start_ev)

    if llm is None:
        from src.services.model_providers import build_env_chat_model
        llm = build_env_chat_model(
            model_ref=model or llm_config.sql_model,
            task="orchestrator",
            temperature=0.7,
            max_tokens=min(llm_config.openai_max_tokens, 1200),
        )
    messages = _build_chat_messages(question, history, memory_context)
    parts: list[str] = []

    try:
        async for chunk in llm.astream(messages):
            token = getattr(chunk, "content", "") or ""
            if token:
                parts.append(token)
                ev = {"agent": "orchestrator", "type": "token", "content": token}
                if event_sink:
                    event_sink(ev)
                yield sse_event(ev)
                await asyncio.sleep(0)

        content = strip_sql_artifacts("".join(parts).strip())
        if content:
            ev = {"agent": "orchestrator", "type": "message", "content": content}
            if event_sink:
                event_sink(ev)
            yield sse_event(ev)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        ev = {"agent": "orchestrator", "type": "done", "elapsed_ms": elapsed_ms}
        if event_sink:
            event_sink(ev)
        yield sse_event(ev)
    except Exception as exc:
        logger.exception("chat stream failed")
        ev = {
            "agent": "orchestrator",
            "type": "error",
            "message": friendly_llm_error(exc),
        }
        if event_sink:
            event_sink(ev)
        yield sse_event(ev)


def _build_chat_messages(
    question: str,
    history: list[dict[str, str]],
    memory_context: str = "",
):
    messages = [SystemMessage(content=CHAT_SYSTEM_PROMPT)]
    if memory_context:
        messages.append(SystemMessage(content=_trim_for_context(memory_context, _MAX_CONTEXT_BLOCK_CHARS)))
    for h in history[-_MAX_HISTORY_MESSAGES:]:
        role = h.get("role", "user")
        content = h.get("content", "")
        if not content:
            continue
        content = _trim_for_context(content, _MAX_HISTORY_MESSAGE_CHARS)
        if role == "assistant":
            messages.append(AIMessage(content=content))
        elif role == "system":
            continue
        else:
            messages.append(HumanMessage(content=content))
    messages.append(HumanMessage(content=question))
    return messages


async def _prepare_database_freshness_signal(
    memory,
    *,
    thread_id: str,
    user_id: str,
    client: DatabaseClient,
) -> DatabaseFreshnessSignal:
    try:
        await memory.repo.upsert_thread(thread_id=thread_id, user_id=user_id)
        thread = await memory.repo.get_thread(thread_id) or {}
        previous = (thread.get("metadata") or {}).get(DB_FRESHNESS_METADATA_KEY)
        signal = build_database_freshness_signal(client, previous=previous, schema_name="public")
        await memory.repo.db.commit()
        return signal
    except Exception as exc:
        try:
            await memory.repo.db.rollback()
        except Exception:
            pass
        logger.warning("database freshness signal failed: %s", exc)
        return DatabaseFreshnessSignal(
            status="unknown",
            schema_name="public",
            current=None,
            previous=None,
            reason="failed to prepare database freshness signal",
            error=f"{type(exc).__name__}: {exc}",
        )


def _required_tools_for_freshness(
    short_name: str,
    signal: DatabaseFreshnessSignal,
) -> set[str]:
    if not signal.requires_fresh_tool:
        return set()
    return set(_FRESHNESS_REQUIRED_TOOLS.get(short_name, set()))


async def _load_knowledge_block(
    db: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    question: str,
) -> str:
    """Build the user's knowledge context block. Failures are non-fatal."""
    try:
        service = KnowledgeService(db)
        return await service.build_context_block(user_id=user_id, workspace_id=workspace_id, question=question)
    except Exception as exc:
        try:
            await db.rollback()
        except Exception:
            pass
        logger.warning("knowledge context fetch failed: %s", exc)
        return ""


def _merge_context_blocks(*blocks: str) -> str:
    parts = [block.strip() for block in blocks if block and block.strip()]
    return "\n\n".join(parts)


@router.post("/agents/{name}")
async def stream_specific_agent(
    name: AgentName,
    req: AgentRequest,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_run),
    client: DatabaseClient = Depends(active_db_client),
    db: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """Bypass orchestrator and invoke a named agent directly."""
    user_id = user.id
    profile = _SHORT_TO_PROFILE.get(name)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"unknown agent '{name}'")

    guardrails = get_guardrail_manager()
    input_decision = guardrails.check_input(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if input_decision.blocked:
        return _guardrail_block_response(
            question=req.question,
            decision=input_decision,
        )

    scope_decision = guardrails.check_scope(
        req.question,
        thread_id=req.thread_id,
        user_id=user_id,
    )
    if scope_decision.blocked:
        return _scope_refusal_response(
            question=req.question,
            decision=scope_decision,
            agent=name,
        )

    memory = get_memory_manager(db, workspace)
    memory_ctx = await memory.prepare_context(
        thread_id=req.thread_id,
        user_id=user_id,
        query=req.question,
        enabled=req.memory_enabled,
    )
    freshness_signal = await _prepare_database_freshness_signal(
        memory,
        thread_id=req.thread_id,
        user_id=user_id,
        client=client,
    )
    freshness_block = freshness_signal.to_prompt_block()
    memory_block = memory.context_block(memory_ctx)
    knowledge_block = await _load_knowledge_block(db, user_id=user_id, workspace_id=workspace.workspace_id, question=req.question)
    memory_block = _merge_context_blocks(freshness_block, memory_block, knowledge_block)
    user_turn_id = await memory.record_turn(
        thread_id=req.thread_id,
        user_id=user_id,
        role="user",
        content=req.question,
        agent=None,
        metadata={"source": f"agent:{name}"},
        enabled=req.memory_enabled,
    )
    try:
        profile_config = get_sql_agent_profile(profile)
        has_explicit_model = bool(req.model)
        agent_llm = await build_user_chat_model(
            db,
            user,
            model_ref=req.model or _implicit_model_ref(user),
            task=name,
            temperature=profile_config.temperature,
            allow_unregistered_openai=not has_explicit_model,
        )
    except ModelProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def event_source():
        events: list[dict] = []
        route_payload = {
            "agent": "orchestrator",
            "type": "route",
            "question": req.question,
            "intent": name,
            "agent_profile": profile,
            "target_short": name,
            "confidence": 1.0,
            "reason": "direct agent endpoint",
            "method": "direct",
            "model": req.model,
            "db_freshness": freshness_signal.to_event(),
        }
        events.append(route_payload)
        yield sse_event(route_payload)

        def event_sink(ev: dict) -> None:
            events.append(ev)

        try:
            agent = await _build_runtime_agent(
                db=db,
                user=user,
                client=client,
                profile=profile,
                short_name=name,
                primary_llm=agent_llm,
                primary_model_ref=req.model or None,
                model_overrides=None,
            )
        except Exception as exc:
            logger.exception("failed to build agent")
            err = {"agent": name, "type": "error",
                   "message": f"build agent failed: {exc}"}
            event_sink(err)
            yield sse_event(err)
            await _schedule_memory_after_response(
                memory,
                thread_id=req.thread_id,
                user_id=user_id,
                user_turn_id=user_turn_id,
                question=req.question,
                route=route_payload,
                events=events,
                enabled=req.memory_enabled,
                freshness_signal=freshness_signal,
            )
            return

        messages = _build_messages(req.question, req.history, memory_block)
        approved_plan = [step.model_dump() for step in (req.approved_plan or [])]
        async for chunk in stream_agent_events(
            agent,
            short_name=name,
            messages=messages,
            initial_state={"approved_plan": approved_plan} if name == "planner" and approved_plan else None,
            event_sink=event_sink,
            required_tool_names=_required_tools_for_freshness(name, freshness_signal),
            freshness_reason=freshness_signal.reason,
        ):
            yield chunk
        await _schedule_memory_after_response(
            memory,
            thread_id=req.thread_id,
            user_id=user_id,
            user_turn_id=user_turn_id,
            question=req.question,
            route=route_payload,
            events=events,
            enabled=req.memory_enabled,
            freshness_signal=freshness_signal,
        )

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _schedule_memory_after_response(
    memory,
    *,
    thread_id: str,
    user_id: str,
    user_turn_id: str | None,
    question: str,
    route: dict,
    events: list[dict],
    enabled: bool,
    freshness_signal: DatabaseFreshnessSignal,
) -> None:
    answer = _final_answer(events)
    await memory.after_response(
        thread_id=thread_id,
        user_id=user_id,
        user_turn_id=user_turn_id,
        question=question,
        answer=answer,
        route=route,
        events=events,
        enabled=enabled,
    )
    await _store_database_freshness_if_satisfied(
        memory,
        thread_id=thread_id,
        user_id=user_id,
        route=route,
        events=events,
        signal=freshness_signal,
    )


async def _store_database_freshness_if_satisfied(
    memory,
    *,
    thread_id: str,
    user_id: str,
    route: dict,
    events: list[dict],
    signal: DatabaseFreshnessSignal,
) -> None:
    if not signal.current:
        return

    short_name = str(route.get("target_short") or route.get("intent") or "")
    required_tools = _required_tools_for_freshness(short_name, signal)
    if required_tools and not _events_include_tools(events, required_tools):
        return
    if signal.requires_fresh_tool and not required_tools:
        return

    try:
        await memory.repo.update_thread_metadata(
            thread_id=thread_id,
            user_id=user_id,
            metadata={DB_FRESHNESS_METADATA_KEY: signal.current},
        )
        await memory.repo.db.commit()
    except Exception as exc:
        await memory.repo.db.rollback()
        logger.warning("database freshness metadata update failed: %s", exc)


def _events_include_tools(events: list[dict], required_tools: set[str]) -> bool:
    called = {str(ev.get("name") or "") for ev in events if ev.get("type") == "tool_start"}
    return required_tools.issubset(called)


def _final_answer(events: list[dict]) -> str:
    agent = ""
    answer = ""
    for ev in reversed(events):
        if ev.get("type") == "message" and ev.get("content"):
            agent = str(ev.get("agent") or "")
            answer = str(ev["content"])
            break
    if not answer:
        token_events = [ev for ev in events if ev.get("type") == "token"]
        if token_events:
            agent = str(token_events[-1].get("agent") or "")
        answer = "".join(str(ev.get("content", "")) for ev in token_events).strip()
    if agent == "schema":
        return strip_noop_schema_sql_artifacts(answer)
    return strip_sql_artifacts(answer)
