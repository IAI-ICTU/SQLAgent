from __future__ import annotations

import re
from dataclasses import dataclass

from src.adapters.database.base import DatabaseClient
from src.domains.database import SchemaInfo, TableInfo


_SQL_IDENTIFIER = r'(?:"(?:[^"]|"")*"|`(?:[^`]|``)*`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_$]*)'
_TABLE_REF_RE = re.compile(
    rf"\b(from|join)\s+(?:only\s+)?((?:{_SQL_IDENTIFIER}\s*\.\s*)?{_SQL_IDENTIFIER})"
    rf"(?:\s+(?:as\s+)?({_SQL_IDENTIFIER}))?",
    re.IGNORECASE,
)
_CTE_RE = re.compile(
    rf"(?:\bwith\s+(?:recursive\s+)?|,\s*)({_SQL_IDENTIFIER})\s*(?:\([^)]*\))?\s+as\s*\(",
    re.IGNORECASE,
)
_QUALIFIED_COLUMN_RE = re.compile(
    rf"({_SQL_IDENTIFIER})\s*\.\s*({_SQL_IDENTIFIER}|\*)",
    re.IGNORECASE,
)
_RESERVED_ALIAS_WORDS = {
    "on",
    "where",
    "join",
    "left",
    "right",
    "full",
    "inner",
    "outer",
    "cross",
    "group",
    "order",
    "having",
    "limit",
    "offset",
    "union",
    "intersect",
    "except",
}
_SYSTEM_SCHEMAS = {
    "information_schema",
    "pg_catalog",
    "pg_toast",
    "mysql",
    "performance_schema",
    "sys",
}


@dataclass(frozen=True)
class SqlValidationError:
    message: str


def validate_sql_against_schema(
    client: DatabaseClient,
    query: str,
    *,
    schema_name: str = "public",
) -> SqlValidationError | None:
    """Conservative schema validation before executing model-generated SQL.

    This is intentionally not a full SQL parser. It catches high-confidence
    mistakes that usually indicate hallucinated schema names:
    - referenced user table does not exist;
    - `alias.column` references a column absent from the aliased table.

    Ambiguous constructs are allowed through and left to the database engine.
    """
    try:
        schema = client.introspect(schema_name)
    except Exception:
        return None
    if not schema.tables:
        return None

    cleaned = _strip_sql_noise(query)
    cte_names = _extract_cte_names(cleaned)
    table_by_name = {table.name.lower(): table for table in schema.tables}
    accepted_schemas = {schema_name.lower(), schema.schema.lower(), "main", ""}
    alias_to_table: dict[str, TableInfo] = {}
    issues: list[str] = []

    for schema_ref, table_ref, alias_ref in _iter_table_refs(cleaned):
        schema_key = (schema_ref or "").lower()
        table_key = (table_ref or "").lower()
        if not table_key or table_key in cte_names:
            continue
        if schema_key in _SYSTEM_SCHEMAS:
            continue
        if schema_key and schema_key not in accepted_schemas:
            continue

        table = table_by_name.get(table_key)
        if table is None:
            issues.append(
                f"unknown table `{_format_ref(schema_ref, table_ref)}`. "
                f"Available tables include: {_preview_names(table_by_name)}"
            )
            continue

        alias_to_table[table_key] = table
        alias_key = (alias_ref or "").lower()
        if alias_key and alias_key not in _RESERVED_ALIAS_WORDS and alias_key not in cte_names:
            alias_to_table[alias_key] = table

    if issues:
        return SqlValidationError("; ".join(issues[:3]))

    column_issues: list[str] = []
    for qualifier, column in _iter_qualified_columns(cleaned):
        qualifier_key = qualifier.lower()
        column_key = column.lower()
        if qualifier_key in _SYSTEM_SCHEMAS or qualifier_key in cte_names or column_key == "*":
            continue
        table = alias_to_table.get(qualifier_key)
        if table is None:
            continue
        available_cols = {col.name.lower(): col for col in table.columns}
        if column_key not in available_cols:
            column_issues.append(
                f"unknown column `{qualifier}.{column}` on table `{table.name}`. "
                f"Available columns include: {_preview_names(available_cols)}"
            )

    if column_issues:
        return SqlValidationError("; ".join(column_issues[:3]))
    return None


def _iter_table_refs(query: str) -> list[tuple[str | None, str | None, str | None]]:
    refs: list[tuple[str | None, str | None, str | None]] = []
    seen: set[tuple[str | None, str | None, str | None]] = set()
    for match in _TABLE_REF_RE.finditer(query):
        if _next_nonspace_char(query, match.end(2)) == "(":
            continue
        schema_name, table_name = _split_identifier_ref(match.group(2))
        alias = _normalize_identifier(match.group(3) or "")
        if alias.lower() in _RESERVED_ALIAS_WORDS:
            alias = ""
        key = (
            schema_name.lower() if schema_name else None,
            table_name.lower() if table_name else None,
            alias.lower() if alias else None,
        )
        if key in seen:
            continue
        seen.add(key)
        refs.append((schema_name, table_name, alias or None))
    return refs


def _iter_qualified_columns(query: str) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _QUALIFIED_COLUMN_RE.finditer(query):
        qualifier = _normalize_identifier(match.group(1))
        column = _normalize_identifier(match.group(2))
        if not qualifier or not column:
            continue
        key = (qualifier.lower(), column.lower())
        if key in seen:
            continue
        seen.add(key)
        refs.append((qualifier, column))
    return refs


def _extract_cte_names(query: str) -> set[str]:
    return {
        _normalize_identifier(match.group(1)).lower()
        for match in _CTE_RE.finditer(query)
        if _normalize_identifier(match.group(1))
    }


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


def _strip_sql_noise(value: str) -> str:
    text = re.sub(r"--[^\r\n]*", " ", value or "")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"'(?:''|[^'])*'", " '' ", text)
    return text


def _next_nonspace_char(value: str, start: int) -> str:
    for char in value[start:]:
        if not char.isspace():
            return char
    return ""


def _format_ref(schema_name: str | None, table_name: str | None) -> str:
    return f"{schema_name}.{table_name}" if schema_name else str(table_name or "")


def _preview_names(values: dict[str, object], *, limit: int = 12) -> str:
    names = sorted(values)[:limit]
    suffix = ", ..." if len(values) > limit else ""
    return ", ".join(f"`{name}`" for name in names) + suffix
