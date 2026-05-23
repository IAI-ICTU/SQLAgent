from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import (
    AuditEvent,
    ConversationThread,
    Dashboard,
    DashboardTile,
    DeletionJob,
    Instruction,
    MemoryItem,
    SqlPair,
    UserDbConnection,
    UserSession,
)
from src.core.configs import config


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RetentionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def purge_expired_sessions(self, *, now: datetime | None = None) -> int:
        now = now or _utcnow()
        result = await self.db.execute(delete(UserSession).where(UserSession.expires_at < now))
        await self.db.flush()
        return int(result.rowcount or 0)

    async def purge_expired_audit_events(self, *, now: datetime | None = None) -> int:
        now = now or _utcnow()
        result = await self.db.execute(
            delete(AuditEvent).where(AuditEvent.purge_after.is_not(None), AuditEvent.purge_after < now)
        )
        await self.db.flush()
        return int(result.rowcount or 0)

    async def purge_soft_deleted_resources(self, *, now: datetime | None = None) -> int:
        now = now or _utcnow()
        cutoff = now - timedelta(days=config.RETENTION_DELETED_PURGE_DAYS)
        total = 0
        for model in (
            DashboardTile,
            Dashboard,
            Instruction,
            SqlPair,
            MemoryItem,
            UserDbConnection,
            ConversationThread,
        ):
            result = await self.db.execute(
                delete(model).where(model.deleted_at.is_not(None), model.deleted_at < cutoff)
            )
            total += int(result.rowcount or 0)
        await self.db.flush()
        return total

    async def run_once(self, *, now: datetime | None = None) -> dict[str, int]:
        now = now or _utcnow()
        sessions = await self.purge_expired_sessions(now=now)
        audit_events = await self.purge_expired_audit_events(now=now)
        soft_deleted = await self.purge_soft_deleted_resources(now=now)
        return {
            "sessions": sessions,
            "audit_events": audit_events,
            "soft_deleted": soft_deleted,
        }

    async def enqueue_deletion(
        self,
        *,
        resource_type: str,
        resource_id: str,
        requested_by_user_id: str | None,
        organization_id: str | None = None,
        workspace_id: str | None = None,
        reason: str | None = None,
    ) -> DeletionJob:
        run_after = _utcnow() + timedelta(days=config.RETENTION_DELETED_PURGE_DAYS)
        job = DeletionJob(
            organization_id=organization_id,
            workspace_id=workspace_id,
            resource_type=resource_type,
            resource_id=resource_id,
            requested_by_user_id=requested_by_user_id,
            reason=reason,
            run_after=run_after,
            created_at=_utcnow(),
            metadata_json={},
        )
        self.db.add(job)
        await self.db.flush()
        return job
