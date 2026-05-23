from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import (
    AccessRole,
    Organization,
    Permission,
    ResourceGrant,
    RolePermission,
    User,
    Workspace,
    WorkspaceMember,
)
from src.auth.roles import Role as PlatformRole


PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("connection.read", "Read workspace database connections"),
    ("connection.write", "Create and manage workspace database connections"),
    ("chat.read", "Read workspace conversation history"),
    ("chat.run", "Run chat and agents in the workspace"),
    ("knowledge.read", "Read workspace knowledge"),
    ("knowledge.write", "Create and manage workspace knowledge"),
    ("dashboard.read", "Read workspace dashboards"),
    ("dashboard.manage", "Create and manage workspace dashboards"),
    ("workspace.read", "Read workspace membership and settings"),
    ("workspace.manage", "Manage workspace membership and roles"),
    ("admin.audit.read", "Read audit events through admin APIs"),
)
PERMISSION_CODES: frozenset[str] = frozenset(code for code, _ in PERMISSIONS)
OWNER_ROLE_NAME = "owner"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _slug(value: str, *, fallback: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return (cleaned or fallback)[:96]


@dataclass(frozen=True)
class WorkspaceContext:
    organization_id: str
    workspace_id: str
    role_name: str
    permissions: frozenset[str]

    def has(self, permission: str) -> bool:
        return permission in self.permissions


class WorkspaceError(Exception):
    pass


class WorkspaceNotFound(WorkspaceError):
    pass


class PermissionDenied(WorkspaceError):
    pass


class WorkspaceService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def ensure_personal_workspace(self, user: User) -> WorkspaceContext:
        if user.active_workspace_id:
            existing = await self.resolve(user, workspace_id=user.active_workspace_id, create_default=False)
            if existing is not None:
                return existing

        membership = (
            await self.db.execute(
                select(WorkspaceMember, Workspace, AccessRole)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .join(AccessRole, AccessRole.id == WorkspaceMember.role_id)
                .where(
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.status == "active",
                    Workspace.is_personal.is_(True),
                    Workspace.deleted_at.is_(None),
                )
                .order_by(Workspace.created_at.asc())
                .limit(1)
            )
        ).first()
        if membership is not None:
            _, workspace, _ = membership
            user.active_workspace_id = workspace.id
            await self.db.flush()
            return await self.resolve_or_raise(user, workspace.id)

        await self.ensure_permission_rows()
        now = _utcnow()
        email_prefix = (user.email.split("@", 1)[0] if user.email else user.id) or user.id
        org = Organization(
            name=f"{user.name or email_prefix}'s Organization",
            slug=f"personal-{_slug(email_prefix, fallback=user.id[:8])}-{user.id[:8]}",
            owner_user_id=user.id,
            kind="personal",
            created_at=now,
            updated_at=now,
        )
        self.db.add(org)
        await self.db.flush()

        workspace = Workspace(
            organization_id=org.id,
            name="Personal Workspace",
            slug="personal",
            is_personal=True,
            created_by_user_id=user.id,
            created_at=now,
            updated_at=now,
        )
        self.db.add(workspace)
        await self.db.flush()

        role = AccessRole(
            organization_id=org.id,
            workspace_id=workspace.id,
            name=OWNER_ROLE_NAME,
            description="Workspace owner with all permissions",
            is_system=True,
            created_at=now,
            updated_at=now,
        )
        self.db.add(role)
        await self.db.flush()

        for code in PERMISSION_CODES:
            self.db.add(RolePermission(role_id=role.id, permission_code=code, created_at=now))
        self.db.add(
            WorkspaceMember(
                organization_id=org.id,
                workspace_id=workspace.id,
                user_id=user.id,
                role_id=role.id,
                status="active",
                created_at=now,
                updated_at=now,
            )
        )
        user.active_workspace_id = workspace.id
        await self.db.flush()
        return WorkspaceContext(
            organization_id=org.id,
            workspace_id=workspace.id,
            role_name=role.name,
            permissions=PERMISSION_CODES,
        )

    async def ensure_permission_rows(self) -> None:
        existing = set((await self.db.execute(select(Permission.code))).scalars().all())
        now = _utcnow()
        for code, description in PERMISSIONS:
            if code not in existing:
                self.db.add(Permission(code=code, description=description, created_at=now))
        await self.db.flush()

    async def resolve(
        self,
        user: User,
        *,
        workspace_id: str | None = None,
        create_default: bool = True,
    ) -> WorkspaceContext | None:
        target_id = workspace_id or user.active_workspace_id
        if target_id is None:
            if not create_default:
                return None
            return await self.ensure_personal_workspace(user)

        row = (
            await self.db.execute(
                select(WorkspaceMember, Workspace, AccessRole)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .join(AccessRole, AccessRole.id == WorkspaceMember.role_id)
                .where(
                    Workspace.id == target_id,
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.status == "active",
                    Workspace.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            if create_default and not workspace_id:
                user.active_workspace_id = None
                await self.db.flush()
                return await self.ensure_personal_workspace(user)
            return None

        member, workspace, role = row
        permission_rows = (
            await self.db.execute(
                select(RolePermission.permission_code).where(RolePermission.role_id == role.id)
            )
        ).scalars().all()
        grant_rows = (
            await self.db.execute(
                select(ResourceGrant.permission_code, ResourceGrant.effect).where(
                    ResourceGrant.workspace_id == workspace.id,
                    ResourceGrant.principal_type == "user",
                    ResourceGrant.principal_id == user.id,
                )
            )
        ).all()

        permissions = set(permission_rows)
        for code, effect in grant_rows:
            if effect == "deny":
                permissions.discard(code)
            elif effect == "allow":
                permissions.add(code)

        if user.role == PlatformRole.ADMIN:
            permissions.update(PERMISSION_CODES)

        if user.active_workspace_id != workspace.id:
            user.active_workspace_id = workspace.id
            await self.db.flush()

        return WorkspaceContext(
            organization_id=member.organization_id,
            workspace_id=workspace.id,
            role_name=role.name,
            permissions=frozenset(permissions),
        )

    async def resolve_or_raise(self, user: User, workspace_id: str | None = None) -> WorkspaceContext:
        ctx = await self.resolve(user, workspace_id=workspace_id)
        if ctx is None:
            raise WorkspaceNotFound("workspace not found")
        return ctx

    async def require(self, user: User, permission: str, *, workspace_id: str | None = None) -> WorkspaceContext:
        ctx = await self.resolve_or_raise(user, workspace_id)
        if not ctx.has(permission):
            raise PermissionDenied(permission)
        return ctx

    async def list_for_user(self, user: User) -> list[dict]:
        rows = (
            await self.db.execute(
                select(WorkspaceMember, Workspace, Organization, AccessRole)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .join(Organization, Organization.id == Workspace.organization_id)
                .join(AccessRole, AccessRole.id == WorkspaceMember.role_id)
                .where(
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.status == "active",
                    Workspace.deleted_at.is_(None),
                    Organization.deleted_at.is_(None),
                )
                .order_by(Organization.created_at.asc(), Workspace.created_at.asc())
            )
        ).all()
        return [
            {
                "id": workspace.id,
                "organization_id": workspace.organization_id,
                "organization_name": org.name,
                "name": workspace.name,
                "slug": workspace.slug,
                "is_personal": bool(workspace.is_personal),
                "role": role.name,
                "is_active": user.active_workspace_id == workspace.id,
                "created_at": workspace.created_at,
                "updated_at": workspace.updated_at,
            }
            for _, workspace, org, role in rows
        ]

    async def switch(self, user: User, workspace_id: str) -> WorkspaceContext:
        ctx = await self.resolve_or_raise(user, workspace_id)
        user.active_workspace_id = ctx.workspace_id
        await self.db.flush()
        return ctx

    async def list_members(self, user: User, workspace_id: str | None = None) -> list[dict]:
        ctx = await self.require(user, "workspace.read", workspace_id=workspace_id)
        rows = (
            await self.db.execute(
                select(WorkspaceMember, User, AccessRole)
                .join(User, User.id == WorkspaceMember.user_id)
                .join(AccessRole, AccessRole.id == WorkspaceMember.role_id)
                .where(
                    WorkspaceMember.workspace_id == ctx.workspace_id,
                    WorkspaceMember.status == "active",
                )
                .order_by(User.email.asc())
            )
        ).all()
        return [
            {
                "user_id": member.user_id,
                "email": member_user.email,
                "name": member_user.name,
                "role": role.name,
                "status": member.status,
                "created_at": member.created_at,
            }
            for member, member_user, role in rows
        ]


async def require_workspace_permission(
    db: AsyncSession,
    user: User,
    permission: str,
    *,
    workspace_id: str | None = None,
) -> WorkspaceContext:
    try:
        return await WorkspaceService(db).require(user, permission, workspace_id=workspace_id)
    except WorkspaceNotFound:
        raise
    except PermissionDenied:
        raise
