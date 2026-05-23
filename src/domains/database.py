"""
Database domain models.

Pure data types with no infrastructure dependencies. Safe to import from
anywhere: domain, application, or infrastructure layer.
"""

from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Schema introspection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool
    default: str | None


@dataclass(frozen=True)
class ForeignKeyInfo:
    column: str
    ref_table: str
    ref_column: str


@dataclass(frozen=True)
class TableInfo:
    name: str
    schema: str
    columns: list[ColumnInfo]
    foreign_keys: list[ForeignKeyInfo]
    row_count: int | None


@dataclass(frozen=True)
class SchemaInfo:
    schema: str
    tables: list[TableInfo] = field(default_factory=list)

    def table_names(self) -> list[str]:
        return [t.name for t in self.tables]

    def to_markdown(self) -> str:
        """Render schema as compact markdown suitable for a system prompt."""
        if not self.tables:
            return f"_(schema `{self.schema}` has no tables)_"

        lines: list[str] = [f"# Schema: `{self.schema}`", ""]
        for t in self.tables:
            row_txt = f" — ~{t.row_count} rows" if t.row_count is not None else ""
            lines.append(f"## `{t.name}`{row_txt}")
            for c in t.columns:
                flags: list[str] = []
                if c.is_primary_key:
                    flags.append("PK")
                if not c.is_nullable:
                    flags.append("NOT NULL")
                flag_txt = f" [{', '.join(flags)}]" if flags else ""
                lines.append(f"- `{c.name}` {c.data_type}{flag_txt}")
            if t.foreign_keys:
                lines.append("- **FKs:**")
                for fk in t.foreign_keys:
                    lines.append(
                        f"  - `{fk.column}` → `{fk.ref_table}.{fk.ref_column}`"
                    )
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Query result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QueryResult:
    """Result of a read-only SELECT query."""

    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool = False

    def to_markdown(self) -> str:
        """Render rows as a markdown table."""
        if not self.rows:
            return "_empty result set_"

        header = "| " + " | ".join(self.columns) + " |"
        sep = "| " + " | ".join("---" for _ in self.columns) + " |"
        body_lines = []
        for row in self.rows:
            vals = [str(row.get(c, "")) for c in self.columns]
            body_lines.append("| " + " | ".join(vals) + " |")

        lines = [header, sep] + body_lines
        if self.truncated:
            lines.append(f"\n_Result truncated — showing {len(self.rows)} of {self.row_count} rows_")
        return "\n".join(lines)
