# Backend `src`

Thư mục `src` chứa backend FastAPI, pipeline agent, auth, service layer và database adapters của SQL Agents.

## Điểm vào ứng dụng

- `app.py`: tạo FastAPI app, mount router, cấu hình CORS và mount frontend build nếu có.
- `core/configs.py`: đọc cấu hình môi trường.
- `core/logger.py`: logging.
- `core/observability.py`: cấu hình LangSmith/tracing nếu bật.

## Kiến trúc thư mục

```text
src/
  adapters/              Adapter LLM và database nguồn phân tích
  auth/                  Auth, session, user, admin, role, permission
  core/                  Config, logger, observability
  domains/               Kiểu domain chung
  pipelines/agents/      Multi-agent graph, prompts, nodes, tools
  routers/               FastAPI routers
  services/              Service layer nghiệp vụ
```

## Metadata DB và user DB

Repo phân biệt rõ hai loại database:

- Metadata DB: PostgreSQL nội bộ của app, chứa user, workspace, connection, conversation, memory, audit, Knowledge, Dashboard.
- User DB: database phân tích do người dùng kết nối, ví dụ PostgreSQL, MySQL hoặc SQLite.

SQL agent chỉ được truy cập user DB thông qua active connection. Metadata DB không được expose cho agent người dùng.

## Storage v2

Storage v2 dùng schema app riêng trong metadata DB:

```text
APP_DB_SCHEMA=app
```

Các bảng app được tạo bằng Alembic. Không nên tạo bảng runtime bằng raw SQL trong service.

Các domain chính:

- organizations.
- workspaces.
- workspace members.
- roles và permissions.
- connections.
- conversation threads/messages.
- agent runs, tool calls, artifacts.
- memory items và embeddings.
- knowledge.
- dashboard.
- audit events.
- deletion jobs.

## Service layer

Service layer nằm trong `src/services` và là nơi xử lý nghiệp vụ:

- resolve workspace context.
- kiểm tra permission.
- mã hóa/giải mã secret khi cần.
- gọi repository hoặc adapter.
- giữ router mỏng.

## Agent pipeline

Pipeline agent nằm ở `src/pipelines/agents`:

- `graph.py`: điều phối graph.
- `registry.py`: registry agent.
- `nodes/`: node cho SQL, Analysis, Schema Advisor, Brainstorm.
- `prompts/`: prompt theo agent.
- `tools/`: SQL tool và chart tool.

## Chạy backend

```bash
uv run uvicorn src.app:app --host 127.0.0.1 --port 8000
```

Nếu port 8000 đã được dùng, chọn port khác hoặc dừng process cũ.

## Migration

```bash
uv run alembic upgrade head
```

Nếu metadata database chưa tồn tại:

```bash
uv run python scripts/create_meta_db.py
uv run alembic upgrade head
```

## Kiểm thử

```bash
uv run python -m unittest discover tests
```

Khi thay đổi auth, workspace, guardrail hoặc storage, cần bổ sung test tenant isolation và permission.
