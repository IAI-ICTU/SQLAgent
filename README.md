# SQL Agents

SQL Agents là hệ thống trợ lý dữ liệu agentic cho cơ sở dữ liệu quan hệ. Người dùng đăng nhập, chọn workspace, kết nối database phân tích, rồi đặt câu hỏi bằng ngôn ngữ tự nhiên. Backend sẽ định tuyến câu hỏi tới agent phù hợp để sinh SQL, phân tích kết quả, tư vấn schema, gợi ý câu hỏi tiếp theo hoặc xử lý yêu cầu nhiều bước.

Hệ thống được thiết kế như một ứng dụng full-stack:

- **Backend**: FastAPI, SQLAlchemy async, Alembic, LangChain, LangGraph, SSE streaming.
- **Frontend**: React 18, Vite, React Router, Zustand, TanStack Query, React Flow, i18next.
- **Metadata DB**: PostgreSQL riêng, mặc định `sql_agents_meta`, schema `app`.
- **User database**: database phân tích do người dùng kết nối, hỗ trợ PostgreSQL, MySQL và SQLite.
- **Benchmark tooling**: Spider/BIRD, compound analytical task, orchestrator routing, guardrail và API/SSE smoke.

Điểm quan trọng nhất: metadata DB và user database được tách biệt. Auth, session, workspace, connection, knowledge, dashboard, memory và audit nằm trong metadata DB; agent chỉ truy vấn user database thông qua active connection của workspace và bị giới hạn bởi guardrail.

## Tính Năng

- **Multi-agent orchestration**: rules-first router + LLM fallback cho các intent `chat`, `sql`, `analysis`, `schema`, `brainstorm`.
- **SQL Agent**: sinh và thực thi SQL đọc, có schema tool, SQL validation và self-correction loop.
- **Analysis Agent**: phân tích trend/comparison/anomaly/driver; có các tool `detect_anomalies`, `compare_periods`, `decompose_change` và chart artifact.
- **Schema Advisor Agent**: tư vấn PK/FK/index/normalization bằng các tool metadata-read, không chạy arbitrary SQL.
- **Brainstorm Agent**: gợi ý câu hỏi khám phá dữ liệu dựa trên schema.
- **Planner Agent**: phân rã yêu cầu nhiều bước thành các step SQL/Analysis, có luồng preview plan trước khi chạy.
- **Model providers**: `direct` mode cho OpenAI/Anthropic/Gemini và `openrouter` mode cho OpenRouter.
- **Workspace + RBAC**: organization, workspace, member, role, permission.
- **Knowledge base**: instruction và SQL pair few-shot theo workspace.
- **Conversation memory**: thread, turn, agent run, tool call, artifact và memory item.
- **Dashboard**: pin SQL/query thành tile và refresh dữ liệu.
- **Guardrails**: chặn DDL/DML/multi-statement, metadata DB access, table ngoài imported scope và SQL hallucination mức cơ bản.
- **Observability**: LangSmith optional cho app runtime và benchmark.

## Yêu Cầu

- Python `3.11+`
- `uv`
- Node.js `18+`
- npm
- Docker Desktop nếu chạy PostgreSQL local

Kiểm tra:

```powershell
python --version
uv --version
node --version
npm --version
docker --version
```

## Chạy Local

Các lệnh dưới đây chạy từ thư mục gốc repo bằng PowerShell.

### 1. Tạo `.env`

```powershell
Copy-Item .env.example .env
```

Cấu hình tối thiểu:

```env
ENVIRONMENT=development
APP_SECRET_KEY=change-me-min-32-chars-random-string
APP_BASE_URL=http://localhost:8000
FRONTEND_BASE_URL=http://localhost:5173
DEBUG=true
LOG_LEVEL=INFO

SESSION_COOKIE_NAME=sa_session
SESSION_TTL_DAYS=30
SESSION_COOKIE_SECURE=false

POSTGRES_HOST=localhost
POSTGRES_PORT=5433
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=sql_agents
METADATA_DB_URL=postgresql+asyncpg://postgres:postgres@localhost:5433/sql_agents_meta

OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=https://api.openai.com/v1
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
OPENROUTER_API_KEY=
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=openrouter:openai/gpt-5.4-mini

LANGSMITH_TRACING=false
LANGSMITH_API_KEY=

GUARDRAIL_SCOPE_ENABLED=true
GUARDRAIL_SCOPE_LLM=false
GUARDRAIL_SCOPE_MODEL=gpt-4o-mini
GUARDRAIL_SCOPE_THRESHOLD=0.7
```

Ghi chú:

- Đổi `APP_SECRET_KEY` thành chuỗi ổn định riêng. Nếu key đổi, session và credential đã mã hóa trước đó có thể không đọc lại được.
- Dùng cùng một host cho backend/frontend, nên giữ `localhost` nhất quán. Trộn `localhost` và `127.0.0.1` dễ gây lỗi cookie/OAuth.
- Backend vẫn khởi động nếu thiếu LLM key, nhưng chat sẽ lỗi cho tới khi cấu hình key trong `.env` hoặc Settings UI.

### 2. Khởi động PostgreSQL

```powershell
docker compose up -d postgres
```

Container mặc định:

- Image: `ankane/pgvector:latest`
- Container: `sql-agents-db`
- Host port: `5433`
- User/password: `postgres` / `postgres`
- User database: `sql_agents`
- Metadata database: `sql_agents_meta`

Kiểm tra:

```powershell
docker ps
docker exec sql-agents-db psql -U postgres -d sql_agents -c "SELECT 1;"
```

Nếu metadata DB chưa tồn tại:

```powershell
uv run python -m scripts.create_meta_db
```

### 3. Cài backend và migrate

```powershell
uv sync
uv run python -m scripts.create_meta_db
uv run alembic upgrade head
```

Kiểm tra metadata schema:

```powershell
docker exec sql-agents-db psql -U postgres -d sql_agents_meta -c "\dt app.*"
```

### 4. Chạy backend

```powershell
uv run uvicorn src.app:app --reload --host localhost --port 8000
```

API chạy tại:

```text
http://localhost:8000
```

Health check:

```powershell
Invoke-RestMethod http://localhost:8000/api/health
```

### 5. Chạy frontend

Mở terminal thứ hai:

```powershell
cd frontend
npm install
npm run dev -- --host localhost --port 5173
```

Frontend chạy tại:

```text
http://localhost:5173
```

## Sử Dụng Lần Đầu

1. Mở `http://localhost:5173`.
2. Đăng ký bằng email/password hoặc OAuth nếu đã cấu hình Google/GitHub.
3. Vào **Databases** và tạo connection tới database phân tích.
4. Test connection, save và activate connection.
5. Vào **Settings -> Model Providers** để chọn mode và cấu hình API key.
6. Vào **Workspace** và đặt câu hỏi dữ liệu.

Ví dụ connection PostgreSQL local:

```text
Type:     PostgreSQL
Host:     localhost
Port:     5433
Database: sql_agents
Username: postgres
Password: postgres
Schema:   public
```

Ví dụ câu hỏi:

```text
How many active employees work in the Engineering department?
```

```text
Phân tích doanh thu theo tháng và chỉ ra xu hướng bất thường.
```

Nếu API trả `409` hoặc app chuyển về `/databases`, user hiện tại chưa có active connection trong workspace.

## Kiến Trúc Runtime

Luồng `/api/query`:

```text
Frontend /workspace
  -> POST /api/query (SSE)
  -> auth + workspace permission
  -> active database connection
  -> input/scope/routing guardrails
  -> orchestrator route
  -> memory + knowledge + database freshness context
  -> selected agent
  -> tool calls
  -> result/message/done SSE events
  -> persist conversation, agent run, tool calls, artifacts
```

Mapping intent:

| Intent | Agent |
|---|---|
| `chat` | Orchestrator direct response |
| `sql` | `sql_agent_with_retry` |
| `analysis` | `analysis_agent` |
| `schema` | `schema_advisor_agent` |
| `brainstorm` | `brainstorm_agent` |
| `planner` | `planner_agent`, chỉ khi gọi Plan mode/direct |

SSE events chính:

```text
route -> start -> token/tool_start/tool_end/result/message -> done
```

## API Chính

| Endpoint | Mục đích |
|---|---|
| `GET /api/health` | kiểm tra backend và database mặc định |
| `GET /api/schema` | introspect active user database |
| `GET /api/tables/preview` | preview bảng |
| `GET /api/agents` | danh sách agent profiles |
| `POST /api/route` | route-only, không chạy agent |
| `POST /api/planner/plan` | tạo plan preview |
| `POST /api/query` | route và stream agent qua SSE |
| `POST /api/agents/{name}` | gọi trực tiếp `sql`, `analysis`, `schema`, `brainstorm`, `planner` |
| `/api/connections` | quản lý database connection |
| `/api/threads` | conversation threads |
| `/api/knowledge/*` | instruction và SQL pairs |
| `/api/dashboard/*` | dashboard và tiles |
| `/api/model-providers/*` | mode, API key, model preferences |
| `/api/workspaces/*` | list/switch workspace |
| `/api/admin/*` | admin users, audit, metadata schema |

## Model Providers

Mode `direct` dùng API key trực tiếp của từng provider:

- OpenAI: `gpt-5.5`, `gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`, `gpt-5.1`, `gpt-5-mini`, `gpt-4.1`, `gpt-4o-mini`
- Anthropic: `anthropic:claude-opus-4-7`, `anthropic:claude-sonnet-4-6`, `anthropic:claude-haiku-4-5-20251001`
- Google Gemini: `google_genai:gemini-2.5-pro`, `google_genai:gemini-2.5-flash`, `google_genai:gemini-2.5-flash-lite`

Mode `openrouter` dùng `OPENROUTER_API_KEY` hoặc key người dùng lưu trong Settings, với model prefix `openrouter:`.

Registry model nằm ở [src/services/model_registry.py](src/services/model_registry.py).

## CLI Agent

`main.py` chạy một câu hỏi trực tiếp qua agent profile, không dùng web UI, workspace hoặc saved connection.

```powershell
uv run python main.py --list-agents
uv run python main.py "How many active employees work in the Engineering department?"
uv run python main.py --agent sql_agent_with_retry --model gpt-4o-mini "List top 5 projects by allocation."
```

CLI dùng `POSTGRES_*` trong `.env`.

## Benchmark

Repo có ba nhóm benchmark chính:

### 1. Output-correctness

Đo agent sinh SQL đúng kết quả hay không.

- Dataset: Spider 1.0, BIRD MINIDEV.
- Metric: EX, EM, Invalid Prediction Rate, latency, token, cost.
- Script chính: `scripts/benchmark/run.py`, `scripts/benchmark/run_experiment.py`, `scripts/benchmark/evaluate.py`, `scripts/benchmark/extra_metrics.py`.

```powershell
uv run python -m scripts.benchmark.run --db-id concert_singer --limit 5
uv run python -m scripts.benchmark.run_experiment `
  --manifest scripts/benchmark/experiments/spider_retry_ablation.toml
```

### 2. Process-correctness

Đo Analysis Agent chọn đúng tool chuyên dụng hay không.

- Dataset: 14 câu tiếng Việt trên BIRD `financial`.
- Metric: Tool-Routing Accuracy, Specialized Tool Usage Rate, Final Answer Rate.
- Variants: `tools_off`, `tools_on`, `tools_on_few_shot`.

```powershell
uv run python -m scripts.manual_test_analysis --dataset bird_financial --ablation `
  --save reports/analysis_bird_financial_ablation.json
```

### 3. Operational benchmark

Đo routing, guardrail, API/SSE và chi phí vận hành.

```powershell
uv run python -m scripts.benchmark.run_orchestrator_eval `
  --out reports/benchmark_v1/orchestrator_routing.md

uv run python -m scripts.benchmark.run_guardrail_eval `
  --out reports/benchmark_v1/guardrail.md

uv run python -m scripts.benchmark.api_workflow_smoke `
  --email thesis-smoke@example.com `
  --password "ChangeMe123!"
```

Dashboard benchmark local:

```powershell
uv run python scripts/benchmark/dashboard_server.py
```

Mở `http://localhost:5099`.

## Kiểm Thử Và Build

Backend:

```powershell
uv run python -m unittest discover tests
```

Frontend:

```powershell
cd frontend
npm run build
```

Migration:

```powershell
uv run alembic upgrade head
```

Production local:

```powershell
cd frontend
npm run build
cd ..
uv run uvicorn src.app:app --host 0.0.0.0 --port 8000
```

Khi `frontend/dist` tồn tại, backend mount React SPA ở `/`.

## Cấu Trúc Repo

```text
src/
  app.py                       FastAPI entrypoint
  routers/                     API routers
  auth/                        auth, sessions, OAuth, RBAC, admin
  services/                    business logic, guardrails, memory, providers
  adapters/
    database/                  PostgreSQL, MySQL, SQLite clients
    llms/                      LangChain provider builders
  pipelines/agents/
    profiles.py                agent profile registry
    registry.py                agent builder dispatch
    nodes/                     SQL, retry, analysis, schema, brainstorm, planner
    prompts/                   system prompts
    tools/                     SQL, schema, analysis, chart tools
  core/                        config, logger, observability
  domains/                     contracts

frontend/
  src/
    routes/                    Home, Workspace, Databases, Settings, Help, Admin
    components/                chat, schema, dashboard, data modeling
    api/                       fetch clients
    store/                     Zustand stores
    i18n/                      en/vi locales
    styles/                    CSS tokens and globals

scripts/
  create_meta_db.py            bootstrap metadata DB
  promote_admin.py             promote admin user
  benchmark/                   benchmark pipeline
  seed/                        seed/expansion SQL scripts

alembic/versions/              migration history
tests/                         unittest regression tests
```

## Admin

Bootstrap admin bằng `.env`:

```env
INITIAL_ADMIN_EMAILS=you@example.com
```

Restart backend rồi đăng nhập lại bằng email đó. Hoặc promote user đã tồn tại:

```powershell
uv run python -m scripts.promote_admin you@example.com
```

Admin pages:

```text
http://localhost:5173/admin
http://localhost:5173/admin/users
http://localhost:5173/admin/schema
```

## Troubleshooting

### Không kết nối được PostgreSQL

```powershell
docker ps
docker logs sql-agents-db
docker exec sql-agents-db psql -U postgres -d sql_agents -c "SELECT 1;"
```

### Alembic báo `sql_agents_meta` không tồn tại

```powershell
uv run python -m scripts.create_meta_db
uv run alembic upgrade head
```

### Login được nhưng chat lỗi `409`

User/workspace hiện tại chưa có active connection. Vào `/databases`, tạo connection, test, save và activate.

### Chat lỗi missing API key hoặc model không hợp lệ

Kiểm tra **Settings -> Model Providers**:

- `direct`: cần key của provider chứa model đang chọn.
- `openrouter`: chỉ dùng OpenRouter key và model `openrouter:*`.

Nếu sửa `.env`, restart backend.

### OAuth hoặc cookie lỗi

Không trộn `localhost` và `127.0.0.1`. Giữ:

```env
APP_BASE_URL=http://localhost:8000
FRONTEND_BASE_URL=http://localhost:5173
```

### User database có bảng `users` nhưng không thấy

Business table tên `users` vẫn phải visible. Nếu bị ẩn, kiểm tra `INTERNAL_APP_TABLES` hoặc `INTERNAL_SCHEMA_TABLES`.

### SQL bị chặn trước khi chạy

`execute_sql` đi qua guardrail và schema validation. DDL/DML/multi-statement bị chặn; bảng/cột hallucinated trả lỗi validation để SQL agent có cơ hội retry.

### Reset dữ liệu dev

Nếu chỉ muốn làm sạch dữ liệu app nội bộ, reset metadata DB `sql_agents_meta`, không drop user database phân tích:

1. Dừng backend.
2. Drop/recreate `sql_agents_meta`.
3. Chạy `uv run alembic upgrade head`.
4. Login lại và tạo active connection mới.
