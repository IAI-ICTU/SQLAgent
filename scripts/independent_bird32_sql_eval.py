"""Independent BIRD financial 32-question SQL generation evaluation.

This runner intentionally does NOT use ``scripts.benchmark.run``, the project
agent registry, or the SQL agent prompts/tools. It is a standalone sanity check
for two simple systems:

- ``baseline``: one LLM call with schema in prompt, returns SQL only.
- ``react``: a minimal tool-calling ReAct loop with local ``get_schema`` and
  ``execute_sql`` tools, returns final SQL after observing execution.

The goal is to answer: "Is the existing benchmark/agent code causing the
result, or do simple independent implementations show the same behavior?"

Usage:

    python scripts/independent_bird32_sql_eval.py
    python scripts/independent_bird32_sql_eval.py --systems baseline,react --limit 32
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

import psycopg
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from psycopg.rows import dict_row

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BIRD_ROOT = ROOT / "data" / "minidev"
DEFAULT_OUT_DIR = ROOT / "benchmark_results" / "independent"
DEFAULT_DB_ID = "financial"
DEFAULT_DBNAME = "bird_minidev"
DEFAULT_LIMIT = 32
ROW_LIMIT = 100_000

WRITE_VERBS_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|merge|call|copy)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BirdQuestion:
    question_id: int
    question: str
    evidence: str | None
    gold_sql: str
    difficulty: str | None

    @property
    def rendered_question(self) -> str:
        if self.evidence:
            return f"{self.question}\n\nHint: {self.evidence}"
        return self.question


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[dict[str, Any]]
    error: str | None = None
    truncated: bool = False


@dataclass
class SystemOutcome:
    predicted_sql: str = ""
    execution_match: bool = False
    execution_error: str | None = None
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0
    messages: list[str] | None = None
    predicted_rows: list[list[Any]] | None = None
    predicted_columns: list[str] | None = None


def clear_proxy_env() -> None:
    """Avoid inherited local dead proxies such as 127.0.0.1:9."""
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(key, None)


def conninfo(*, dbname: str) -> str:
    return (
        f"host={os.environ.get('POSTGRES_HOST', 'localhost')} "
        f"port={os.environ.get('POSTGRES_PORT', '5432')} "
        f"user={os.environ.get('POSTGRES_USER', 'postgres')} "
        f"password={os.environ.get('POSTGRES_PASSWORD', '')} "
        f"dbname={dbname} "
        f"connect_timeout={os.environ.get('POSTGRES_CONNECT_TIMEOUT', '10')}"
    )


def load_bird_questions(root: Path, *, db_id: str, limit: int) -> list[BirdQuestion]:
    path = root / "MINIDEV" / "mini_dev_postgresql.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    out: list[BirdQuestion] = []
    for record in records:
        if record.get("db_id") != db_id:
            continue
        out.append(
            BirdQuestion(
                question_id=int(record["question_id"]),
                question=str(record["question"]),
                evidence=record.get("evidence"),
                gold_sql=str(record["SQL"]),
                difficulty=record.get("difficulty"),
            )
        )
        if len(out) >= limit:
            break
    return out


def load_allowed_tables(root: Path, *, db_id: str) -> list[str]:
    path = root / "MINIDEV" / "dev_tables.json"
    entries = json.loads(path.read_text(encoding="utf-8"))
    for entry in entries:
        if entry.get("db_id") == db_id:
            return list(entry.get("table_names_original", []))
    raise ValueError(f"db_id {db_id!r} not found in {path}")


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def is_safe_read_sql(sql: str) -> tuple[bool, str | None]:
    stripped = sql.strip().rstrip(";")
    if not stripped:
        return False, "empty SQL"
    if ";" in stripped:
        return False, "multi-statement SQL is blocked"
    if WRITE_VERBS_RE.search(stripped):
        return False, "write/DDL verb is blocked"
    if not re.match(r"^\s*(select|with)\b", stripped, re.IGNORECASE | re.DOTALL):
        return False, "only SELECT/WITH queries are allowed"
    return True, None


def execute_sql(sql: str, *, dbname: str, limit: int = ROW_LIMIT) -> QueryResult:
    safe, reason = is_safe_read_sql(sql)
    if not safe:
        return QueryResult(columns=[], rows=[], error=reason)
    try:
        with psycopg.connect(conninfo(dbname=dbname), row_factory=dict_row) as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return QueryResult(columns=[], rows=[])
                columns = [desc.name for desc in cur.description]
                rows: list[dict[str, Any]] = []
                truncated = False
                for index, row in enumerate(cur):
                    if index >= limit:
                        truncated = True
                        break
                    rows.append(dict(row))
                return QueryResult(columns=columns, rows=rows, truncated=truncated)
    except Exception as exc:
        return QueryResult(columns=[], rows=[], error=f"{type(exc).__name__}: {exc}")


def introspect_schema_markdown(*, dbname: str, allowed_tables: list[str]) -> str:
    """Return compact markdown schema for the allowed BIRD financial tables."""
    with psycopg.connect(conninfo(dbname=dbname), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name, column_name, data_type, is_nullable, ordinal_position
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = ANY(%s)
                ORDER BY table_name, ordinal_position
                """,
                (allowed_tables,),
            )
            columns = list(cur.fetchall())
            cur.execute(
                """
                SELECT
                    tc.table_name,
                    kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'PRIMARY KEY'
                  AND tc.table_name = ANY(%s)
                ORDER BY tc.table_name, kcu.ordinal_position
                """,
                (allowed_tables,),
            )
            pk_rows = list(cur.fetchall())
            cur.execute(
                """
                SELECT
                    tc.table_name,
                    kcu.column_name,
                    ccu.table_name AS foreign_table_name,
                    ccu.column_name AS foreign_column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage ccu
                  ON ccu.constraint_name = tc.constraint_name
                 AND ccu.table_schema = tc.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'FOREIGN KEY'
                  AND tc.table_name = ANY(%s)
                ORDER BY tc.table_name, kcu.column_name
                """,
                (allowed_tables,),
            )
            fk_rows = list(cur.fetchall())

    pks: dict[str, set[str]] = {}
    for row in pk_rows:
        pks.setdefault(row["table_name"], set()).add(row["column_name"])
    fks: dict[str, list[dict[str, Any]]] = {}
    for row in fk_rows:
        fks.setdefault(row["table_name"], []).append(row)

    by_table: dict[str, list[dict[str, Any]]] = {table: [] for table in allowed_tables}
    for row in columns:
        by_table.setdefault(row["table_name"], []).append(row)

    lines = ["# PostgreSQL schema: public", ""]
    for table in allowed_tables:
        table_cols = by_table.get(table, [])
        if not table_cols:
            continue
        lines.append(f"## {table}")
        for col in table_cols:
            flags = []
            if col["column_name"] in pks.get(table, set()):
                flags.append("PK")
            if col["is_nullable"] == "NO":
                flags.append("NOT NULL")
            suffix = f" [{' '.join(flags)}]" if flags else ""
            lines.append(f"- {col['column_name']}: {col['data_type']}{suffix}")
        if fks.get(table):
            lines.append("Foreign keys:")
            for fk in fks[table]:
                lines.append(
                    f"- {fk['column_name']} -> {fk['foreign_table_name']}.{fk['foreign_column_name']}"
                )
        lines.append("")
    return "\n".join(lines).strip()


def strip_sql(text: str) -> str:
    text = (text or "").strip()
    match = re.search(r"```(?:sql)?\s*(.*?)\s*```", text, re.IGNORECASE | re.DOTALL)
    if match:
        text = match.group(1).strip()
    text = re.sub(r"^\s*SQL\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    return text.rstrip(";").strip() + (";" if text.strip() else "")


def rows_as_tuples(result: QueryResult) -> list[tuple[Any, ...]]:
    return [tuple(row.get(col) for col in result.columns) for row in result.rows]


def execution_match(pred: QueryResult, gold: QueryResult, gold_sql: str) -> bool:
    if pred.error or gold.error:
        return False
    if pred.truncated or gold.truncated:
        return False
    if len(pred.columns) != len(gold.columns):
        return False
    pred_rows = rows_as_tuples(pred)
    gold_rows = rows_as_tuples(gold)
    if re.search(r"\border\s+by\b", gold_sql, re.IGNORECASE):
        return pred_rows == gold_rows
    return sorted(map(repr, pred_rows)) == sorted(map(repr, gold_rows))


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    return value


def result_preview(result: QueryResult, *, max_rows: int = 5) -> str:
    if result.error:
        return f"ERROR: {result.error}"
    rows = result.rows[:max_rows]
    return json.dumps(
        {"columns": result.columns, "rows": json_safe(rows), "row_count": len(result.rows)},
        ensure_ascii=True,
    )


def token_usage(message: AIMessage) -> tuple[int, int]:
    usage = getattr(message, "usage_metadata", None) or {}
    return int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0)


def build_llm(*, model: str, temperature: float) -> ChatOpenAI:
    return ChatOpenAI(model=model, temperature=temperature)


def run_baseline(
    llm: ChatOpenAI,
    *,
    question: BirdQuestion,
    schema_markdown: str,
    dbname: str,
) -> SystemOutcome:
    prompt = f"""You are a PostgreSQL expert.

Given this database schema:

{schema_markdown}

Write exactly one PostgreSQL SELECT query that answers the question.
Return only the SQL. Do not include markdown or explanation.

Question:
{question.rendered_question}
"""
    t0 = time.perf_counter()
    try:
        response = llm.invoke(
            [
                SystemMessage(content="You generate PostgreSQL SELECT queries only."),
                HumanMessage(content=prompt),
            ]
        )
        predicted_sql = strip_sql(str(response.content))
        in_tok, out_tok = token_usage(response)
    except Exception as exc:
        return SystemOutcome(
            execution_error=f"baseline model error: {type(exc).__name__}: {exc}",
            latency_ms=(time.perf_counter() - t0) * 1000,
        )

    pred_result = execute_sql(predicted_sql, dbname=dbname)
    return SystemOutcome(
        predicted_sql=predicted_sql,
        execution_error=pred_result.error,
        latency_ms=(time.perf_counter() - t0) * 1000,
        input_tokens=in_tok,
        output_tokens=out_tok,
        predicted_columns=pred_result.columns,
        predicted_rows=[list(row) for row in rows_as_tuples(pred_result)[:20]],
    )


def make_react_tools(*, dbname: str, schema_markdown: str):
    @tool
    def get_schema() -> str:
        """Return the database schema with table names, columns, primary keys, and foreign keys."""
        return schema_markdown

    @tool
    def execute_sql_tool(query: str) -> str:
        """Execute one read-only PostgreSQL SELECT/WITH query and return a JSON preview or error."""
        result = execute_sql(query, dbname=dbname, limit=200)
        return result_preview(result)

    return [get_schema, execute_sql_tool]


def run_react(
    llm: ChatOpenAI,
    *,
    question: BirdQuestion,
    schema_markdown: str,
    dbname: str,
    max_steps: int = 8,
) -> SystemOutcome:
    tools = make_react_tools(dbname=dbname, schema_markdown=schema_markdown)
    tool_map = {t.name: t for t in tools}
    model = llm.bind_tools(tools)
    messages: list[Any] = [
        SystemMessage(
            content=(
                "You are a minimal ReAct Text-to-SQL agent. "
                "First call get_schema. Then write a PostgreSQL SELECT query, "
                "call execute_sql_tool to test it, revise if it errors, and when done "
                "return only the final SQL query. No markdown, no explanation."
            )
        ),
        HumanMessage(content=question.rendered_question),
    ]
    t0 = time.perf_counter()
    input_tokens = 0
    output_tokens = 0
    tool_calls = 0
    last_sql = ""
    trace: list[str] = []

    try:
        for _ in range(max_steps):
            response = model.invoke(messages)
            in_tok, out_tok = token_usage(response)
            input_tokens += in_tok
            output_tokens += out_tok
            messages.append(response)

            calls = getattr(response, "tool_calls", None) or []
            if calls:
                for call in calls:
                    name = call["name"]
                    args = call.get("args") or {}
                    tool_calls += 1
                    if name == "execute_sql_tool":
                        last_sql = str(args.get("query", "")).strip()
                    selected_tool = tool_map.get(name)
                    if selected_tool is None:
                        content = f"ERROR: unknown tool {name}"
                    else:
                        content = str(selected_tool.invoke(args))
                    trace.append(f"{name}({json.dumps(args, ensure_ascii=True)[:300]}) -> {content[:500]}")
                    messages.append(ToolMessage(content=content, tool_call_id=call["id"]))
                continue

            predicted_sql = strip_sql(str(response.content))
            if not predicted_sql and last_sql:
                predicted_sql = strip_sql(last_sql)
            pred_result = execute_sql(predicted_sql, dbname=dbname)
            return SystemOutcome(
                predicted_sql=predicted_sql,
                execution_error=pred_result.error,
                latency_ms=(time.perf_counter() - t0) * 1000,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                tool_calls=tool_calls,
                messages=trace,
                predicted_columns=pred_result.columns,
                predicted_rows=[list(row) for row in rows_as_tuples(pred_result)[:20]],
            )

        predicted_sql = strip_sql(last_sql)
        pred_result = execute_sql(predicted_sql, dbname=dbname) if predicted_sql else QueryResult([], [], "no final SQL")
        return SystemOutcome(
            predicted_sql=predicted_sql,
            execution_error=pred_result.error or "max ReAct steps reached",
            latency_ms=(time.perf_counter() - t0) * 1000,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tool_calls=tool_calls,
            messages=trace,
            predicted_columns=pred_result.columns,
            predicted_rows=[list(row) for row in rows_as_tuples(pred_result)[:20]],
        )
    except Exception as exc:
        return SystemOutcome(
            predicted_sql=strip_sql(last_sql),
            execution_error=f"react model/tool error: {type(exc).__name__}: {exc}",
            latency_ms=(time.perf_counter() - t0) * 1000,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tool_calls=tool_calls,
            messages=trace,
        )


def summarize(records: list[dict[str, Any]], systems: list[str]) -> str:
    lines = ["# Independent BIRD Financial SQL Eval", ""]
    lines.append(f"Questions: {len(records)}")
    lines.append("")
    lines.append("| System | EX | Errors | Avg latency | Avg tool calls | Avg input tok | Avg output tok |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for system in systems:
        outs = [r["systems"][system] for r in records]
        correct = sum(1 for o in outs if o["execution_match"])
        errors = sum(1 for o in outs if o.get("execution_error"))
        avg_latency = sum(float(o["latency_ms"]) for o in outs) / len(outs)
        avg_tools = sum(int(o.get("tool_calls", 0)) for o in outs) / len(outs)
        avg_in = sum(int(o.get("input_tokens", 0)) for o in outs) / len(outs)
        avg_out = sum(int(o.get("output_tokens", 0)) for o in outs) / len(outs)
        lines.append(
            f"| `{system}` | {correct}/{len(outs)} = {correct / len(outs) * 100:.1f}% | "
            f"{errors} | {avg_latency / 1000:.2f}s | {avg_tools:.2f} | {avg_in:.0f} | {avg_out:.0f} |"
        )

    lines.append("")
    lines.append("## Per-question")
    lines.append("")
    header = "| # | QID | Difficulty | " + " | ".join(f"`{s}`" for s in systems) + " |"
    lines.append(header)
    lines.append("|---:|---:|---|" + "|".join(["---"] * len(systems)) + "|")
    for index, record in enumerate(records, 1):
        cells = []
        for system in systems:
            outcome = record["systems"][system]
            mark = "OK" if outcome["execution_match"] else "FAIL"
            err = outcome.get("execution_error")
            if err:
                mark += f" ({str(err).splitlines()[0][:60]})"
            cells.append(mark)
        lines.append(
            f"| {index} | {record['question_id']} | {record.get('difficulty') or ''} | "
            + " | ".join(cells)
            + " |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bird-root", type=Path, default=DEFAULT_BIRD_ROOT)
    parser.add_argument("--db-id", default=DEFAULT_DB_ID)
    parser.add_argument("--dbname", default=DEFAULT_DBNAME)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--systems", default="baseline,react", help="Comma-separated: baseline,react")
    parser.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    parser.add_argument("--temperature", type=float, default=float(os.environ.get("SQL_AGENT_TEMPERATURE", "0.0")))
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--keep-proxy", action="store_true", help="Do not clear HTTP(S)_PROXY env vars.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", override=True)
    if not args.keep_proxy:
        clear_proxy_env()
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"

    systems = [part.strip() for part in args.systems.split(",") if part.strip()]
    unknown = set(systems) - {"baseline", "react"}
    if unknown:
        raise SystemExit(f"Unknown systems: {sorted(unknown)}")

    questions = load_bird_questions(args.bird_root, db_id=args.db_id, limit=args.limit)
    allowed_tables = load_allowed_tables(args.bird_root, db_id=args.db_id)
    schema_markdown = introspect_schema_markdown(dbname=args.dbname, allowed_tables=allowed_tables)
    llm = build_llm(model=args.model, temperature=args.temperature)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    jsonl_path = args.out_dir / f"bird_{args.db_id}_{len(questions)}_independent_{stamp}.jsonl"
    md_path = args.out_dir / f"bird_{args.db_id}_{len(questions)}_independent_{stamp}.md"

    print(f"[independent] {len(questions)} BIRD {args.db_id} questions -> {jsonl_path}")
    print(f"systems: {', '.join(systems)}")

    records: list[dict[str, Any]] = []
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for index, question in enumerate(questions, 1):
            print(f"\n[{index}/{len(questions)}] Q{question.question_id}: {question.question}")
            gold_result = execute_sql(question.gold_sql, dbname=args.dbname)
            record: dict[str, Any] = {
                "db_id": args.db_id,
                "question_id": question.question_id,
                "difficulty": question.difficulty,
                "question": question.question,
                "evidence": question.evidence,
                "gold_sql": question.gold_sql,
                "gold_error": gold_result.error,
                "gold_columns": gold_result.columns,
                "gold_rows": [list(row) for row in rows_as_tuples(gold_result)[:20]],
                "systems": {},
            }
            for system in systems:
                if system == "baseline":
                    outcome = run_baseline(llm, question=question, schema_markdown=schema_markdown, dbname=args.dbname)
                else:
                    outcome = run_react(llm, question=question, schema_markdown=schema_markdown, dbname=args.dbname)

                pred_result = QueryResult(
                    columns=outcome.predicted_columns or [],
                    rows=[
                        {f"col_{i}": value for i, value in enumerate(row)}
                        for row in (outcome.predicted_rows or [])
                    ],
                    error=outcome.execution_error,
                )
                # Re-execute for full comparison, because outcome stores only preview rows.
                full_pred = execute_sql(outcome.predicted_sql, dbname=args.dbname) if outcome.predicted_sql else QueryResult([], [], "empty predicted SQL")
                outcome.execution_error = outcome.execution_error or full_pred.error
                outcome.execution_match = execution_match(full_pred, gold_result, question.gold_sql)
                outcome.predicted_columns = full_pred.columns
                outcome.predicted_rows = [list(row) for row in rows_as_tuples(full_pred)[:20]]

                record["systems"][system] = json_safe(outcome.__dict__)
                status = "OK" if outcome.execution_match else "FAIL"
                print(
                    f"  {system:<8} {status:<4} tools={outcome.tool_calls:<2} "
                    f"tokens={outcome.input_tokens}/{outcome.output_tokens} "
                    f"{outcome.latency_ms:.0f}ms"
                )
            fh.write(json.dumps(json_safe(record), ensure_ascii=False) + "\n")
            fh.flush()
            records.append(record)

    md_path.write_text(summarize(records, systems), encoding="utf-8")
    print(f"\nDone. JSONL: {jsonl_path}")
    print(f"Report: {md_path}")


if __name__ == "__main__":
    main()
