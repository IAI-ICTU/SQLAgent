"""storage v2 app schema

Revision ID: 0008_storage_v2_app_schema
Revises: 0007_dashboard
Create Date: 2026-05-04
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0008_storage_v2_app_schema"
down_revision: Union[str, None] = "0007_dashboard"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_SCHEMA = "app"
EMBEDDING_DIMENSIONS = 1536


def _execute_statements(sql: str) -> None:
    for statement in sql.split(";"):
        statement = statement.strip()
        if statement:
            op.execute(statement)


def upgrade() -> None:
    # Storage v2 is intentionally a clean metadata layout. Legacy public app
    # tables are removed instead of backfilled.
    _execute_statements(
        """
        DROP TABLE IF EXISTS public.guardrail_events CASCADE;
        DROP TABLE IF EXISTS public.agent_episodes CASCADE;
        DROP TABLE IF EXISTS public.memory_items CASCADE;
        DROP TABLE IF EXISTS public.conversation_turns CASCADE;
        DROP TABLE IF EXISTS public.conversation_threads CASCADE;
        DROP TABLE IF EXISTS public.dashboard_tiles CASCADE;
        DROP TABLE IF EXISTS public.dashboards CASCADE;
        DROP TABLE IF EXISTS public.knowledge_sql_pairs CASCADE;
        DROP TABLE IF EXISTS public.knowledge_instructions CASCADE;
        DROP TABLE IF EXISTS public.active_connections CASCADE;
        DROP TABLE IF EXISTS public.user_db_connections CASCADE;
        DROP TABLE IF EXISTS public.sessions CASCADE;
        DROP TABLE IF EXISTS public.oauth_accounts CASCADE;
        DROP TABLE IF EXISTS public.users CASCADE;
        CREATE SCHEMA IF NOT EXISTS app;
        CREATE EXTENSION IF NOT EXISTS vector;
        """
    )

    _execute_statements(
        f"""
        CREATE TABLE app.users (
            id VARCHAR(36) PRIMARY KEY,
            email VARCHAR(255) NOT NULL UNIQUE,
            name VARCHAR(255),
            avatar_url VARCHAR(512),
            password_hash VARCHAR(255),
            password_updated_at TIMESTAMPTZ,
            role VARCHAR(16) NOT NULL DEFAULT 'user',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            active_workspace_id VARCHAR(36),
            deactivated_at TIMESTAMPTZ,
            deleted_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX ix_app_users_email ON app.users(email);
        CREATE INDEX ix_app_users_active_workspace_id ON app.users(active_workspace_id);

        CREATE TABLE app.oauth_accounts (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            provider VARCHAR(32) NOT NULL,
            provider_account_id VARCHAR(255) NOT NULL,
            access_token_enc VARCHAR(2048),
            refresh_token_enc VARCHAR(2048),
            expires_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_provider_account UNIQUE(provider, provider_account_id)
        );
        CREATE INDEX ix_oauth_accounts_user_id ON app.oauth_accounts(user_id);

        CREATE TABLE app.sessions (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            expires_at TIMESTAMPTZ NOT NULL,
            last_seen_at TIMESTAMPTZ NOT NULL,
            user_agent VARCHAR(512),
            ip VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX ix_sessions_user_id ON app.sessions(user_id);
        CREATE INDEX ix_sessions_user_expires ON app.sessions(user_id, expires_at);
        CREATE INDEX ix_sessions_expires ON app.sessions(expires_at);

        CREATE TABLE app.organizations (
            id VARCHAR(36) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            slug VARCHAR(255) NOT NULL,
            owner_user_id VARCHAR(36) REFERENCES app.users(id) ON DELETE SET NULL,
            kind VARCHAR(32) NOT NULL DEFAULT 'personal',
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ,
            CONSTRAINT uq_organizations_slug UNIQUE(slug)
        );
        CREATE INDEX ix_organizations_owner ON app.organizations(owner_user_id);

        CREATE TABLE app.workspaces (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            name VARCHAR(255) NOT NULL,
            slug VARCHAR(255) NOT NULL,
            is_personal BOOLEAN NOT NULL DEFAULT FALSE,
            created_by_user_id VARCHAR(36) REFERENCES app.users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ,
            CONSTRAINT uq_workspaces_org_slug UNIQUE(organization_id, slug)
        );
        CREATE INDEX ix_workspaces_org ON app.workspaces(organization_id);

        CREATE TABLE app.permissions (
            code VARCHAR(96) PRIMARY KEY,
            description VARCHAR(255),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        CREATE TABLE app.roles (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            name VARCHAR(64) NOT NULL,
            description VARCHAR(255),
            is_system BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_roles_workspace_name UNIQUE(workspace_id, name)
        );
        CREATE INDEX ix_roles_workspace ON app.roles(workspace_id);

        CREATE TABLE app.role_permissions (
            id VARCHAR(36) PRIMARY KEY,
            role_id VARCHAR(36) NOT NULL REFERENCES app.roles(id) ON DELETE CASCADE,
            permission_code VARCHAR(96) NOT NULL REFERENCES app.permissions(code) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_role_permission UNIQUE(role_id, permission_code)
        );
        CREATE INDEX ix_role_permissions_code ON app.role_permissions(permission_code);

        CREATE TABLE app.workspace_members (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            role_id VARCHAR(36) NOT NULL REFERENCES app.roles(id) ON DELETE RESTRICT,
            status VARCHAR(16) NOT NULL DEFAULT 'active',
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_workspace_member_user UNIQUE(workspace_id, user_id)
        );
        CREATE INDEX ix_workspace_members_user ON app.workspace_members(user_id);

        CREATE TABLE app.resource_grants (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            resource_type VARCHAR(64) NOT NULL,
            resource_id VARCHAR(36) NOT NULL,
            principal_type VARCHAR(16) NOT NULL,
            principal_id VARCHAR(36) NOT NULL,
            permission_code VARCHAR(96) NOT NULL REFERENCES app.permissions(code) ON DELETE CASCADE,
            effect VARCHAR(16) NOT NULL DEFAULT 'allow',
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_resource_grant UNIQUE(resource_type, resource_id, principal_type, principal_id, permission_code)
        );
        CREATE INDEX ix_resource_grants_workspace ON app.resource_grants(workspace_id);
        CREATE INDEX ix_resource_grants_principal ON app.resource_grants(principal_type, principal_id);

        CREATE TABLE app.user_db_connections (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            name VARCHAR(128) NOT NULL,
            db_type VARCHAR(32) NOT NULL,
            host VARCHAR(255),
            port INTEGER,
            username VARCHAR(128),
            password_enc VARCHAR(2048),
            database VARCHAR(255),
            ssl_mode VARCHAR(32),
            extras_json JSONB,
            status VARCHAR(32) NOT NULL DEFAULT 'untested',
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            last_used_at TIMESTAMPTZ,
            last_tested_at TIMESTAMPTZ,
            deleted_at TIMESTAMPTZ,
            CONSTRAINT uq_workspace_conn_name UNIQUE(workspace_id, name)
        );
        CREATE INDEX ix_user_db_conn_user ON app.user_db_connections(user_id);
        CREATE INDEX ix_user_db_conn_workspace ON app.user_db_connections(workspace_id);
        CREATE INDEX ix_user_db_conn_status ON app.user_db_connections(workspace_id, status);

        CREATE TABLE app.active_connections (
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            connection_id VARCHAR(36) NOT NULL REFERENCES app.user_db_connections(id) ON DELETE CASCADE,
            set_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY(user_id, workspace_id)
        );
        CREATE INDEX ix_active_connections_workspace ON app.active_connections(workspace_id);

        CREATE TABLE app.knowledge_instructions (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            connection_id VARCHAR(36) REFERENCES app.user_db_connections(id) ON DELETE SET NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            instruction TEXT NOT NULL,
            questions JSONB,
            is_default BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_knowledge_instr_user ON app.knowledge_instructions(user_id);
        CREATE INDEX ix_knowledge_instr_workspace ON app.knowledge_instructions(workspace_id, is_default);

        CREATE TABLE app.knowledge_sql_pairs (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            connection_id VARCHAR(36) REFERENCES app.user_db_connections(id) ON DELETE SET NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            question VARCHAR(1000) NOT NULL,
            sql TEXT,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_knowledge_sqlpair_user ON app.knowledge_sql_pairs(user_id);
        CREATE INDEX ix_knowledge_sqlpair_workspace ON app.knowledge_sql_pairs(workspace_id, created_at);

        CREATE TABLE app.dashboards (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            connection_id VARCHAR(36) REFERENCES app.user_db_connections(id) ON DELETE SET NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            auto_refresh_enabled BOOLEAN NOT NULL DEFAULT FALSE,
            auto_refresh_seconds INTEGER NOT NULL DEFAULT 60,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ,
            CONSTRAINT uq_dashboard_workspace_user UNIQUE(workspace_id, user_id)
        );
        CREATE INDEX ix_dashboards_workspace ON app.dashboards(workspace_id);

        CREATE TABLE app.dashboard_tiles (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            dashboard_id VARCHAR(36) NOT NULL REFERENCES app.dashboards(id) ON DELETE CASCADE,
            connection_id VARCHAR(36) REFERENCES app.user_db_connections(id) ON DELETE SET NULL,
            title VARCHAR(200) NOT NULL,
            sql TEXT NOT NULL,
            tile_type VARCHAR(16) NOT NULL,
            config_json JSONB,
            position INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_dashboard_tile_dashboard ON app.dashboard_tiles(dashboard_id);
        CREATE INDEX ix_dashboard_tile_workspace ON app.dashboard_tiles(workspace_id, position);

        CREATE TABLE app.conversation_threads (
            id VARCHAR(120) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            title VARCHAR(200),
            short_summary TEXT,
            long_summary TEXT,
            token_estimate INTEGER NOT NULL DEFAULT 0,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_conversation_threads_workspace_updated ON app.conversation_threads(workspace_id, updated_at DESC);
        CREATE INDEX ix_conversation_threads_user_updated ON app.conversation_threads(user_id, updated_at DESC);

        CREATE TABLE app.conversation_messages (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            thread_id VARCHAR(120) NOT NULL REFERENCES app.conversation_threads(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            role VARCHAR(16) NOT NULL CHECK(role IN ('user', 'assistant', 'system', 'tool')),
            agent VARCHAR(32),
            content TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_conversation_messages_thread_created ON app.conversation_messages(thread_id, created_at DESC);
        CREATE INDEX ix_conversation_messages_workspace_created ON app.conversation_messages(workspace_id, created_at DESC);

        CREATE TABLE app.agent_runs (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            thread_id VARCHAR(120) REFERENCES app.conversation_threads(id) ON DELETE SET NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            agent VARCHAR(32) NOT NULL,
            intent VARCHAR(64) NOT NULL,
            question TEXT NOT NULL,
            final_answer TEXT,
            route_metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            result_preview JSONB,
            sql_text TEXT,
            status VARCHAR(32) NOT NULL DEFAULT 'success',
            latency_ms INTEGER,
            created_at TIMESTAMPTZ NOT NULL,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_agent_runs_thread_created ON app.agent_runs(thread_id, created_at DESC);
        CREATE INDEX ix_agent_runs_workspace_agent_created ON app.agent_runs(workspace_id, agent, created_at DESC);

        CREATE TABLE app.tool_calls (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            agent_run_id VARCHAR(36) NOT NULL REFERENCES app.agent_runs(id) ON DELETE CASCADE,
            name VARCHAR(128) NOT NULL,
            args_json JSONB,
            output_preview JSONB,
            status VARCHAR(32) NOT NULL DEFAULT 'done',
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX ix_tool_calls_run_created ON app.tool_calls(agent_run_id, created_at);

        CREATE TABLE app.message_artifacts (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            message_id VARCHAR(36) NOT NULL REFERENCES app.conversation_messages(id) ON DELETE CASCADE,
            artifact_type VARCHAR(64) NOT NULL,
            payload_json JSONB,
            created_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX ix_message_artifacts_message ON app.message_artifacts(message_id);

        CREATE TABLE app.memory_items (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            thread_id VARCHAR(120) REFERENCES app.conversation_threads(id) ON DELETE SET NULL,
            namespace VARCHAR(64) NOT NULL DEFAULT 'default',
            memory_type VARCHAR(32) NOT NULL CHECK(memory_type IN ('long_term', 'episodic', 'semantic')),
            content TEXT NOT NULL,
            source_message_id VARCHAR(36) REFERENCES app.conversation_messages(id) ON DELETE SET NULL,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            importance DOUBLE PRECISION NOT NULL DEFAULT 0,
            confidence DOUBLE PRECISION NOT NULL DEFAULT 0,
            schema_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            last_accessed_at TIMESTAMPTZ,
            deleted_at TIMESTAMPTZ
        );
        CREATE INDEX ix_memory_items_workspace_namespace_type ON app.memory_items(workspace_id, namespace, memory_type, updated_at DESC);
        CREATE INDEX ix_memory_items_user_namespace ON app.memory_items(user_id, namespace);

        CREATE TABLE app.memory_embeddings (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL REFERENCES app.organizations(id) ON DELETE CASCADE,
            workspace_id VARCHAR(36) NOT NULL REFERENCES app.workspaces(id) ON DELETE CASCADE,
            memory_item_id VARCHAR(36) NOT NULL REFERENCES app.memory_items(id) ON DELETE CASCADE,
            embedding vector({EMBEDDING_DIMENSIONS}),
            model VARCHAR(128),
            dimensions INTEGER NOT NULL DEFAULT {EMBEDDING_DIMENSIONS},
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_memory_embedding_item UNIQUE(memory_item_id)
        );
        CREATE INDEX ix_memory_embeddings_workspace ON app.memory_embeddings(workspace_id);
        CREATE INDEX ix_memory_embeddings_vector ON app.memory_embeddings USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

        CREATE TABLE app.audit_events (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) REFERENCES app.organizations(id) ON DELETE SET NULL,
            workspace_id VARCHAR(36) REFERENCES app.workspaces(id) ON DELETE SET NULL,
            actor_user_id VARCHAR(36) REFERENCES app.users(id) ON DELETE SET NULL,
            event_type VARCHAR(96) NOT NULL,
            stage VARCHAR(32),
            action VARCHAR(32),
            severity VARCHAR(32),
            reason TEXT,
            original_text TEXT,
            sanitized_text TEXT,
            agent VARCHAR(32),
            tool_name VARCHAR(128),
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL,
            purge_after TIMESTAMPTZ
        );
        CREATE INDEX ix_audit_events_workspace_created ON app.audit_events(workspace_id, created_at DESC);
        CREATE INDEX ix_audit_events_actor_created ON app.audit_events(actor_user_id, created_at DESC);
        CREATE INDEX ix_audit_events_type_created ON app.audit_events(event_type, created_at DESC);

        CREATE TABLE app.deletion_jobs (
            id VARCHAR(36) PRIMARY KEY,
            organization_id VARCHAR(36) REFERENCES app.organizations(id) ON DELETE SET NULL,
            workspace_id VARCHAR(36) REFERENCES app.workspaces(id) ON DELETE SET NULL,
            resource_type VARCHAR(64) NOT NULL,
            resource_id VARCHAR(36) NOT NULL,
            reason VARCHAR(255),
            status VARCHAR(32) NOT NULL DEFAULT 'pending',
            requested_by_user_id VARCHAR(36) REFERENCES app.users(id) ON DELETE SET NULL,
            run_after TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX ix_deletion_jobs_status_run ON app.deletion_jobs(status, run_after);
        CREATE INDEX ix_deletion_jobs_resource ON app.deletion_jobs(resource_type, resource_id);
        """
    )

    permissions = [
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
    ]
    value_rows = []
    for code, description in permissions:
        escaped_description = description.replace("'", "''")
        value_rows.append(f"('{code}', '{escaped_description}', now())")
    values = ", ".join(value_rows)
    op.execute(
        f"""
        INSERT INTO app.permissions(code, description, created_at)
        VALUES {values}
        ON CONFLICT (code) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS app CASCADE;")
