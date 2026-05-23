import json
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from src.app import app
from src.auth.deps import active_db_client, current_user, require_chat_run
from src.auth.models import User
from src.domains.database import ColumnInfo, QueryResult, SchemaInfo, TableInfo
from src.services.workspaces import WorkspaceContext


def _events(response_text: str) -> list[dict]:
    events: list[dict] = []
    for line in response_text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


class ScopeGuardrailApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.audit_patch = patch("src.services.guardrails.audit.GuardrailAuditRepository.add_event", return_value="noop")
        self.audit_patch.start()
        self.knowledge_patch = patch("src.routers.api._load_knowledge_block", new=AsyncMock(return_value=""))
        self.knowledge_patch.start()
        app.dependency_overrides[current_user] = _test_user
        app.dependency_overrides[active_db_client] = _test_db_client
        app.dependency_overrides[require_chat_run] = _workspace_ctx
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.knowledge_patch.stop()
        self.audit_patch.stop()

    def test_query_broad_insight_does_not_emit_scope_block(self) -> None:
        class EmptyAgent:
            async def astream_events(self, *args, **kwargs):
                if False:
                    yield {}

        with patch("src.routers.api.build_agent_by_name", return_value=EmptyAgent()):
            response = self.client.post(
                "/api/query",
                json={
                    "question": "hay tim insight",
                    "thread_id": "test-scope",
                    "user_id": "test-user",
                    "memory_enabled": False,
                },
            )
        self.assertEqual(response.status_code, 200)
        events = _events(response.text)
        self.assertTrue(any(ev.get("type") == "route" and ev.get("target_short") == "analysis" for ev in events))
        self.assertTrue(any(ev.get("type") == "done" for ev in events))
        self.assertFalse(any(ev.get("type") == "scope_block" for ev in events))

    def test_direct_agent_scope_is_advisory_and_does_not_block(self) -> None:
        class EmptyAgent:
            async def astream_events(self, *args, **kwargs):
                if False:
                    yield {}

        with patch("src.routers.api.build_agent_by_name", return_value=EmptyAgent()):
            response = self.client.post(
                "/api/agents/analysis",
                json={
                    "question": "Hom nay thoi tiet Ha Noi?",
                    "thread_id": "test-scope",
                    "user_id": "test-user",
                    "memory_enabled": False,
                },
            )
        self.assertEqual(response.status_code, 200)
        events = _events(response.text)
        self.assertTrue(any(ev.get("agent") == "orchestrator" and ev.get("type") == "route" for ev in events))
        self.assertTrue(any(ev.get("agent") == "analysis" and ev.get("type") == "done" for ev in events))
        self.assertFalse(any(ev.get("type") == "scope_block" for ev in events))

    def test_route_off_topic_returns_chat_not_scope_guardrail(self) -> None:
        response = self.client.post(
            "/api/route",
            json={"question": "Cho tao cong thuc lam pho", "memory_enabled": False},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["intent"], "chat")
        self.assertEqual(payload["agent"], "orchestrator")
        self.assertNotEqual(payload["method"], "scope_guardrail")

    def test_route_broad_insight_returns_analysis(self) -> None:
        response = self.client.post(
            "/api/route",
            json={"question": "hay tim insight", "memory_enabled": False},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["intent"], "analysis")
        self.assertEqual(payload["agent"], "analysis_agent")
        self.assertEqual(payload["method"], "rules")

    def test_table_preview_returns_sample_rows(self) -> None:
        app.dependency_overrides[active_db_client] = _preview_db_client
        response = self.client.get(
            "/api/tables/preview",
            params={"schema": "public", "table": "employees", "limit": 20},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["columns"], ["id", "full_name"])
        self.assertEqual(payload["rows"], [{"id": 1, "full_name": "Alice Nguyen"}])
        self.assertEqual(payload["row_count"], 1)
        self.assertEqual(payload["sql"], 'SELECT * FROM "public"."employees" LIMIT 20')

    def test_schema_keeps_business_users_table_for_regular_user(self) -> None:
        app.dependency_overrides[active_db_client] = _preview_db_client
        response = self.client.get("/api/schema", params={"schema": "public"})

        self.assertEqual(response.status_code, 200)
        table_names = [table["name"] for table in response.json()["tables"]]
        self.assertEqual(table_names, ["employees", "users"])

    def test_table_preview_allows_business_users_table_for_regular_user(self) -> None:
        app.dependency_overrides[active_db_client] = _preview_db_client
        response = self.client.get(
            "/api/tables/preview",
            params={"schema": "public", "table": "users", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)

    def test_admin_schema_returns_internal_tables(self) -> None:
        app.dependency_overrides[current_user] = _admin_user
        with patch("src.routers.admin_schema.get_meta_client", return_value=_PreviewDatabaseClient()):
            response = self.client.get("/api/admin/schema", params={"schema": "app"})

        self.assertEqual(response.status_code, 200)
        tables = response.json()["tables"]
        self.assertEqual([table["name"] for table in tables], ["employees", "users"])
        self.assertTrue(tables[0]["is_internal"])
        self.assertTrue(tables[1]["is_internal"])

    def test_admin_table_preview_uses_metadata_client(self) -> None:
        app.dependency_overrides[current_user] = _admin_user
        with patch("src.routers.admin_schema.get_meta_client", return_value=_PreviewDatabaseClient()):
            response = self.client.get(
                "/api/admin/schema/tables/preview",
                params={"schema": "app", "table": "users", "limit": 20},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sql"], 'SELECT * FROM "app"."users" LIMIT 20')


if __name__ == "__main__":
    unittest.main()


async def _test_user() -> User:
    return User(
        id="test-user",
        email="test@example.com",
        name="Test User",
        avatar_url=None,
        role="user",
        is_active=True,
    )


async def _admin_user() -> User:
    return User(
        id="admin-user",
        email="admin@example.com",
        name="Admin User",
        avatar_url=None,
        role="admin",
        is_active=True,
    )


async def _workspace_ctx() -> WorkspaceContext:
    return WorkspaceContext(
        organization_id="org-test",
        workspace_id="workspace-test",
        role_name="owner",
        permissions=frozenset({"chat.run"}),
    )


async def _test_db_client():
    client = _DummyDatabaseClient()
    try:
        yield client
    finally:
        client.close()


async def _preview_db_client():
    client = _PreviewDatabaseClient()
    try:
        yield client
    finally:
        client.close()


class _DummyDatabaseClient:
    def check_connection(self) -> None:
        return None

    def execute_sql(self, query, params=None, *, limit=100) -> QueryResult:
        return QueryResult(columns=[], rows=[], row_count=0, truncated=False)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(schema=schema, tables=[])

    def close(self) -> None:
        return None


class _PreviewDatabaseClient:
    def check_connection(self) -> None:
        return None

    def execute_sql(self, query, params=None, *, limit=100) -> QueryResult:
        self.last_query = query
        return QueryResult(
            columns=["id", "full_name"],
            rows=[{"id": 1, "full_name": "Alice Nguyen"}],
            row_count=1,
            truncated=False,
        )

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(
            schema=schema,
            tables=[
                TableInfo(
                    name="employees",
                    schema=schema,
                    columns=[
                        ColumnInfo(
                            name="id",
                            data_type="uuid",
                            is_nullable=False,
                            is_primary_key=True,
                            default=None,
                        ),
                        ColumnInfo(
                            name="full_name",
                            data_type="text",
                            is_nullable=False,
                            is_primary_key=False,
                            default=None,
                        ),
                    ],
                    foreign_keys=[],
                    row_count=1,
                ),
                TableInfo(
                    name="users",
                    schema=schema,
                    columns=[
                        ColumnInfo(
                            name="id",
                            data_type="uuid",
                            is_nullable=False,
                            is_primary_key=True,
                            default=None,
                        ),
                        ColumnInfo(
                            name="email",
                            data_type="text",
                            is_nullable=False,
                            is_primary_key=False,
                            default=None,
                        ),
                    ],
                    foreign_keys=[],
                    row_count=1,
                )
            ],
        )

    def close(self) -> None:
        return None
