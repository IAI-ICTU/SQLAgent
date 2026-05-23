"""Smoke benchmark for the production API/SSE agent workflow.

This script exercises the same path used by the frontend chat UI:

1. Authenticate via /api/auth/login or /api/auth/register.
2. Optionally ensure the user has an active database connection.
3. Call /api/route for intent-routing smoke cases.
4. Call /api/query and collect server-sent events for end-to-end cases.
5. Write machine-readable JSON plus a compact Markdown report.

It is intentionally small. Spider/BIRD already measure SQL execution
accuracy; this benchmark measures whether the production HTTP workflow is
wired correctly: auth, workspace, active connection, route event, agent
streaming events, tool events, final message, and done/error status.

Usage:

    uv run python -m scripts.benchmark.api_workflow_smoke \
        --email thesis-smoke@example.com --password "ChangeMe123!"

The backend must already be running, for example:

    uv run uvicorn src.app:app --reload
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv(override=True)


DEFAULT_BASE_URL = os.environ.get("API_WORKFLOW_BASE_URL", "http://localhost:8000")
DEFAULT_EMAIL = os.environ.get("API_WORKFLOW_EMAIL", "thesis-smoke@example.com")
DEFAULT_PASSWORD = os.environ.get("API_WORKFLOW_PASSWORD", "ChangeMe123!")
DEFAULT_OUT = Path("reports/api_workflow_smoke.json")
DEFAULT_MARKDOWN = Path("reports/api_workflow_smoke.md")


@dataclass(frozen=True)
class RouteCase:
    case_id: str
    question: str
    expected_intent: str


@dataclass(frozen=True)
class StreamCase:
    case_id: str
    question: str
    expected_target: str
    force_agent: str | None = None
    required_events: tuple[str, ...] = ("route", "start", "message", "done")
    required_tools: tuple[str, ...] = ()


@dataclass
class CaseResult:
    case_id: str
    ok: bool
    expected: str | None = None
    actual: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    latency_ms: int | None = None


ROUTE_CASES: tuple[RouteCase, ...] = (
    RouteCase(
        case_id="route_chat",
        question="Chào bạn, bạn làm được gì?",
        expected_intent="chat",
    ),
    RouteCase(
        case_id="route_sql",
        question="Có bao nhiêu nhân viên trong database?",
        expected_intent="sql",
    ),
    RouteCase(
        case_id="route_analysis",
        question="Phân tích xu hướng lương theo phòng ban.",
        expected_intent="analysis",
    ),
    RouteCase(
        case_id="route_schema",
        question="Schema public có những bảng nào và khóa ngoại ra sao?",
        expected_intent="schema",
    ),
    RouteCase(
        case_id="route_brainstorm",
        question="Tôi nên hỏi những câu hỏi dữ liệu nào tiếp theo?",
        expected_intent="brainstorm",
    ),
)


STREAM_CASES: tuple[StreamCase, ...] = (
    StreamCase(
        case_id="stream_chat_auto",
        question="Chào bạn, trả lời ngắn bằng tiếng Việt.",
        expected_target="orchestrator",
        force_agent=None,
        required_events=("route", "start", "message", "done"),
    ),
    StreamCase(
        case_id="stream_sql_direct",
        question="Có bao nhiêu nhân viên? Hãy chạy truy vấn SQL cần thiết và trả lời ngắn.",
        expected_target="sql",
        force_agent="sql",
        required_events=("route", "start", "tool_start", "tool_end", "message", "done"),
        required_tools=("execute_sql",),
    ),
    StreamCase(
        case_id="stream_analysis_direct",
        question="Phân tích ngắn gọn xu hướng lương theo phòng ban.",
        expected_target="analysis",
        force_agent="analysis",
        required_events=("route", "start", "message", "done"),
    ),
    StreamCase(
        case_id="stream_schema_direct",
        question="Kiểm tra schema public và tóm tắt bảng, khóa chính, khóa ngoại.",
        expected_target="schema",
        force_agent="schema",
        required_events=("route", "start", "tool_start", "tool_end", "message", "done"),
        required_tools=("get_schema",),
    ),
    StreamCase(
        case_id="stream_brainstorm_direct",
        question="Gợi ý 5 câu hỏi tiếp theo để hiểu database này tốt hơn.",
        expected_target="brainstorm",
        force_agent="brainstorm",
        required_events=("route", "start", "message", "done"),
    ),
)


class ApiError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, body: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


class ApiClient:
    def __init__(self, base_url: str, *, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar)
        )

    def get_json(self, path: str) -> Any:
        return self.request_json("GET", path)

    def post_json(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request_json("POST", path, payload)

    def patch_json(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request_json("PATCH", path, payload)

    def request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url(path),
            data=body,
            method=method,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            raise ApiError(
                f"{method} {path} failed with HTTP {exc.code}",
                status=exc.code,
                body=text,
            ) from exc
        except urllib.error.URLError as exc:
            raise ApiError(f"{method} {path} failed: {exc.reason}") from exc
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ApiError(f"{method} {path} returned non-JSON body: {text[:300]}") from exc

    def stream_sse(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        max_seconds: float,
    ) -> list[dict[str, Any]]:
        req = urllib.request.Request(
            self._url(path),
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Accept": "text/event-stream",
                "Content-Type": "application/json",
            },
        )
        started = time.monotonic()
        events: list[dict[str, Any]] = []
        data_lines: list[str] = []
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                while True:
                    if time.monotonic() - started > max_seconds:
                        raise ApiError(f"SSE stream exceeded {max_seconds:.0f}s")
                    raw = resp.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                        continue
                    if line == "":
                        if not data_lines:
                            continue
                        text = "\n".join(data_lines)
                        data_lines = []
                        try:
                            event = json.loads(text)
                        except json.JSONDecodeError:
                            event = {"type": "bad_json", "raw": text}
                        events.append(event)
                        if event.get("type") in {"done", "error"}:
                            break
        except socket.timeout as exc:
            raise ApiError(f"SSE stream timed out after {self.timeout:.0f}s") from exc
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            raise ApiError(
                f"POST {path} failed with HTTP {exc.code}",
                status=exc.code,
                body=text,
            ) from exc
        except urllib.error.URLError as exc:
            raise ApiError(f"POST {path} failed: {exc.reason}") from exc
        return events

    def _url(self, path: str) -> str:
        return urllib.parse.urljoin(self.base_url + "/", path.lstrip("/"))


def login_or_register(
    client: ApiClient,
    *,
    email: str,
    password: str,
    register_if_needed: bool,
) -> dict[str, Any]:
    me = client.get_json("/api/auth/me")
    if me.get("authenticated"):
        return me["user"]

    try:
        payload = client.post_json("/api/auth/login", {"email": email, "password": password})
        return payload["user"]
    except ApiError as exc:
        if exc.status not in {401, 404} or not register_if_needed:
            raise

    try:
        payload = client.post_json(
            "/api/auth/register",
            {"email": email, "password": password, "name": "Thesis API smoke"},
        )
        return payload["user"]
    except ApiError as exc:
        if exc.status != 409:
            raise
        payload = client.post_json("/api/auth/login", {"email": email, "password": password})
        return payload["user"]


def ensure_active_connection(client: ApiClient, *, connection_name: str) -> dict[str, Any] | None:
    active = client.get_json("/api/connections/active")
    if active:
        return active

    connections = client.get_json("/api/connections") or []
    for conn in connections:
        if conn.get("name") == connection_name:
            return client.post_json(f"/api/connections/{conn['id']}/activate", {})

    payload = {
        "name": connection_name,
        "db_type": "postgresql",
        "host": os.environ.get("POSTGRES_HOST", "localhost"),
        "port": int(os.environ.get("POSTGRES_PORT", "5433")),
        "username": os.environ.get("POSTGRES_USER", "postgres"),
        "password": os.environ.get("POSTGRES_PASSWORD", "postgres"),
        "database": os.environ.get("POSTGRES_DB", "sql_agents"),
        "ssl_mode": None,
        "extras": None,
    }
    created = client.post_json("/api/connections", payload)
    return client.post_json(f"/api/connections/{created['id']}/activate", {})


def run_route_case(client: ApiClient, case: RouteCase, *, thread_prefix: str) -> CaseResult:
    started = time.perf_counter()
    try:
        payload = client.post_json(
            "/api/route",
            {
                "question": case.question,
                "thread_id": f"{thread_prefix}-{case.case_id}",
                "memory_enabled": False,
                "history": [],
            },
        )
        actual = payload.get("intent")
        ok = actual == case.expected_intent
        return CaseResult(
            case_id=case.case_id,
            ok=ok,
            expected=case.expected_intent,
            actual=actual,
            details=payload,
            latency_ms=_elapsed_ms(started),
        )
    except Exception as exc:
        return CaseResult(
            case_id=case.case_id,
            ok=False,
            expected=case.expected_intent,
            error=_error_text(exc),
            latency_ms=_elapsed_ms(started),
        )


def run_stream_case(
    client: ApiClient,
    case: StreamCase,
    *,
    thread_prefix: str,
    stream_timeout: float,
    model_overrides: dict[str, str],
) -> CaseResult:
    started = time.perf_counter()
    try:
        events = client.stream_sse(
            "/api/query",
            {
                "question": case.question,
                "thread_id": f"{thread_prefix}-{case.case_id}",
                "memory_enabled": False,
                "force_agent": case.force_agent,
                "model_overrides": model_overrides,
                "history": [],
            },
            max_seconds=stream_timeout,
        )
        event_types = [str(ev.get("type")) for ev in events]
        tool_names = [
            str(ev.get("name"))
            for ev in events
            if ev.get("type") in {"tool_start", "tool_end"} and ev.get("name")
        ]
        route = next((ev for ev in events if ev.get("type") == "route"), {})
        actual_target = route.get("target_short") or route.get("intent") or route.get("agent")
        missing_events = [event for event in case.required_events if event not in event_types]
        missing_tools = [tool for tool in case.required_tools if tool not in tool_names]
        errors = [ev.get("message") for ev in events if ev.get("type") == "error"]
        ok = (
            actual_target == case.expected_target
            and not missing_events
            and not missing_tools
            and not errors
        )
        return CaseResult(
            case_id=case.case_id,
            ok=ok,
            expected=case.expected_target,
            actual=str(actual_target),
            details={
                "event_types": event_types,
                "tool_names": tool_names,
                "route": route,
                "missing_events": missing_events,
                "missing_tools": missing_tools,
                "errors": errors,
                "event_count": len(events),
                "last_event": events[-1] if events else None,
            },
            error="; ".join(str(err) for err in errors if err) or None,
            latency_ms=_elapsed_ms(started),
        )
    except Exception as exc:
        return CaseResult(
            case_id=case.case_id,
            ok=False,
            expected=case.expected_target,
            error=_error_text(exc),
            latency_ms=_elapsed_ms(started),
        )


def render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# API workflow smoke benchmark",
        "",
        f"- Generated at: `{payload['generated_at']}`",
        f"- Base URL: `{payload['base_url']}`",
        f"- User: `{payload['user'].get('email', '?')}`",
        f"- Active connection: `{payload.get('active_connection_name') or 'not checked'}`",
        "",
        "## Summary",
        "",
        f"- Route cases: **{payload['summary']['route_passed']} / {payload['summary']['route_total']}** passed",
        f"- Stream cases: **{payload['summary']['stream_passed']} / {payload['summary']['stream_total']}** passed",
        "",
        "## Route cases",
        "",
        "| case | expected | actual | ok | latency ms |",
        "|---|---:|---:|---:|---:|",
    ]
    for result in payload["route_results"]:
        lines.append(
            "| {case_id} | {expected} | {actual} | {ok} | {latency} |".format(
                case_id=result["case_id"],
                expected=result.get("expected") or "",
                actual=result.get("actual") or "",
                ok="yes" if result["ok"] else "NO",
                latency=result.get("latency_ms") or "",
            )
        )

    lines.extend([
        "",
        "## Stream cases",
        "",
        "| case | expected target | actual target | ok | event types | tool names | latency ms |",
        "|---|---:|---:|---:|---|---|---:|",
    ])
    for result in payload["stream_results"]:
        details = result.get("details") or {}
        lines.append(
            "| {case_id} | {expected} | {actual} | {ok} | {events} | {tools} | {latency} |".format(
                case_id=result["case_id"],
                expected=result.get("expected") or "",
                actual=result.get("actual") or "",
                ok="yes" if result["ok"] else "NO",
                events=_compact_sequence(details.get("event_types") or []),
                tools=_compact_sequence(details.get("tool_names") or []),
                latency=result.get("latency_ms") or "",
            )
        )

    failures = [
        result for result in payload["route_results"] + payload["stream_results"]
        if not result["ok"]
    ]
    if failures:
        lines.extend(["", "## Failures", ""])
        for result in failures:
            message = result.get("error") or json.dumps(result.get("details") or {}, ensure_ascii=False)
            lines.append(f"- `{result['case_id']}`: {message}")

    return "\n".join(lines) + "\n"


def _compact_sequence(items: list[str]) -> str:
    """Render repeated event/tool names compactly while preserving order."""
    if not items:
        return ""
    parts: list[str] = []
    last = items[0]
    count = 1
    for item in items[1:]:
        if item == last:
            count += 1
            continue
        parts.append(f"{last} x{count}" if count > 1 else last)
        last = item
        count = 1
    parts.append(f"{last} x{count}" if count > 1 else last)
    return ", ".join(parts)


def build_payload(
    *,
    base_url: str,
    user: dict[str, Any],
    active_connection: dict[str, Any] | None,
    route_results: list[CaseResult],
    stream_results: list[CaseResult],
    args: argparse.Namespace,
) -> dict[str, Any]:
    route_passed = sum(1 for result in route_results if result.ok)
    stream_passed = sum(1 for result in stream_results if result.ok)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "base_url": base_url,
        "user": user,
        "active_connection_name": (active_connection or {}).get("name"),
        "active_connection_database": (active_connection or {}).get("database"),
        "args": {
            "skip_route": args.skip_route,
            "skip_stream": args.skip_stream,
            "ensure_connection": not args.no_ensure_connection,
            "stream_timeout": args.stream_timeout,
        },
        "summary": {
            "route_total": len(route_results),
            "route_passed": route_passed,
            "route_accuracy": route_passed / len(route_results) if route_results else None,
            "stream_total": len(stream_results),
            "stream_passed": stream_passed,
            "stream_success_rate": stream_passed / len(stream_results) if stream_results else None,
        },
        "route_results": [asdict(result) for result in route_results],
        "stream_results": [asdict(result) for result in stream_results],
    }


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _error_text(exc: Exception) -> str:
    if isinstance(exc, ApiError) and exc.body:
        return f"{exc} | body={exc.body[:500]}"
    return f"{type(exc).__name__}: {exc}"


def _parse_model_overrides(value: str | None) -> dict[str, str]:
    if not value:
        return {}
    payload = json.loads(value)
    if not isinstance(payload, dict):
        raise ValueError("--model-overrides must be a JSON object")
    return {str(key): str(val) for key, val in payload.items() if str(val).strip()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Backend base URL.")
    parser.add_argument("--email", default=DEFAULT_EMAIL, help="Benchmark user email.")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="Benchmark user password.")
    parser.add_argument("--no-register", action="store_true", help="Do not auto-register the benchmark user.")
    parser.add_argument(
        "--no-ensure-connection",
        action="store_true",
        help="Do not create/activate a Postgres connection from POSTGRES_* env vars.",
    )
    parser.add_argument("--connection-name", default="Thesis API Workflow Smoke")
    parser.add_argument("--skip-route", action="store_true", help="Skip /api/route cases.")
    parser.add_argument("--skip-stream", action="store_true", help="Skip /api/query SSE cases.")
    parser.add_argument("--stream-timeout", type=float, default=180.0, help="Max seconds per SSE case.")
    parser.add_argument("--http-timeout", type=float, default=60.0, help="Socket timeout seconds.")
    parser.add_argument(
        "--model-overrides",
        default=None,
        help="Optional JSON object passed as QueryRequest.model_overrides.",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MARKDOWN)
    args = parser.parse_args()

    client = ApiClient(args.base_url, timeout=args.http_timeout)
    model_overrides = _parse_model_overrides(args.model_overrides)

    print(f"API base: {args.base_url}")
    user = login_or_register(
        client,
        email=args.email,
        password=args.password,
        register_if_needed=not args.no_register,
    )
    print(f"Authenticated as: {user.get('email')} ({user.get('id')})")

    active_connection = None
    if not args.no_ensure_connection:
        active_connection = ensure_active_connection(client, connection_name=args.connection_name)
        print(
            "Active connection: "
            f"{active_connection.get('name')} -> {active_connection.get('database')}"
        )

    route_results: list[CaseResult] = []
    stream_results: list[CaseResult] = []
    thread_prefix = f"api-smoke-{int(time.time())}"

    if not args.skip_route:
        for case in ROUTE_CASES:
            print(f"[route] {case.case_id}")
            route_results.append(run_route_case(client, case, thread_prefix=thread_prefix))

    if not args.skip_stream:
        for case in STREAM_CASES:
            print(f"[stream] {case.case_id}")
            stream_results.append(
                run_stream_case(
                    client,
                    case,
                    thread_prefix=thread_prefix,
                    stream_timeout=args.stream_timeout,
                    model_overrides=model_overrides,
                )
            )

    payload = build_payload(
        base_url=args.base_url,
        user=user,
        active_connection=active_connection,
        route_results=route_results,
        stream_results=stream_results,
        args=args,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.write_text(render_markdown(payload), encoding="utf-8")

    print(f"\nJSON: {args.out}")
    print(f"Markdown: {args.markdown}")
    print(
        "Summary: "
        f"route {payload['summary']['route_passed']}/{payload['summary']['route_total']}, "
        f"stream {payload['summary']['stream_passed']}/{payload['summary']['stream_total']}"
    )

    if (
        payload["summary"]["route_passed"] != payload["summary"]["route_total"]
        or payload["summary"]["stream_passed"] != payload["summary"]["stream_total"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
