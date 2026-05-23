"""
Knowledge router — manages user-defined instructions and SQL pairs that
augment the agent's prompt context.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.db import get_session
from src.auth.deps import current_user, require_knowledge_read, require_knowledge_write
from src.auth.models import Instruction, SqlPair, User
from src.services.knowledge import KnowledgeService
from src.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


# ---------------------------------------------------------------------- #
# DTOs
# ---------------------------------------------------------------------- #


class InstructionIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    questions: list[str] | None = None
    is_default: bool = False


class InstructionPatch(BaseModel):
    instruction: str | None = Field(default=None, min_length=1, max_length=2000)
    questions: list[str] | None = None
    is_default: bool | None = None


class InstructionOut(BaseModel):
    id: str
    instruction: str
    questions: list[str]
    is_default: bool
    created_at: str
    updated_at: str


class SqlPairIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    sql: str | None = Field(default=None, max_length=8000)


class SqlPairPatch(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=1000)
    sql: str | None = Field(default=None, max_length=8000)


class SqlPairOut(BaseModel):
    id: str
    question: str
    sql: str | None
    created_at: str
    updated_at: str


def _instr_out(record: Instruction) -> InstructionOut:
    return InstructionOut(
        id=record.id,
        instruction=record.instruction,
        questions=list(record.questions or []),
        is_default=bool(record.is_default),
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


def _pair_out(record: SqlPair) -> SqlPairOut:
    return SqlPairOut(
        id=record.id,
        question=record.question,
        sql=record.sql,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


# ---------------------------------------------------------------------- #
# Instructions
# ---------------------------------------------------------------------- #


@router.get("/instructions", response_model=list[InstructionOut])
async def list_instructions(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_read),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    items = await service.list_instructions(user.id, workspace_id=workspace.workspace_id)
    return [_instr_out(record) for record in items]


@router.post("/instructions", response_model=InstructionOut, status_code=201)
async def create_instruction(
    payload: InstructionIn,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    try:
        record = await service.create_instruction(
            user_id=user.id,
            workspace=workspace,
            instruction=payload.instruction,
            questions=payload.questions,
            is_default=payload.is_default,
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _instr_out(record)


@router.patch("/instructions/{instr_id}", response_model=InstructionOut)
async def update_instruction(
    instr_id: str,
    payload: InstructionPatch,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    try:
        record = await service.update_instruction(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            instr_id=instr_id,
            payload=payload.model_dump(exclude_unset=True),
        )
        await db.commit()
    except LookupError as exc:
        raise HTTPException(404, "instruction not found") from exc
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _instr_out(record)


@router.delete("/instructions/{instr_id}", status_code=204)
async def delete_instruction(
    instr_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    await service.delete_instruction(user_id=user.id, workspace_id=workspace.workspace_id, instr_id=instr_id)
    await db.commit()


# ---------------------------------------------------------------------- #
# SQL pairs
# ---------------------------------------------------------------------- #


@router.get("/sql-pairs", response_model=list[SqlPairOut])
async def list_sql_pairs(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_read),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    items = await service.list_sql_pairs(user.id, workspace_id=workspace.workspace_id)
    return [_pair_out(record) for record in items]


@router.post("/sql-pairs", response_model=SqlPairOut, status_code=201)
async def create_sql_pair(
    payload: SqlPairIn,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    try:
        record = await service.create_sql_pair(
            user_id=user.id,
            workspace=workspace,
            question=payload.question,
            sql=payload.sql,
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _pair_out(record)


@router.patch("/sql-pairs/{pair_id}", response_model=SqlPairOut)
async def update_sql_pair(
    pair_id: str,
    payload: SqlPairPatch,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    try:
        record = await service.update_sql_pair(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            pair_id=pair_id,
            payload=payload.model_dump(exclude_unset=True),
        )
        await db.commit()
    except LookupError as exc:
        raise HTTPException(404, "sql pair not found") from exc
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _pair_out(record)


@router.delete("/sql-pairs/{pair_id}", status_code=204)
async def delete_sql_pair(
    pair_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_knowledge_write),
    db: AsyncSession = Depends(get_session),
):
    service = KnowledgeService(db)
    await service.delete_sql_pair(user_id=user.id, workspace_id=workspace.workspace_id, pair_id=pair_id)
    await db.commit()
