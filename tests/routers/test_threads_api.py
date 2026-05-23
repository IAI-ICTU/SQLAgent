from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.app import app
from src.auth.deps import current_user, require_chat_read, require_chat_run
from src.auth.models import User
from src.services.memory.models import ConversationTurn
from src.services.workspaces import WorkspaceContext


class ThreadsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        app.dependency_overrides[current_user] = _test_user
        app.dependency_overrides[require_chat_read] = _workspace_ctx
        app.dependency_overrides[require_chat_run] = _workspace_ctx
        self.repo = _FakeThreadRepo()
        self.manager = type("Manager", (), {"repo": self.repo})()
        self.patch = patch("src.routers.threads.get_memory_manager", return_value=self.manager)
        self.patch.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.patch.stop()

    def test_list_threads_uses_current_user_and_serializes_rows(self) -> None:
        response = self.client.get("/api/threads", params={"agent": "sql", "limit": 10})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.repo.list_args, {"user_id": "test-user", "agent": "sql", "limit": 10})
        payload = response.json()
        self.assertEqual(len(payload["items"]), 1)
        item = payload["items"][0]
        self.assertEqual(item["id"], "thread-1")
        self.assertTrue(item["title"].endswith("..."))
        self.assertEqual(item["turn_count"], 2)
        self.assertEqual(item["last_agent"], "sql")

    def test_get_thread_turns_returns_turns_for_current_user(self) -> None:
        response = self.client.get("/api/threads/thread-1/turns", params={"limit": 50})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.repo.turn_args, {"thread_id": "thread-1", "user_id": "test-user", "limit": 50})
        payload = response.json()
        self.assertEqual(payload["items"][0]["role"], "user")
        self.assertEqual(payload["items"][0]["content"], "How many employees?")
        self.assertEqual(payload["items"][1]["agent"], "sql")
        self.assertIn("created_at", payload["items"][1])

    def test_patch_and_delete_return_404_when_not_owned_or_missing(self) -> None:
        self.repo.update_ok = False
        self.repo.delete_ok = False

        patch_response = self.client.patch("/api/threads/thread-2", json={"title": "New title"})
        delete_response = self.client.delete("/api/threads/thread-2")

        self.assertEqual(patch_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)


async def _test_user() -> User:
    return User(
        id="test-user",
        email="test@example.com",
        name="Test User",
        avatar_url=None,
    )


async def _workspace_ctx() -> WorkspaceContext:
    return WorkspaceContext(
        organization_id="org-test",
        workspace_id="workspace-test",
        role_name="owner",
        permissions=frozenset({"chat.read", "chat.run"}),
    )


class _FakeThreadRepo:
    def __init__(self) -> None:
        self.list_args = None
        self.turn_args = None
        self.update_ok = True
        self.delete_ok = True
        self.now = datetime(2026, 4, 30, 12, 0, tzinfo=timezone.utc)

    def list_user_threads(self, *, user_id, agent=None, limit=50):
        self.list_args = {"user_id": user_id, "agent": agent, "limit": limit}
        return [{
            "id": "thread-1",
            "title": None,
            "short_summary": None,
            "created_at": self.now,
            "updated_at": self.now,
            "first_user_message": "Show the total number of employees grouped by department and include a short note",
            "turn_count": 2,
            "last_agent": "sql",
        }]

    def get_thread_turns(self, *, thread_id, user_id, limit=200):
        self.turn_args = {"thread_id": thread_id, "user_id": user_id, "limit": limit}
        return [
            ConversationTurn(
                id="turn-1",
                thread_id=thread_id,
                user_id=user_id,
                role="user",
                agent=None,
                content="How many employees?",
                created_at=self.now,
            ),
            ConversationTurn(
                id="turn-2",
                thread_id=thread_id,
                user_id=user_id,
                role="assistant",
                agent="sql",
                content="There are 42 employees.",
                metadata={"route": {"intent": "sql", "confidence": 1}},
                created_at=self.now,
            ),
        ]

    def update_thread_title(self, *, thread_id, user_id, title):
        return self.update_ok

    def delete_thread(self, *, thread_id, user_id):
        return self.delete_ok


if __name__ == "__main__":
    unittest.main()
