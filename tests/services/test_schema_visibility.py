import unittest
from unittest.mock import patch

from src.domains.database import ColumnInfo, QueryResult, SchemaInfo, TableInfo
from src.services.schema_visibility import (
    ImportedTablesConfig,
    SchemaVisibilityClient,
    filter_internal_schema,
    query_references_non_imported_table,
    query_references_internal_table,
)


class SchemaVisibilityTests(unittest.TestCase):
    def test_filter_internal_schema_keeps_business_tables_by_default(self) -> None:
        info = SchemaInfo(
            schema="public",
            tables=[
                TableInfo(
                    name="employees",
                    schema="public",
                    columns=[],
                    foreign_keys=[],
                    row_count=10,
                ),
                TableInfo(
                    name="users",
                    schema="public",
                    columns=[],
                    foreign_keys=[],
                    row_count=1,
                ),
            ],
        )

        filtered = filter_internal_schema(info)

        self.assertEqual(filtered.table_names(), ["employees", "users"])

    def test_filter_internal_schema_uses_explicit_app_table_override(self) -> None:
        info = SchemaInfo(
            schema="public",
            tables=[
                TableInfo(name="employees", schema="public", columns=[], foreign_keys=[], row_count=10),
                TableInfo(name="write_audit", schema="public", columns=[], foreign_keys=[], row_count=1),
            ],
        )

        with patch.dict("os.environ", {"INTERNAL_APP_TABLES": "write_audit"}, clear=False):
            filtered = filter_internal_schema(info)

        self.assertEqual(filtered.table_names(), ["employees"])

    def test_query_reference_detection_targets_table_references(self) -> None:
        with patch.dict("os.environ", {"INTERNAL_APP_TABLES": "user_sessions"}, clear=False):
            self.assertTrue(query_references_internal_table("select * from employees e join user_sessions s on true"))
            self.assertFalse(query_references_internal_table('select * from "public"."users" limit 1'))
            self.assertFalse(query_references_internal_table("select users from employees"))

    def test_imported_table_detection_ignores_extract_from_expression(self) -> None:
        config = ImportedTablesConfig(
            schema="public",
            tables=frozenset({"account", "district", "client", "disp", "card"}),
        )

        self.assertFalse(
            query_references_non_imported_table(
                "SELECT T1.account_id FROM account AS T1 "
                "JOIN district AS T2 ON T1.district_id = T2.district_id "
                "WHERE EXTRACT(YEAR FROM T1.date) = 1993",
                config,
            )
        )
        self.assertFalse(
            query_references_non_imported_table(
                "SELECT EXTRACT(YEAR FROM age(CURRENT_DATE, c.birth_date)) "
                "FROM client c JOIN disp d ON c.client_id = d.client_id "
                "JOIN card ca ON d.disp_id = ca.disp_id",
                config,
            )
        )

    def test_imported_table_detection_stops_from_clause_at_subquery_boundary(self) -> None:
        config = ImportedTablesConfig(
            schema="public",
            tables=frozenset({"client", "disp", "trans"}),
        )

        self.assertFalse(
            query_references_non_imported_table(
                "WITH female_clients AS ("
                "  SELECT client_id FROM client WHERE gender = 'F'"
                "), account_avg AS ("
                "  SELECT d.account_id, ROUND(AVG(t.amount)::numeric, 2) AS avg_salary "
                "  FROM disp d JOIN trans t ON t.account_id = d.account_id "
                "  JOIN female_clients fc ON fc.client_id = d.client_id "
                "  GROUP BY d.account_id"
                ") "
                "SELECT aa.account_id, aa.avg_salary "
                "FROM account_avg aa "
                "WHERE aa.avg_salary = (SELECT MIN(avg_salary) FROM account_avg)",
                config,
            )
        )

    def test_visibility_client_blocks_explicit_internal_sql(self) -> None:
        client = SchemaVisibilityClient(_DummyClient())

        with patch.dict("os.environ", {"INTERNAL_APP_TABLES": "write_audit"}, clear=False):
            with self.assertRaises(PermissionError):
                client.execute_sql("select * from write_audit")

        result = client.execute_sql("select full_name from employees")
        self.assertEqual(result.columns, ["full_name"])


class _DummyClient:
    def check_connection(self) -> None:
        return None

    def execute_sql(self, query, params=None, *, limit=100) -> QueryResult:
        return QueryResult(columns=["full_name"], rows=[], row_count=0)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(
            schema=schema,
            tables=[
                TableInfo(
                    name="employees",
                    schema=schema,
                    columns=[
                        ColumnInfo(
                            name="full_name",
                            data_type="text",
                            is_nullable=False,
                            is_primary_key=False,
                            default=None,
                        )
                    ],
                    foreign_keys=[],
                    row_count=10,
                )
            ],
        )

    def close(self) -> None:
        return None


if __name__ == "__main__":
    unittest.main()
