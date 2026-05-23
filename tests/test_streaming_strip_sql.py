import json
from types import SimpleNamespace
import unittest

from src.routers.streaming import (
    ensure_chart_artifact,
    stream_agent_events,
    strip_noop_schema_sql_artifacts,
    strip_sql_artifacts,
)


class StripSqlArtifactsTests(unittest.TestCase):
    def test_removes_explicit_sql_fence(self) -> None:
        text = """Co 3 bang.

```sql
SELECT COUNT(*) FROM information_schema.tables;
```
"""
        self.assertEqual(strip_sql_artifacts(text), "Co 3 bang.")

    def test_removes_unlabeled_sql_fence(self) -> None:
        text = """Ket qua la 10.

```
SELECT department_id, COUNT(*) FROM employees GROUP BY department_id;
```
"""
        self.assertEqual(strip_sql_artifacts(text), "Ket qua la 10.")

    def test_preserves_non_sql_fence(self) -> None:
        text = """Example:

```python
print("hello")
```
"""
        self.assertIn("```python", strip_sql_artifacts(text))

    def test_preserves_chart_fence(self) -> None:
        text = """Ket qua theo phong ban.

```chart
{"title":"Nhan su","type":"bar","data":[{"label":"A","value":1},{"label":"B","value":2}]}
```
"""
        cleaned = strip_sql_artifacts(text)
        self.assertIn("```chart", cleaned)
        self.assertIn('"type":"bar"', cleaned)

    def test_repairs_unclosed_chart_from_tool_output(self) -> None:
        chart = """```chart
{"title":"Nhan su","type":"bar","data":[{"label":"A","value":1},{"label":"B","value":2}]}
```"""
        text = "Tong quan nhan su.\n\n```chart"

        repaired = ensure_chart_artifact(text, chart)

        self.assertIn(chart, repaired)
        self.assertNotIn("```chart\n\n```chart", repaired)

    def test_inserts_missing_chart_from_tool_output(self) -> None:
        chart = """```chart
{"title":"Nhan su","type":"bar","data":[{"label":"A","value":1},{"label":"B","value":2}]}
```"""
        text = "Tong quan nhan su.\n\n\u2191 Engineering dan dau."

        repaired = ensure_chart_artifact(text, chart)

        self.assertTrue(repaired.startswith("Tong quan nhan su."))
        self.assertIn(chart, repaired)
        self.assertIn("\u2191 Engineering dan dau.", repaired)

    def test_removes_prefixed_inline_sql(self) -> None:
        text = "Ket qua la 5.\nSQL: SELECT * FROM employees LIMIT 5"
        self.assertEqual(strip_sql_artifacts(text), "Ket qua la 5.")

    def test_removes_inline_backtick_sql(self) -> None:
        text = "Ket qua duoc tinh bang `SELECT COUNT(*) FROM employees`."
        self.assertEqual(strip_sql_artifacts(text), "Ket qua duoc tinh bang.")

    def test_removes_schema_noop_sql_fence(self) -> None:
        text = """Schema public hien co 9 bang.

```sql
-- Không có khuyến nghị ALTER TABLE / CREATE INDEX cho yêu cầu chỉ liệt kê bảng.
```
"""
        self.assertEqual(strip_noop_schema_sql_artifacts(text), "Schema public hien co 9 bang.")

    def test_preserves_schema_real_ddl_fence(self) -> None:
        text = """Nen them index cho khoa ngoai.

```sql
CREATE INDEX idx_employees_department_id ON employees(department_id);
```
"""
        cleaned = strip_noop_schema_sql_artifacts(text)
        self.assertIn("```sql", cleaned)
        self.assertIn("CREATE INDEX idx_employees_department_id", cleaned)


class StreamAgentEventsTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_message_uses_final_state_not_internal_tokens(self) -> None:
        class FakePlannerGraph:
            async def astream_events(self, *_args, **_kwargs):
                yield {
                    "event": "on_chat_model_stream",
                    "data": {"chunk": SimpleNamespace(content='{"steps":[{"agent_type":"sql"}]}')},
                }
                yield {
                    "event": "on_chain_end",
                    "data": {
                        "output": {
                            "messages": [SimpleNamespace(content="Câu trả lời cuối cùng.")]
                        }
                    },
                }

        payloads = []
        async for chunk in stream_agent_events(
            FakePlannerGraph(),
            short_name="planner",
            messages=[("human", "lập kế hoạch nhiều bước")],
        ):
            payloads.append(json.loads(chunk.removeprefix("data: ").strip()))

        self.assertNotIn("token", [payload["type"] for payload in payloads])
        message = next(payload for payload in payloads if payload["type"] == "message")
        self.assertEqual(message["content"], "Câu trả lời cuối cùng.")


if __name__ == "__main__":
    unittest.main()
