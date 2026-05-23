from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Sequence

from src.adapters.database.base import DatabaseClient
from src.domains.database import QueryResult, SchemaInfo, TableInfo


DEFAULT_INTERNAL_TABLES = frozenset()
IMPORTED_TABLES_EXTRAS_KEY = "imported_tables"
_SYSTEM_SCHEMAS = frozenset({"information_schema", "pg_catalog", "pg_toast", "mysql", "performance_schema", "sys"})
_SQL_IDENTIFIER = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_$]*)'
_TABLE_REF_RE = re.compile(
    rf"\b(?:from|join)\s+(?:only\s+)?((?:{_SQL_IDENTIFIER}\s*\.\s*)?{_SQL_IDENTIFIER})",
    re.IGNORECASE,
)
_CTE_RE = re.compile(
    rf"(?:\bwith\s+(?:recursive\s+)?|,\s*)({_SQL_IDENTIFIER})\s*(?:\([^)]*\))?\s+as\s*\(",
    re.IGNORECASE,
)
_FROM_RE = re.compile(r"\bfrom\b", re.IGNORECASE)
_CLAUSE_END_RE = re.compile(
    r"\b(where|group\s+by|order\s+by|having|limit|offset|fetch|union|intersect|except|returning)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ImportedTablesConfig:
    schema: str
    tables: frozenset[str]

    @property
    def normalized_schema(self) -> str:
        return self.schema.lower()

    @property
    def normalized_tables(self) -> frozenset[str]:
        return frozenset(table.lower() for table in self.tables)

    def allows(self, table: str) -> bool:
        return table.lower() in self.normalized_tables


def build_imported_tables_config(schema: str, tables: Sequence[str]) -> dict[str, Any]:
    normalized = sorted({str(table).strip() for table in tables if str(table).strip()}, key=str.lower)
    return {
        "schema": str(schema or "public").strip() or "public",
        "tables": normalized,
    }


def imported_tables_from_extras(extras: dict | None) -> ImportedTablesConfig | None:
    if not isinstance(extras, dict):
        return None
    raw = extras.get(IMPORTED_TABLES_EXTRAS_KEY)
    if not isinstance(raw, dict):
        return None
    tables = raw.get("tables")
    if not isinstance(tables, list):
        return None
    clean_tables = frozenset(str(table).strip() for table in tables if str(table).strip())
    if not clean_tables:
        return None
    schema = str(raw.get("schema") or raw.get("schema_name") or "public").strip() or "public"
    return ImportedTablesConfig(schema=schema, tables=clean_tables)


def internal_table_names() -> set[str]:
    # Storage v2 separates app metadata by database/schema, so normal business
    # tables named "users" or "sessions" must remain visible. This list is now
    # an explicit deployment override only. INTERNAL_SCHEMA_TABLES is kept as a
    # deprecated alias for older environments.
    raw = ",".join(
        value
        for value in (
            os.getenv("INTERNAL_APP_TABLES", ""),
            os.getenv("INTERNAL_SCHEMA_TABLES", ""),
        )
        if value
    )
    extra = {
        name.strip().lower()
        for name in raw.split(",")
        if name.strip()
    }
    return set(DEFAULT_INTERNAL_TABLES) | extra


def is_internal_table(name: str) -> bool:
    return name.lower() in internal_table_names()


def filter_internal_schema(info: SchemaInfo) -> SchemaInfo:
    hidden = internal_table_names()
    visible_names = {table.name.lower() for table in info.tables if table.name.lower() not in hidden}
    tables: list[TableInfo] = []
    for table in info.tables:
        if table.name.lower() in hidden:
            continue
        foreign_keys = [
            fk for fk in table.foreign_keys
            if fk.ref_table.lower() in visible_names and fk.ref_table.lower() not in hidden
        ]
        tables.append(
            TableInfo(
                name=table.name,
                schema=table.schema,
                columns=table.columns,
                foreign_keys=foreign_keys,
                row_count=table.row_count,
            )
        )
    return SchemaInfo(schema=info.schema, tables=tables)


def filter_imported_schema(info: SchemaInfo, config: ImportedTablesConfig) -> SchemaInfo:
    visible_names = {table.name.lower() for table in info.tables if config.allows(table.name)}
    tables: list[TableInfo] = []
    for table in info.tables:
        if table.name.lower() not in visible_names:
            continue
        foreign_keys = [
            fk for fk in table.foreign_keys
            if fk.ref_table.lower() in visible_names
        ]
        tables.append(
            TableInfo(
                name=table.name,
                schema=table.schema,
                columns=table.columns,
                foreign_keys=foreign_keys,
                row_count=table.row_count,
            )
        )
    return SchemaInfo(schema=info.schema, tables=tables)


def query_references_internal_table(query: str) -> bool:
    text = _strip_sql_noise(query).lower().replace('"', "").replace("`", "")
    for table in internal_table_names():
        pattern = rf"(?:\bfrom|\bjoin|,)\s+(?:only\s+)?(?:[a-z0-9_]+\.)?{re.escape(table)}(?![a-z0-9_])"
        if re.search(pattern, text):
            return True
    return False


def query_references_non_imported_table(query: str, config: ImportedTablesConfig) -> bool:
    text = _strip_sql_noise(query)
    cte_names = _extract_cte_names(text)
    for schema_name, table_name in _iter_table_references(text):
        if not table_name:
            continue
        table_key = table_name.lower()
        if table_key in cte_names:
            continue
        if schema_name and schema_name.lower() in _SYSTEM_SCHEMAS:
            continue
        if schema_name and schema_name.lower() != config.normalized_schema:
            return True
        if not config.allows(table_name):
            return True
    return False


class SchemaVisibilityClient(DatabaseClient):
    """DatabaseClient wrapper that hides internal app/dev tables from users."""

    def __init__(self, inner: DatabaseClient) -> None:
        self._inner = inner

    def check_connection(self) -> None:
        return self._inner.check_connection()

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        if query_references_internal_table(query):
            raise PermissionError("internal table access requires admin role")
        return self._inner.execute_sql(query, params, limit=limit)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return filter_internal_schema(self._inner.introspect(schema))

    def close(self) -> None:
        return self._inner.close()


class ImportedTablesVisibilityClient(DatabaseClient):
    """DatabaseClient wrapper that limits a workspace to imported tables."""

    def __init__(self, inner: DatabaseClient, config: ImportedTablesConfig) -> None:
        self._inner = inner
        self._config = config

    def check_connection(self) -> None:
        return self._inner.check_connection()

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        if query_references_non_imported_table(query, self._config):
            raise PermissionError("table is not imported into this workspace")
        result = self._inner.execute_sql(query, params, limit=limit)
        return _filter_metadata_result(query, result, self._config)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return filter_imported_schema(self._inner.introspect(schema), self._config)

    def close(self) -> None:
        return self._inner.close()


def _strip_sql_noise(value: str) -> str:
    text = re.sub(r"--[^\r\n]*", " ", value)
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"'(?:''|[^'])*'", " ", text)
    text = _mask_extract_calls(text)
    return text


def _mask_extract_calls(value: str) -> str:
    result: list[str] = []
    pattern = re.compile(r"\bextract\s*\(", re.IGNORECASE)
    index = 0
    while True:
        match = pattern.search(value, index)
        if not match:
            result.append(value[index:])
            break
        result.append(value[index:match.start()])
        cursor = match.end() - 1
        depth = 0
        while cursor < len(value):
            char = value[cursor]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    cursor += 1
                    break
            cursor += 1
        result.append(" EXTRACT_VALUE ")
        index = cursor
    return "".join(result)


def _extract_cte_names(query: str) -> set[str]:
    return {
        _normalize_identifier(match.group(1)).lower()
        for match in _CTE_RE.finditer(query)
        if _normalize_identifier(match.group(1))
    }


def _iter_table_references(query: str) -> list[tuple[str | None, str | None]]:
    references: list[tuple[str | None, str | None]] = []
    seen: set[tuple[str | None, str | None]] = set()

    def add(value: str) -> None:
        schema_name, table_name = _split_identifier_ref(value)
        key = (
            schema_name.lower() if schema_name else None,
            table_name.lower() if table_name else None,
        )
        if key in seen:
            return
        seen.add(key)
        references.append((schema_name, table_name))

    for match in _TABLE_REF_RE.finditer(query):
        if _next_nonspace_char(query, match.end()) == "(":
            continue
        add(match.group(1))

    for from_match in _FROM_RE.finditer(query):
        clause = query[from_match.end():_find_clause_end(query, from_match.end())]
        for segment in _split_top_level_commas(clause)[1:]:
            candidate = segment.strip()
            if not candidate or candidate.startswith("("):
                continue
            match = re.match(
                rf"^(?:only\s+)?((?:{_SQL_IDENTIFIER}\s*\.\s*)?{_SQL_IDENTIFIER})(?!\s*\()",
                candidate,
                re.IGNORECASE,
            )
            if match:
                add(match.group(1))

    return references


def _split_identifier_ref(value: str) -> tuple[str | None, str | None]:
    parts = [_normalize_identifier(part) for part in re.split(r"\s*\.\s*", value) if part.strip()]
    parts = [part for part in parts if part]
    if not parts:
        return None, None
    if len(parts) == 1:
        return None, parts[0]
    return parts[-2], parts[-1]


def _normalize_identifier(value: str) -> str:
    text = str(value or "").strip()
    if len(text) >= 2 and (
        (text[0] == text[-1] == '"')
        or (text[0] == text[-1] == "`")
        or (text[0] == "[" and text[-1] == "]")
    ):
        text = text[1:-1]
    return text.replace('""', '"').replace("``", "`").strip()


def _next_nonspace_char(value: str, start: int) -> str:
    for char in value[start:]:
        if not char.isspace():
            return char
    return ""


def _find_clause_end(value: str, start: int) -> int:
    depth = 0
    index = start
    while index < len(value):
        char = value[index]
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")":
            if depth == 0:
                return index
            depth -= 1
            index += 1
            continue
        if depth == 0:
            match = _CLAUSE_END_RE.match(value, index)
            if match:
                return index
        index += 1
    return len(value)


def _split_top_level_commas(value: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(value):
        if char == "(":
            depth += 1
            continue
        if char == ")":
            depth = max(0, depth - 1)
            continue
        if char == "," and depth == 0:
            parts.append(value[start:index])
            start = index + 1
    parts.append(value[start:])
    return parts


def _filter_metadata_result(
    query: str,
    result: QueryResult,
    config: ImportedTablesConfig,
) -> QueryResult:
    if not _looks_like_metadata_query(query) or not result.rows:
        return result

    table_columns = [
        column
        for column in result.columns
        if column.lower() in {"table_name", "tablename", "relname"}
    ]
    if not table_columns:
        return result

    rows = [
        row for row in result.rows
        if any(config.allows(str(row.get(column) or "")) for column in table_columns)
    ]
    return QueryResult(
        columns=result.columns,
        rows=rows,
        row_count=len(rows),
        truncated=result.truncated,
    )


def _looks_like_metadata_query(query: str) -> bool:
    text = _strip_sql_noise(query).lower()
    return (
        "information_schema" in text
        or "pg_catalog" in text
        or "pg_class" in text
        or "pg_tables" in text
        or "sqlite_master" in text
    )
