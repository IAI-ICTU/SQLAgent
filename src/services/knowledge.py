"""
Knowledge service.

Manages user-defined "knowledge" that augments the agent context:

- ``Instruction``: free-form directives that guide SQL generation. A
  ``is_default=True`` instruction is appended to every prompt; otherwise it
  applies only when the user's question matches one of its keywords.
- ``SqlPair``: example mappings (natural-language question -> SQL) used as
  few-shot exemplars for the agent.

The retrieval here is intentionally simple (substring match against the
question text). It mirrors WrenAI's "Knowledge" section conceptually but
without a vector store.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import Instruction, SqlPair
from src.services.workspaces import WorkspaceContext


_MAX_INSTRUCTION_LEN = 2000
_MAX_QUESTION_LEN = 1000
_MAX_SQL_LEN = 8000
_MAX_KNOWLEDGE_BLOCK = 4000  # cap injected context size


def datetime_now() -> datetime:
    return datetime.now(timezone.utc)


class KnowledgeService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------ #
    # Instructions
    # ------------------------------------------------------------------ #

    async def list_instructions(self, user_id: str, *, workspace_id: str) -> list[Instruction]:
        rows = await self.db.execute(
            select(Instruction)
            .where(Instruction.user_id == user_id)
            .where(Instruction.workspace_id == workspace_id)
            .where(Instruction.deleted_at.is_(None))
            .order_by(Instruction.is_default.desc(), Instruction.created_at.desc())
        )
        return list(rows.scalars())

    async def get_instruction(self, user_id: str, instr_id: str, *, workspace_id: str) -> Instruction | None:
        row = await self.db.execute(
            select(Instruction).where(
                Instruction.id == instr_id,
                Instruction.user_id == user_id,
                Instruction.workspace_id == workspace_id,
                Instruction.deleted_at.is_(None),
            )
        )
        return row.scalar_one_or_none()

    async def create_instruction(
        self,
        *,
        user_id: str,
        workspace: WorkspaceContext,
        instruction: str,
        questions: list[str] | None = None,
        is_default: bool = False,
    ) -> Instruction:
        text = (instruction or "").strip()
        if not text:
            raise ValueError("instruction must not be empty")
        if len(text) > _MAX_INSTRUCTION_LEN:
            raise ValueError(f"instruction too long (max {_MAX_INSTRUCTION_LEN} chars)")
        record = Instruction(
            organization_id=workspace.organization_id,
            workspace_id=workspace.workspace_id,
            user_id=user_id,
            instruction=text,
            questions=_clean_questions(questions),
            is_default=bool(is_default),
        )
        self.db.add(record)
        await self.db.flush()
        return record

    async def update_instruction(
        self,
        *,
        user_id: str,
        workspace_id: str,
        instr_id: str,
        payload: dict[str, Any],
    ) -> Instruction:
        record = await self.get_instruction(user_id, instr_id, workspace_id=workspace_id)
        if record is None:
            raise LookupError("instruction not found")
        if "instruction" in payload:
            text = (payload["instruction"] or "").strip()
            if not text:
                raise ValueError("instruction must not be empty")
            if len(text) > _MAX_INSTRUCTION_LEN:
                raise ValueError(f"instruction too long (max {_MAX_INSTRUCTION_LEN} chars)")
            record.instruction = text
        if "questions" in payload:
            record.questions = _clean_questions(payload["questions"])
        if "is_default" in payload:
            record.is_default = bool(payload["is_default"])
        await self.db.flush()
        return record

    async def delete_instruction(self, *, user_id: str, workspace_id: str, instr_id: str) -> None:
        record = await self.get_instruction(user_id, instr_id, workspace_id=workspace_id)
        if record is not None:
            record.deleted_at = datetime_now()
            await self.db.flush()

    # ------------------------------------------------------------------ #
    # SQL pairs
    # ------------------------------------------------------------------ #

    async def list_sql_pairs(self, user_id: str, *, workspace_id: str) -> list[SqlPair]:
        rows = await self.db.execute(
            select(SqlPair)
            .where(SqlPair.user_id == user_id)
            .where(SqlPair.workspace_id == workspace_id)
            .where(SqlPair.deleted_at.is_(None))
            .order_by(SqlPair.created_at.desc())
        )
        return list(rows.scalars())

    async def get_sql_pair(self, user_id: str, pair_id: str, *, workspace_id: str) -> SqlPair | None:
        row = await self.db.execute(
            select(SqlPair).where(
                SqlPair.id == pair_id,
                SqlPair.user_id == user_id,
                SqlPair.workspace_id == workspace_id,
                SqlPair.deleted_at.is_(None),
            )
        )
        return row.scalar_one_or_none()

    async def create_sql_pair(
        self,
        *,
        user_id: str,
        workspace: WorkspaceContext,
        question: str,
        sql: str | None = None,
    ) -> SqlPair:
        q = (question or "").strip()
        s = (sql or "").strip()
        if not q:
            raise ValueError("question must not be empty")
        if len(q) > _MAX_QUESTION_LEN:
            raise ValueError(f"question too long (max {_MAX_QUESTION_LEN} chars)")
        if len(s) > _MAX_SQL_LEN:
            raise ValueError(f"sql too long (max {_MAX_SQL_LEN} chars)")
        record = SqlPair(
            organization_id=workspace.organization_id,
            workspace_id=workspace.workspace_id,
            user_id=user_id,
            question=q,
            sql=s or None,
        )
        self.db.add(record)
        await self.db.flush()
        return record

    async def update_sql_pair(
        self,
        *,
        user_id: str,
        workspace_id: str,
        pair_id: str,
        payload: dict[str, Any],
    ) -> SqlPair:
        record = await self.get_sql_pair(user_id, pair_id, workspace_id=workspace_id)
        if record is None:
            raise LookupError("sql pair not found")
        if "question" in payload:
            q = (payload["question"] or "").strip()
            if not q:
                raise ValueError("question must not be empty")
            if len(q) > _MAX_QUESTION_LEN:
                raise ValueError(f"question too long (max {_MAX_QUESTION_LEN} chars)")
            record.question = q
        if "sql" in payload:
            s = (payload["sql"] or "").strip()
            if len(s) > _MAX_SQL_LEN:
                raise ValueError(f"sql too long (max {_MAX_SQL_LEN} chars)")
            record.sql = s or None
        await self.db.flush()
        return record

    async def delete_sql_pair(self, *, user_id: str, workspace_id: str, pair_id: str) -> None:
        record = await self.get_sql_pair(user_id, pair_id, workspace_id=workspace_id)
        if record is not None:
            record.deleted_at = datetime_now()
            await self.db.flush()

    # ------------------------------------------------------------------ #
    # Context block for agents
    # ------------------------------------------------------------------ #

    async def build_context_block(
        self,
        *,
        user_id: str,
        workspace_id: str,
        question: str | None = None,
        max_pairs: int = 5,
    ) -> str:
        """Return a system-prompt block summarizing the user's knowledge.

        - All ``is_default`` instructions are always included.
        - Non-default instructions are matched against ``question`` via
          substring on any of their ``questions`` keywords.
        - Up to ``max_pairs`` SQL pairs are included; if ``question`` is
          provided, those whose stored question shares words with it are
          ranked first.
        """
        instructions = await self.list_instructions(user_id, workspace_id=workspace_id)
        sql_pairs = await self.list_sql_pairs(user_id, workspace_id=workspace_id)
        return _format_block(
            instructions=instructions,
            sql_pairs=sql_pairs,
            question=question,
            max_pairs=max_pairs,
        )


# --------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------- #


def _clean_questions(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return []
    out: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if text and text not in out:
            out.append(text[:300])
    return out[:20]


def _ascii_fold(text: str) -> str:
    value = (text or "").lower().replace("đ", "d").replace("Đ", "d")
    value = "".join(
        c for c in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", value).strip()


def _matches_question(keywords: list[str] | None, question_norm: str) -> bool:
    if not keywords:
        return False
    for kw in keywords:
        kw_norm = _ascii_fold(kw)
        if kw_norm and kw_norm in question_norm:
            return True
    return False


def _format_block(
    *,
    instructions: list[Instruction],
    sql_pairs: list[SqlPair],
    question: str | None,
    max_pairs: int,
) -> str:
    if not instructions and not sql_pairs:
        return ""

    question_norm = _ascii_fold(question) if question else ""

    selected_instructions: list[str] = []
    for instr in instructions:
        if instr.is_default or (
            question_norm and _matches_question(instr.questions or [], question_norm)
        ):
            selected_instructions.append(instr.instruction.strip())

    # Only complete pairs (with non-empty SQL) are useful as few-shot examples;
    # drafts (saved questions without SQL) are kept in the panel but excluded
    # from the agent prompt.
    complete_pairs = [pair for pair in sql_pairs if pair.sql and pair.sql.strip()]
    ranked_pairs = list(complete_pairs)
    if question_norm:
        question_words = set(question_norm.split())

        def score(pair: SqlPair) -> int:
            words = set(_ascii_fold(pair.question).split())
            return len(words & question_words)

        ranked_pairs.sort(key=score, reverse=True)
    selected_pairs = ranked_pairs[:max_pairs]

    if not selected_instructions and not selected_pairs:
        return ""

    parts: list[str] = ["## User Knowledge (Custom Instructions & Examples)"]
    if selected_instructions:
        parts.append("### Instructions")
        for idx, text in enumerate(selected_instructions, start=1):
            parts.append(f"{idx}. {text}")
    if selected_pairs:
        parts.append("### Question / SQL Examples")
        for idx, pair in enumerate(selected_pairs, start=1):
            parts.append(f"Example {idx}:")
            parts.append(f"Q: {pair.question.strip()}")
            parts.append(f"SQL: {pair.sql.strip()}")
    parts.append(
        "Apply the instructions above to your reasoning. Use the SQL examples "
        "as guidance for style and patterns; do not copy them blindly if the "
        "user's question differs."
    )

    block = "\n".join(parts)
    if len(block) > _MAX_KNOWLEDGE_BLOCK:
        block = block[:_MAX_KNOWLEDGE_BLOCK].rstrip() + "\n[...truncated]"
    return block
