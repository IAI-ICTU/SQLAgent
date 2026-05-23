from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from src.auth.db import session_scope
from src.auth.models import AuditEvent
from src.core.configs import config
from src.services.guardrails.models import GuardrailDecision

logger = logging.getLogger(__name__)


class GuardrailAuditRepository:
    """SQLAlchemy-backed audit log for guardrail decisions."""

    def ensure_schema(self) -> None:
        # Storage v2 is Alembic-managed; runtime schema mutation is forbidden.
        return None

    def add_event(
        self,
        decision: GuardrailDecision,
        *,
        thread_id: str | None = None,
        user_id: str | None = None,
        original_text: str | None = None,
        agent: str | None = None,
        tool_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        if decision.action == "allow":
            return None
        event_id = str(uuid.uuid4())
        payload = {
            "thread_id": thread_id,
            **decision.metadata,
            **(metadata or {}),
        }
        coro = self._write_event(
            event_id=event_id,
            decision=decision,
            user_id=user_id,
            original_text=original_text,
            agent=agent,
            tool_name=tool_name,
            metadata=payload,
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running event loop (e.g. sync CLI / smoke test context). The
            # async connection pool is bound to a loop that doesn't exist
            # here, and ``asyncio.run`` would create a one-shot loop that
            # breaks pool teardown. Drop the audit silently — runtime/server
            # contexts always have a running loop and reach the else branch.
            coro.close()
            logger.debug("guardrail audit skipped: no running event loop")
            return None
        task = loop.create_task(coro)
        task.add_done_callback(_log_task_failure)
        return event_id

    async def _write_event(
        self,
        *,
        event_id: str,
        decision: GuardrailDecision,
        user_id: str | None,
        original_text: str | None,
        agent: str | None,
        tool_name: str | None,
        metadata: dict[str, Any],
    ) -> None:
        async with session_scope() as db:
            db.add(
                AuditEvent(
                    id=event_id,
                    actor_user_id=user_id,
                    event_type=f"guardrail.{decision.stage}.{decision.action}",
                    stage=decision.stage,
                    action=decision.action,
                    severity=decision.severity,
                    reason=decision.reason,
                    original_text=original_text,
                    sanitized_text=decision.sanitized_text,
                    agent=agent,
                    tool_name=tool_name,
                    metadata_json=metadata,
                    created_at=datetime.now(timezone.utc),
                    purge_after=datetime.now(timezone.utc) + timedelta(days=config.RETENTION_AUDIT_DAYS),
                )
            )


def _log_task_failure(task: asyncio.Task) -> None:
    try:
        task.result()
    except Exception as exc:
        logger.warning("guardrail audit failed: %s", exc)
