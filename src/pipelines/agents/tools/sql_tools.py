import json
import logging
import os
import re
from typing import Any

from langchain_core.tools import tool

from src.adapters.database.base import DatabaseClient
from src.domains.database import SchemaInfo, TableInfo
from src.services.guardrails import get_guardrail_manager
from src.services.sql_validation import validate_sql_against_schema

logger = logging.getLogger(__name__)

_SCHEMA_TOOL_MAX_CHARS = int(os.getenv("SCHEMA_TOOL_MAX_CHARS", "24000"))
_SQL_RESULT_TOOL_MAX_CHARS = int(os.getenv("SQL_RESULT_TOOL_MAX_CHARS", "16000"))
_TABLE_OVERVIEW_MAX_CHARS = 4000
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def build_schema_read_tools(client: DatabaseClient, *, schema_format: str = "markdown") -> list:
    """Build schema-only tools for agents that must not run arbitrary SQL."""
    guardrails = get_guardrail_manager()
    normalized_schema_format = _normalize_schema_format(schema_format)

    @tool
    def get_schema(schema_name: str = "public", table_filter: str | None = None) -> str:
        """
        Inspect the database and return its structure.

        Returns a compact markdown document listing matching tables in the
        given schema (default ``public``) along with columns, primary keys,
        foreign keys, and approximate row counts. For large databases, pass
        ``table_filter`` with a table name, column name, or comma-separated
        keywords to keep the schema small.

        Args:
            schema_name: Name of the database schema to introspect.
            table_filter: Optional table/column keywords to narrow the schema.
        """
        return _get_schema_markdown(
            client,
            guardrails=guardrails,
            schema_name=schema_name,
            table_filter=table_filter,
            tool_name="get_schema",
            output_format=normalized_schema_format,
        )

    return [get_schema]


def build_sql_tools(client: DatabaseClient, *, schema_format: str = "markdown") -> list:
    """
    Build the ``get_schema`` and ``execute_sql`` tools bound to a specific
    database client.
    """
    guardrails = get_guardrail_manager()

    @tool
    def execute_sql(query: str) -> str:
        """
        Run a read-only SQL query against the database and return the result.

        Results are returned as a markdown table capped at 100 rows.

        Args:
            query: A single SELECT statement.
        """
        decision = guardrails.check_sql_query(query, tool_name="execute_sql")
        if decision.blocked:
            guardrails.audit(
                decision,
                original_text=query,
                tool_name="execute_sql",
            )
            return f"Guardrail blocked SQL: {decision.reason}"
        if decision.action == "sanitize" and decision.sanitized_text:
            guardrails.audit(
                decision,
                original_text=query,
                tool_name="execute_sql",
            )
            query = decision.sanitized_text
        validation_error = validate_sql_against_schema(client, query)
        if validation_error is not None:
            return f"SQL error: validation failed before execution: {validation_error.message}"
        try:
            result = client.execute_sql(query, limit=100)
        except Exception as exc:
            logger.info("execute_sql error: %s", exc)
            return f"SQL error: {exc}"
        result, _ = guardrails.filter_query_result(result, tool_name="execute_sql")
        return _limit_tool_output(
            result.to_markdown(),
            max_chars=_SQL_RESULT_TOOL_MAX_CHARS,
            label="SQL result",
        )

    return build_schema_read_tools(client, schema_format=schema_format) + [execute_sql]


def build_brainstorm_tools(client: DatabaseClient) -> list:
    """Build tools for Brainstorm Agent: schema context only, no SQL execution."""
    return build_schema_read_tools(client)


def build_schema_advisor_tools(client: DatabaseClient) -> list:
    """Build metadata-read tools for Schema Advisor Agent.

    These tools keep the schema advisor specialized: it can inspect structure,
    constraints, table profile, and indexes, but it cannot run arbitrary user
    SQL through ``execute_sql``.
    """
    guardrails = get_guardrail_manager()
    tools = build_schema_read_tools(client)

    @tool
    def inspect_schema_health(schema_name: str = "public", table_filter: str | None = None) -> str:
        """
        Summarize schema design health from introspection metadata.

        Reports table/column counts and flags common design issues such as
        missing primary keys, tables without foreign keys, very wide tables,
        and nullable columns. Use this before writing schema advice.

        Args:
            schema_name: Name of the schema to inspect.
            table_filter: Optional table/column keywords to focus the scan.
        """
        info_or_error = _introspect_schema(
            client,
            guardrails=guardrails,
            schema_name=schema_name,
            tool_name="inspect_schema_health",
        )
        if isinstance(info_or_error, str):
            return info_or_error
        filters = _parse_table_filter(table_filter)
        tables = [
            table for table in info_or_error.tables
            if not filters or _matches_table_filter(table, filters)
        ]
        if not tables:
            return f"No tables matched filter `{table_filter}` in schema `{info_or_error.schema}`."

        total_columns = sum(len(table.columns) for table in tables)
        estimated_rows = sum(table.row_count or 0 for table in tables)
        lines = [
            f"# Schema health: `{info_or_error.schema}`",
            "",
            f"- Tables inspected: {len(tables)}",
            f"- Columns inspected: {total_columns}",
            f"- Approximate rows: {estimated_rows:,}",
            "",
            "## Findings",
        ]

        findings: list[str] = []
        for table in tables:
            pk_cols = [col.name for col in table.columns if col.is_primary_key]
            nullable_cols = [col.name for col in table.columns if col.is_nullable]
            if not pk_cols:
                findings.append(f"[error] `{table.name}` has no primary key.")
            if not table.foreign_keys and _looks_like_relational_table(table):
                findings.append(f"[warning] `{table.name}` has no declared foreign keys.")
            if len(table.columns) >= 25:
                findings.append(f"[info] `{table.name}` is wide ({len(table.columns)} columns).")
            if len(nullable_cols) > max(8, len(table.columns) * 0.7):
                findings.append(f"[info] `{table.name}` has many nullable columns ({len(nullable_cols)}).")

        lines.extend(findings[:40] if findings else ["No obvious structural issues from introspection metadata."])
        if len(findings) > 40:
            lines.append(f"... {len(findings) - 40} more findings omitted; use table_filter for a narrower scan.")
        return "\n".join(lines)

    @tool
    def inspect_table_profile(schema_name: str = "public", table_name: str = "") -> str:
        """
        Inspect one table's structural profile.

        Returns row count, columns, primary key columns, foreign keys, nullable
        columns, and candidate relationship columns inferred from names.

        Args:
            schema_name: Name of the schema containing the table.
            table_name: Exact table name to inspect.
        """
        clean_table = _clean_identifier(table_name)
        if clean_table is None:
            return "schema advisor tool error: table_name must be a simple table identifier."
        info_or_error = _introspect_schema(
            client,
            guardrails=guardrails,
            schema_name=schema_name,
            tool_name="inspect_table_profile",
        )
        if isinstance(info_or_error, str):
            return info_or_error
        table = _find_table(info_or_error, clean_table)
        if table is None:
            return (
                f"Table `{clean_table}` not found in schema `{info_or_error.schema}`.\n\n"
                f"Available tables: {_join_names([t.name for t in info_or_error.tables])}"
            )

        pk_cols = [col.name for col in table.columns if col.is_primary_key]
        nullable_cols = [col.name for col in table.columns if col.is_nullable]
        candidate_fk_cols = [
            col.name for col in table.columns
            if col.name.lower().endswith("_id") and col.name not in pk_cols
        ]
        lines = [
            f"# Table profile: `{info_or_error.schema}.{table.name}`",
            "",
            f"- Approximate rows: {table.row_count if table.row_count is not None else 'unknown'}",
            f"- Column count: {len(table.columns)}",
            f"- Primary key columns: {_join_plain(pk_cols) if pk_cols else '(none)'}",
            f"- Nullable columns: {_join_plain(nullable_cols[:20]) if nullable_cols else '(none)'}",
            f"- Candidate relationship columns: {_join_plain(candidate_fk_cols[:20]) if candidate_fk_cols else '(none inferred)'}",
            "",
            "## Foreign keys",
        ]
        if table.foreign_keys:
            lines.extend(f"- `{fk.column}` -> `{fk.ref_table}.{fk.ref_column}`" for fk in table.foreign_keys)
        else:
            lines.append("(none declared)")
        lines.extend(["", "## Columns"])
        for col in table.columns:
            flags: list[str] = []
            if col.is_primary_key:
                flags.append("PK")
            if not col.is_nullable:
                flags.append("NOT NULL")
            if col.default is not None:
                flags.append(f"default={col.default}")
            suffix = f" [{', '.join(flags)}]" if flags else ""
            lines.append(f"- `{col.name}` {col.data_type}{suffix}")
        return "\n".join(lines)

    @tool
    def inspect_indexes(schema_name: str = "public", table_name: str | None = None) -> str:
        """
        Inspect indexes for a schema or one table when the database supports it.

        Uses vendor metadata tables/PRAGMA through fixed read-only queries.
        It does not accept arbitrary SQL.

        Args:
            schema_name: Schema/database name to inspect.
            table_name: Optional exact table name to narrow the index listing.
        """
        schema_decision = guardrails.check_schema_name(schema_name, tool_name="inspect_indexes")
        if schema_decision.blocked:
            guardrails.audit(schema_decision, original_text=schema_name, tool_name="inspect_indexes")
            return f"Guardrail blocked inspect_indexes: {schema_decision.reason}"
        clean_table = _clean_identifier(table_name) if table_name else None
        if table_name and clean_table is None:
            return "schema advisor tool error: table_name must be a simple table identifier."
        return _inspect_indexes(client, schema_name=schema_name, table_name=clean_table)

    return tools + [inspect_schema_health, inspect_table_profile, inspect_indexes]


def _get_schema_markdown(
    client: DatabaseClient,
    *,
    guardrails,
    schema_name: str,
    table_filter: str | None,
    tool_name: str,
    output_format: str = "markdown",
) -> str:
    info_or_error = _introspect_schema(
        client,
        guardrails=guardrails,
        schema_name=schema_name,
        tool_name=tool_name,
    )
    if isinstance(info_or_error, str):
        return info_or_error
    if output_format == "json":
        return _schema_to_limited_json(info_or_error, table_filter=table_filter)
    return _schema_to_limited_markdown(info_or_error, table_filter=table_filter)


def _normalize_schema_format(value: str) -> str:
    normalized = (value or "markdown").strip().lower()
    return "json" if normalized in {"json", "structured", "structured_json"} else "markdown"


def _introspect_schema(
    client: DatabaseClient,
    *,
    guardrails,
    schema_name: str,
    tool_name: str,
) -> SchemaInfo | str:
    decision = guardrails.check_schema_name(schema_name, tool_name=tool_name)
    if decision.blocked:
        guardrails.audit(decision, original_text=schema_name, tool_name=tool_name)
        return f"Guardrail blocked {tool_name}: {decision.reason}"
    try:
        return client.introspect(schema_name)
    except Exception as exc:
        logger.exception("%s failed", tool_name)
        return f"Error fetching schema metadata: {exc}"


def _schema_to_limited_markdown(info: SchemaInfo, *, table_filter: str | None = None) -> str:
    """Render schema for the LLM without letting large DBs blow the context."""
    if not info.tables:
        return f"_(schema `{info.schema}` has no tables)_"

    filters = _parse_table_filter(table_filter)
    all_tables = info.tables
    tables = [table for table in all_tables if _matches_table_filter(table, filters)] if filters else all_tables
    if not tables:
        return (
            f"# Schema: `{info.schema}`\n\n"
            f"No tables matched filter `{table_filter}`.\n\n"
            f"Available tables: {_join_names([table.name for table in all_tables])}"
        )

    lines: list[str] = [f"# Schema: `{info.schema}`", ""]
    if filters:
        lines.append(f"_Filtered by: `{table_filter}`_")
        lines.append("")
    else:
        lines.append(
            "Available tables: "
            + _join_names([table.name for table in all_tables], max_chars=_TABLE_OVERVIEW_MAX_CHARS)
        )
        lines.append("")

    omitted: list[str] = []
    current = "\n".join(lines)
    for table in tables:
        block = _table_to_markdown(table)
        next_size = len(current) + len(block) + 2
        if next_size > _SCHEMA_TOOL_MAX_CHARS:
            omitted.append(table.name)
            continue
        lines.append(block)
        current = "\n".join(lines)

    if omitted:
        lines.append(_schema_truncation_note(omitted))

    return _limit_tool_output(
        "\n".join(lines).rstrip() + "\n",
        max_chars=_SCHEMA_TOOL_MAX_CHARS,
        label="schema",
    )


def _table_to_markdown(table: TableInfo) -> str:
    row_txt = f" - ~{table.row_count} rows" if table.row_count is not None else ""
    lines = [f"## `{table.name}`{row_txt}"]
    for column in table.columns:
        flags: list[str] = []
        if column.is_primary_key:
            flags.append("PK")
        if not column.is_nullable:
            flags.append("NOT NULL")
        flag_txt = f" [{', '.join(flags)}]" if flags else ""
        lines.append(f"- `{column.name}` {column.data_type}{flag_txt}")
    if table.foreign_keys:
        lines.append("- **FKs:**")
        for fk in table.foreign_keys:
            lines.append(f"  - `{fk.column}` -> `{fk.ref_table}.{fk.ref_column}`")
    return "\n".join(lines) + "\n"


def _parse_table_filter(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip().lower() for part in value.replace("\n", ",").split(",") if part.strip()]


def _matches_table_filter(table: TableInfo, filters: list[str]) -> bool:
    if not filters:
        return True
    table_name = table.name.lower()
    column_names = [column.name.lower() for column in table.columns]
    return any(
        token in table_name or any(token in column_name for column_name in column_names)
        for token in filters
    )


def _join_names(names: list[str], *, max_chars: int = 1200) -> str:
    text = ", ".join(f"`{name}`" for name in names)
    if len(text) <= max_chars:
        return text
    visible = []
    total = 0
    for name in names:
        piece = f"`{name}`"
        next_total = total + len(piece) + (2 if visible else 0)
        if next_total > max_chars:
            break
        visible.append(piece)
        total = next_total
    remaining = max(0, len(names) - len(visible))
    return ", ".join(visible) + (f", ... ({remaining} more)" if remaining else "")


def _schema_truncation_note(omitted: list[str]) -> str:
    return (
        "\n[Schema truncated]\n"
        f"Omitted tables: {_join_names(omitted)}.\n"
        "If a needed table or column is missing, call get_schema again with "
        "table_filter set to the relevant table/column keyword."
    )


def _schema_to_limited_json(info: SchemaInfo, *, table_filter: str | None = None) -> str:
    """Render schema as JSON so the LLM sees explicit table/column structure."""
    filters = _parse_table_filter(table_filter)
    all_tables = info.tables
    tables = [table for table in all_tables if _matches_table_filter(table, filters)] if filters else all_tables

    payload: dict[str, Any] = {
        "schema": info.schema,
        "format": "schema_introspection_v1",
        "table_count": len(all_tables),
        "filtered_by": table_filter if filters else None,
        "available_tables": [table.name for table in all_tables],
        "tables": [],
        "truncated": False,
    }

    if not all_tables:
        payload["message"] = f"schema `{info.schema}` has no tables"
        return _json_dumps(payload)

    if not tables:
        payload["message"] = f"No tables matched filter `{table_filter}`"
        return _json_dumps(payload)

    omitted: list[str] = []
    for index, table in enumerate(tables):
        table_payload = _table_to_structured_payload(table)
        payload["tables"].append(table_payload)
        candidate = _json_dumps(payload)
        if len(candidate) > _SCHEMA_TOOL_MAX_CHARS:
            payload["tables"].pop()
            omitted = [candidate_table.name for candidate_table in tables[index:]]
            break

    if omitted:
        payload["truncated"] = True
        payload["omitted_tables"] = omitted
        payload["hint"] = (
            "If a needed table or column is missing, call get_schema again with "
            "table_filter set to the relevant table/column keyword."
        )

    rendered = _json_dumps(payload)
    if len(rendered) <= _SCHEMA_TOOL_MAX_CHARS:
        return rendered

    # Last-resort valid JSON fallback for schemas with a very large table list.
    fallback = {
        "schema": info.schema,
        "format": "schema_introspection_v1",
        "table_count": len(all_tables),
        "filtered_by": table_filter if filters else None,
        "available_tables": [table.name for table in all_tables[:100]],
        "available_tables_truncated": len(all_tables) > 100,
        "tables": [],
        "truncated": True,
        "hint": "Call get_schema with table_filter to inspect a smaller set of tables.",
    }
    return _json_dumps(fallback)


def _table_to_structured_payload(table: TableInfo) -> dict[str, Any]:
    return {
        "name": table.name,
        "schema": table.schema,
        "row_count": table.row_count,
        "columns": [
            {
                "name": column.name,
                "data_type": column.data_type,
                "nullable": column.is_nullable,
                "primary_key": column.is_primary_key,
                "default": column.default,
            }
            for column in table.columns
        ],
        "foreign_keys": [
            {
                "column": fk.column,
                "ref_table": fk.ref_table,
                "ref_column": fk.ref_column,
            }
            for fk in table.foreign_keys
        ],
    }


def _json_dumps(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True)


def _limit_tool_output(text: str, *, max_chars: int, label: str) -> str:
    if len(text) <= max_chars:
        return text
    suffix = (
        f"\n\n[{label} truncated to {max_chars} characters to avoid the model "
        "context limit. Ask for a narrower table_filter or query fewer/wider rows "
        "if more detail is needed.]"
    )
    return text[: max(0, max_chars - len(suffix))].rstrip() + suffix


def _find_table(info: SchemaInfo, table_name: str) -> TableInfo | None:
    target = table_name.lower()
    return next((table for table in info.tables if table.name.lower() == target), None)


def _clean_identifier(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value or not _IDENT_RE.match(value):
        return None
    return value


def _looks_like_relational_table(table: TableInfo) -> bool:
    names = {col.name.lower() for col in table.columns}
    if any(name.endswith("_id") for name in names):
        return True
    return len(table.columns) >= 4 and (table.row_count or 0) > 0


def _join_plain(values: list[str], *, max_chars: int = 600) -> str:
    text = ", ".join(f"`{value}`" for value in values)
    if len(text) <= max_chars:
        return text
    visible: list[str] = []
    total = 0
    for value in values:
        piece = f"`{value}`"
        next_total = total + len(piece) + (2 if visible else 0)
        if next_total > max_chars:
            break
        visible.append(piece)
        total = next_total
    remaining = len(values) - len(visible)
    return ", ".join(visible) + (f", ... ({remaining} more)" if remaining > 0 else "")


def _inspect_indexes(
    client: DatabaseClient,
    *,
    schema_name: str,
    table_name: str | None,
) -> str:
    client_type = type(client).__name__.lower()
    try:
        if "postgres" in client_type:
            params: list[Any] = [schema_name]
            where = "WHERE schemaname = %s"
            if table_name:
                where += " AND tablename = %s"
                params.append(table_name)
            result = client.execute_sql(
                f"""
                SELECT schemaname, tablename, indexname, indexdef
                FROM pg_indexes
                {where}
                ORDER BY tablename, indexname
                """,
                tuple(params),
                limit=500,
            )
            return _limit_tool_output(
                "# Indexes\n\n" + result.to_markdown(),
                max_chars=_TABLE_OVERVIEW_MAX_CHARS,
                label="Index metadata",
            )

        if "mysql" in client_type:
            params = [schema_name]
            where = "WHERE TABLE_SCHEMA = %s"
            if table_name:
                where += " AND TABLE_NAME = %s"
                params.append(table_name)
            result = client.execute_sql(
                f"""
                SELECT
                    TABLE_SCHEMA AS table_schema,
                    TABLE_NAME AS table_name,
                    INDEX_NAME AS index_name,
                    NON_UNIQUE AS non_unique,
                    SEQ_IN_INDEX AS seq_in_index,
                    COLUMN_NAME AS column_name
                FROM information_schema.STATISTICS
                {where}
                ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
                """,
                tuple(params),
                limit=1000,
            )
            return _limit_tool_output(
                "# Indexes\n\n" + result.to_markdown(),
                max_chars=_TABLE_OVERVIEW_MAX_CHARS,
                label="Index metadata",
            )

        if "sqlite" in client_type:
            if not table_name:
                return "SQLite index introspection requires table_name."
            quoted_table = '"' + table_name.replace('"', '""') + '"'
            result = client.execute_sql(f"PRAGMA index_list({quoted_table})", limit=500)
            return _limit_tool_output(
                f"# Indexes for `{table_name}`\n\n" + result.to_markdown(),
                max_chars=_TABLE_OVERVIEW_MAX_CHARS,
                label="Index metadata",
            )

        return f"Index introspection is not available for client type `{type(client).__name__}`."
    except Exception as exc:
        logger.info("inspect_indexes failed: %s", exc)
        return f"schema advisor tool error: index inspection failed: {exc}"
